"""providers: Claude API and Ollama calls against the Python mocks (11.4), the semaphore, cancellation and error mapping
(server.md 7-12; server tests 9-14, 17 and 18 at the provider level)."""
from __future__ import annotations

import contextlib
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from canon_beat_mapper import providers
from canon_beat_mapper.errors import ApiError, LlmError, retryable
from canon_beat_mapper.jscompat import parse_json
from canon_beat_mapper.providers import CancelToken, Output, retry_after_ms, run_provider, validate_job
from canon_beat_mapper.providers import anthropic as claude
from canon_beat_mapper.providers import ollama
from canon_beat_mapper.providers.semaphore import FifoSemaphore
from canon_beat_mapper.settings import Settings, format_env_value
from tests.mocks.mock_anthropic import KEY, start_mock_anthropic
from tests.mocks.mock_ollama import start_mock_ollama

needs_sdk = pytest.mark.skipif(not claude.sdk_available(), reason='the anthropic package is not installed')

STORY = ('Romeo meets Juliet at a feast. Juliet falls for Romeo at once. Tybalt sees Romeo and swears revenge. '
         'Romeo and Juliet marry in secret. Tybalt kills Mercutio in a fight. Romeo kills Tybalt and is banished. '
         'Juliet takes a potion to fake her death. Romeo finds Juliet and drinks poison. Juliet wakes and stabs herself.')
EXTRACT = f'You are a story analyst. Reply with only JSON.\n\nTITLE: Romeo and Juliet\nSTORY TEXT:\n<<<\n{STORY}\n>>>'
SCHEMA = {'type': 'object', 'properties': {'summary': {'type': 'string'}, 'events': {'type': 'array'}},
          'required': ['summary', 'events'], 'additionalProperties': True}


# ---------------------------------------------------------------- fixtures and helpers

def _reset(mock) -> None:
    mock.set_delay(0)
    mock.set_stall(0, 0)
    mock.set_header_delay(0)
    with mock.lock:
        mock.fails.clear()
        getattr(mock, 'breaks', []).clear()


@pytest.fixture(scope='module')
def _claude_server():
    mock = start_mock_anthropic()
    yield mock
    mock.close()


@pytest.fixture(scope='module')
def _ollama_server():
    mock = start_mock_ollama()
    yield mock
    mock.close()


@pytest.fixture
def cm(_claude_server):
    """The mock Claude API, reset after the test."""
    yield _claude_server
    _reset(_claude_server)


@pytest.fixture
def om(_ollama_server):
    """The mock Ollama, reset after the test."""
    yield _ollama_server
    _reset(_ollama_server)


@pytest.fixture(autouse=True)
def _fresh_clients(monkeypatch):
    # the SDK reads ANTHROPIC_* from the environment when the settings leave a value out
    for k in [k for k in os.environ if k.startswith('ANTHROPIC_')]:
        monkeypatch.delenv(k)
    monkeypatch.setattr(claude, '_effort_caps', {})
    claude.clear_clients()
    yield
    claude.clear_clients()


def settings_for(tmp_path: Path, cm=None, om=None, **env: str) -> Settings:
    values: dict[str, str] = {}
    if cm is not None:
        values |= {'ANTHROPIC_BASE_URL': cm.url, 'ANTHROPIC_API_KEY': KEY}
    if om is not None:
        values |= {'OLLAMA_HOST': om.url, 'OLLAMA_MODEL': 'mock-llm:1b'}
    values |= env
    path = Path(tempfile.mkdtemp(dir=tmp_path)) / '.env'
    path.write_text(''.join(f'{k}={format_env_value(v)}\n' for k, v in values.items()), encoding='utf-8')
    return Settings(str(path), {}, {})


class Lines:
    """A sink that keeps the lines /api/llm would have sent."""

    def __init__(self) -> None:
        self.cancel = CancelToken()
        self.lines: list[dict] = []

    def queued(self, ahead: int) -> None:
        self.lines.append({'type': 'queued', 'ahead': ahead})

    def start(self, provider: str, model: str) -> None:
        self.lines.append({'type': 'start', 'provider': provider, 'model': model})

    def progress(self, chars: int, phase: str) -> None:
        self.lines.append({'type': 'progress', 'chars': chars, 'phase': phase})

    def retry(self, attempt: int, wait_ms: int, message: str) -> None:
        self.lines.append({'type': 'retry', 'attempt': attempt, 'waitMs': wait_ms, 'message': message})

    def of(self, kind: str) -> list[dict]:
        return [x for x in self.lines if x['type'] == kind]


def call(settings: Settings, provider: str, sink: Lines | None = None, **body: Any) -> tuple[Any, Lines]:
    """One request; returns (result or LlmError, sink)."""
    sink = sink or Lines()
    try:
        job = validate_job({'provider': provider, 'prompt': 'hello', **body})
        return run_provider(provider, job, settings, sink), sink
    except LlmError as e:
        return e, sink


