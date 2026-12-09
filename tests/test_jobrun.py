"""jobrun: the real job bodies through the queue, with the quick engine and a fake model provider (replies from
tests.mocks.fake_llm through the real call_model): analysis and comparison writes, auto-compares after an original's
or a fanfic's analysis (queue.md 10.6, with fix3's P13 rule), stale comparisons, concurrent edits, cancel and
resume, restart recovery, the P18 note, and the failures a job can end with."""
from __future__ import annotations

import errno
import os
import threading
from collections.abc import Callable
from typing import Any

import pytest

from canon_beat_mapper import jobrun, providers
from canon_beat_mapper import store as store_mod
from canon_beat_mapper.errors import LlmError
from canon_beat_mapper.jscompat import js_json, u16len
from canon_beat_mapper.model import al_fp, an_fp, orig
from canon_beat_mapper.ops import Ops
from canon_beat_mapper.providers import anthropic as claude
from canon_beat_mapper.providers import cancelled
from canon_beat_mapper.undo import UndoStore
from tests.mocks.fake_llm import fake_reply
from tests.mocks.mock_anthropic import start_mock_anthropic
from tests.test_providers import needs_sdk, settings_for
from tests.test_queue import C1, example, job, make_env, plain, status, stored, wait_for

O1 = 'TITLE: Romeo and Juliet\nSTORY TEXT:'
FA = 'TITLE: Wake Before Dawn\nSTORY TEXT:'
FC = 'TITLE: Rival Roasters\nSTORY TEXT:'
LIVE = ('queued', 'running', 'waiting')


