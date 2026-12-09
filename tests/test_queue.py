"""queue: records, order, dependencies (with fix3's P13 rule), dedup, the pump, retries, commands, bulk enqueue (per
project, P14), persistence, startup recovery, shutdown and events (design 4, queue.md 18).

Job bodies are replaced by `Bodies`, which holds every started job until the test gives it an outcome, so each state
of the queue can be looked at. test_jobrun.py runs the real bodies.
"""
from __future__ import annotations

import errno
import os
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from canon_beat_mapper import queue as queue_mod
from canon_beat_mapper.errors import ApiError, LlmError
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json, now_ms, parse_json
from canon_beat_mapper.normalize import hydrate
from canon_beat_mapper.ops import Ops
from canon_beat_mapper.queue import JobQueue
from canon_beat_mapper.store import DataDir, Prefs, ProjectStore
from canon_beat_mapper.undo import UndoStore

C1 = 'clientaaaa01'
KEY = 'sk-ant-test-secret-0123456789'
RECORD_KEYS = ['id', 'kind', 'pid', 'pname', 'sid', 'stitle', 'role', 'oid', 'eng', 'model', 'deep', 'status', 'ord',
               'created', 'started', 'finished', 'step', 'sub', 'prog', 'chars', 'error', 'errCode', 'note',
               'attempts', 'retryAt', 'cp', 'phase', 'usage', 'modelUsed']


# ---------------------------------------------------------------- stand-ins for the other packages