class Background:
    """call() on another thread."""

    def __init__(self, settings: Settings, provider: str, **body: Any) -> None:
        self.sink = Lines()
        self.result: Any = None
        self.ended_at = 0.0
        self.thread = threading.Thread(target=self._run, args=(settings, provider, body), daemon=True)
        self.thread.start()

    def _run(self, settings: Settings, provider: str, body: dict) -> None:
        self.result, _ = call(settings, provider, self.sink, **body)
        self.ended_at = time.monotonic()

    def join(self, timeout: float) -> Any:
        self.thread.join(timeout)
        assert not self.thread.is_alive(), 'the call did not end'
        return self.result


def wait_for(pred: Callable[[], Any], timeout: float = 5.0) -> None:
    end = time.monotonic() + timeout
    while not pred():
        if time.monotonic() > end:
            raise AssertionError('condition not met in time')
        time.sleep(0.01)


def closed_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


@contextlib.contextmanager
def silent_port() -> Iterator[int]:
    """A local port whose accept queue is full, so a new connection gets no answer (like a firewalled host)."""
    ls = socket.socket()
    ls.bind(('127.0.0.1', 0))
    ls.listen(0)
    port = ls.getsockname()[1]
    fill = [socket.socket() for _ in range(3)]
    for s in fill:
        s.setblocking(False)
        s.connect_ex(('127.0.0.1', port))
    time.sleep(0.2)
    try:
        yield port
    finally:
        for s in fill:
            s.close()
        ls.close()


def is_code(r: Any, code: str) -> bool:
    return isinstance(r, LlmError) and r.code == code


# ---------------------------------------------------------------- request validation and helpers

@pytest.mark.parametrize('body', [
    {'provider': 'nope', 'prompt': 'x'}, {'provider': 'ollama'}, {'provider': 'ollama', 'prompt': ' 　 '},
    {'provider': 'ollama', 'prompt': 'x', 'schema': [1]}, {'provider': 'anthropic', 'prompt': 'x', 'model': 'bad model!'},
    {'provider': 'anthropic', 'prompt': 'x', 'deep': 'yes'}, {'provider': 'anthropic', 'prompt': 'x', 'system': 5},
])
def test_validate_job_refuses(body):
    with pytest.raises(ApiError) as e:
        validate_job(body)
    assert (e.value.status, e.value.code) == (400, 'invalid')


def test_validate_job_normalises():
    assert validate_job({'provider': 'ollama', 'prompt': 'x', 'model': None, 'schema': {}, 'deep': None}) == {
        'provider': 'ollama', 'model': '', 'prompt': 'x', 'system': '', 'schema': {}, 'deep': False}


def test_retry_after_ms():
    assert retry_after_ms({'retry-after-ms': '1500'}) == 1500
    assert retry_after_ms({'retry-after-ms': '0', 'retry-after': '2'}) == 2000
    assert retry_after_ms({'retry-after': '1.5x'}) == 1500
    assert retry_after_ms({'retry-after': '0'}) == 0
    assert retry_after_ms({}) is None
    assert retry_after_ms({'retry-after': 'soon'}) is None
    assert retry_after_ms({'retry-after': 'Wed, 21 Oct 2015 07:28:00 GMT'}) is None
    later = time.strftime('%a, %d %b %Y %H:%M:%S GMT', time.gmtime(time.time() + 30))
    assert 25_000 < retry_after_ms({'retry-after': later}) <= 30_000


def test_cancel_token():
    t = CancelToken()
    calls: list = []
    unregister = t.on_cancel(lambda: calls.append('a'))
    t.on_cancel(lambda: 1 / 0)                      # a failing closer is logged, not raised
    t.on_cancel(lambda: calls.append('b'))
    unregister()
    assert not t.wait(0.01)
    t.cancel()
    t.cancel()
    assert calls == ['b'] and t.is_set() and t.wait(0)
    t.on_cancel(lambda: calls.append('late'))       # already cancelled: runs at once
    assert calls == ['b', 'late']


def test_output_throttles_progress_and_retries():
    sink = Lines()
    out = Output(sink)
    out.retry(1, 499.6, 'Busy.')
    out.add_chars('ab😀')
    out.add_chars('cd')                              # same phase within 0.5 s: no line
    out.add_chars('<x>', 'thinking')                 # a new phase: a line
    out.retry(2, 1000, 'late')                       # output already arrived: no retry line
    assert sink.lines == [{'type': 'retry', 'attempt': 1, 'waitMs': 500, 'message': 'Busy.'},
                          {'type': 'progress', 'chars': 4, 'phase': 'writing'},
                          {'type': 'progress', 'chars': 9, 'phase': 'thinking'}]


# ---------------------------------------------------------------- the semaphore

def _acquire_in_thread(sem: FifoSemaphore, token: CancelToken, log: list, name: str) -> dict:
    box: dict = {}

    def run() -> None:
        try:
            box['release'] = sem.acquire(token, lambda n: log.append((name, n)))
            log.append((name, 'in'))
        except LlmError as e:
            box['error'] = e
    box['thread'] = threading.Thread(target=run, daemon=True)
    box['thread'].start()
    return box