class Provider:
    """providers.run_provider stand-in. Replies come from `answer(prompt, n)` (fake_reply by default). hold(pred)
    keeps matching requests waiting until the returned Event is set (a cancel ends the wait); `before(prompt)` runs
    first, for side effects such as editing the project meanwhile."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.answer: Callable[[str, int], Any] = lambda prompt, n: fake_reply(prompt)
        self.before: Callable[[str], None] = lambda prompt: None
        self.model = 'mock-used'
        self.queued = 0
        self._gates: list[tuple[Callable[[str], bool], threading.Event]] = []
        self._lock = threading.Lock()

    def hold(self, pred: Callable[[str], bool]) -> threading.Event:
        ev = threading.Event()
        self._gates.append((pred, ev))
        return ev

    def count(self, pred: Callable[[str], bool]) -> int:
        with self._lock:
            return sum(1 for p in self.prompts if pred(p))

    def __call__(self, provider: str, job: dict, settings: Any, sink: Any) -> dict:
        prompt = job['prompt']
        with self._lock:
            self.prompts.append(prompt)
            n = len(self.prompts)
        if self.queued:
            sink.queued(self.queued)
        for pred, ev in self._gates:
            if pred(prompt):
                while not ev.wait(0.01):
                    if sink.cancel.is_set():
                        raise cancelled()
        self.before(prompt)
        sink.start(provider, self.model)
        reply = self.answer(prompt, n)
        text = reply if isinstance(reply, str) else js_json(reply)
        sink.progress(u16len(text), 'writing')
        return {'text': text, 'usage': {'input': 10, 'output': 5}, 'stopReason': 'end_turn', 'model': self.model}


@pytest.fixture
def provider(monkeypatch) -> Provider:
    p = Provider()
    monkeypatch.setattr(providers, 'run_provider', p)
    return p


@pytest.fixture
def env(tmp_data, provider):
    e = make_env(tmp_data)
    yield e
    e.q.stop(timeout=5)


@pytest.fixture
def claude_env(tmp_data, tmp_path, monkeypatch):
    """The queue with the real Claude API provider, against the mock Claude API (env.mock)."""
    for k in [k for k in os.environ if k.startswith('ANTHROPIC_')]:
        monkeypatch.delenv(k)
    mock = start_mock_anthropic()
    e = make_env(tmp_data, start=False)
    e.q.settings = settings_for(tmp_path, cm=mock)
    e.q.start()
    e.mock = mock
    yield e
    e.q.stop(timeout=5)
    mock.close()
    claude.clear_clients()


def enqueue(env, kind: str, sid: str, pid: str = 'pex', **kw: Any) -> str:
    return env.q.enqueue(C1, pid, kind, sid, **kw)['job']['id']


def done(env, *ids: str, timeout: float = 10) -> None:
    wait_for(lambda: all(status(env, j) not in LIVE for j in ids), timeout)
    for j in ids:
        assert status(env, j) == 'done', job(env, j)


def story(env, sid: str, pid: str = 'pex') -> dict:
    return env.store.get(pid)['stories'][sid]


def job_events(env, jid: str) -> list[dict]:
    return [e for e in env.events if e.get('job') == jid]


def long_text(n: int = 110) -> str:
    names = ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio']
    return ''.join(f'{names[i % 5]} meets {names[(i + 1) % 5]} at the market and they argue about the feud number '
                   f'{i}.' + ('\n' if i % 5 == 4 else ' ') for i in range(n))


def part(k: int) -> Callable[[str], bool]:
    return lambda p: f'PART {k} of 3' in p


# ---------------------------------------------------------------- analysis and comparison writes

def test_quick_analysis_of_a_fanfic_compares_it_in_the_same_job(env):
    example(env)
    before = story(env, 'fa')
    jid = enqueue(env, 'analyse', 'fa')
    done(env, jid)
    s = story(env, 'fa')
    assert (s['engine'], s['model']) == ('quick', None)
    assert s['an'] != before['an'] and s['an']['events']
    assert s['analyzedAt'] > before['analyzedAt'] and s['analyzedAt'] <= job(env, jid)['finished']
    assert s['al']['engine'] == 'quick' and 'stale' not in s['al']
    j = job(env, jid)
    assert (j['phase'], j['cp'], j['note'], j['step'], j['sub'], j['prog']) == ('align', None, '', '', '', None)
    evs = job_events(env, jid)
    assert [(e['jobKind'], e['changed']) for e in evs] == [('analyse', ['fa']), ('compare', ['fa'])]
    assert 'by' not in evs[0]
    wait_for(lambda: stored(env)[0]['status'] == 'done')   # jobs.json is written after the lock is released


def test_quick_comparison_job(env):
    example(env)
    jid = enqueue(env, 'compare', 'fb')
    done(env, jid)
    s = story(env, 'fb')
    assert s['al']['engine'] == 'quick' and 'stale' not in s['al']
    assert [e['jobKind'] for e in job_events(env, jid)] == ['compare']
    assert env.hub.of('jobEnded')[-1]['outcome'] == 'done'


def test_model_job_stores_the_model_used(env, provider):
    example(env)
    jid = enqueue(env, 'analyse', 'fa', eng='api')
    done(env, jid)
    s = story(env, 'fa')
    assert (s['engine'], s['model']) == ('api', 'mock-used')
    j = job(env, jid)
    assert j['modelUsed'] == 'mock-used' and j['usage']['input'] >= 20 and j['usage']['output'] >= 10
    assert s['al']['engine'] == 'api'
    provider.model = ''
    jid = enqueue(env, 'analyse', 'fb', eng='api')
    done(env, jid)
    assert story(env, 'fb')['model'] == 'claude-server-default'          # no model chosen or reported


def test_waiting_for_the_provider_shows_and_clears(env, provider):
    example(env)
    provider.queued = 2
    gate = provider.hold(lambda p: FA in p)
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')
    wait_for(lambda: job(env, jid)['sub'] == 'Waiting for Ollama: 2 requests ahead')
    gate.set()
    wait_for(lambda: job(env, jid)['step'].startswith('Comparing') or status(env, jid) == 'done')
    done(env, jid)


# ---------------------------------------------------------------- auto-compares (queue.md 10.6)

def test_original_reanalysis_queues_compares_right_after_it(env, provider):
    example(env)
    example(env, 'pother')
    gate = provider.hold(lambda p: FC in p)
    env.q.set_queue(True, None)
    busy = enqueue(env, 'analyse', 'fc', eng='ollama')          # fc has a live job: no auto-compare for it
    orig_job = enqueue(env, 'analyse', 'o1')
    other = enqueue(env, 'analyse', 'fa', pid='pother', eng='ollama')
    with env.q.lock:
        o, x = (next(j for j in env.q.jobs if j['id'] == i) for i in (orig_job, other))
        x['ord'] = o['ord'] + 1
        env.q.jobs.sort(key=lambda j: (j['ord'], j['id']))
    env.q.set_queue(False, None)
    done(env, orig_job)
    j = job(env, orig_job)
    assert j['note'] == 'comparing 2 fanfics with it next'
    with env.q.lock:
        compares = [dict(k) for k in env.q.jobs if k['kind'] == 'compare']
    assert [(c['sid'], c['oid'], c['eng'], c['deep'], c['ord']) for c in compares] == \
        [('fa', 'o1', 'quick', False, j['ord'] + 1), ('fb', 'o1', 'quick', False, j['ord'] + 2)]
    assert job(env, other)['ord'] == j['ord'] + 3            # the jobs after them are pushed on
    done(env, *(c['id'] for c in compares))
    assert story(env, 'fc')['al']['stale'] is True            # its comparison is out of date until it is redone
    assert 'stale' not in story(env, 'fa')['al'] and 'stale' not in story(env, 'fb')['al']
    gate.set()
    done(env, busy, other)
    assert 'stale' not in story(env, 'fc')['al'] and story(env, 'fc')['al']['engine'] == 'ollama'


def test_fanfic_analysis_compares_after_the_originals_job(env, provider):
    example(env)
    gate = provider.hold(lambda p: O1 in p)
    orig_job = enqueue(env, 'analyse', 'o1', eng='ollama')
    wait_for(lambda: provider.count(lambda p: O1 in p))
    fic_job = enqueue(env, 'analyse', 'fa')
    done(env, fic_job)
    assert job(env, fic_job)['note'] == 'it will be compared when the original is done'
    with env.q.lock:
        c = dict(next(k for k in env.q.jobs if k['kind'] == 'compare'))
    assert (c['sid'], c['oid'], c['eng'], c['status']) == ('fa', 'o1', 'quick', 'queued')
    assert env.q.view(job(env, c['id']))['blockedBy'] == orig_job
    assert [k['id'] for k in env.q.live_jobs()] == [orig_job, c['id']]
    gate.set()
    done(env, orig_job)
    assert job(env, orig_job)['note'] == 'comparing 2 fanfics with it next'     # fa has its own comparison queued
    done(env, c['id'])
    assert job(env, c['id'])['started'] >= job(env, orig_job)['finished']
    fa = story(env, 'fa')
    assert 'stale' not in fa['al'] and fa['al']['engine'] == 'quick'
    with env.q.lock:
        rest = [k['id'] for k in env.q.jobs if k['kind'] == 'compare' and k['id'] != c['id']]
    done(env, *rest)


def test_analyse_all_with_the_quick_engine_compares_every_fanfic(env):
    # the original's and the fanfics' quick jobs run at the same time, so their writes land in any order
    texts = [s['text'] for s in example(env)['stories'].values()]
    fids = ['f1', 'f2', 'f3', 'f4']
    for r in range(20):
        pid = f'all{r}'
        stories = {sid: {'id': sid, 'role': 'original' if sid == 'o' else 'fanfic', 'title': sid, 'author': '',
                         'text': texts[i % len(texts)], 'engine': None, 'analyzedAt': None, 'an': None, 'al': None}
                   for i, sid in enumerate(['o', *fids])}
        env.store.create({'id': pid, 'name': pid, 'created': '2026-01-01T00:00:00.000Z', 'originalId': 'o',
                          'ficIds': fids, 'hidden': [], 'stories': stories})
        assert env.q.bulk(C1, pid, 'unanalysed', eng='quick')['n'] == 5
        wait_for(lambda: not env.q.live_jobs(pid), 10)
        p = env.store.get(pid)
        with env.q.lock:
            notes = [(j['sid'], j['kind'], j['note']) for j in env.q.jobs if j['pid'] == pid]
        assert all(p['stories'][f]['al'] for f in fids), (r, notes)
        assert sum(1 for _, kind, _ in notes if kind == 'compare') <= len(fids)


@pytest.mark.parametrize('order', ['original job ends first', 'original lands before the fanfic job ends'])
def test_fanfic_stored_before_the_original_is_compared_once(env, monkeypatch, order):
    # the fanfic's beats are stored first, so it sees no original; the original's job then sees a live fanfic job
    plain(env)
    env.q.set_queue(True, None)
    o, f = enqueue(env, 'analyse', 'o', pid='pplain'), enqueue(env, 'analyse', 'f', pid='pplain')
    store_analysis, persist = jobrun._store_analysis, env.q.persist
    fic_stored, held = threading.Event(), []

    def hooked_store(q, j, *args):
        if j['id'] == o:
            assert fic_stored.wait(5)
        info = store_analysis(q, j, *args)
        if j['id'] == f:
            fic_stored.set()
            if order == 'original job ends first':
                wait_for(lambda: status(env, o) == 'done')
        return info

    def hooked_persist():
        if order != 'original job ends first' and threading.current_thread().name == f'job-{f}' and not held:
            held.append(True)
            wait_for(lambda: status(env, o) == 'done')
        persist()
    monkeypatch.setattr(jobrun, '_store_analysis', hooked_store)
    monkeypatch.setattr(env.q, 'persist', hooked_persist)
    env.q.set_queue(False, None)
    done(env, o, f)
    wait_for(lambda: not env.q.live_jobs('pplain'))
    assert story(env, 'f', 'pplain')['al']
    assert [e['changed'] for e in env.events if e.get('jobKind') == 'compare'] == [['f']]


def test_second_analysis_goes_before_the_waiting_comparison(env, provider):
    """P13: the fanfic is analysed again while its comparison waits for the original's job. The new analysis runs
    at once (it does not wait behind that comparison), leaves the comparison to the queued job, and only one
    comparison of the fanfic is made, against the new beats."""
    example(env)
    env.q.set_queue(None, 2)
    gate = provider.hold(lambda p: O1 in p)
    orig_job = enqueue(env, 'analyse', 'o1', eng='ollama')
    wait_for(lambda: provider.count(lambda p: O1 in p))
    first = enqueue(env, 'analyse', 'fa')
    done(env, first)
    with env.q.lock:
        fc = next(k['id'] for k in env.q.jobs if k['kind'] == 'compare')
    second = enqueue(env, 'analyse', 'fa')
    done(env, second)
    assert status(env, orig_job) == 'running' and status(env, fc) == 'queued'
    assert job(env, second)['note'] == 'the comparison queued for it uses the new beats'
    second_an = [e for e in job_events(env, second)]
    assert len(second_an) == 1                      # the analysis only; no comparison of its own
    gate.set()
    done(env, orig_job, fc)
    fa = story(env, 'fa')
    writes = job_events(env, fc)
    assert len(writes) == 1 and writes[0]['rev'] > second_an[0]['rev']
    assert 'stale' not in fa['al']
    with env.q.lock:
        rest = [k['id'] for k in env.q.jobs if k['kind'] == 'compare' and k['id'] != fc]
    done(env, *rest)
    assert sum(1 for e in env.events if e.get('jobKind') == 'compare' and 'fa' in e['changed']) == 1


# ---------------------------------------------------------------- concurrent changes

def test_comparison_is_stale_when_a_text_was_reanalysed_meanwhile(env, provider):
    example(env)

    def reanalyse(prompt):
        if 'FANFIC:' in prompt or 'ONLY the beats array' in prompt:
            env.store.update('pex', lambda p: p['stories']['o1'].update(analyzedAt='2026-12-09T00:00:00.000Z'))
    provider.before = reanalyse
    jid = enqueue(env, 'compare', 'fa', eng='ollama')
    done(env, jid)
    assert story(env, 'fa')['al']['stale'] is True
    assert job(env, jid)['note'] == 'one of the texts was re-analysed meanwhile, so compare it again'
    assert env.hub.of('jobEnded')[-1]['job']['note'] == job(env, jid)['note']


def test_an_edit_made_during_a_job_is_kept(env, provider):
    example(env)

    def edit(prompt):
        if FA in prompt:
            env.store.update('pex', lambda p: p['stories']['fa'].update(title='Renamed meanwhile'), by=C1)
    provider.before = edit
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')
    done(env, jid)
    s = story(env, 'fa')
    assert s['title'] == 'Renamed meanwhile' and s['engine'] == 'ollama' and s['an']['events']
    assert job(env, jid)['stitle'] == 'Renamed meanwhile'      # its comparison step read the story again


# ---------------------------------------------------------------- undo of an op whose jobs ran (design 5.5)

NEW_TEXT = ('Juliet runs away to Mantua before the feast. Romeo stays in Verona and marries Rosaline. Tybalt makes '
            'peace with the Montagues. Nobody dies, and the families share a meal.')


def ops(env) -> Ops:
    return Ops(env.store, UndoStore(), env.q, env.engines)


def test_undo_of_a_text_edit_after_its_reanalysis_and_comparisons(env):
    example(env)
    o = ops(env)
    old_text = story(env, 'o1')['text']
    r = o.run('pex', 'edit_story', C1, {'sid': 'o1', 'text': NEW_TEXT, 'analyse': {'eng': 'quick'}})
    done(env, r['job']['job']['id'])
    wait_for(lambda: not env.q.live_jobs('pex'))       # the comparisons it queued against the new beats
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    p = env.store.get('pex')
    og = orig(p)
    assert og['text'] == old_text and og['textEdited'] > og['analyzedAt']      # "edited after the last analysis"
    beats = {e['id'] for e in og['an']['events']}
    for f in map(p['stories'].get, p['ficIds']):        # each comparison is of the original's analysis it now has
        assert not f['al'].get('stale') and {b['o'] for b in f['al']['beats'].values() if b['o']} <= beats
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'empty'}       # job results are no undo steps


def test_an_analysis_running_at_undo_time_is_older_than_the_text_put_back(env, provider):
    example(env)
    o = ops(env)
    old_text = story(env, 'fa')['text']
    gate = provider.hold(lambda prompt: FA in prompt)
    r = o.run('pex', 'edit_story', C1, {'sid': 'fa', 'text': NEW_TEXT, 'analyse': {'eng': 'ollama'}})
    wait_for(lambda: provider.count(lambda prompt: FA in prompt))       # it has read the edited text
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    assert story(env, 'fa')['textEdited'] is None
    gate.set()
    done(env, r['job']['job']['id'])
    s = story(env, 'fa')
    assert s['text'] == old_text and s['engine'] == 'ollama'
    assert s['textEdited'] > s['analyzedAt']          # the analysis of the edited text is not shown as current


def test_undo_of_an_added_fanfic_cancels_its_running_analysis(env, provider):
    example(env)
    o = ops(env)
    added = 'TITLE: Lark Song\nSTORY TEXT:'
    provider.hold(lambda prompt: added in prompt)
    r = o.run('pex', 'add_fanfic', C1, {'title': 'Lark Song', 'text': NEW_TEXT, 'analyse': {'eng': 'ollama'}})
    sid, jid = r['result']['sid'], r['job']['job']['id']
    wait_for(lambda: provider.count(lambda prompt: added in prompt))
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    wait_for(lambda: status(env, jid) == 'cancelled')
    p = env.store.get('pex')
    assert sid not in p['stories'] and p['ficIds'] == ['fa', 'fb', 'fc'] and not env.q.live_jobs('pex')


C2 = 'clientbbbb02'
FIC_TEXT = ('Romeo meets Juliet at the feast. Tybalt challenges Romeo in the square. Juliet drinks the potion. Romeo '
            'returns from Mantua and finds her asleep.')
OTHER_TEXT = 'Mercutio opens a bakery in Verona. Benvolio buys bread every day. Tybalt burns the ovens.'


def idle(env, pid: str = 'pex') -> None:
    wait_for(lambda: not env.q.live_jobs(pid), 15)


def hint(s: dict) -> bool:
    """The page's "The text was edited after the last analysis." (view.js: textEdited > analyzedAt)."""
    return bool(s.get('textEdited')) and s['textEdited'] > (s.get('analyzedAt') or '')


