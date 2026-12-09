"""Model calls: one request to the Claude API or to Ollama, with queueing, progress, retries and cancellation.

Ports server.md 7-11 (the /api/llm flow, `openStream`, `Semaphore`) and llm.md 8 (`serverLLM`): `run_provider`
serves POST /api/llm and every job request; `call_model` is the job side, reporting to a JobCtx.
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
import weakref
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, Protocol

from ..errors import ApiError, LlmError
from ..jscompat import JS_WS, js_round, js_trim, now_ms, u16len
from ..settings import MODEL_RE, PROVIDERS
from .semaphore import FifoSemaphore, cancelled

if TYPE_CHECKING:
    from ..settings import Settings

log = logging.getLogger(__name__)

PROGRESS_EVERY_S = 0.5


class CancelToken:
    """Cancels one job attempt, /api/llm request or probe, and closes what it registered (sockets, waits)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._closers: dict[int, Callable[[], None]] = {}
        self._next = 0

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout_s: float) -> bool:
        """Sleeps up to timeout_s; True as soon as the token is cancelled."""
        return self._event.wait(timeout_s)

    def on_cancel(self, fn: Callable[[], None]) -> Callable[[], None]:
        """Registers a closer and returns an idempotent unregister. On a cancelled token fn runs at once."""
        with self._lock:
            if not self._event.is_set():
                key = self._next
                self._next += 1
                self._closers[key] = fn
                return lambda: self._unregister(key)
        _call(fn)
        return _noop

    def _unregister(self, key: int) -> None:
        with self._lock:
            self._closers.pop(key, None)

    def cancel(self) -> None:
        """Sets the token and runs every registered closer (after releasing the token's lock). Idempotent."""
        with self._lock:
            if self._event.is_set():
                return
            self._event.set()
            closers = list(self._closers.values())
            self._closers.clear()
        for fn in closers:
            _call(fn)


def _noop() -> None:
    pass


def _call(fn: Callable[[], None]) -> None:
    try:
        fn()
    except Exception:
        log.exception('A cancel callback failed')


class Sink(Protocol):
    """Where a provider reports a request's progress (the NDJSON lines of server.md 7.3, without done/error)."""
    cancel: CancelToken

    def queued(self, ahead: int) -> None: ...
    def start(self, provider: str, model: str) -> None: ...
    def progress(self, chars: int, phase: str) -> None: ...
    def retry(self, attempt: int, wait_ms: int, message: str) -> None: ...


class Output:
    """The helpers a provider writes through (openStream's): counts output characters, sends progress at most every
    0.5 s per phase, and announces retries only before any output arrived."""

    def __init__(self, sink: Sink) -> None:
        self.sink = sink
        self.cancel = sink.cancel
        self.chars = 0
        self._phase: str | None = None
        self._last = -1e9

    def start(self, provider: str, model: str) -> None:
        self.sink.start(provider, model)

    def progress(self, phase: str) -> None:
        now = time.monotonic()
        if phase == self._phase and now - self._last < PROGRESS_EVERY_S:
            return
        self._phase = phase
        self._last = now
        self.sink.progress(self.chars, phase)

    def add_chars(self, text: str, phase: str = 'writing') -> None:
        self.chars += u16len(text)
        self.progress(phase)

    def retry(self, attempt: int, wait_ms: float, message: str) -> None:
        if self.chars == 0:
            self.sink.retry(attempt, js_round(wait_ms), message)


_FLOAT = re.compile(f'[{JS_WS}]*([+-]?(?:Infinity|[0-9]+\\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\\.[0-9]+(?:[eE][+-]?[0-9]+)?))')


def _parse_float(s: str) -> float:
    """JavaScript parseFloat: the number at the start of s, NaN if there is none."""
    m = _FLOAT.match(s)
    return float(m[1].replace('Infinity', 'inf')) if m else math.nan


def retry_after_ms(headers: Any) -> float | None:
    """How long a 429/503/529 answer asks the client to wait (retry-after-ms, retry-after seconds or date), in ms."""
    ms = _parse_float(headers.get('retry-after-ms') or '')
    if ms > 0:
        return ms
    ra = headers.get('retry-after')
    if not ra:
        return None
    s = _parse_float(ra)
    if s == s:
        return s * 1000
    try:
        at = parsedate_to_datetime(ra).timestamp() * 1000 - now_ms()
    except (TypeError, ValueError, OverflowError):
        return None
    return at if at > 0 else None


# ---------------------------------------------------------------- semaphores, one pair per Settings

_sem_lock = threading.Lock()
_semaphores: weakref.WeakKeyDictionary[Settings, dict[str, FifoSemaphore]] = weakref.WeakKeyDictionary()


def _limit(ref: weakref.ref, provider: str) -> int:
    settings = ref()
    return settings.config()[provider]['concurrency'] if settings is not None else 1