def test_semaphore_fifo_and_ahead():
    limit = [1]
    sem = FifoSemaphore(lambda: limit[0])
    log: list = []
    first = sem.acquire(CancelToken(), lambda n: log.append(('a', n)))
    b = _acquire_in_thread(sem, CancelToken(), log, 'b')
    wait_for(lambda: ('b', 1) in log)
    c = _acquire_in_thread(sem, CancelToken(), log, 'c')
    wait_for(lambda: ('c', 2) in log)
    first()
    first()                                          # idempotent
    wait_for(lambda: ('b', 'in') in log and ('c', 1) in log)
    assert ('c', 'in') not in log
    b['thread'].join(1)
    b['release']()
    wait_for(lambda: ('c', 'in') in log)
    c['release']()
    assert [x for x in log if x[0] == 'c'] == [('c', 2), ('c', 1), ('c', 'in')]
    assert not any(x[0] == 'a' for x in log)


def test_semaphore_cancel_and_raised_limit():
    limit = [1]
    sem = FifoSemaphore(lambda: limit[0])
    log: list = []
    held = sem.acquire(CancelToken(), lambda n: None)
    tb, tc = CancelToken(), CancelToken()
    b = _acquire_in_thread(sem, tb, log, 'b')
    c = _acquire_in_thread(sem, tc, log, 'c')
    wait_for(lambda: ('c', 2) in log)
    t0 = time.monotonic()
    tb.cancel()
    b['thread'].join(1)
    assert time.monotonic() - t0 < 0.5
    assert b['error'].code == 'cancelled' and b['error'].message == 'The request was cancelled.'
    wait_for(lambda: ('c', 1) in log)                # c moved up
    limit[0] = 2
    sem.pump()                                       # a raised limit admits at once
    wait_for(lambda: ('c', 'in') in log)
    c['release']()
    held()
    with pytest.raises(LlmError):
        sem.acquire(tb, lambda n: None)              # already cancelled


def test_semaphore_lowered_limit_counts_the_overflow():
    limit = [2]
    sem = FifoSemaphore(lambda: limit[0])
    r1 = sem.acquire(CancelToken(), lambda n: None)
    r2 = sem.acquire(CancelToken(), lambda n: None)
    limit[0] = 1
    log: list = []
    w = _acquire_in_thread(sem, CancelToken(), log, 'w')
    wait_for(lambda: ('w', 2) in log)                # one over the limit plus its own place
    r1()
    wait_for(lambda: ('w', 1) in log)
    r2()
    wait_for(lambda: ('w', 'in') in log)
    w['release']()


def test_job_sink_texts():
    subs: list = []

    class Ctx:
        cancel = CancelToken()
        sub = subs.append
    sink = providers._JobSink(Ctx(), 'Ollama')
    sink.queued(1)
    sink.queued(3)
    sink.queued(0)
    sink.retry(1, 400, 'Ollama is busy. Retrying.')
    sink.retry(1, 5600, '')
    assert subs == ['Waiting for Ollama: 1 request ahead', 'Waiting for Ollama: 3 requests ahead', 'Waiting for Ollama…',
                    'Ollama is busy. Retrying.; trying again in 1 s', 'Busy; trying again in 6 s']


# ---------------------------------------------------------------- Ollama

def test_ollama_streams_to_done(tmp_path, om):
    st = settings_for(tmp_path, om=om)
    r, s = call(st, 'ollama', prompt=EXTRACT, system='Be terse.')
    assert s.lines[0] == {'type': 'start', 'provider': 'ollama', 'model': 'mock-llm:1b'}
    assert any(x['phase'] == 'writing' and x['chars'] > 0 for x in s.of('progress'))
    assert len(parse_json(r['text'])['events']) == 9
    assert (r['model'], r['stopReason']) == ('mock-llm:1b', 'stop')
    assert r['usage']['input'] > 0 and r['usage']['output'] > 0
    assert 'warning' not in r
    sent = om.last()
    assert sent['body']['format'] == 'json'
    assert sent['body']['options'] == {'num_ctx': 16384, 'temperature': 0.2}
    assert sent['body']['stream'] is True and sent['body']['keep_alive'] == '10m'
    assert [m['role'] for m in sent['body']['messages']] == ['system', 'user']
    assert 'authorization' not in sent['headers']
    assert sent['finished'] and not sent['aborted']

    r, s = call(st, 'ollama', prompt=EXTRACT, schema=SCHEMA, model='mock-llm:8b')
    assert r['model'] == 'mock-llm:8b'
    assert om.last()['body']['format'] == SCHEMA and om.last()['body']['model'] == 'mock-llm:8b'


def test_ollama_settings_reach_the_request(tmp_path, om):
    st = settings_for(tmp_path, om=om, OLLAMA_API_KEY='ollama-secret', OLLAMA_KEEP_ALIVE='-1', OLLAMA_NUM_CTX='8192')
    r, _ = call(st, 'ollama')
    assert parse_json(r['text']) == {'ok': True}
    sent = om.last()
    assert sent['headers']['authorization'] == 'Bearer ollama-secret'
    assert sent['body']['keep_alive'] == -1 and sent['body']['options']['num_ctx'] == 8192