@pytest.mark.parametrize('how', ['analysed with the edit', 'analysed on its own'])
def test_undo_of_an_add_after_its_text_edit_and_reanalysis_were_undone(env, how):
    example(env)
    o = ops(env)
    o.run('pex', 'rename', C1, {'name': 'Mine'})
    sid = o.run('pex', 'add_fanfic', C1, {'title': 'Lark', 'text': FIC_TEXT,
                                          'analyse': {'eng': 'quick'}})['result']['sid']
    idle(env)
    if how == 'analysed with the edit':
        o.run('pex', 'edit_story', C1, {'sid': sid, 'text': OTHER_TEXT, 'analyse': {'eng': 'quick'}})
    else:
        o.run('pex', 'edit_story', C1, {'sid': sid, 'text': OTHER_TEXT})
        done(env, enqueue(env, 'analyse', sid, eng='quick'))
    idle(env)
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    s = story(env, sid)
    assert s['text'] == FIC_TEXT and hint(s)                # its beats are of the edited text
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}           # the add: gone
    p = env.store.get('pex')
    assert sid not in p['stories'] and p['ficIds'] == ['fa', 'fb', 'fc'] and p['name'] == 'Mine'
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}           # then the rename
    assert env.store.get('pex')['name'] != 'Mine'


def test_undo_of_an_add_after_an_analysis_landed_under_an_undone_text_edit(env, provider):
    """The analysis of the edited text lands after the edit was undone and marks the text as edited after it; the
    add is still undone in one step."""
    example(env)
    o = ops(env)
    o.run('pex', 'rename', C1, {'name': 'Mine'})
    sid = o.run('pex', 'add_fanfic', C1, {'title': 'Lark', 'text': FIC_TEXT,
                                          'analyse': {'eng': 'quick'}})['result']['sid']
    idle(env)
    gate = provider.hold(lambda prompt: 'TITLE: Lark\n' in prompt)
    r = o.run('pex', 'edit_story', C1, {'sid': sid, 'text': OTHER_TEXT, 'analyse': {'eng': 'ollama'}})
    wait_for(lambda: provider.count(lambda prompt: 'TITLE: Lark\n' in prompt))      # it has read the edited text
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    gate.set()
    done(env, r['job']['job']['id'])
    idle(env)
    s = story(env, sid)
    assert s['text'] == FIC_TEXT and s['engine'] == 'ollama' and hint(s)
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    p = env.store.get('pex')
    assert sid not in p['stories'] and p['name'] == 'Mine'