class Hub:
    """EventHub stand-in: publish records at once; coalesced events wait for flush(), which runs each make()."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []
        self.pending: dict[str, Callable] = {}
        self._lock = threading.Lock()

    def publish(self, type_: str, payload: dict, to: str | None = None) -> None:
        with self._lock:
            self.events.append((type_, payload))

    def coalesce(self, key: str, delay_s: float, make: Callable) -> None:
        with self._lock:
            self.pending.setdefault(key, make)

    def flush(self) -> list[tuple[str, dict]]:
        with self._lock:
            makes, self.pending = list(self.pending.values()), {}
        for make in makes:
            r = make()
            if r:
                self.publish(*r)
        return self.events

    def of(self, type_: str) -> list[dict]:
        with self._lock:
            return [p for t, p in self.events if t == type_]


class Engines:
    """Engines stand-in: a fixed default engine, remembered models, and a record of remember()."""

    def __init__(self) -> None:
        self.eng = 'quick'
        self.models = {'api': '', 'ollama': ''}
        self.remembered: list[tuple[str, str]] = []

    def default_engine(self) -> str:
        return self.eng

    def default_model(self, eng: str) -> str:
        return self.models.get(eng, '')

    def server_model(self, eng: str) -> str:
        return {'api': 'claude-server-default', 'ollama': 'llama-server-default'}.get(eng, '')

    def remember(self, eng: str, model: str) -> None:
        self.remembered.append((eng, model))


class Settings:
    def __init__(self) -> None:
        self.cfg = {'anthropic': {'apiKey': KEY}, 'ollama': {'apiKey': '', 'numCtx': 4096}}

    def config(self, force: bool = False) -> dict:
        return self.cfg


class Bodies:
    """A run_job stand-in: each started attempt waits until the test gives its job an outcome with finish():
    None (return), an exception (raise) or a function (called with q, j, ctx). A cancel ends a waiting attempt with
    LlmError('cancelled')."""

    def __init__(self) -> None:
        self.cond = threading.Condition()
        self.runs: list[tuple[str, Any]] = []
        self.outcomes: dict[str, list] = {}

    def __call__(self, q, j, ctx) -> None:
        with self.cond:
            self.runs.append((j['id'], ctx))
            self.cond.notify_all()
            while not self.outcomes.get(j['id']):
                if ctx.cancel.is_set():
                    raise LlmError('cancelled', 'The request was cancelled.')
                self.cond.wait(0.01)
            out = self.outcomes[j['id']].pop(0)
        if isinstance(out, BaseException):
            raise out
        if callable(out):
            out(q, j, ctx)

    def finish(self, jid: str, out: Any = None) -> None:
        with self.cond:
            self.outcomes.setdefault(jid, []).append(out)
            self.cond.notify_all()

    def count(self, jid: str) -> int:
        with self.cond:
            return sum(1 for i, _ in self.runs if i == jid)

    def ctx(self, jid: str):
        with self.cond:
            return [c for i, c in self.runs if i == jid][-1]


def wait_for(pred: Callable[[], Any], timeout: float = 5.0) -> Any:
    deadline = time.monotonic() + timeout
    while True:
        v = pred()
        if v:
            return v
        if time.monotonic() > deadline:
            raise AssertionError('timed out waiting')
        time.sleep(0.005)


def make_env(tmp_data, *, start: bool = True) -> SimpleNamespace:
    data = DataDir(str(tmp_data))
    events: list[dict] = []
    store = ProjectStore(data, events.append)
    prefs = Prefs(data)
    hub, engines, settings = Hub(), Engines(), Settings()
    q = JobQueue(data, store, engines, settings, prefs, hub)
    env = SimpleNamespace(data=data, store=store, prefs=prefs, hub=hub, engines=engines, settings=settings, q=q,
                          events=events)
    if start:
        q.start()
    return env


def example(env, pid: str = 'pex') -> dict:
    """The example stored as project `pid` (original o1 analysed, fanfics fa, fb, fc analysed and compared)."""
    p = hydrate(make_sample())
    p['id'] = pid
    return env.store.create(p)


def plain(env, pid: str = 'pplain', **texts: str) -> dict:
    """A project with original o and fanfics f, g, none analysed."""
    def story(sid: str, role: str) -> dict:
        return {'id': sid, 'role': role, 'title': sid.upper() + ' title', 'author': '', 'text': texts.get(sid, 'Some text.'),
                'engine': None, 'analyzedAt': None, 'an': None, 'al': None}
    return env.store.create({'id': pid, 'name': 'Plain ' + pid, 'created': '2026-01-01T00:00:00.000Z',
                             'originalId': 'o', 'ficIds': ['f', 'g'], 'hidden': [],
                             'stories': {'o': story('o', 'original'), 'f': story('f', 'fanfic'),
                                         'g': story('g', 'fanfic')}})


def job(env, jid: str) -> dict:
    with env.q.lock:
        return dict(next(j for j in env.q.jobs if j['id'] == jid))


def status(env, jid: str) -> str:
    return job(env, jid)['status']


def stored(env) -> list[dict]:
    with open(os.path.join(env.data.path, 'jobs.json'), encoding='utf-8') as f:
        return parse_json(f.read())['jobs']


@pytest.fixture
def bodies(monkeypatch) -> Bodies:
    b = Bodies()
    monkeypatch.setattr(queue_mod, 'run_job', b)
    return b


@pytest.fixture
def env(tmp_data, bodies):
    e = make_env(tmp_data)
    yield e
    e.q.stop(timeout=5)


def enqueue(env, kind: str, sid: str, pid: str = 'pex', **kw: Any) -> dict:
    return env.q.enqueue(C1, pid, kind, sid, **kw)


# ---------------------------------------------------------------- enqueue

def test_enqueue_answer_record_and_view(env, bodies):
    example(env)
    r = enqueue(env, 'analyse', 'fa')
    assert r['pid'] == 'pex' and r['dup'] is False and r['ahead'] == 0
    v = r['job']
    assert 'cp' not in v and v['resumable'] is False and v['blockedBy'] is None
    assert list(v) == [k for k in RECORD_KEYS if k != 'cp'] + ['resumable', 'blockedBy']
    assert v['id'].startswith('j') and v['kind'] == 'analyse' and v['pname'] == 'Romeo and Juliet: three fics compared'
    assert (v['stitle'], v['role'], v['oid'], v['eng'], v['model'], v['deep']) == \
        ('Wake Before Dawn', 'fanfic', 'o1', 'quick', '', False)
    wait_for(lambda: bodies.count(v['id']))
    j = job(env, v['id'])
    assert list(j) == RECORD_KEYS
    assert j['status'] == 'running' and j['attempts'] == 1 and j['step'] == 'Starting…' and j['started']
    r2 = enqueue(env, 'analyse', 'fb')
    assert r2['ahead'] == 1                        # running jobs count
    assert [s['id'] for s in stored(env)] == [v['id'], r2['job']['id']]


def test_enqueue_refusals_change_nothing(env):
    example(env)
    plain(env)
    env.store.update('pplain', lambda p: p['stories']['f'].update(text=' \n\t', title='A rather long title of a fanfic here'))
    cases = [
        (('pgone', 'analyse', 'o1'), (410, 'gone', 'That project was deleted.')),
        (('pex', 'analyse', 'nope'), (410, 'gone', 'That text is no longer in this project.')),
        (('pplain', 'analyse', 'f'), (409, 'notext', 'Add the text of “A rather long title of a fanf…” first.')),
        (('pex', 'compare', 'o1'), (400, 'invalid', 'The original cannot be compared with itself.')),
        (('pplain', 'compare', 'g'), (409, 'noorig', 'Analyse the original first.')),
        (('pex', 'other', 'fa'), (400, 'invalid', 'Unknown job kind.')),
    ]
    for (pid, kind, sid), want in cases:
        with pytest.raises(ApiError) as e:
            env.q.enqueue(C1, pid, kind, sid)
        assert (e.value.status, e.value.code, e.value.message) == want
    env.store.update('pplain', lambda p: p['stories']['o'].update(an={'events': [{'id': 'e1'}]}))
    with pytest.raises(ApiError) as e:
        env.q.enqueue(C1, 'pplain', 'compare', 'g')
    assert (e.value.status, e.value.code, e.value.message) == (409, 'nofic', 'Analyse this fanfic first.')
    for eng in ('claude', 'other', 5):
        with pytest.raises(ApiError) as e:
            env.q.enqueue(C1, 'pex', 'analyse', 'fa', eng=eng)
        assert (e.value.status, e.value.code, e.value.message) == \
            (400, 'bad_engine', 'That engine is not available here. Choose another engine.')
    assert env.q.jobs == []


def test_engine_model_deep_and_remember(env):
    example(env)
    env.engines.eng = 'ollama'
    env.engines.models['ollama'] = 'qwen-remembered'
    r = enqueue(env, 'analyse', 'fa', deep=1)
    assert (r['job']['eng'], r['job']['model'], r['job']['deep']) == ('ollama', 'qwen-remembered', True)
    r = enqueue(env, 'analyse', 'fb', eng='api', model=None)
    assert (r['job']['eng'], r['job']['model']) == ('api', '')
    r = enqueue(env, 'analyse', 'fc', eng='quick', model='ignored', deep=True)
    assert (r['job']['eng'], r['job']['model'], r['job']['deep']) == ('quick', '', False)
    with pytest.raises(ApiError) as e:
        enqueue(env, 'analyse', 'fa', eng='api', model=7)
    assert e.value.code == 'invalid'
    # remember happens before the checks, as in the browser version: a refused enqueue still remembers
    with pytest.raises(ApiError):
        enqueue(env, 'compare', 'o1', eng='api', model='m1', remember=True)
    enqueue(env, 'analyse', 'fa', eng='quick', remember=True)
    assert env.engines.remembered == [('api', 'm1')]


def test_dedup_only_against_queued_jobs(env, bodies):
    example(env)
    a = enqueue(env, 'analyse', 'fa', eng='ollama', model='m')
    wait_for(lambda: bodies.count(a['job']['id']))          # running: a second one is a new job
    b = enqueue(env, 'analyse', 'fa', eng='ollama', model='m')
    assert b['dup'] is False and status(env, b['job']['id']) == 'queued'
    c = enqueue(env, 'analyse', 'fa', eng='ollama', model='m')
    assert c['dup'] is True and c['job']['id'] == b['job']['id']
    assert enqueue(env, 'analyse', 'fa', eng='ollama', model='other')['dup'] is False
    assert enqueue(env, 'analyse', 'fa', eng='ollama', model='m', deep=True)['dup'] is False
    assert len(env.q.jobs) == 4


def test_enqueue_refused_on_the_example_stores_nothing(env):
    ops = Ops(env.store, UndoStore(), env.q, env.engines)
    with pytest.raises(ApiError) as e:
        with ops.client_lock(C1):
            ops.resolve_or_materialize('example', C1, check=lambda p: env.q.check(p, 'compare', 'o1'))
    assert e.value.code == 'invalid'
    assert env.store.list() == [] and env.q.jobs == []
    with ops.client_lock(C1):
        pid, view = ops.resolve_or_materialize('example', C1, check=lambda p: env.q.check(p, 'analyse', 'fa'))
        r = env.q.enqueue(C1, pid, 'analyse', 'fa')
    assert view is not None and r['pid'] == pid and [p['id'] for p in env.store.list()] == [pid]


# ---------------------------------------------------------------- order and dependencies

def _add(q: JobQueue, kind: str, sid: str, pid: str = 'p', oid: str = 'o', **kw: Any) -> dict:
    with q.lock:
        return q.add_job({'kind': kind, 'pid': pid, 'pname': 'P', 'sid': sid, 'stitle': sid, 'role': 'fanfic',
                          'oid': oid, 'eng': 'quick', 'model': '', 'deep': False, **kw})[0]


def _blocker(q: JobQueue, j: dict) -> str | None:
    return q.view(j)['blockedBy']


def test_blocked_by_rules(tmp_data):
    q = make_env(tmp_data, start=False).q          # never pumps: jobs stay as set here
    a1 = _add(q, 'analyse', 'f')
    a2 = _add(q, 'analyse', 'f', model='other')
    assert _blocker(q, a1) is None and _blocker(q, a2) == a1['id']          # same text, in order
    c = _add(q, 'compare', 'f')
    assert _blocker(q, c) == a1['id']
    o = _add(q, 'analyse', 'o')
    assert _blocker(q, o) is None                  # the original does not wait for a fanfic's jobs
    c2 = _add(q, 'compare', 'g')
    assert _blocker(q, c2) == o['id']             # a comparison waits for its original
    other = _add(q, 'analyse', 'f', pid='q')
    assert _blocker(q, other) is None             # other projects never block


def test_analysis_goes_before_a_waiting_comparison(tmp_data):
    """P13 (fix3 3e0c07b): a comparison waits for every live analysis of its texts, whatever the order, and an
    analysis does not wait for a comparison of the same text that has not started."""
    q = make_env(tmp_data, start=False).q
    c = _add(q, 'compare', 'f')
    a = _add(q, 'analyse', 'f')
    assert _key(c) < _key(a)
    assert _blocker(q, a) is None and _blocker(q, c) == a['id']
    c['status'] = 'running'
    assert _blocker(q, a) == c['id']               # a running comparison is waited for
    c['status'] = 'done'
    assert _blocker(q, a) is None
    late = _add(q, 'analyse', 'o')
    c3 = _add(q, 'compare', 'g', ord=late['ord'] - 10)
    assert _key(c3) < _key(late) and _blocker(q, c3) == late['id']


def _key(j: dict) -> tuple:
    return j['ord'], j['id']


def test_pending_prefers_the_running_job(tmp_data):
    q = make_env(tmp_data, start=False).q
    c = _add(q, 'compare', 'f')
    a = _add(q, 'analyse', 'f')
    assert q.pending('p', 'f')['id'] == c['id']
    a['status'] = 'running'
    assert q.pending('p', 'f')['id'] == a['id']
    assert q.pending('p', 'g') is None
    assert 'cp' not in q.pending('p', 'f')


def test_set_order_pushes_by_floor_plus_one(tmp_data):
    q = make_env(tmp_data, start=False).q
    js = [_add(q, 'analyse', s, ord=o) for s, o in (('a', 10), ('b', 10), ('c', 11.5), ('d', 30))]
    with q.lock:
        q.set_order(js)
    assert [j['ord'] for j in js] == [10, 11, 11.5, 30]
    with q.lock:
        q.set_order([js[3], js[0], js[1], js[2]])
    assert [j['ord'] for j in js] == [31, 32, 33, 30]
    assert [j['id'] for j in q.jobs] == [js[3]['id'], js[0]['id'], js[1]['id'], js[2]['id']]


def test_one_text_never_runs_twice_at_once(env, bodies):
    example(env)
    env.q.set_queue(None, 3)
    a = enqueue(env, 'analyse', 'fa', eng='ollama')['job']['id']
    b = enqueue(env, 'analyse', 'fa', eng='api')['job']['id']
    wait_for(lambda: bodies.count(a))
    assert status(env, b) == 'queued' and env.q.view(job(env, b))['blockedBy'] == a
    bodies.finish(a)
    wait_for(lambda: bodies.count(b))
    bodies.finish(b)
    wait_for(lambda: status(env, b) == 'done')


def test_concurrency_limits_model_jobs_only(env, bodies):
    example(env)
    a = enqueue(env, 'analyse', 'fa', eng='ollama')['job']['id']
    b = enqueue(env, 'analyse', 'fb', eng='api')['job']['id']
    quick = enqueue(env, 'analyse', 'fc')['job']['id']
    wait_for(lambda: bodies.count(a) and bodies.count(quick))
    time.sleep(0.05)
    assert status(env, b) == 'queued'
    env.q.set_queue(None, 2)
    wait_for(lambda: bodies.count(b))
    for jid in (a, b, quick):
        bodies.finish(jid)
    wait_for(lambda: all(status(env, j) == 'done' for j in (a, b, quick)))


def test_pause_stops_new_starts_only(env, bodies):
    example(env)
    a = enqueue(env, 'analyse', 'fa')['job']['id']
    wait_for(lambda: bodies.count(a))
    snap = env.q.set_queue(True, None)
    assert snap['paused'] is True and env.prefs.get()['queue']['paused'] is True
    b = enqueue(env, 'analyse', 'fb')['job']['id']
    bodies.finish(a, LlmError('overloaded', 'busy'))
    wait_for(lambda: status(env, a) == 'waiting')
    assert env.q.command(a, 'now') == {'applied': True}
    time.sleep(0.1)
    assert status(env, a) == 'waiting' and status(env, b) == 'queued' and bodies.count(a) == 1
    env.q.set_queue(False, None)
    wait_for(lambda: bodies.count(a) == 2 and bodies.count(b))


# ---------------------------------------------------------------- retries and the end of an attempt

def test_transient_errors_wait_then_fail(env, bodies):
    example(env)
    jid = enqueue(env, 'analyse', 'fa', eng='api')['job']['id']
    for attempt, delay in ((1, 30_000), (2, 120_000), (3, 300_000)):
        wait_for(lambda: bodies.count(jid) == attempt)
        t0 = now_ms()
        bodies.finish(jid, LlmError('rate_limited', 'slow down'))
        wait_for(lambda: status(env, jid) == 'waiting')
        j = job(env, jid)
        assert t0 + delay <= j['retryAt'] <= now_ms() + delay
        assert (j['attempts'], j['errCode'], j['finished']) == (attempt, 'rate_limited', None)
        assert j['error'] == 'The Claude API is busy or a usage limit was reached.'
        env.q.command(jid, 'now')
    wait_for(lambda: bodies.count(jid) == 4)
    assert job(env, jid)['error'] is None and job(env, jid)['started']
    bodies.finish(jid, LlmError('rate_limited'))
    wait_for(lambda: status(env, jid) == 'failed')
    j = job(env, jid)
    assert j['attempts'] == 4 and j['finished'] and j['errCode'] == 'rate_limited'
    ended = env.hub.of('jobEnded')
    assert [(e['job']['id'], e['outcome']) for e in ended] == [(jid, 'failed')]
    assert 'cp' not in ended[0]['job']


@pytest.mark.parametrize('status_code, final', [(400, True), (401, True), (408, False), (409, False), (500, False),
                                                (None, False), (0, False)])
def test_api_error_status_decides_retry(env, bodies, status_code, final):
    example(env)
    jid = enqueue(env, 'analyse', 'fa', eng='api')['job']['id']
    wait_for(lambda: bodies.count(jid))
    bodies.finish(jid, LlmError('api_error', 'HTTP error', status_code))
    wait_for(lambda: status(env, jid) in ('failed', 'waiting'))
    assert status(env, jid) == ('failed' if final else 'waiting')
    assert job(env, jid)['error'] == 'The Claude API returned an error. HTTP error'


def test_wake_thread_retries_by_itself(env, bodies, monkeypatch):
    monkeypatch.setattr(queue_mod, 'RETRY_DELAYS_MS', (100, 100, 100))
    example(env)
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')['job']['id']
    wait_for(lambda: bodies.count(jid))
    t0 = time.monotonic()
    bodies.finish(jid, LlmError('timeout'))
    wait_for(lambda: bodies.count(jid) == 2, timeout=3)
    assert time.monotonic() - t0 >= 0.29            # the wake-up waits at least 300 ms
    assert job(env, jid)['error'] is None


def test_failures_and_error_texts(env, bodies):
    example(env)
    a = enqueue(env, 'analyse', 'fa', eng='api')['job']['id']
    b = enqueue(env, 'analyse', 'fb', eng='quick')['job']['id']
    wait_for(lambda: bodies.count(a) and bodies.count(b))
    bodies.finish(a, LlmError('bad_request', f'key {KEY} rejected', 400))
    bodies.finish(b, RuntimeError('boom'))
    wait_for(lambda: status(env, a) == 'failed' and status(env, b) == 'failed')
    assert job(env, a)['error'] == 'The request was rejected. key … rejected'
    assert (job(env, b)['errCode'], job(env, b)['error']) == ('error', 'Analysis failed (error). boom')


def test_cancel_running_queued_and_waiting(env, bodies):
    example(env)
    env.q.set_queue(None, 1)
    a = enqueue(env, 'analyse', 'fa', eng='api')['job']['id']
    b = enqueue(env, 'analyse', 'fb', eng='api')['job']['id']
    wait_for(lambda: bodies.count(a))
    with env.q.lock:
        next(j for j in env.q.jobs if j['id'] == a).update(cp={'kind': 'extract'}, phase='')
    assert env.q.command(b, 'cancel') == {'applied': True}
    assert status(env, b) == 'cancelled' and job(env, b)['finished']
    assert env.q.command(a, 'cancel') == {'applied': True}
    wait_for(lambda: status(env, a) == 'cancelled')
    j = job(env, a)
    assert j['error'] is None and j['cp'] == {'kind': 'extract'} and env.q.view(j)['resumable'] is True
    assert env.q.command(a, 'cancel') == {'applied': False}
    assert env.hub.of('jobEnded') == []                 # no toast for a stop
    c = enqueue(env, 'analyse', 'fc', eng='api')['job']['id']
    wait_for(lambda: bodies.count(c))
    bodies.finish(c, LlmError('overloaded'))
    wait_for(lambda: status(env, c) == 'waiting')
    env.q.command(c, 'cancel')
    assert status(env, c) == 'cancelled' and job(env, c)['errCode'] == 'overloaded'


def test_a_body_that_returns_after_a_late_cancel_is_done(env, bodies):
    example(env)
    jid = enqueue(env, 'analyse', 'fa', eng='api')['job']['id']
    wait_for(lambda: bodies.count(jid))
    gate = threading.Event()
    stored_result = threading.Event()

    def body(q, j, ctx):        # the result is stored; the cancel arrives after that and is not checked again
        stored_result.set()
        gate.wait(5)
    bodies.finish(jid, body)
    wait_for(stored_result.is_set)
    env.q.command(jid, 'cancel')
    gate.set()
    wait_for(lambda: status(env, jid) == 'done')
    assert [e['outcome'] for e in env.hub.of('jobEnded')] == ['done']


# ---------------------------------------------------------------- commands

def test_retry_remove_now_and_clear(env, bodies):
    example(env)
    a = enqueue(env, 'analyse', 'fa')['job']['id']
    wait_for(lambda: bodies.count(a))
    bodies.finish(a)
    wait_for(lambda: status(env, a) == 'done')
    assert env.q.command(a, 'retry') == {'applied': False}          # only failed and cancelled jobs
    assert env.q.command(a, 'now') == {'applied': False}
    b = enqueue(env, 'analyse', 'fb')['job']['id']
    wait_for(lambda: bodies.count(b))
    assert env.q.command(b, 'remove') == {'applied': False}         # only finished jobs
    with env.q.lock:
        next(j for j in env.q.jobs if j['id'] == b).update(note='old note', usage={'input': 3, 'output': 4},
                                                            phase='align', modelUsed='m-used')
    bodies.finish(b, LlmError('empty', 'nothing'))
    wait_for(lambda: status(env, b) == 'failed')
    before = job(env, b)
    assert env.q.command(b, 'retry') == {'applied': True}
    wait_for(lambda: bodies.count(b) == 2)
    j = job(env, b)
    assert (j['attempts'], j['error'], j['errCode'], j['finished'], j['note']) == (1, None, None, None, '')
    assert j['ord'] == before['ord'] and j['usage'] == {'input': 3, 'output': 4} and j['modelUsed'] == 'm-used'
    assert j['step'] == 'Resuming…' and j['started']
    bodies.finish(b)
    wait_for(lambda: status(env, b) == 'done')
    c = enqueue(env, 'analyse', 'fc')['job']['id']
    assert env.q.command(a, 'remove') == {'applied': True}
    assert [j['id'] for j in env.q.jobs] == [b, c]
    with pytest.raises(ApiError) as e:
        env.q.command(a, 'cancel')
    assert (e.value.status, e.value.code, e.value.message) == (404, 'not_found', 'No such job.')
    with pytest.raises(ApiError) as e:
        env.q.command(b, 'open')
    assert (e.value.status, e.value.code, e.value.message) == (400, 'invalid', 'Unknown job command.')
    assert env.q.clear() == {'removed': 1}
    assert [j['id'] for j in env.q.jobs] == [c]
    assert [s['id'] for s in stored(env)] == [c]


def test_up_and_down(env, bodies):
    example(env)
    env.q.set_queue(True, None)
    x, y, z = (enqueue(env, 'analyse', s, eng='ollama')['job']['id'] for s in ('fa', 'fb', 'fc'))
    assert env.q.command(x, 'up') == {'applied': False}
    assert env.q.command(z, 'down') == {'applied': False}
    assert env.q.command(z, 'up') == {'applied': True}
    assert [j['id'] for j in env.q.jobs] == [x, z, y]
    ords = [j['ord'] for j in env.q.jobs]
    assert ords == sorted(ords) and len(set(ords)) == 3
    assert env.q.command(x, 'down') == {'applied': True}
    assert [j['id'] for j in env.q.jobs] == [z, x, y]


def test_up_skips_a_running_job(env, bodies):
    example(env)
    a, b, c = (enqueue(env, 'analyse', s, eng='ollama')['job']['id'] for s in ('fa', 'fb', 'fc'))
    wait_for(lambda: bodies.count(a))
    env.q.set_queue(True, None)
    assert env.q.command(b, 'up') == {'applied': False}           # a running job cannot be passed by moving
    assert env.q.command(c, 'up') == {'applied': True}
    assert [j['id'] for j in env.q.jobs] == [a, c, b]


def test_cancel_where(env, bodies):
    example(env)
    example(env, 'pother')
    env.q.set_queue(True, None)
    ids = [enqueue(env, 'analyse', s)['job']['id'] for s in ('fa', 'fb')]
    other = enqueue(env, 'analyse', 'fa', pid='pother')['job']['id']
    assert env.q.cancel_where('pex', 'fb') == 1
    assert [status(env, j) for j in ids] == ['queued', 'cancelled']
    env.q.set_queue(False, None)
    wait_for(lambda: bodies.count(ids[0]))
    assert env.q.cancel_where('pex') == 1
    wait_for(lambda: status(env, ids[0]) == 'cancelled')
    assert status(env, other) != 'cancelled'
    assert env.q.cancel_where('pnone') == 0


def test_set_queue_clamps_and_persists(env):
    assert env.q.set_queue(None, 7)['conc'] == 3
    assert env.q.set_queue(None, 0)['conc'] == 1
    assert env.q.set_queue(None, 2.9)['conc'] == 2
    snap = env.q.set_queue(True, None)
    assert (snap['paused'], snap['conc']) == (True, 2) and set(snap) == {'now', 'seq', 'paused', 'conc', 'jobs'}
    assert env.prefs.get()['queue'] == {'paused': True, 'conc': 2}


def test_set_queue_write_error_changes_nothing(env, monkeypatch):
    from canon_beat_mapper import store as store_mod

    def full(path, data):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(store_mod, 'atomic_write', full)
    with pytest.raises(ApiError) as e:
        env.q.set_queue(True, 3)
    assert (e.value.status, e.value.code) == (500, 'write_failed')
    assert (env.q.paused, env.q.conc) == (False, 1)


# ---------------------------------------------------------------- bulk enqueue

def test_bulk_unanalysed_selection(env):
    plain(env, 'pa', g='  ')
    env.store.update('pa', lambda p: p['stories']['f'].update(an={'events': []}))
    plain(env, 'pb')
    env.q.set_queue(True, None)
    held = enqueue(env, 'analyse', 'o', pid='pb')['job']['id']
    r = env.q.bulk(C1, 'pa', 'unanalysed')
    assert (r['pid'], r['n'], r['eng'], r['model']) == ('pa', 1, 'quick', '')
    assert [job(env, i)['sid'] for i in r['ids']] == ['o']
    r = env.q.bulk(C1, 'pb', 'unanalysed', eng='ollama', model='m')
    assert [job(env, i)['sid'] for i in r['ids']] == ['f', 'g']     # o has a pending job
    assert all(job(env, i)['eng'] == 'ollama' and job(env, i)['model'] == 'm' for i in r['ids'])
    assert status(env, held) == 'queued'
    again = env.q.bulk(C1, 'pb', 'unanalysed', eng='ollama', model='m')
    assert again['n'] == 0                           # pending texts are skipped


def test_bulk_compare_all_counts_duplicates(env):
    example(env)
    plain(env)
    env.q.set_queue(True, None)
    r = env.q.bulk(C1, 'pex', 'compare-all')
    assert r['n'] == 3 and [job(env, i)['sid'] for i in r['ids']] == ['fa', 'fb', 'fc']
    r2 = env.q.bulk(C1, 'pex', 'compare-all')
    assert r2['n'] == 3 and r2['ids'] == r['ids'] and len(env.q.jobs) == 3
    with pytest.raises(ApiError) as e:
        env.q.bulk(C1, 'pplain', 'compare-all')
    assert (e.value.status, e.value.code, e.value.message) == (409, 'noorig', 'Analyse the original first.')
    with pytest.raises(ApiError) as e:
        env.q.bulk(C1, 'pex', 'everything')
    assert (e.value.status, e.value.code) == (400, 'invalid')
    with pytest.raises(ApiError) as e:
        env.q.bulk(C1, 'pex', 'compare-all', eng='claude')
    assert e.value.code == 'bad_engine'


def test_bulk_is_for_the_project_it_names(env):
    """P14: bulk enqueue queues every selected text of the project the request names, whatever else changes."""
    plain(env, 'palpha', **{'o': 'a', 'f': 'b', 'g': 'c'})
    plain(env, 'pbeta')
    env.q.set_queue(True, None)
    r = env.q.bulk(C1, 'palpha', 'unanalysed')
    assert r['n'] == 3 and {job(env, i)['pid'] for i in r['ids']} == {'palpha'}


def test_bulk_items_on_the_in_memory_example(env):
    p = make_sample()
    assert env.q.bulk_items(p, 'compare-all') == ['fa', 'fb', 'fc']
    assert env.q.bulk_items(p, 'unanalysed') == []


# ---------------------------------------------------------------- persistence, recovery, shutdown

def _write_jobs(tmp_data, jobs: list, raw: str | None = None) -> None:
    text = raw if raw is not None else js_json({'format': 'canon-beat-mapper-jobs', 'version': 1, 'jobs': jobs})
    (tmp_data / 'jobs.json').write_text(text, encoding='utf-8')


def _record(**kw: Any) -> dict:
    r = {'id': 'jrec1', 'kind': 'analyse', 'pid': 'pex', 'pname': 'P', 'sid': 'fa', 'stitle': 'T', 'role': 'fanfic',
         'oid': 'o1', 'eng': 'quick', 'model': '', 'deep': False, 'status': 'queued', 'ord': 1000, 'created':
         '2026-12-01T00:00:00.000Z', 'started': None, 'finished': None, 'step': '', 'sub': '', 'prog': None,
         'chars': 0, 'error': None, 'errCode': None, 'note': '', 'attempts': 0, 'retryAt': 0, 'cp': None,
         'phase': '', 'usage': None, 'modelUsed': ''}
    r.update(kw)
    return r


def test_startup_recovery_resumes_running_jobs(tmp_data, bodies):
    _write_jobs(tmp_data, [_record(status='running', attempts=2, step='Mapping part 2 of 3…', sub='x',
                                   cp={'kind': 'extract', 'parts': [{'events': []}]},
                                   started='2026-12-01T00:00:01.000Z', eng='ollama')])
    e = make_env(tmp_data, start=False)
    e.q.set_queue(True, None)
    e.q.start()
    try:
        j = job(e, 'jrec1')
        assert (j['status'], j['attempts'], j['step'], j['sub']) == ('queued', 1, '', '')
        assert j['cp'] == {'kind': 'extract', 'parts': [{'events': []}]} and j['started'] == '2026-12-01T00:00:01.000Z'
        assert stored(e)[0]['status'] == 'queued'
        e.q.set_queue(False, None)
        wait_for(lambda: bodies.count('jrec1'))
        j = job(e, 'jrec1')
        assert (j['step'], j['attempts']) == ('Resuming…', 2)
        assert bodies.ctx('jrec1').cp == {'kind': 'extract', 'parts': [{'events': []}]}
    finally:
        e.q.stop(timeout=5)


def test_waiting_jobs_keep_their_retry_time(tmp_data, bodies):
    _write_jobs(tmp_data, [_record(status='waiting', retryAt=now_ms() + 400, attempts=1, error='e', errCode='timeout',
                                   eng='ollama')])
    e = make_env(tmp_data)
    try:
        assert status(e, 'jrec1') == 'waiting'
        wait_for(lambda: bodies.count('jrec1'), timeout=3)
    finally:
        e.q.stop(timeout=5)


def test_load_repairs_or_drops_records(tmp_data, bodies):
    _write_jobs(tmp_data, [
        _record(id='jok', status='done', finished='2026-12-01T00:00:02.000Z', cp={'kind': 'x'}),
        {'id': 'jmin', 'kind': 'compare', 'pid': 'pex', 'sid': 'fb', 'status': 'cancelled', 'extra': 1},
        _record(id='jodd', status='paused'),
        _record(id='jclaude', status='queued', eng='claude'),
        _record(id='jclaude2', status='done', eng='claude'),
        _record(id='jbad', ord='soon', attempts=-3, deep='yes', prog=[1], phase='later', note=None),
        _record(id='jok', status='failed'),                     # duplicate id
        _record(id=''), _record(pid=None, id='jnopid'), _record(kind='rewrite', id='jkind'), 'junk',
    ])
    e = make_env(tmp_data, start=False)
    e.q.set_queue(True, None)
    e.q.start()
    try:
        by = {j['id']: j for j in e.q.jobs}
        assert set(by) == {'jok', 'jmin', 'jodd', 'jclaude', 'jclaude2', 'jbad'}
        assert list(by['jmin']) == RECORD_KEYS and 'extra' not in by['jmin']
        assert (by['jmin']['status'], by['jmin']['note'], by['jmin']['deep'], by['jmin']['created'] is not None) == \
            ('cancelled', '', False, True)
        assert (by['jodd']['status'], by['jodd']['errCode'], by['jodd']['error']) == \
            ('failed', 'error', 'This job was stored in an unknown state.')
        assert (by['jclaude']['status'], by['jclaude']['errCode'], by['jclaude']['error']) == \
            ('failed', 'bad_engine', 'That engine is not available here. Choose another engine.')
        assert by['jclaude2']['status'] == 'done'
        bad = by['jbad']
        assert isinstance(bad['ord'], int) and bad['attempts'] == 0 and bad['deep'] is False
        assert (bad['prog'], bad['phase'], bad['note']) == (None, '', '')
        assert by['jok']['cp'] == {'kind': 'x'}
    finally:
        e.q.stop(timeout=5)


def test_unreadable_jobs_file_is_kept_aside(tmp_data):
    _write_jobs(tmp_data, [], raw='{"format": "canon-beat-mapper-jobs", "jobs": [')
    e = make_env(tmp_data)
    try:
        assert e.q.jobs == []
        names = os.listdir(tmp_data)
        assert any(n.startswith('jobs.json.bad-') for n in names) and 'jobs.json' in names
    finally:
        e.q.stop(timeout=5)


def test_jobs_json_round_trip_with_checkpoint(env, tmp_data, bodies):
    example(env)
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')['job']['id']
    wait_for(lambda: bodies.count(jid))
    ctx = bodies.ctx(jid)
    ctx.cp = {'kind': 'extract', 'key': 'k', 'parts': [{'events': [{'id': 'e1', 'title': 'lone \ud800'}]}],
              'syn': None}
    ctx.save()
    on_disk = stored(env)[0]
    assert on_disk['cp'] == ctx.cp and on_disk['status'] == 'running'
    ctx.cp['parts'].append({'events': []})               # the pipeline keeps changing its copy
    assert job(env, jid)['cp']['parts'] == [on_disk['cp']['parts'][0]]
    with open(tmp_data / 'jobs.json', encoding='utf-8') as f:
        text = f.read()
    assert text.startswith('{"format":"canon-beat-mapper-jobs","version":1,"jobs":[') and '\\ud800' in text
    env.q.stop(timeout=5)
    again = make_env(tmp_data, start=False).q
    assert again._load()[0]['cp'] == on_disk['cp']


def test_shutdown_stores_running_jobs_as_queued(env, tmp_data, bodies):
    example(env)
    env.q.set_queue(None, 3)
    a, b, c = (enqueue(env, 'analyse', s, eng='ollama')['job']['id'] for s in ('fa', 'fb', 'fc'))
    wait_for(lambda: all(bodies.count(j) for j in (a, b, c)))
    gate = threading.Event()

    def returns(q, j, ctx):          # its result was stored before the cancel reached it
        gate.wait(5)

    def raises(q, j, ctx):
        gate.wait(5)
        raise LlmError('unreachable', 'gone away')
    bodies.finish(b, returns)
    bodies.finish(c, raises)
    time.sleep(0.05)
    stopper = threading.Thread(target=env.q.stop, kwargs={'timeout': 5})
    stopper.start()
    wait_for(lambda: env.q.stopping)
    for jid in (a, b, c):
        j = job(env, jid)
        assert (j['status'], j['attempts'], j['step'], j['finished']) == ('queued', 0, '', None)
    gate.set()
    stopper.join(6)
    assert (status(env, a), status(env, b), status(env, c)) == ('queued', 'done', 'queued')
    assert job(env, c)['error'] is None and job(env, c)['attempts'] == 0
    assert [(e['job']['id'], e['outcome']) for e in env.hub.of('jobEnded')] == [(b, 'done')]
    assert {s['id']: s['status'] for s in stored(env)} == {a: 'queued', b: 'done', c: 'queued'}
    q2 = make_env(tmp_data, start=False).q
    assert [j['status'] for j in q2._load()] == ['queued', 'done', 'queued']


def test_no_older_snapshot_over_a_newer_one(env, tmp_data, monkeypatch):
    example(env)
    env.q.set_queue(True, None)
    enqueue(env, 'analyse', 'fa')
    with env.q.lock:
        old = env.q._snap()
    enqueue(env, 'analyse', 'fb')
    with env.q.lock:
        new = env.q._snap()
    env.q._write(new)
    env.q._write(old)
    assert len(stored(env)) == 2
    # from many threads at once: the file always ends with the newest snapshot
    writes = []
    real = queue_mod.atomic_write

    def slow(path, data):
        writes.append(len(data))
        time.sleep(0.002)
        real(path, data)
    monkeypatch.setattr(queue_mod, 'atomic_write', slow)
    for s in ('fc', 'o1'):
        enqueue(env, 'analyse', s, eng='ollama')
    with env.q.lock:
        snaps = [env.q._snap() for _ in range(8)]
    threads = [threading.Thread(target=env.q._write, args=(s,)) for s in reversed(snaps)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert env.q._written_seq == snaps[-1][0] and len(stored(env)) == 4


def test_the_queue_lock_is_free_during_the_file_write(env, monkeypatch):
    example(env)
    started = threading.Event()

    def slow(path, data):
        started.set()
        time.sleep(0.5)
    monkeypatch.setattr(queue_mod, 'atomic_write', slow)
    t = threading.Thread(target=env.q.persist)
    t.start()
    started.wait(2)
    t0 = time.monotonic()
    env.q.snapshot()
    with env.q.lock:
        pass
    assert time.monotonic() - t0 < 0.2
    t.join()


def test_write_errors_keep_the_queue_in_memory(env, monkeypatch, caplog):
    def full(path, data):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(queue_mod, 'atomic_write', full)
    example(env)
    env.q.set_queue(True, None)
    r = enqueue(env, 'analyse', 'fa')
    assert status(env, r['job']['id']) == 'queued'
    assert 'Could not write' in caplog.text


# ---------------------------------------------------------------- events

def test_events_and_seq(env, bodies):
    example(env)
    env.hub.flush()
    jid = enqueue(env, 'analyse', 'fa')['job']['id']
    wait_for(lambda: bodies.count(jid))
    ctx = bodies.ctx(jid)
    ctx.step('Reading…')
    ctx.sub('Waiting for Ollama: 1 request ahead')
    ctx.chars(120, 'writing')
    ctx.started('model-x')
    ctx.prog(1, 3)
    ctx.usage({'input': 10, 'output': 5})
    ctx.usage({'input': 2, 'output': None})
    events = env.hub.flush()
    prog_ev = env.hub.of('progress')
    assert len(prog_ev) == 1                        # coalesced per job
    p = prog_ev[0]
    assert list(p) == ['now', 'seq', 'id', 'status', 'step', 'sub', 'prog', 'chars', 'modelUsed', 'usage']
    assert (p['id'], p['status'], p['step'], p['sub'], p['prog'], p['chars'], p['modelUsed'], p['usage']) == \
        (jid, 'running', 'Reading…', '', {'i': 1, 'n': 3}, 120, 'model-x', {'input': 12, 'output': 5})
    seqs = [e[1]['seq'] for e in events if e[0] in ('jobs', 'progress')]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    snap = env.q.snapshot()
    assert snap['seq'] > max(seqs)
    bodies.finish(jid)
    wait_for(lambda: status(env, jid) == 'done')
    env.hub.flush()
    last = env.hub.of('jobs')[-1]
    assert last['seq'] > snap['seq'] and last['jobs'][0]['status'] == 'done'
    assert all('cp' not in v for e in env.hub.of('jobs') for v in e['jobs'])
    assert [e['outcome'] for e in env.hub.of('jobEnded')] == ['done']


def test_progress_event_of_a_removed_job_is_dropped(env, bodies):
    example(env)
    jid = enqueue(env, 'analyse', 'fa')['job']['id']
    wait_for(lambda: bodies.count(jid))
    bodies.ctx(jid).step('x')
    bodies.finish(jid)
    wait_for(lambda: status(env, jid) == 'done')
    env.q.command(jid, 'remove')
    env.hub.flush()
    assert env.hub.of('progress') == []