def test_ollama_special_models(tmp_path, om):
    st = settings_for(tmp_path, om=om)
    r, _ = call(st, 'ollama', model='missing-model')
    assert is_code(r, 'model_not_found')
    assert r.message == 'Ollama has no model "missing-model". Pull it with: ollama pull missing-model'
    r, _ = call(st, 'ollama', model='length-model')
    assert is_code(r, 'truncated') and 'OLLAMA_NUM_CTX' in r.message
    r, _ = call(st, 'ollama', model='full-ctx-model')
    assert 'context' in r['warning']
    r, s = call(st, 'ollama', model='think-model', prompt=EXTRACT)
    assert len(parse_json(r['text'])['events']) == 9
    assert s.of('progress')[0]['phase'] == 'thinking'
    r, _ = call(st, 'ollama', model='error-model', prompt=EXTRACT)
    assert is_code(r, 'api_error') and r.message.startswith('Ollama reported an error: mock failure')


def test_ollama_needs_a_model(tmp_path, om):
    r, s = call(settings_for(tmp_path, OLLAMA_HOST=om.url), 'ollama')
    assert is_code(r, 'model_not_found') and r.message == 'Choose an Ollama model in Engine settings.'
    assert s.lines == []


def test_ollama_unreachable(tmp_path):
    port = closed_port()
    r, _ = call(settings_for(tmp_path, OLLAMA_HOST=f'127.0.0.1:{port}', OLLAMA_MODEL='m'), 'ollama')
    assert is_code(r, 'unreachable')
    assert r.message == f"Can't reach Ollama at http://127.0.0.1:{port}. Is it running? Start it with: ollama serve"


@pytest.mark.parametrize('host, address', [
    ('http://[::1]', ('::1', 80)), ('https://[2001:db8::5]', ('2001:db8::5', 443)),
    ('http://[::1]:11434', ('::1', 11434)), ('http://127.0.0.1', ('127.0.0.1', 80)),
    ('https://ollama.example/base/', ('ollama.example', 443))])
def test_ollama_connection_address(host, address):
    # with no port, the scheme's port, as fetch() uses: an IPv6 literal is not read again as host:port
    conn, _ = ollama._connection({'host': host, 'apiKey': ''}, 5)
    assert (conn.host, conn.port) == address


def test_ollama_connect_that_gets_no_answer(tmp_path, monkeypatch):
    # Node's fetch stops connecting after 10 s and reports the host unreachable; a shorter idle timeout comes first
    monkeypatch.setattr(ollama, 'CONNECT_TIMEOUT_S', 0.5)
    with silent_port() as port:
        for idle in ('900', '0'):
            t0 = time.monotonic()
            r, _ = call(settings_for(tmp_path, OLLAMA_HOST=f'127.0.0.1:{port}', OLLAMA_MODEL='m',
                                     OLLAMA_IDLE_TIMEOUT_SEC=idle), 'ollama')
            assert is_code(r, 'unreachable') and r.message == ollama._unreachable({'host': f'http://127.0.0.1:{port}'})
            assert time.monotonic() - t0 < 3
        monkeypatch.setattr(ollama, 'CONNECT_TIMEOUT_S', 5)
        t0 = time.monotonic()
        r, _ = call(settings_for(tmp_path, OLLAMA_HOST=f'127.0.0.1:{port}', OLLAMA_MODEL='m',
                                 OLLAMA_IDLE_TIMEOUT_SEC='1'), 'ollama')
        assert is_code(r, 'timeout') and r.message.startswith('Ollama sent nothing for 1 seconds')
        assert time.monotonic() - t0 < 3


def test_ollama_idle_timeout(tmp_path, om):
    om.set_delay(1500)
    st = settings_for(tmp_path, om=om, OLLAMA_IDLE_TIMEOUT_SEC='1')
    t0 = time.monotonic()
    r, _ = call(st, 'ollama')
    assert is_code(r, 'timeout')
    assert r.message == ('Ollama sent nothing for 1 seconds, so the request was stopped. Try a smaller model, or raise '
                         'OLLAMA_IDLE_TIMEOUT_SEC.')
    assert time.monotonic() - t0 < 2.5
    wait_for(lambda: om.last()['aborted'], 2)


def test_ollama_retries_when_busy(tmp_path, om):
    st = settings_for(tmp_path, om=om)
    om.fail_next(503, headers={'retry-after-ms': '100'})
    r, s = call(st, 'ollama')
    assert parse_json(r['text']) == {'ok': True}
    assert s.of('retry') == [{'type': 'retry', 'attempt': 1, 'waitMs': 100, 'message': 'Ollama is busy. Retrying.'}]
    om.fail_next(429, headers={'retry-after': '120'})
    r, s = call(st, 'ollama')
    assert is_code(r, 'rate_limited') and s.of('retry') == []
    om.fail_next(500)
    r, _ = call(st, 'ollama')
    assert is_code(r, 'api_error') and r.status == 500
    assert r.message == f'Ollama at {om.url} answered HTTP 500: mock failure.'


def test_ollama_queue(tmp_path, om):
    om.set_delay(300)
    st = settings_for(tmp_path, om=om, OLLAMA_CONCURRENCY='1')
    a = Background(st, 'ollama')
    wait_for(lambda: a.sink.of('start'))
    b = Background(st, 'ollama')
    assert parse_json(a.join(10)['text']) == {'ok': True}
    assert parse_json(b.join(10)['text']) == {'ok': True}
    assert a.sink.of('queued') == []
    assert b.sink.lines[0] == {'type': 'queued', 'ahead': 1}
    assert b.sink.lines[1]['type'] == 'start'