def test_undo_of_an_edit_made_while_an_analysis_of_the_old_text_ran(env, provider):
    """The analysis read the text before the edit and landed after it: undo puts back the text it was made from,
    so no "edited after the last analysis" hint."""
    example(env)
    o = ops(env)
    before = story(env, 'fa')
    gate = provider.hold(lambda prompt: FA in prompt)
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')
    wait_for(lambda: provider.count(lambda prompt: FA in prompt))       # it has read the old text
    o.run('pex', 'edit_story', C1, {'sid': 'fa', 'text': NEW_TEXT})
    gate.set()
    done(env, jid)
    idle(env)
    assert hint(story(env, 'fa'))                         # right: the analysis is of the text before the edit
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    s = story(env, 'fa')
    assert s['text'] == before['text'] and s['engine'] == 'ollama' and s['textEdited'] == before['textEdited']
    assert not hint(s)


def test_undo_of_an_edit_and_its_edit_back_each_analysed(env):
    """Text A, edited to B and analysed, then back to A and analysed. Two undos put back A with the analysis of A:
    both are complete, and no hint is shown."""
    example(env)
    o = ops(env)
    a = story(env, 'fa')
    o.run('pex', 'edit_story', C1, {'sid': 'fa', 'text': NEW_TEXT, 'analyse': {'eng': 'quick'}})
    idle(env)
    o.run('pex', 'edit_story', C1, {'sid': 'fa', 'text': a['text'], 'analyse': {'eng': 'quick'}})
    idle(env)
    an_of_a = story(env, 'fa')['an']
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    s = story(env, 'fa')
    assert s['text'] == NEW_TEXT and hint(s)              # B with the analysis of A
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    s = story(env, 'fa')
    assert s['text'] == a['text'] and s['an'] == an_of_a and s['textEdited'] == a['textEdited'] and not hint(s)


