"""Claude API calls through the `anthropic` package, imported only when used (server.md 10, 12.1, 12.3).

Clients are built with max_retries=0: the retry loop here sends the page's retry notices, and a cancel interrupts its
waits. A stream is cancelled by shutting its socket down, which wakes a reader blocked in recv (stream.close() alone
does not).
"""
from __future__ import annotations

import functools
import importlib.util
import logging
import re
import socket
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ..errors import LlmError
from ..jscompat import lone_to_fffd, u16slice
from ..model import EFFORTS
from . import Output, retry_after_ms
from .semaphore import cancelled

if TYPE_CHECKING:
    from . import CancelToken

log = logging.getLogger(__name__)

NO_SDK = 'Install the anthropic package (pip install anthropic)'
NO_KEY = ('No ANTHROPIC_API_KEY in .env, and no `ant auth login` sign-in was found. '
          'Add an API key in Engine settings.')
# Models that accept the server-side refusal fallback.
FALLBACK_MODELS = re.compile(r'claude-(fable-5-[12]|mythos-5-[12]|opus-5(-5)?|sonnet-5-5)')
FALLBACK_BETA = 'server-side-fallback-2026-07-01'
MAX_RETRIES = 4
TIMEOUT_S = 30 * 60
CONNECT_TIMEOUT_S = 10      # how long Node's fetch waits for a connection

_lock = threading.Lock()                    # a leaf: guards the three caches below
_clients: dict[str, Any] = {}               # apiKey + '\0' + baseUrl -> client
_retry1: dict[int, tuple[Any, Any]] = {}    # id(client) -> (client, client with one retry)
_effort_caps: dict[str, dict | None] = {}   # model -> capabilities.effort, None if unknown
_warned_socket = False


@functools.cache
def sdk_available() -> bool:
    """Whether the anthropic package can be imported."""
    return importlib.util.find_spec('anthropic') is not None


def client_for(a: dict) -> Any:
    """The SDK client for the anthropic settings section, one per (key, base URL)."""
    key = a['apiKey'] + '\0' + a['baseUrl']
    with _lock:
        client = _clients.get(key)
    if client is None:
        import anthropic
        opts: dict[str, Any] = {'max_retries': 0, 'timeout': anthropic.Timeout(TIMEOUT_S, connect=CONNECT_TIMEOUT_S)}
        if a['apiKey']:
            opts['api_key'] = a['apiKey']   # otherwise the SDK looks for an `ant auth login` profile
        if a['baseUrl']:
            opts['base_url'] = a['baseUrl']
        client = anthropic.Anthropic(**opts)
        with _lock:
            client = _clients.setdefault(key, client)
    return client


def retry1(client: Any) -> Any:
    """The same client with one automatic retry (for the effort lookup and the model list)."""
    with _lock:
        hit = _retry1.get(id(client))
        if hit is not None and hit[0] is client:
            return hit[1]
    r = client.with_options(max_retries=1)
    with _lock:
        _retry1[id(client)] = (client, r)
    return r


def clear_clients() -> None:
    """Forgets every client (the key or base URL changed, or a sign-in should be looked up again)."""
    with _lock:
        _clients.clear()
        _retry1.clear()


def bump_effort(e: str) -> str:
    """One effort level up, for "deep" requests. With no effort set, ask for high."""
    if not e:
        return 'high'
    if e not in EFFORTS:
        return e
    return EFFORTS[min(EFFORTS.index(e) + 1, len(EFFORTS) - 1)]


def fit_effort(e: str, caps: dict | None) -> str:
    """The highest effort at or below e that the model accepts; '' if it takes none; e as asked if unknown."""
    if not e or not caps:
        return e
    if not caps.get('supported'):
        return ''
    for i in range(EFFORTS.index(e) if e in EFFORTS else -1, -1, -1):
        level = caps.get(EFFORTS[i])
        if level and level.get('supported'):
            return EFFORTS[i]
    return ''