def test_ollama_cancel_closes_the_request(tmp_path, om):
    om.set_stall(1, 15)
    a = Background(settings_for(tmp_path, om=om), 'ollama')
    wait_for(lambda: a.sink.of('progress'))
    t0 = time.monotonic()
    a.sink.cancel.cancel()
    assert is_code(a.join(1), 'cancelled')
    assert a.ended_at - t0 < 1
    wait_for(lambda: om.last()['aborted'], 1)
    assert not om.last()['finished']


def test_ollama_cancel_while_waiting_for_headers(tmp_path, om):
    om.set_header_delay(2)
    a = Background(settings_for(tmp_path, om=om), 'ollama')
    time.sleep(0.3)
    t0 = time.monotonic()
    a.sink.cancel.cancel()
    assert is_code(a.join(2), 'cancelled')
    assert a.ended_at - t0 < 0.5
    assert a.sink.of('progress') == []


def test_ollama_cancel_during_retry_wait(tmp_path, om):
    om.fail_next(503)                                # waits 2 s before trying again
    a = Background(settings_for(tmp_path, om=om), 'ollama')
    wait_for(lambda: a.sink.of('retry'))
    n = om.requests()
    t0 = time.monotonic()
    a.sink.cancel.cancel()
    assert is_code(a.join(1), 'cancelled')
    assert a.ended_at - t0 < 0.5 and om.requests() == n


def test_ollama_probe_and_models(tmp_path, om):
    st = settings_for(tmp_path, om=om)
    assert ollama.probe(st.config()) == {'ready': True, 'error': '', 'version': '0.5.7-mock',
                                         'models': ['mock-llm:1b', 'mock-llm:8b']}
    models = ollama.list_models(st.config())
    assert [[m['id'], m['name'], m['family'], m['params']] for m in models] == [
        ['mock-llm:1b', 'mock-llm:1b', 'llama', '1B'], ['mock-llm:8b', 'mock-llm:8b', 'llama', '8B']]
    assert all(isinstance(m['size'], int) for m in models)
    down = ollama.probe(settings_for(tmp_path, OLLAMA_HOST=f'127.0.0.1:{closed_port()}').config())
    assert down['ready'] is False and 'ollama serve' in down['error']
    om.fail_next(401, path='/api/tags')
    with pytest.raises(LlmError) as e:
        ollama.list_models(st.config())
    assert e.value.code == 'auth'


# ---------------------------------------------------------------- the Claude API

@needs_sdk
def test_claude_streams_to_done(tmp_path, cm):
    st = settings_for(tmp_path, cm=cm)
    r, s = call(st, 'anthropic', prompt=EXTRACT, system='Be terse.', schema=SCHEMA)
    assert s.lines[0] == {'type': 'start', 'provider': 'anthropic', 'model': 'claude-opus-5-5'}
    assert {x['phase'] for x in s.of('progress')} == {'thinking', 'writing'}
    assert len(parse_json(r['text'])['events']) == 9
    assert (r['stopReason'], r['model']) == ('end_turn', 'claude-opus-5-5')
    assert r['usage']['input'] > 0 and r['usage']['output'] > 0
    body, headers = cm.last()['body'], cm.last()['headers']
    assert body['output_config'] == {'effort': 'high', 'format': {'type': 'json_schema', 'schema': SCHEMA}}
    assert body['fallbacks'] == 'default'
    assert claude.FALLBACK_BETA in headers['anthropic-beta']
    assert (body['model'], body['max_tokens'], body['system'], body['stream']) == ('claude-opus-5-5', 64000,
                                                                                 'Be terse.', True)
    assert not {'temperature', 'top_p', 'top_k', 'thinking', 'betas'} & set(body)
    assert headers.get('x-api-key') == KEY or headers.get('authorization') == f'Bearer {KEY}'
    assert headers.get('x-stainless-retry-count', '0') == '0'


@needs_sdk
def test_claude_effort(tmp_path, cm):
    st = settings_for(tmp_path, cm=cm)
    r, _ = call(st, 'anthropic', deep=True)
    assert parse_json(r['text']) == {'ok': True}
    assert cm.last()['body']['output_config'] == {'effort': 'xhigh'}
    call(st, 'anthropic', deep=True, model='claude-sonnet-4-6')          # no xhigh on this model
    assert cm.last()['body']['output_config'] == {'effort': 'high'}
    call(st, 'anthropic', model='claude-haiku-4-5')                       # no effort at all
    assert 'output_config' not in cm.last()['body']
    before = cm.count('/v1/models/claude-haiku-5-5')
    for _ in range(2):
        call(st, 'anthropic', model='claude-haiku-5-5')                   # unknown to the Models API: asked once
    assert cm.count('/v1/models/claude-haiku-5-5') - before == 1
    body, headers = cm.last()['body'], cm.last()['headers']
    assert body['output_config'] == {'effort': 'high'}                    # unknown: sent as configured
    assert 'fallbacks' not in body and 'anthropic-beta' not in headers    # not a fallback model
    r, _ = call(settings_for(tmp_path, cm=cm, ANTHROPIC_EFFORT=''), 'anthropic', deep=True)
    assert cm.last()['body']['output_config'] == {'effort': 'high'}      # deep with no effort asks for high