def _hand_edit(o: Ops, client: str, sid: str, what: str) -> None:
    """A beat dialog save on story sid by `client`: a new beat, or another canon beat for the match of its first."""
    p = o.store.get('pex')
    s, og = p['stories'][sid], orig(p)
    base = {'anFp': an_fp(s), 'origAnFp': an_fp(og), 'alFp': al_fp(s)}
    if what == 'a new beat':
        args = {'eid': None, 'title': 'Written in tab B', 'summary': 'By hand.', 'weight': 'major', 'fn': 'setup',
                'pos': 50, 'match': {'o': None, 'rel': 'same', 'note': ''}}
    else:
        e = s['an']['events'][0]
        m = s['al']['beats'].get(e['id']) or {}
        other = next(c['id'] for c in og['an']['events'] if c['id'] != m.get('o'))
        args = {k: e[k] for k in ('title', 'summary', 'weight', 'fn', 'pos')}
        args.update(eid=e['id'], match={'o': other, 'rel': 'altered', 'note': 'Matched by hand.'})
    r = o.run('pex', 'save_beat', client, {'sid': sid, 'base': base, **args})
    assert r['result']['matchSkipped'] is False


@pytest.mark.parametrize('what', ['a new beat', 'a match'])
def test_undo_of_an_add_keeps_it_after_a_hand_edit_in_another_tab(env, what):
    example(env)
    o = ops(env)
    o.run('pex', 'rename', C1, {'name': 'Mine'})
    sid = o.run('pex', 'add_fanfic', C1, {'title': 'Lark', 'text': FIC_TEXT,
                                          'analyse': {'eng': 'quick'}})['result']['sid']
    idle(env)
    assert story(env, sid)['al']                          # analysed and compared
    _hand_edit(o, C2, sid, what)
    kept = story(env, sid)
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'none'}        # as for a title changed there
    assert story(env, sid) == kept