def effort_caps_for(client: Any, model: str, cancel: CancelToken) -> dict | None:
    """The effort levels the model accepts (Models API capabilities.effort as a dict), cached per model; None when
    unknown. A 404 is remembered (e.g. a proxy without this endpoint); other errors are asked again next time."""
    with _lock:
        if model in _effort_caps:
            return _effort_caps[model]
    import anthropic
    caps = None
    try:
        info = retry1(client).models.retrieve(model, timeout=10)
        effort = getattr(getattr(info, 'capabilities', None), 'effort', None)
        caps = effort if effort is None or isinstance(effort, dict) else effort.model_dump()
        with _lock:
            _effort_caps[model] = caps
    except anthropic.APIStatusError as e:
        if e.status_code == 404:
            with _lock:
                _effort_caps[model] = None
    except Exception:
        log.debug('Effort lookup for %s failed', model, exc_info=True)
    if cancel.is_set():
        raise cancelled()
    return caps


def map_error(e: BaseException, a: dict, model: str | None = None) -> LlmError:
    """An SDK error as an error code and a sentence the user can act on (server.md 10.6), most specific first."""
    if isinstance(e, LlmError):
        return e
    import anthropic as sdk
    status = getattr(e, 'status_code', None)
    detail = u16slice(str(getattr(e, 'api_message', None) or e), 0, 400)
    if isinstance(e, sdk.CredentialsError) or (
            isinstance(e, TypeError) and 'Could not resolve authentication method' in str(e)):
        clear_clients()
        return LlmError('no_key', NO_KEY)
    if isinstance(e, TypeError):
        log.error('Claude API call failed', exc_info=e)
        return LlmError('error', str(e))
    if isinstance(e, UnicodeEncodeError):
        # the SDK writes the body as UTF-8 before anything is sent: sending it again cannot help
        return LlmError('bad_request', f'The request could not be sent: {detail}')
    if isinstance(e, sdk.AuthenticationError):
        if not a['apiKey']:
            clear_clients()   # let a fresh `ant auth login` be picked up next time
        return LlmError('auth', 'The Claude API rejected the API key (HTTP 401). Check ANTHROPIC_API_KEY in Engine '
                                'settings.' if a['apiKey'] else
                        'The Claude API rejected the saved sign-in (HTTP 401). Run `ant auth login` again, or add an '
                        'API key in Engine settings.')
    if isinstance(e, sdk.PermissionDeniedError):
        return LlmError('auth', f'This API key is not allowed to do that (HTTP 403): {detail}')
    if isinstance(e, sdk.NotFoundError):
        return LlmError('model_not_found',
                        f'The Claude API has no model "{model}" for this key. Choose another model in Engine settings.'
                        if model else 'The Claude API answered "not found" (HTTP 404). Check ANTHROPIC_BASE_URL.')
    if isinstance(e, sdk.RateLimitError):
        return LlmError('rate_limited', 'The Claude API rate limit was reached and retries ran out. Wait a minute and '
                                        'try again, or lower ANTHROPIC_CONCURRENCY.')
    if isinstance(e, sdk.APIStatusError) and status == 529:
        return LlmError('overloaded', 'Claude is overloaded right now and retries ran out. Try again in a few minutes.')
    if isinstance(e, sdk.BadRequestError):
        return LlmError('bad_request', f'The Claude API rejected the request: {detail}')
    if isinstance(e, sdk.ContentTooLargeError):
        return LlmError('bad_request', 'The text is too large for the Claude API (HTTP 413). Shorten it and try again.')
    if isinstance(e, sdk.APITimeoutError) and type(e.__cause__).__name__ != 'ConnectTimeout':
        return LlmError('timeout', 'The Claude API did not answer in time. Try again.')
    if isinstance(e, sdk.APIConnectionError):   # a connect that timed out too, as Node's fetch reports it
        return LlmError('unreachable', f"Can't reach the Claude API at {a['baseUrl']}. Check ANTHROPIC_BASE_URL and "
                                       'your connection.' if a['baseUrl'] else
                        "Can't reach the Claude API. Check your internet connection.")
    if isinstance(e, sdk.PaymentRequiredError):
        return LlmError('api_error', f'The Claude API reports a billing problem (HTTP 402): {detail}', 402)
    if isinstance(e, sdk.APIStatusError) and status < 400:
        # an error event inside a stream whose answer was HTTP 200: no status, as in the JS SDK, so a job retries it
        return LlmError('api_error', f'The Claude API returned an error: {detail}')
    if isinstance(e, sdk.APIError):
        return LlmError('api_error', f'The Claude API returned an error{f" (HTTP {status})" if status else ""}: '
                                     f'{detail}', status)
    return LlmError('api_error', f'The Claude API call failed: {detail}')