@needs_sdk
def test_claude_effort_lookup_retries_once(tmp_path, cm):
    path = '/v1/models/claude-sonnet-4-6'
    cm.fail_next(500, path=path)
    before = cm.count(path)
    r, _ = call(settings_for(tmp_path, cm=cm), 'anthropic', model='claude-sonnet-4-6', deep=True)
    assert parse_json(r['text']) == {'ok': True}
    assert cm.count(path) - before == 2
    assert cm.last()['body']['output_config'] == {'effort': 'high'}


@needs_sdk
def test_claude_stop_reasons_and_errors(tmp_path, cm):
    st = settings_for(tmp_path, cm=cm)
    r, _ = call(st, 'anthropic', model='missing-model')
    assert is_code(r, 'model_not_found')
    assert r.message == 'The Claude API has no model "missing-model" for this key. Choose another model in Engine settings.'
    r, _ = call(st, 'anthropic', model='refuse-model')
    assert is_code(r, 'refused')
    assert r.message == ('Claude declined this request (category: cyber). Try rephrasing the text, or use another '
                         'engine.')
    r, _ = call(st, 'anthropic', model='truncate-model')
    assert is_code(r, 'truncated') and '64000-token output limit' in r.message
    cm.fail_next(400)
    r, _ = call(st, 'anthropic')
    assert is_code(r, 'bad_request') and r.message == 'The Claude API rejected the request: Mock failure'
    cm.fail_next(403)
    r, _ = call(st, 'anthropic')
    assert is_code(r, 'auth') and r.message == 'This API key is not allowed to do that (HTTP 403): Mock failure'


@needs_sdk
def test_claude_retries(tmp_path, cm):
    st = settings_for(tmp_path, cm=cm)
    cm.fail_next(529)
    before = cm.requests()
    r, s = call(st, 'anthropic')
    assert parse_json(r['text']) == {'ok': True}
    assert s.of('retry') == [{'type': 'retry', 'attempt': 1, 'waitMs': 500, 'message': 'Claude is overloaded. Retrying.'}]
    assert cm.requests() - before == 2
    cm.fail_next(429, headers={'retry-after-ms': '100'})
    r, s = call(st, 'anthropic')
    assert s.of('retry') == [{'type': 'retry', 'attempt': 1, 'waitMs': 100,
                              'message': 'The Claude API rate limit was reached. Retrying.'}]
    cm.fail_next(429, headers={'x-should-retry': 'false'})
    r, s = call(st, 'anthropic')
    assert is_code(r, 'rate_limited') and s.of('retry') == []
    cm.fail_next(400, headers={'x-should-retry': 'true', 'retry-after-ms': '10'})
    r, s = call(st, 'anthropic')
    assert parse_json(r['text']) == {'ok': True} and len(s.of('retry')) == 1


@needs_sdk
@pytest.mark.parametrize('kind', ['overloaded_error', 'api_error'])
def test_claude_error_event_inside_the_stream(tmp_path, cm, kind):
    # an SSE error event after HTTP 200 has no status, as in the JavaScript SDK, so a job tries it again
    cm.break_next(kind)
    r, s = call(settings_for(tmp_path, cm=cm), 'anthropic')
    assert is_code(r, 'api_error') and r.status is None and retryable(r.code, r.status)
    detail = 'Overloaded' if kind == 'overloaded_error' else 'Mock failure'
    assert r.message == f'The Claude API returned an error: {detail}'
    assert s.of('retry') == [] and s.of('progress')


@needs_sdk
def test_claude_stream_that_ends_early(tmp_path, cm):
    # a body that ends cleanly before message_stop is a dropped connection, not a reply (the JS SDK throws)
    cm.break_next('cut')
    r, s = call(settings_for(tmp_path, cm=cm), 'anthropic')
    assert is_code(r, 'api_error') and r.status is None and retryable(r.code, r.status)
    assert r.message == 'The Claude API call failed: stream ended without producing a Message with role=assistant'
    assert s.of('progress') and cm.last()['finished']


@needs_sdk
def test_claude_lone_surrogates_are_sent_as_replacement_characters(tmp_path, cm):
    # the SDK writes UTF-8, which has no lone surrogates; a valid pair (from_js joins it) stays as it is
    r, _ = call(settings_for(tmp_path, cm=cm), 'anthropic', prompt='She smiled \ud83d and left \ud83d\ude00.',
                system='Be terse \udc00.')
    assert parse_json(r['text']) == {'ok': True}
    body = cm.last()['body']
    assert body['messages'][0]['content'] == 'She smiled \ufffd and left \U0001f600.'
    assert body['system'] == 'Be terse \ufffd.'
    before = cm.requests()
    r, s = call(settings_for(tmp_path, cm=cm), 'anthropic', schema={'type': 'object', 'description': '\ud800'})
    assert is_code(r, 'bad_request') and not retryable(r.code, r.status)       # not sent, and not tried again
    assert r.message.startswith('The request could not be sent: ') and 'surrogates not allowed' in r.message
    assert cm.requests() == before and s.of('retry') == []