def test_undo_of_an_add_removes_it_after_its_hand_edit_was_undone(env):
    example(env)
    o = ops(env)
    sid = o.run('pex', 'add_fanfic', C1, {'title': 'Lark', 'text': FIC_TEXT,
                                          'analyse': {'eng': 'quick'}})['result']['sid']
    idle(env)
    _hand_edit(o, C2, sid, 'a new beat')
    assert o.run('pex', 'undo', C2, {})['result'] == {'outcome': 'all'}
    assert o.run('pex', 'undo', C1, {})['result'] == {'outcome': 'all'}
    assert sid not in env.store.get('pex')['stories']


# ---------------------------------------------------------------- cancel, resume, restart

def test_cancel_keeps_the_checkpoint_and_retry_resumes(env, provider):
    plain(env, f=long_text())
    gate = provider.hold(part(2))
    jid = enqueue(env, 'analyse', 'f', pid='pplain', eng='ollama')
    wait_for(lambda: provider.count(part(2)))
    assert job(env, jid)['cp']['parts'][0]['events']
    assert env.q.command(jid, 'cancel') == {'applied': True}
    wait_for(lambda: status(env, jid) == 'cancelled')
    j = job(env, jid)
    assert j['error'] is None and len(j['cp']['parts']) == 1 and env.q.view(j)['resumable'] is True
    assert stored(env)[0]['cp'] == j['cp']
    gate.set()
    env.q.command(jid, 'retry')
    wait_for(lambda: job(env, jid)['attempts'] == 1 and job(env, jid)['step'] != '')
    done(env, jid)
    assert provider.count(part(1)) == 1 and provider.count(part(2)) == 2 and provider.count(part(3)) == 1
    j = job(env, jid)
    assert j['note'] == 'analyse the original to compare it' and j['cp'] is None
    assert story(env, 'f', 'pplain')['an']['events']