def semaphore(settings: Settings, provider: str) -> FifoSemaphore:
    """The request semaphore of a provider; its size is that provider's concurrency setting."""
    with _sem_lock:
        sems = _semaphores.get(settings)
        if sems is None:
            ref = weakref.ref(settings)
            sems = _semaphores[settings] = {p: FifoSemaphore(lambda p=p: _limit(ref, p)) for p in PROVIDERS}
        return sems[provider]


def pump(settings: Settings, providers: list[str] | tuple[str, ...] = PROVIDERS) -> None:
    """Applies a concurrency change to queued requests at once (called after the settings changed)."""
    for p in providers:
        semaphore(settings, p).pump()


# ---------------------------------------------------------------- requests

def _bad(msg: str) -> ApiError:
    return ApiError(400, 'invalid', msg)


def validate_job(body: dict) -> dict:
    """POST /api/llm body -> {provider, model, prompt, system, schema, deep} (server.md 7.1); ApiError 400 invalid."""
    provider, model, prompt = body.get('provider'), body.get('model'), body.get('prompt')
    system, schema, deep = body.get('system'), body.get('schema'), body.get('deep')
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise _bad('"provider" must be "anthropic" or "ollama".')
    if model is not None and (not isinstance(model, str) or not MODEL_RE.fullmatch(model)):
        raise _bad('"model" must be a model name of up to 120 characters.')
    if not isinstance(prompt, str) or not js_trim(prompt):
        raise _bad('"prompt" must be a non-empty string.')
    if system is not None and not isinstance(system, str):
        raise _bad('"system" must be a string.')
    if schema is not None and not isinstance(schema, dict):
        raise _bad('"schema" must be a JSON Schema object.')
    if deep is not None and not isinstance(deep, bool):
        raise _bad('"deep" must be true or false.')
    return {'provider': provider, 'model': model or '', 'prompt': prompt, 'system': system or '',
            'schema': schema, 'deep': bool(deep)}


def run_provider(provider: str, job: dict, settings: Settings, sink: Sink) -> dict:
    """One model request (a validated job): waits for the provider's semaphore, re-reads the settings and runs it.
    Returns {text, usage: {input, output}, stopReason, model, warning?}; raises LlmError."""
    from . import anthropic, ollama
    cfg = settings.config()
    if provider == 'ollama' and not (job['model'] or cfg['ollama']['model']):
        raise LlmError('model_not_found', 'Choose an Ollama model in Engine settings.')
    release = semaphore(settings, provider).acquire(sink.cancel, sink.queued)
    try:
        if sink.cancel.is_set():
            raise cancelled()
        now = settings.config()   # settings may have changed while queued
        run = anthropic.run if provider == 'anthropic' else ollama.run
        try:
            return run(job, now, Output(sink))
        except LlmError:
            raise
        except Exception as e:
            log.exception('Unexpected error in a %s request', provider)
            raise LlmError('api_error', f'Unexpected error: {str(e) or type(e).__name__}') from e
    finally:
        release()


class _JobSink:
    """Reports a job's request to its JobCtx with the page's sub-status texts (serverLLM)."""

    def __init__(self, ctx: Any, who: str) -> None:
        self.ctx = ctx
        self.cancel = ctx.cancel
        self.who = who

    def queued(self, ahead: int) -> None:
        self.ctx.sub(f'Waiting for {self.who}: {ahead} request{"" if ahead == 1 else "s"} ahead' if ahead
                     else f'Waiting for {self.who}…')

    def start(self, provider: str, model: str) -> None:
        self.ctx.started(model)

    def progress(self, chars: int, phase: str) -> None:
        self.ctx.chars(chars, phase)

    def retry(self, attempt: int, wait_ms: int, message: str) -> None:
        self.ctx.sub(f'{message or "Busy"}; trying again in {max(1, js_round(wait_ms / 1000))} s')


def call_model(prompt: str, ctx: Any, schema: dict | None) -> str:
    """One model request of a job (serverLLM): the engine, model and deep flag come from ctx, its progress goes to
    ctx. Returns the reply text; raises LlmError."""
    provider = 'anthropic' if ctx.eng == 'api' else 'ollama'
    try:
        job = validate_job({'provider': provider, 'model': ctx.model or None, 'prompt': prompt, 'schema': schema,
                            'deep': bool(ctx.deep)})
    except ApiError as e:
        raise LlmError('bad_request', e.message, 400) from e
    who = 'Ollama' if provider == 'ollama' else 'the Claude API'
    result = run_provider(provider, job, ctx.settings, _JobSink(ctx, who))
    ctx.usage(result['usage'])
    if result.get('model'):
        ctx.started(result['model'])
    # Ollama filled its context, so it cut the start of the prompt: a map built from that would miss part of the text
    if result.get('warning'):
        raise LlmError('context_full', str(result['warning']))
    return result['text']