@needs_sdk
def test_claude_retries_run_out(tmp_path, cm, monkeypatch):
    monkeypatch.setattr(claude, 'MAX_RETRIES', 1)
    cm.fail_next(529, times=2, headers={'retry-after-ms': '10'})
    r, s = call(settings_for(tmp_path, cm=cm), 'anthropic')
    assert is_code(r, 'overloaded') and len(s.of('retry')) == 1


@needs_sdk
def test_claude_wrong_key(tmp_path, cm):
    st = settings_for(tmp_path, cm=cm, ANTHROPIC_API_KEY='wrong-key-123')
    r, _ = call(st, 'anthropic')
    assert is_code(r, 'auth')
    assert r.message == 'The Claude API rejected the API key (HTTP 401). Check ANTHROPIC_API_KEY in Engine settings.'
    p = claude.probe(st.config())
    assert p == {'ready': False, 'error': r.message, 'models': []}
    assert claude.probe(settings_for(tmp_path, cm=cm).config()) == {'ready': True, 'error': '',
                                                                    'models': ['claude-opus-5-5']}


@needs_sdk
def test_claude_unreachable(tmp_path, monkeypatch):
    monkeypatch.setattr(claude, 'MAX_RETRIES', 0)
    url = f'http://127.0.0.1:{closed_port()}'
    r, _ = call(settings_for(tmp_path, ANTHROPIC_BASE_URL=url, ANTHROPIC_API_KEY=KEY), 'anthropic',
                model='claude-x')
    assert is_code(r, 'unreachable')
    assert r.message == f"Can't reach the Claude API at {url}. Check ANTHROPIC_BASE_URL and your connection."


@needs_sdk
def test_claude_connect_that_gets_no_answer(tmp_path, monkeypatch):
    # as with Node's fetch: a connect that gets no answer stops after a short while and is "unreachable"
    monkeypatch.setattr(claude, 'MAX_RETRIES', 0)
    monkeypatch.setattr(claude, 'CONNECT_TIMEOUT_S', 0.5)
    with silent_port() as port:
        url = f'http://127.0.0.1:{port}'
        t0 = time.monotonic()
        r, _ = call(settings_for(tmp_path, ANTHROPIC_BASE_URL=url, ANTHROPIC_API_KEY=KEY, ANTHROPIC_EFFORT=''),
                    'anthropic', model='claude-x')
        assert is_code(r, 'unreachable'), r
        assert r.message == f"Can't reach the Claude API at {url}. Check ANTHROPIC_BASE_URL and your connection."
        assert time.monotonic() - t0 < 3


@needs_sdk
def test_claude_models(tmp_path, cm):
    st = settings_for(tmp_path, cm=cm)
    cm.fail_next(500, path='/v1/models')
    before = cm.count('/v1/models')
    assert claude.list_models(st.config()) == [{'id': 'claude-opus-5-5', 'name': 'Claude Opus 5.5'}]
    assert cm.count('/v1/models') - before == 2


def _no_credentials(monkeypatch, tmp_path: Path) -> None:
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))


@needs_sdk
def test_claude_no_credentials_at_request_time(tmp_path, cm, monkeypatch):
    _no_credentials(monkeypatch, tmp_path)
    st = settings_for(tmp_path, ANTHROPIC_BASE_URL=cm.url)
    r, _ = call(st, 'anthropic', model='claude-x')
    assert is_code(r, 'no_key') and r.message == claude.NO_KEY
    assert claude.probe(st.config()) == {'ready': False, 'error': claude.NO_KEY, 'models': []}


@needs_sdk
def test_claude_no_credentials_at_construction(tmp_path, cm, monkeypatch):
    _no_credentials(monkeypatch, tmp_path)
    empty = tmp_path / 'config'
    empty.mkdir()
    monkeypatch.setenv('ANTHROPIC_CONFIG_DIR', str(empty))
    st = settings_for(tmp_path, ANTHROPIC_BASE_URL=cm.url)
    import anthropic
    with pytest.raises(anthropic.CredentialsError):
        anthropic.Anthropic(base_url=cm.url)
    r, _ = call(st, 'anthropic', model='claude-x')
    assert is_code(r, 'no_key') and r.message == claude.NO_KEY
    err = claude.map_error(anthropic.CredentialsError('no profile'), st.config()['anthropic'])
    assert (err.code, err.message) == ('no_key', claude.NO_KEY)


@needs_sdk
def test_claude_other_type_errors_are_errors(tmp_path, cm, monkeypatch):
    st = settings_for(tmp_path, cm=cm)
    err = claude.map_error(TypeError('bad argument'), st.config()['anthropic'])
    assert (err.code, err.message) == ('error', 'bad argument')

    class Broken:
        def __init__(self, client):
            self.client = client
            self.messages = self
            self.beta = self

        def stream(self, **params):
            raise TypeError('stream() got an unexpected keyword argument')

        def __getattr__(self, name):
            return getattr(self.client, name)

    real = claude.client_for
    monkeypatch.setattr(claude, 'client_for', lambda a: Broken(real(a)))
    r, _ = call(st, 'anthropic', model='claude-x')
    assert is_code(r, 'error') and r.message == 'stream() got an unexpected keyword argument'