def test_restart_resumes_from_the_checkpoint(tmp_data, provider):
    first = make_env(tmp_data)
    plain(first, f=long_text())
    gate = provider.hold(part(2))
    jid = enqueue(first, 'analyse', 'f', pid='pplain', eng='ollama')
    wait_for(lambda: provider.count(part(2)))
    first.q.stop(timeout=5)
    rec = stored(first)[0]
    assert (rec['status'], rec['attempts'], len(rec['cp']['parts'])) == ('queued', 0, 1)
    gate.set()
    steps = []
    second = make_env(tmp_data, start=False)
    real_touch = second.q.touch

    def touch(j):
        steps.append(j['step'])
        real_touch(j)
    second.q.touch = touch
    second.q.start()
    try:
        assert job(second, jid)['step'] in ('Resuming…', '') or steps
        done(second, jid)
        assert provider.count(part(1)) == 1 and provider.count(part(3)) == 1
        assert 'Mapping part 1 of 3…' not in steps and 'Mapping part 3 of 3…' in steps
        assert job(second, jid)['attempts'] == 1
    finally:
        second.q.stop(timeout=5)


# ---------------------------------------------------------------- P18: empty parts become a note

def test_empty_part_becomes_a_note(env, provider):
    plain(env, f=long_text(), o=long_text())
    provider.answer = lambda prompt, n: {'summary': '', 'events': []} if 'PART 2 of 3' in prompt else fake_reply(prompt)
    fic = enqueue(env, 'analyse', 'f', pid='pplain', eng='ollama')
    done(env, fic)
    assert job(env, fic)['note'] == ('no beats came back for part 2 of the text; check the map; '
                                     'analyse the original to compare it')
    assert env.hub.of('jobEnded')[-1]['job']['note'] == job(env, fic)['note']
    original = enqueue(env, 'analyse', 'o', pid='pplain', eng='ollama')
    done(env, original)
    # the fanfic analysed above gets a comparison queued after it; the note keeps the gap first
    assert job(env, original)['note'] == ('no beats came back for part 2 of the text; check the map; '
                                          'comparing 1 fanfic with it next')
    with env.q.lock:
        rest = [k['id'] for k in env.q.jobs if k['kind'] == 'compare']
    done(env, *rest)


def test_gap_of_an_earlier_read_in_parts_is_not_noted(env, provider):
    # a read in parts with an empty part is stopped; with num_ctx raised the retry reads the text in one request
    plain(env, f=long_text())
    provider.answer = lambda prompt, n: {'summary': '', 'events': []} if 'PART 2 of 3' in prompt else fake_reply(prompt)
    gate = provider.hold(part(3))
    jid = enqueue(env, 'analyse', 'f', pid='pplain', eng='ollama')
    wait_for(lambda: provider.count(part(3)))
    assert job(env, jid)['cp']['gaps'] == [2]
    env.q.command(jid, 'cancel')
    wait_for(lambda: status(env, jid) == 'cancelled')
    gate.set()
    env.settings.cfg['ollama']['numCtx'] = 65536
    before = len(provider.prompts)
    env.q.command(jid, 'retry')
    done(env, jid)
    assert len(provider.prompts) == before + 1 and 'PART' not in provider.prompts[-1]
    assert job(env, jid)['note'] == 'analyse the original to compare it'


# ---------------------------------------------------------------- failures