def _retry_wait(e: BaseException, attempt: int) -> tuple[float, str] | None:
    """(wait in ms, reason) when a failed attempt to open the stream is tried again; None when it is not."""
    import anthropic as sdk
    if attempt >= MAX_RETRIES:
        return None
    backoff = min(500 * 2 ** attempt, 8000)
    if isinstance(e, sdk.APIConnectionError):
        return backoff, 'Could not reach the Claude API.'
    if not isinstance(e, sdk.APIStatusError):
        return None
    status, headers = e.status_code, e.response.headers
    hint = headers.get('x-should-retry')
    if not (hint == 'true' or (hint != 'false' and (status in (408, 409, 429) or status >= 500))):
        return None
    ra = retry_after_ms(headers)
    why = ('The Claude API rate limit was reached.' if status == 429 else 'Claude is overloaded.' if status == 529
           else f'The Claude API answered HTTP {status}.')
    return (ra if ra is not None and 0 < ra <= 60_000 else backoff), why


def _closer(stream: Any) -> Callable[[], None]:
    def close() -> None:
        global _warned_socket
        try:
            ns = stream.response.extensions.get('network_stream')
            sock = ns.get_extra_info('socket') if ns is not None else None
        except Exception:
            sock = None
        if sock is None:
            if not _warned_socket:
                _warned_socket = True
                log.warning('Cancelling may wait for the next bytes from the Claude API (the SDK hides the socket).')
        else:
            try:
                sock.shutdown(socket.SHUT_RDWR)   # wakes a reader blocked in recv at once
            except OSError:
                pass
        try:
            stream.close()
        except Exception:
            pass
    return close


def _open(client: Any, params: dict, a: dict, out: Output) -> tuple[Any, Callable[[], None]]:
    """Opens the stream, retrying what the SDK would retry; returns it with the unregister of its cancel closer."""
    model = params['model']
    for attempt in range(MAX_RETRIES + 1):
        if out.cancel.is_set():
            raise cancelled()
        try:
            if FALLBACK_MODELS.fullmatch(model):
                # If the model declines for policy reasons, the API re-runs the request on its default fallback model.
                manager = client.beta.messages.stream(**params, betas=[FALLBACK_BETA], fallbacks='default')
            else:
                manager = client.messages.stream(**params)
            stream = manager.__enter__()
        except Exception as e:
            if out.cancel.is_set():
                raise cancelled() from e
            wait = _retry_wait(e, attempt)
            if wait is None:
                raise map_error(e, a, model) from e
            out.retry(attempt + 1, wait[0], wait[1] + ' Retrying.')
            if out.cancel.wait(wait[0] / 1000):
                raise cancelled() from e
            continue
        unregister = out.cancel.on_cancel(_closer(stream))   # runs the closer at once if already cancelled
        if out.cancel.is_set():
            raise cancelled()
        return stream, unregister
    raise AssertionError('unreachable')