@needs_sdk
def test_claude_cancel_closes_the_stream(tmp_path, cm):
    cm.set_stall(1, 15)
    a = Background(settings_for(tmp_path, cm=cm, ANTHROPIC_EFFORT=''), 'anthropic', prompt=EXTRACT)
    wait_for(lambda: any(x['phase'] == 'writing' for x in a.sink.of('progress')))
    time.sleep(0.2)                                  # the first delta has arrived; the mock now holds the rest
    t0 = time.monotonic()
    a.sink.cancel.cancel()
    assert is_code(a.join(1), 'cancelled')
    assert a.ended_at - t0 < 1
    wait_for(lambda: cm.last()['aborted'], 1)
    assert not cm.last()['finished']


@needs_sdk
def test_claude_cancel_while_waiting_for_headers(tmp_path, cm):
    cm.set_header_delay(2)
    t_start = time.monotonic()
    a = Background(settings_for(tmp_path, cm=cm, ANTHROPIC_EFFORT=''), 'anthropic')
    time.sleep(0.3)
    a.sink.cancel.cancel()
    assert is_code(a.join(3), 'cancelled')
    assert a.ended_at - t_start < 2.5                # within 0.5 s of the headers
    assert a.sink.of('progress') == []               # no model output was read


@needs_sdk
def test_claude_cancel_during_retry_wait(tmp_path, cm):
    cm.fail_next(529, headers={'retry-after': '30'})
    a = Background(settings_for(tmp_path, cm=cm), 'anthropic')
    wait_for(lambda: a.sink.of('retry'))
    assert a.sink.of('retry')[0]['waitMs'] == 30_000
    n = cm.requests()
    t0 = time.monotonic()
    a.sink.cancel.cancel()
    assert is_code(a.join(1), 'cancelled')
    assert a.ended_at - t0 < 0.5 and cm.requests() == n


@needs_sdk
def test_claude_cancel_while_queued(tmp_path, cm):
    cm.set_stall(1, 15)
    st = settings_for(tmp_path, cm=cm, ANTHROPIC_CONCURRENCY='1', ANTHROPIC_EFFORT='')
    a = Background(st, 'anthropic', prompt=EXTRACT)
    wait_for(lambda: a.sink.of('progress'))
    n = cm.requests()
    b = Background(st, 'anthropic')
    wait_for(lambda: b.sink.of('queued'))
    assert b.sink.lines == [{'type': 'queued', 'ahead': 1}]
    t0 = time.monotonic()
    b.sink.cancel.cancel()
    assert is_code(b.join(1), 'cancelled')
    assert b.ended_at - t0 < 0.5 and cm.requests() == n
    a.sink.cancel.cancel()
    assert is_code(a.join(1), 'cancelled')


@needs_sdk
def test_call_model_reports_to_the_job(tmp_path, cm):
    subs: list = []
    st = settings_for(tmp_path, cm=cm, ANTHROPIC_EFFORT='')

    class Ctx:
        eng, model, deep, settings, cancel = 'api', '', False, st, CancelToken()
        started_with: list = []
        usages: list = []
        chars_seen: list = []

        def sub(self, t):
            subs.append(t)

        def started(self, m):
            self.started_with.append(m)

        def usage(self, u):
            self.usages.append(u)

        def chars(self, c, phase=None):
            self.chars_seen.append((c, phase))

    cm.fail_next(529, headers={'retry-after-ms': '50'})
    ctx = Ctx()
    assert parse_json(providers.call_model('hello', ctx, None)) == {'ok': True}
    assert subs == ['Claude is overloaded. Retrying.; trying again in 1 s']
    assert ctx.started_with == ['claude-opus-5-5', 'claude-opus-5-5']
    assert ctx.usages[0]['input'] > 0 and ctx.chars_seen


def test_without_the_sdk(tmp_path, monkeypatch):
    monkeypatch.setattr(claude, 'sdk_available', lambda: False)
    st = settings_for(tmp_path, ANTHROPIC_API_KEY=KEY)
    r, s = call(st, 'anthropic')
    assert is_code(r, 'no_sdk') and r.message == claude.NO_SDK == 'Install the anthropic package (pip install anthropic)'
    assert claude.probe(st.config()) == {'ready': False, 'error': claude.NO_SDK, 'models': []}


@pytest.mark.parametrize('module,banner', [
    ('tests.mocks.mock_anthropic', r'Mock Claude API listening on (http://127\.0\.0\.1:\d+)\. Use ANTHROPIC_BASE_URL=\1 '
                                   r'and ANTHROPIC_API_KEY=test-key'),
    ('tests.mocks.mock_ollama', r'Mock Ollama listening on http://127\.0\.0\.1:\d+ \(models: mock-llm:1b, mock-llm:8b\)'),
])
def test_mocks_run_standalone(module, banner):
    proc = subprocess.Popen([sys.executable, '-m', module, '--port', '0', '--delay', '0'],
                            cwd=Path(__file__).resolve().parent.parent, stdout=subprocess.PIPE, text=True)
    try:
        assert re.fullmatch(banner, proc.stdout.readline().rstrip('\n'))
    finally:
        proc.terminate()
        proc.wait(5)
        proc.stdout.close()