def test_deleted_project_fails_gone_and_stays_deleted(env, provider):
    example(env)

    def delete(prompt):
        if FA in prompt:
            env.store.delete('pex')
    provider.before = delete
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')
    wait_for(lambda: status(env, jid) == 'failed')
    j = job(env, jid)
    assert (j['errCode'], j['error']) == ('gone', 'The project or text was removed.')
    assert not env.store.exists('pex')
    assert env.hub.of('jobEnded')[-1]['outcome'] == 'failed'


def test_removed_story_fails_gone(env, provider):
    example(env)

    def remove(prompt):
        if FA in prompt:
            env.store.update('pex', lambda p: (p['ficIds'].remove('fa'), p['stories'].pop('fa')))
    provider.before = remove
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')
    wait_for(lambda: status(env, jid) == 'failed')
    assert job(env, jid)['errCode'] == 'gone'


def test_write_error_fails_save_failed(env, provider, monkeypatch):
    example(env)

    def full(path, data):
        raise OSError(errno.ENOSPC, 'No space left on device')

    def break_disk(prompt):
        monkeypatch.setattr(store_mod, 'atomic_write', full)
    provider.before = break_disk
    jid = enqueue(env, 'analyse', 'fa', eng='ollama')
    wait_for(lambda: status(env, jid) == 'failed')
    j = job(env, jid)
    assert (j['errCode'], j['error']) == \
        ('save_failed', 'The result could not be saved. Storage is full. Delete old projects or save a project file.')
    monkeypatch.undo()


def test_text_emptied_before_the_job_runs(env):
    example(env)
    env.q.set_queue(True, None)
    jid = enqueue(env, 'analyse', 'fa')
    env.store.update('pex', lambda p: p['stories']['fa'].update(text='  '))
    env.q.set_queue(False, None)
    wait_for(lambda: status(env, jid) == 'failed')
    assert (job(env, jid)['errCode'], job(env, jid)['error']) == ('notext', 'This text is empty.')


def test_no_beats_fails_empty(env):
    plain(env, f='x')
    jid = enqueue(env, 'analyse', 'f', pid='pplain')
    wait_for(lambda: status(env, jid) == 'failed')
    assert (job(env, jid)['errCode'], job(env, jid)['error']) == ('empty', 'No beats were found in that text.')


@needs_sdk
@pytest.mark.parametrize('how, message', [
    ('overloaded_error', 'The Claude API returned an error: Overloaded'),
    ('cut', 'The Claude API call failed: stream ended without producing a Message with role=assistant')])
def test_claude_stream_broken_midway_waits_to_retry(claude_env, how, message):
    # an error event after HTTP 200, or a body that ends before message_stop: retried later, as in the JS version
    env = claude_env
    example(env)
    env.mock.break_next(how)
    jid = enqueue(env, 'analyse', 'fa', eng='api')
    wait_for(lambda: status(env, jid) != 'running' and job(env, jid)['attempts'] == 1, 10)
    j = job(env, jid)
    assert (j['status'], j['errCode'], j['attempts']) == ('waiting', 'api_error', 1)
    assert j['error'] == 'The Claude API returned an error. ' + message
    assert env.mock.requests() == 1
    env.q.command(jid, 'now')
    done(env, jid)
    assert story(env, 'fa')['engine'] == 'api' and env.mock.requests() == 3      # analysis, then comparison


def test_comparison_needs_both_analyses_at_run_time(env):
    example(env)
    env.q.set_queue(True, None)
    a = enqueue(env, 'compare', 'fa')
    env.store.update('pex', lambda p: p['stories']['fa'].update(an=None))
    env.q.set_queue(False, None)
    wait_for(lambda: status(env, a) == 'failed')
    assert (job(env, a)['errCode'], job(env, a)['error']) == ('nofic', 'This fanfic has not been analysed yet.')
    env.q.set_queue(True, None)
    b = enqueue(env, 'compare', 'fb')
    env.store.update('pex', lambda p: p['stories']['o1'].update(an=None))
    env.q.set_queue(False, None)
    wait_for(lambda: status(env, b) == 'failed')
    assert (job(env, b)['errCode'], job(env, b)['error']) == ('noorig', 'The original has not been analysed yet.')


def test_transient_provider_error_waits_with_the_text(env, provider):
    example(env)

    def overloaded(prompt, n):
        raise LlmError('overloaded', 'Claude is overloaded.')
    provider.answer = overloaded
    jid = enqueue(env, 'analyse', 'fa', eng='api')
    wait_for(lambda: status(env, jid) == 'waiting')
    j = job(env, jid)
    assert (j['errCode'], j['error'], j['attempts']) == ('overloaded', 'The Claude API is overloaded right now.', 1)