def run(job: dict, cfg: dict, out: Output) -> dict:
    """One Messages request, streamed: {text, usage, stopReason, model}. Raises LlmError."""
    if not sdk_available():
        raise LlmError('no_sdk', NO_SDK)
    a = cfg['anthropic']
    model = job['model'] or a['model']
    try:
        client = client_for(a)
    except Exception as e:
        raise (LlmError('api_error', f'Could not set up the Claude API client: {e}') if a['apiKey']
               else LlmError('no_key', NO_KEY)) from e

    # A deep read asks for one level more; either way, send only a level this model accepts.
    want = bump_effort(a['effort']) if job['deep'] else a['effort']
    effort = fit_effort(want, effort_caps_for(client, model, out.cancel)) if want else want
    # No temperature/top_p/top_k (current models reject them) and no thinking parameter (adaptive by default).
    # The SDK writes UTF-8, which cannot hold a lone surrogate (the JS escapes it): send U+FFFD, as Ollama reads it.
    params: dict[str, Any] = {'model': model, 'max_tokens': a['maxTokens'],
                              'messages': [{'role': 'user', 'content': lone_to_fffd(job['prompt'])}]}
    if job['system']:
        params['system'] = lone_to_fffd(job['system'])
    oc: dict[str, Any] = {}
    if effort:
        oc['effort'] = effort
    if job['schema'] is not None:
        oc['format'] = {'type': 'json_schema', 'schema': job['schema']}
    if oc:
        params['output_config'] = oc

    out.start('anthropic', model)
    stream, unregister = _open(client, params, a, out)
    stopped = False
    try:
        for ev in stream:
            if ev.type == 'content_block_start':
                kind = getattr(ev.content_block, 'type', None)
                if kind in ('thinking', 'redacted_thinking'):
                    out.progress('thinking')
                elif kind == 'text':
                    out.progress('writing')
            elif ev.type == 'text':
                out.add_chars(ev.text, 'writing')
            elif ev.type == 'message_stop':
                stopped = True
        msg = stream.get_final_message() if stopped else None
    except Exception as e:
        if out.cancel.is_set():
            raise cancelled() from e
        raise map_error(e, a, model) from e
    finally:
        unregister()
        stream.close()
    if out.cancel.is_set():
        raise cancelled()
    if msg is None:
        # the body ended before message_stop (the JS SDK throws this): a dropped connection, so a job retries it
        raise LlmError('api_error', 'The Claude API call failed: stream ended without producing a Message with '
                                    'role=assistant')

    # Check stop_reason before reading content.
    if msg.stop_reason == 'refusal':
        details = getattr(msg, 'stop_details', None)
        cat = details.get('category') if isinstance(details, dict) else getattr(details, 'category', None)
        raise LlmError('refused', f'Claude declined this request{f" (category: {cat})" if cat else ""}. Try '
                                  'rephrasing the text, or use another engine.')
    if msg.stop_reason == 'max_tokens':
        raise LlmError('truncated', f"Claude's reply hit the {a['maxTokens']}-token output limit before it finished. "
                                    'Raise ANTHROPIC_MAX_TOKENS in .env, or analyse a shorter text.')
    if msg.stop_reason == 'model_context_window_exceeded':
        raise LlmError('truncated', f"The text and the reply together filled {model}'s context window, so the reply "
                                    'was cut off. Choose a model with a larger context window, or analyse a shorter '
                                    'text.')
    usage = msg.usage
    return {
        'text': ''.join(b.text for b in msg.content if b.type == 'text'),
        'usage': {'input': getattr(usage, 'input_tokens', None) or 0,
                  'output': getattr(usage, 'output_tokens', None) or 0},
        'stopReason': msg.stop_reason,
        'model': msg.model or model,
    }


def probe(cfg: dict) -> dict:
    """{ready, error, models}: one Models API call with no retry (server.md 12.1)."""
    if not sdk_available():
        return {'ready': False, 'error': NO_SDK, 'models': []}
    try:
        page = client_for(cfg['anthropic']).models.list(limit=1, timeout=10)
        return {'ready': True, 'error': '', 'models': [m.id for m in page.data]}
    except Exception as e:
        return {'ready': False, 'error': map_error(e, cfg['anthropic']).message, 'models': []}


def list_models(cfg: dict) -> list[dict]:
    """The first page of the Models API as [{id, name}], with one retry (server.md 12.3). Raises SDK errors."""
    page = retry1(client_for(cfg['anthropic'])).models.list(limit=100, timeout=15)
    return [{'id': m.id, 'name': m.display_name or m.id} for m in page.data]
