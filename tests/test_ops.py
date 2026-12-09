"""ops: every edit operation of design 5.4, the example map and materialization, beat staleness (5.5), undo through
the ops, new project, import and delete. The queue and the engines are stubs that record their calls."""
import copy
import errno
import threading
import time
from types import SimpleNamespace

import pytest

from canon_beat_mapper import store as store_mod
from canon_beat_mapper.errors import ApiError
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json, ms_from_iso, now_ms, u16len
from canon_beat_mapper.model import al_fp, an_fp, orig
from canon_beat_mapper.normalize import hydrate, serialize
from canon_beat_mapper.ops import STALE, Ops, fix_omitted
from canon_beat_mapper.payload import project_view
from canon_beat_mapper.store import DataDir, Gone, ProjectStore
from canon_beat_mapper.undo import UndoStore

C1 = 'clientaaaa01'
C2 = 'clientbbbb02'
REANALYSED = '2026-12-05T00:00:00.000Z'


def _lock_free(store, pid):
    """Whether another thread can take the project's lock now."""
    got = []

    def probe():
        lk = store.lock(pid)
        ok = lk.acquire(blocking=False)
        if ok:
            lk.release()
        got.append(ok)
    t = threading.Thread(target=probe)
    t.start()
    t.join()
    return got[0]


class FakeQueue:
    def __init__(self, store):
        self.store = store
        self.calls = []
        self.refuse = None
        self.lock_free = []

    def enqueue(self, client, pid, kind, sid, *, eng=None, model=None, deep=False, remember=False, quiet=False):
        self.lock_free.append(_lock_free(self.store, pid))
        self.calls.append(('enqueue', client, pid, kind, sid,
                           {'eng': eng, 'model': model, 'deep': deep, 'remember': remember, 'quiet': quiet}))
        if self.refuse:
            raise self.refuse
        return {'pid': pid, 'job': {'id': 'j1'}, 'dup': False, 'ahead': 0}

    def cancel_where(self, pid, sid=None):
        if self.store.exists(pid):
            self.lock_free.append(_lock_free(self.store, pid))
        self.calls.append(('cancel_where', pid, sid))
        return 2


class FakeEngines:
    def default_engine(self):
        return 'api'


@pytest.fixture
def env(tmp_data):
    events = []
    store = ProjectStore(DataDir(str(tmp_data)), events.append)
    undo = UndoStore()
    queue = FakeQueue(store)
    return SimpleNamespace(store=store, undo=undo, queue=queue, events=events,
                           ops=Ops(store, undo, queue, FakeEngines()))


def _example(env, pid='pex'):
    """The example stored as project pid, with rev 1."""
    p = hydrate(make_sample())
    p['id'] = pid
    return env.store.create(p)


def _plain(env, pid='pplain'):
    """A project whose original is not analysed, with one fanfic."""
    return env.ops.store.create({
        'id': pid, 'name': 'Plain', 'created': '2026-01-01T00:00:00.000Z', 'originalId': 'o', 'ficIds': ['f'],
        'hidden': [], 'stories': {
            'o': {'id': 'o', 'role': 'original', 'title': 'O', 'author': '', 'text': 'one', 'engine': None,
                  'analyzedAt': None, 'an': None, 'al': None},
            'f': {'id': 'f', 'role': 'fanfic', 'title': 'F', 'author': 'Au', 'text': 'two', 'engine': None,
                  'analyzedAt': None, 'an': None, 'al': None}}})


def _run(env, pid, op, /, client=C1, **args):
    return env.ops.run(pid, op, client, args)


def _error(call, /, *a, **kw):
    with pytest.raises(ApiError) as e:
        call(*a, **kw)
    return e.value.status, e.value.code, e.value.message


def _base(p, sid, box):
    s = p['stories'][sid]
    o = orig(p)
    return {'anFp': an_fp(s), 'origAnFp': an_fp(o) if o else '', 'alFp': al_fp(s) if box else ''}


def _beat(p, sid, eid=None, **kw):
    """save_beat arguments as the page sends them for the dialog opened on project p now."""
    s = p['stories'][sid]
    box = s['role'] == 'fanfic' and bool(s['al']) and not s['al'].get('stale') and bool(orig(p)['an'])
    args = {'sid': sid, 'eid': eid, 'base': _base(p, sid, box), 'title': 'T', 'summary': 'S', 'weight': 'major',
            'fn': 'Setup', 'pos': 50}
    if box:
        args['match'] = {'o': None, 'rel': 'same', 'note': ''}
    args.update(kw)
    return args


def _reanalyse(env, pid, sid):
    env.store.update(pid, lambda p: p['stories'][sid].update(analyzedAt=REANALYSED))


def _events(p, sid):
    return {e['id']: e for e in p['stories'][sid]['an']['events']}


# ---------------------------------------------------------------- common rules

def test_run_refusals(env):
    _example(env)
    assert _error(_run, env, 'pex', 'rename', client='short', name='x') == (400, 'invalid', 'Missing client id.')
    assert _error(_run, env, 'pex', 'rename', client=None, name='x')[2] == 'Missing client id.'
    assert _error(_run, env, 'pex', 'explode') == (400, 'invalid', 'Unknown operation.')
    assert _error(_run, env, 'pex', 'rename', name=5) == (400, 'invalid', '"name" must be a string.')
    assert _error(_run, env, 'pex', 'add_fanfic', title='t', analyse=True)[2] == '"analyse" must be an object.'
    assert _error(_run, env, 'pex', 'add_fanfic', title='t', analyse={'deep': 'yes'})[2] == \
        '"deep" must be true or false.'
    with pytest.raises(Gone):
        _run(env, 'pmissing', 'rename', name='x')
    with pytest.raises(Gone):
        _run(env, 'a/b', 'rename', name='x')
    assert env.store.get('pex')['rev'] == 1


def test_rename(env):
    _example(env)
    env.events.clear()
    r = _run(env, 'pex', 'rename', name='  New\r\nname \n')
    assert r['pid'] == 'pex' and r['rev'] == 2 and r['result'] == {'name': 'Newname'}
    assert r['project']['name'] == 'Newname' and r['undo'] == {'available': True}
    assert list(r) == ['pid', 'rev', 'project', 'result', 'undo']
    assert env.events[0]['by'] == C1 and env.events[0]['changed'] == []
    for name in ('', '  ', 'Newname'):            # blank or equal: no change, no write, no undo step
        r = _run(env, 'pex', 'rename', client=C2, name=name)
        assert r == {'pid': 'pex', 'rev': 2, 'result': {'name': 'Newname'}, 'undo': {'available': False}}
    assert len(env.events) == 1
    assert _run(env, 'pex', 'rename', name='😀' * 45)['rev'] == 3          # 90 UTF-16 units
    assert _error(_run, env, 'pex', 'rename', name='😀' * 45 + 'x') == \
        (400, 'invalid', 'The project name can be at most 90 characters.')


def test_toggle_lane_has_no_undo_step(env):
    _example(env)
    r = _run(env, 'pex', 'toggle_lane', sid='fb')
    assert r['result'] == {'sid': 'fb', 'hidden': True} and r['project']['hidden'] == ['fb']
    assert r['undo'] == {'available': False}
    r = _run(env, 'pex', 'toggle_lane', sid='fa')
    assert r['project']['hidden'] == ['fb', 'fa']
    r = _run(env, 'pex', 'toggle_lane', sid='fb')
    assert r['result'] == {'sid': 'fb', 'hidden': False} and r['project']['hidden'] == ['fa']
    assert _error(_run, env, 'pex', 'toggle_lane', sid='o1') == (410, 'gone', 'That text is no longer in this project.')
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'empty'}


def test_add_fanfic(env):
    _plain(env)
    assert _error(_run, env, 'pplain', 'add_fanfic', title=' \r\n ', text='x') == \
        (400, 'title_required', 'Give it a title.')
    assert _error(_run, env, 'pplain', 'add_fanfic', title='T', text=' \n ', analyse={}) == \
        (400, 'text_required', 'Paste or load the text to analyse.')
    r = _run(env, 'pplain', 'add_fanfic', title=' New\nfic ', author=' Me ', text='a\r\nb\rc ')
    sid = r['result']['sid']
    assert r['rev'] == 2 and r['undo'] == {'available': True} and 'job' not in r
    p = env.store.get('pplain')
    assert p['ficIds'] == ['f', sid]
    assert p['stories'][sid] == {'id': sid, 'role': 'fanfic', 'title': 'Newfic', 'author': 'Me', 'engine': None,
                                 'model': None, 'analyzedAt': None, 'textEdited': None, 'an': None, 'al': None,
                                 'text': 'a\nb\nc '}
    assert env.queue.calls == []


def test_add_fanfic_with_analyse_queues_after_the_lock(env):
    _plain(env)
    r = _run(env, 'pplain', 'add_fanfic', title='T', text='words',
             analyse={'eng': 'api', 'model': 'm1', 'deep': True, 'remember': True})
    sid = r['result']['sid']
    assert r['job'] == {'pid': 'pplain', 'job': {'id': 'j1'}, 'dup': False, 'ahead': 0}
    assert list(r)[-1] == 'job'
    assert env.queue.calls == [('enqueue', C1, 'pplain', 'analyse', sid,
                                {'eng': 'api', 'model': 'm1', 'deep': True, 'remember': True, 'quiet': False})]
    assert env.queue.lock_free == [True]
    env.queue.refuse = ApiError(400, 'bad_engine', 'That engine is not available here. Choose another engine.')
    r = _run(env, 'pplain', 'add_fanfic', title='T2', text='words', analyse={'eng': 'nope'})
    assert r['rev'] == 3 and 'job' not in r
    assert r['jobError'] == {'code': 'bad_engine',
                             'message': 'That engine is not available here. Choose another engine.'}


def test_edit_story(env):
    _plain(env)
    r = _run(env, 'pplain', 'edit_story', sid='f', title=' F2 ')
    assert r['result'] == {'sid': 'f', 'textChanged': False}
    s = env.store.get('pplain')['stories']['f']
    assert (s['title'], s['author'], s['text'], s['textEdited']) == ('F2', 'Au', 'two', None)
    r = _run(env, 'pplain', 'edit_story', sid='f', text='two')            # same text: no change at all
    assert r['result'] == {'sid': 'f', 'textChanged': False} and 'project' not in r
    before = now_ms()
    r = _run(env, 'pplain', 'edit_story', sid='f', author='', text='new\r\ntext')
    assert r['result'] == {'sid': 'f', 'textChanged': True}
    s = env.store.get('pplain')['stories']['f']
    assert s['author'] == '' and s['text'] == 'new\ntext' and ms_from_iso(s['textEdited']) >= before - 1
    assert _error(_run, env, 'pplain', 'edit_story', sid='f', title='') == (400, 'title_required', 'Give it a title.')
    assert _error(_run, env, 'pplain', 'edit_story', sid='f', text='  ', analyse={})[1] == 'text_required'
    assert _error(_run, env, 'pplain', 'edit_story', sid='zz', title='x') == \
        (410, 'gone', 'That text is no longer in this project.')
    r = _run(env, 'pplain', 'edit_story', sid='o', analyse={'eng': 'quick'})
    assert 'project' not in r and r['job']['pid'] == 'pplain'
    assert env.queue.calls[-1][3:5] == ('analyse', 'o')


def test_edit_story_keeps_the_analysis(env):
    _example(env)
    an = env.store.get('pex')['stories']['fa']['an']
    _run(env, 'pex', 'edit_story', sid='fa', text='rewritten')
    s = env.store.get('pex')['stories']['fa']
    assert s['an'] == an and s['al'] and s['analyzedAt'] == '2026-12-01T10:00:00.000Z'


def test_copy_fanfic(env):
    _example(env)
    src = hydrate(make_sample())['stories']['fb']
    r = _run(env, 'pex', 'copy_fanfic', fromPid='example', fromSid='fb')
    sid = r['result']['sid']
    assert r['result'] == {'sid': sid, 'title': src['title']}
    p = env.store.get('pex')
    copied = p['stories'][sid]
    assert p['ficIds'] == ['fa', 'fb', 'fc', sid]
    assert copied == {**src, 'id': sid, 'role': 'fanfic', 'al': None}
    assert list(copied) == list(src)
    # the copy and the original are analysed: compare it with the default engine (its engine is 'sample')
    assert env.queue.calls == [('enqueue', C1, 'pex', 'compare', sid,
                                {'eng': 'api', 'model': None, 'deep': False, 'remember': False, 'quiet': False})]
    assert r['job']['pid'] == 'pex' and env.queue.lock_free == [True]


def test_copy_fanfic_from_a_stored_project(env):
    _example(env)
    env.store.update('pex', lambda p: p['stories']['fc'].update(engine='quick'))
    _plain(env)
    r = _run(env, 'pplain', 'copy_fanfic', fromPid='pex', fromSid='fc')
    assert 'job' not in r and env.queue.calls == []            # the target's original is not analysed
    r = _run(env, 'pex', 'copy_fanfic', fromPid='pex', fromSid='fc')
    assert env.queue.calls[-1][5]['eng'] == 'quick'
    r = _run(env, 'pex', 'copy_fanfic', fromPid='pplain', fromSid='f')
    assert 'job' not in r                                       # the copy is not analysed
    gone = (410, 'gone', 'Could not load that fanfic.')
    assert _error(_run, env, 'pex', 'copy_fanfic', fromPid='pex', fromSid='o1') == gone
    assert _error(_run, env, 'pex', 'copy_fanfic', fromPid='pex', fromSid='nope') == gone
    assert _error(_run, env, 'pex', 'copy_fanfic', fromPid='pnope', fromSid='fa') == gone
    assert _error(_run, env, 'pex', 'copy_fanfic', fromPid='a/b', fromSid='fa') == gone
    assert _error(_run, env, 'pex', 'copy_fanfic', fromPid='example', fromSid='o1') == gone


def test_remove_fanfic(env):
    _example(env)
    _run(env, 'pex', 'toggle_lane', sid='fb')
    r = _run(env, 'pex', 'remove_fanfic', sid='fb')
    assert r['result'] == {'sid': 'fb', 'cancelled': 2}
    assert env.queue.calls == [('cancel_where', 'pex', 'fb')] and env.queue.lock_free == [True]
    p = env.store.get('pex')
    assert p['ficIds'] == ['fa', 'fc'] and 'fb' not in p['stories'] and p['hidden'] == ['fb']
    assert _error(_run, env, 'pex', 'remove_fanfic', sid='fb') == (410, 'gone', 'That text is no longer in this project.')
    assert _error(_run, env, 'pex', 'remove_fanfic', sid='o1')[1] == 'gone'
    r = _run(env, 'pex', 'undo')
    assert r['result'] == {'outcome': 'all'}
    p = env.store.get('pex')
    assert p['ficIds'] == ['fa', 'fb', 'fc'] and p['stories']['fb'] == hydrate(make_sample())['stories']['fb']
    assert list(p['stories']) == ['o1', 'fa', 'fb', 'fc']


# ---------------------------------------------------------------- beats

def test_fix_omitted():
    p = hydrate(make_sample())
    f = p['stories']['fa']
    f['al']['beats']['e2']['o'] = 'e2'            # e2 is matched now; e4 is no longer matched
    f['al']['omitted']['zz'] = 'not canon'
    fix_omitted(p, f)
    om = f['al']['omitted']
    assert 'e2' not in om and 'zz' not in om and om['e4'] == ''
    assert list(om)[-1] == 'e4' and om['e3'] == "Paris's suit happens offstage."
    canon = [e['id'] for e in p['stories']['o1']['an']['events']]
    used = {b['o'] for b in f['al']['beats'].values() if b['o']}
    assert set(om) == set(canon) - used
    del f['al']['omitted']
    fix_omitted(p, f)
    assert list(f['al']['omitted']) == [e for e in canon if e not in used]
    g = {'al': None}
    fix_omitted(p, g)
    assert g == {'al': None}


def test_save_beat_new_canon_beat(env):
    p = _example(env)
    env.store.update('pex', lambda q: q['stories']['fc']['al'].update(stale=True))
    p = env.store.get('pex')
    stale_omitted = copy.deepcopy(p['stories']['fc']['al']['omitted'])
    r = _run(env, 'pex', 'save_beat', **_beat(p, 'o1', title=' New\nbeat ', summary=' a\r\nb ', pos=37.0))
    eid = r['result']['eid']
    assert r['result'] == {'eid': eid, 'matchSkipped': False}
    q = env.store.get('pex')
    e = _events(q, 'o1')[eid]
    assert list(e) == ['id', 'chars', 'drivers', 'outcome', 'title', 'summary', 'weight', 'fn', 'pos']
    assert e == {'id': eid, 'chars': [], 'drivers': [], 'outcome': '', 'title': 'Newbeat', 'summary': 'a\nb',
                 'weight': 'major', 'fn': 'Setup', 'pos': 37}
    assert isinstance(e['pos'], int) and '"pos":37' in js_json(e)
    pos = [x['pos'] for x in q['stories']['o1']['an']['events']]
    assert pos == sorted(pos)
    assert q['stories']['fa']['al']['omitted'][eid] == '' and list(q['stories']['fa']['al']['omitted'])[-1] == eid
    assert q['stories']['fb']['al']['omitted'][eid] == ''
    assert q['stories']['fc']['al']['omitted'] == stale_omitted   # a stale comparison is left alone
    assert r['undo'] == {'available': True}


def test_save_beat_existing_fanfic_beat_and_its_match(env):
    p = _example(env)
    fa = p['stories']['fa']
    assert fa['al']['beats']['e1'] == {'o': 'e1', 'rel': 'same', 'sim': .9, 'note': 'The same brawl, told in a line.'}
    order = [x['id'] for x in fa['an']['events']]
    # same canon beat: its sim is kept
    r = _run(env, 'pex', 'save_beat', **_beat(p, 'fa', 'e1', pos=3, match={'o': 'e1', 'rel': 'altered',
                                                                             'note': ' changed\nnote '}))
    assert r['result'] == {'eid': 'e1', 'matchSkipped': False}
    p = env.store.get('pex')
    assert [x['id'] for x in p['stories']['fa']['an']['events']] == order
    assert p['stories']['fa']['al']['beats']['e1'] == {'o': 'e1', 'rel': 'altered', 'sim': .9, 'note': 'changednote'}
    # another canon beat: sim .6; e1 becomes omitted, e2 is no longer omitted
    _run(env, 'pex', 'save_beat', **_beat(p, 'fa', 'e1', pos=3, match={'o': 'e2', 'rel': 'same', 'note': ''}))
    p = env.store.get('pex')
    assert p['stories']['fa']['al']['beats']['e1'] == {'o': 'e2', 'rel': 'same', 'sim': .6, 'note': ''}
    om = p['stories']['fa']['al']['omitted']
    assert 'e2' not in om and om['e1'] == '' and list(om)[-1] == 'e1'
    # no canon beat: new in the fanfic
    _run(env, 'pex', 'save_beat', **_beat(p, 'fa', 'e1', pos=3, match={'o': '', 'rel': 'same', 'note': 'n'}))
    p = env.store.get('pex')
    assert p['stories']['fa']['al']['beats']['e1'] == {'o': None, 'rel': 'new', 'sim': 0, 'note': 'n'}
    assert 'e2' in p['stories']['fa']['al']['omitted']
    # a previous entry without sim, same canon beat: still no sim
    env.store.update('pex', lambda q: q['stories']['fa']['al']['beats'].update(e2={'o': 'e4', 'rel': 'same',
                                                                                     'note': ''}))
    p = env.store.get('pex')
    _run(env, 'pex', 'save_beat', **_beat(p, 'fa', 'e2', pos=7, match={'o': 'e4', 'rel': 'inverted', 'note': ''}))
    assert env.store.get('pex')['stories']['fa']['al']['beats']['e2'] == {'o': 'e4', 'rel': 'inverted', 'note': ''}


def test_save_beat_new_fanfic_beat_moves_into_place(env):
    p = _example(env)
    r = _run(env, 'pex', 'save_beat', **_beat(p, 'fa', pos=0, match={'o': 'e2', 'rel': 'same', 'note': ''}))
    eid = r['result']['eid']
    p = env.store.get('pex')
    assert p['stories']['fa']['an']['events'][0]['id'] == eid
    assert p['stories']['fa']['al']['beats'][eid] == {'o': 'e2', 'rel': 'same', 'sim': .6, 'note': ''}
    assert list(p['stories']['fa']['al']['beats'])[-1] == eid


def test_save_beat_skips_the_match_when_the_comparison_changed(env):
    p = _example(env)
    args = _beat(p, 'fa', 'e1', title='Renamed', pos=3, match={'o': 'e2', 'rel': 'same', 'note': 'mine'})
    env.store.update('pex', lambda q: q['stories']['fa']['al']['beats']['e3'].update(note='compared again'))
    r = _run(env, 'pex', 'save_beat', **args)
    assert r['result'] == {'eid': 'e1', 'matchSkipped': True}
    p = env.store.get('pex')
    assert _events(p, 'fa')['e1']['title'] == 'Renamed'
    assert p['stories']['fa']['al']['beats']['e1']['o'] == 'e1'
    # the comparison went stale meanwhile: the same
    env.store.update('pex', lambda q: q['stories']['fa']['al'].update(stale=True))
    args = _beat(env.store.get('pex'), 'fa', 'e1', pos=3)
    assert 'match' not in args
    args['base']['alFp'] = al_fp(p['stories']['fa'])
    args['match'] = {'o': 'e2', 'rel': 'same', 'note': ''}
    assert _run(env, 'pex', 'save_beat', **args)['result']['matchSkipped'] is True


def test_save_beat_without_a_match_box_leaves_the_match(env):
    p = _example(env)
    beats = copy.deepcopy(p['stories']['fa']['al']['beats'])
    args = _beat(p, 'fa', 'e1', pos=3)
    args['base']['alFp'] = ''
    args.pop('match')
    r = _run(env, 'pex', 'save_beat', **args)
    assert r['result'] == {'eid': 'e1', 'matchSkipped': False}
    assert env.store.get('pex')['stories']['fa']['al']['beats'] == beats
    # a match sent without a match box is ignored, so a deleted canon beat in it does not refuse the save (rule 5)
    _run(env, 'pex', 'delete_beat', client=C2, sid='o1', eid='e9', base=_base(p, 'o1', False))
    args['match'] = {'o': 'e9', 'rel': 'same', 'note': ''}
    args['title'] = 'Again'
    assert _run(env, 'pex', 'save_beat', **args)['result'] == {'eid': 'e1', 'matchSkipped': False}
    assert env.store.get('pex')['stories']['fa']['al']['beats']['e1'] == beats['e1']


@pytest.mark.parametrize('change', [
    {'pos': 37.5}, {'pos': 101}, {'pos': -1}, {'pos': True}, {'pos': '5'}, {'pos': float('nan')},
    {'weight': 'huge'}, {'weight': None}, {'fn': ''}, {'fn': '  '}, {'fn': 'x' * 81}, {'fn': 3},
    {'title': None}, {'summary': 4}, {'sid': 3}, {'eid': 5}, {'base': None}, {'base': {'anFp': ''}},
    {'match': None}, {'match': {'o': 'e1', 'rel': 'new', 'note': ''}}, {'match': {'o': 3, 'rel': 'same', 'note': ''}},
    {'match': {'o': 'e1', 'rel': 'same'}}, {'match': 'e1'},
])
def test_save_beat_invalid_arguments(env, change):
    p = _example(env)
    args = _beat(p, 'fa', 'e1')
    args.update(change)
    assert _error(_run, env, 'pex', 'save_beat', **args) == (400, 'invalid', 'Invalid beat.')


def test_save_beat_accepts_the_limits(env):
    p = _example(env)
    for kw in ({'pos': 0}, {'pos': 100}, {'pos': 100.0}, {'fn': 'x' * 80}, {'weight': 'detail'}):
        _run(env, 'pex', 'save_beat', **_beat(p, 'o1', 'e1', **kw))
        p = env.store.get('pex')


def test_save_beat_title_required_after_the_staleness_checks(env):
    p = _example(env)
    args = _beat(p, 'o1', 'e1', title=' \n ')
    assert _error(_run, env, 'pex', 'save_beat', **args) == (400, 'title_required', 'Give it a title.')
    _reanalyse(env, 'pex', 'o1')
    assert _error(_run, env, 'pex', 'save_beat', **args)[1] == 'stale'


STALE_ERR = (409, 'stale', STALE)


def test_save_beat_staleness_rules(env):
    p = _example(env)
    # rule 1: the story is gone, or has no analysis
    args = _beat(p, 'fb', 'e1', match={'o': 'e3', 'rel': 'same', 'note': ''})
    _run(env, 'pex', 'remove_fanfic', sid='fb')
    assert _error(_run, env, 'pex', 'save_beat', **args) == STALE_ERR
    env.store.update('pex', lambda q: q['stories']['fa'].update(an=None, al=None))
    assert _error(_run, env, 'pex', 'save_beat', **_beat(p, 'fa', 'e1')) == STALE_ERR
    # rule 2: the story was analysed again
    p = _example(env, 'pex2')
    args = _beat(p, 'fc', 'e1')
    _reanalyse(env, 'pex2', 'fc')
    assert _error(_run, env, 'pex2', 'save_beat', **args) == STALE_ERR
    # rule 3: the original was analysed again while a match box was shown
    p = env.store.get('pex2')
    args = _beat(p, 'fa', 'e1')
    _reanalyse(env, 'pex2', 'o1')
    assert _error(_run, env, 'pex2', 'save_beat', **args) == STALE_ERR
    args['base']['alFp'] = ''                     # no match box: the original does not matter
    args.pop('match')
    assert _run(env, 'pex2', 'save_beat', **args)['result'] == {'eid': 'e1', 'matchSkipped': False}
    # rule 4: the beat was deleted
    p = _example(env, 'pex3')
    args = _beat(p, 'o1', 'e2')
    _run(env, 'pex3', 'delete_beat', client=C2, sid='o1', eid='e2', base=_base(p, 'o1', False))
    assert _error(_run, env, 'pex3', 'save_beat', **args) == STALE_ERR
    # rule 5: the canon beat of the match was deleted
    p = env.store.get('pex3')
    assert _error(_run, env, 'pex3', 'save_beat', **_beat(p, 'fa', 'e1', match={'o': 'e2', 'rel': 'same',
                                                                                  'note': ''})) == STALE_ERR
    assert env.store.get('pex3')['rev'] == 2


def test_delete_beat_on_the_original(env):
    p = _example(env)
    env.store.update('pex', lambda q: q['stories']['fc']['al'].update(stale=True))
    r = _run(env, 'pex', 'delete_beat', sid='o1', eid='e4', base=_base(p, 'o1', False))
    assert r['result'] == {'eid': 'e4'} and r['undo'] == {'available': True}
    q = env.store.get('pex')
    assert 'e4' not in _events(q, 'o1')
    assert q['stories']['fa']['al']['beats']['e2'] == {'o': None, 'rel': 'new', 'sim': .92,
                                                       'note': 'Its canon beat was deleted.'}
    assert 'e4' not in q['stories']['fa']['al']['omitted']
    assert q['stories']['fb']['al']['beats']['e3']['o'] is None
    assert q['stories']['fc']['al']['beats']['e3']['o'] == 'e4'          # stale: left as it was


def test_delete_beat_on_a_fanfic(env):
    p = _example(env)
    r = _run(env, 'pex', 'delete_beat', sid='fa', eid='e2', base=_base(p, 'fa', True))
    q = env.store.get('pex')
    assert 'e2' not in _events(q, 'fa') and 'e2' not in q['stories']['fa']['al']['beats']
    assert q['stories']['fa']['al']['omitted']['e4'] == ''                # its canon beat is omitted now
    assert r['result'] == {'eid': 'e2'}
    env.store.update('pex', lambda q: q['stories']['fb']['al'].update(stale=True))
    q = env.store.get('pex')
    _run(env, 'pex', 'delete_beat', sid='fb', eid='e2', base=_base(q, 'fb', False))
    assert 'e2' not in env.store.get('pex')['stories']['fb']['al']['beats']   # also on a stale comparison
    env.store.update('pex', lambda q: q['stories']['fc'].update(al=None))
    q = env.store.get('pex')
    _run(env, 'pex', 'delete_beat', sid='fc', eid='e2', base=_base(q, 'fc', False))
    assert 'e2' not in _events(env.store.get('pex'), 'fc')


def test_delete_beat_staleness_rules(env):
    p = _example(env)
    # rule 4: another client deleted the same beat
    base = _base(p, 'o1', False)
    _run(env, 'pex', 'delete_beat', client=C2, sid='o1', eid='e3', base=base)
    assert _error(_run, env, 'pex', 'delete_beat', sid='o1', eid='e3', base=base) == STALE_ERR
    # rule 2: the story was analysed again
    p = env.store.get('pex')
    base = _base(p, 'fb', True)
    _reanalyse(env, 'pex', 'fb')
    assert _error(_run, env, 'pex', 'delete_beat', sid='fb', eid='e1', base=base) == STALE_ERR
    # rule 3: a fanfic beat whose dialog showed the match box, after the original was analysed again
    p = env.store.get('pex')
    base = _base(p, 'fa', True)
    _reanalyse(env, 'pex', 'o1')
    assert _error(_run, env, 'pex', 'delete_beat', sid='fa', eid='e1', base=base) == STALE_ERR
    base['alFp'] = ''
    assert _run(env, 'pex', 'delete_beat', sid='fa', eid='e1', base=base)['result'] == {'eid': 'e1'}
    # rule 1
    assert _error(_run, env, 'pex', 'delete_beat', sid='zz', eid='e1', base=base) == STALE_ERR
    assert _error(_run, env, 'pex', 'delete_beat', sid='fa', eid='', base=base) == (400, 'invalid', 'Invalid beat.')
    assert _error(_run, env, 'pex', 'delete_beat', sid='fa', eid='e1', base={})[2] == 'Invalid beat.'


# ---------------------------------------------------------------- the example and materialization

def test_an_op_on_the_example_materializes_it(env):
    before = now_ms()
    r = _run(env, 'example', 'rename', name='Mine')
    pid = r['pid']
    assert pid != 'example' and pid.startswith('p') and r['rev'] == 1
    assert r['project']['name'] == 'Mine' and r['project']['sample'] is False and r['project']['id'] == pid
    assert r['undo'] == {'available': True}
    p = env.store.get(pid)
    assert ms_from_iso(p['created']) >= before - 1 and env.store.list()[0]['id'] == pid
    want = serialize(hydrate(make_sample()))
    got = serialize(p)
    assert js_json({**got, 'id': 0, 'name': 0, 'created': 0, 'updated': 0}) == \
        js_json({**want, 'id': 0, 'name': 0, 'created': 0, 'updated': 0})
    assert [e['by'] for e in env.events] == [C1]
    # guard (b): the next request of this client on 'example' goes to the same project
    r = _run(env, 'example', 'toggle_lane', sid='fa')
    assert r['pid'] == pid and r['rev'] == 2
    # another client gets its own project
    assert _run(env, 'example', 'toggle_lane', client=C2, sid='fa')['pid'] not in ('example', pid)
    # undo goes back to the fresh example, not before the materialization
    r = _run(env, 'example', 'undo')
    assert r['pid'] == pid and r['result'] == {'outcome': 'all'}
    assert env.store.get(pid)['name'] == make_sample()['name']
    assert _run(env, pid, 'undo')['result'] == {'outcome': 'empty'}
    assert env.store.exists(pid)


def test_failing_ops_on_the_example_store_nothing(env):
    sample = hydrate(make_sample())
    with pytest.raises(ApiError):
        _run(env, 'example', 'add_fanfic', title='')
    with pytest.raises(ApiError):
        _run(env, 'example', 'edit_story', sid='zz', title='x')
    args = _beat(sample, 'fa', 'e1')
    args['base']['anFp'] = 'a0'
    with pytest.raises(ApiError):
        _run(env, 'example', 'save_beat', **args)
    assert env.store.list() == [] and env.events == []
    r = _run(env, 'example', 'undo')
    assert r == {'pid': 'example', 'rev': 0, 'result': {'outcome': 'empty'}, 'undo': {'available': False}}
    assert env.store.list() == []


def test_beat_edits_on_the_example_use_its_fingerprints(env):
    sample = hydrate(make_sample())
    r = _run(env, 'example', 'save_beat', **_beat(sample, 'fa', 'e1', pos=3, match={'o': 'e2', 'rel': 'same',
                                                                                      'note': ''}))
    assert r['result'] == {'eid': 'e1', 'matchSkipped': False}
    assert env.store.get(r['pid'])['stories']['fa']['al']['beats']['e1']['o'] == 'e2'


def test_rename_without_a_change_does_not_materialize_the_example(env):
    name = make_sample()['name']
    for given in ('  ', name, f' {name}\n'):
        r = _run(env, 'example', 'rename', name=given)
        assert r == {'pid': 'example', 'rev': 0, 'result': {'name': name}, 'undo': {'available': False}}
    assert env.store.list() == [] and env.events == []
    # other ops store the example even when they change nothing, as the page's edits did
    s = make_sample()['stories']['fa']
    r = _run(env, 'example', 'edit_story', sid='fa', title=s['title'], author=s['author'])
    assert r['pid'] != 'example' and r['rev'] == 1 and r['undo'] == {'available': False}


def test_toggle_lane_and_copy_on_the_example(env):
    r = _run(env, 'example', 'toggle_lane', sid='fc')
    assert r['undo'] == {'available': False} and r['project']['hidden'] == ['fc']
    r = _run(env, 'example', 'copy_fanfic', client=C2, fromPid='example', fromSid='fa')
    assert env.queue.calls[-1][2] == r['pid'] != 'example' and env.queue.calls[-1][3] == 'compare'


def test_forget_client_and_deleted_projects_end_the_mapping(env):
    pid = _run(env, 'example', 'rename', name='A')['pid']
    env.ops.forget_client(C1)
    pid2 = _run(env, 'example', 'rename', name='B')['pid']
    assert pid2 != pid
    env.ops.delete_project(pid2, C1)
    pid3 = _run(env, 'example', 'rename', name='C')['pid']
    assert pid3 not in (pid, pid2)
    env.store.delete(pid3)                        # deleted another way: the map entry no longer resolves
    assert env.ops.resolve('example', C1) is None
    assert env.ops.resolve('pother', C1) == 'pother'


def test_resolve_or_materialize(env):
    def refuse(p):
        assert p['id'] == 'example' and p['stories']['fa']['an']
        raise ApiError(409, 'noorig', 'Analyse the original first.')
    with env.ops.client_lock(C1):
        with pytest.raises(ApiError):
            env.ops.resolve_or_materialize('example', C1, check=refuse)
    assert env.store.list() == []
    with env.ops.client_lock(C1):
        pid, view = env.ops.resolve_or_materialize('example', C1, check=lambda p: None)
    assert view['id'] == pid and view['rev'] == 1 and view['sample'] is False and 'text' not in view['stories']['fa']
    assert not env.undo.available(C1, pid)
    with env.ops.client_lock(C1):
        assert env.ops.resolve_or_materialize('example', C1, check=refuse) == (pid, None)
    assert env.ops.resolve_or_materialize('pany', C1) == ('pany', None)
    assert _run(env, 'example', 'rename', name='X')['pid'] == pid


def test_an_op_and_an_enqueue_from_one_client_make_one_project(env, monkeypatch):
    create = env.store.create

    def slow_create(p, **kw):
        time.sleep(.05)
        return create(p, **kw)
    monkeypatch.setattr(env.store, 'create', slow_create)
    barrier = threading.Barrier(2)
    got = {}

    def op():
        barrier.wait()
        got['op'] = _run(env, 'example', 'rename', name='Mine')['pid']

    def enqueue():
        barrier.wait()
        with env.ops.client_lock(C1):
            got['job'] = env.ops.resolve_or_materialize('example', C1, check=lambda p: None)[0]
    threads = [threading.Thread(target=op), threading.Thread(target=enqueue)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got['op'] == got['job'] and [e['id'] for e in env.store.list()] == [got['op']]


def test_client_locks_do_not_pile_up(env):
    for n in range(5):
        _run(env, 'example', 'rename', client=f'clientxxxx{n:02}', name='x')
    assert env.ops._clients == {}


# ---------------------------------------------------------------- undo through the ops

def test_undo_keeps_what_another_client_changed(env):
    _example(env)
    _run(env, 'pex', 'rename', name='Mine')
    _run(env, 'pex', 'edit_story', client=C2, sid='fa', title='Theirs')
    r = _run(env, 'pex', 'undo')
    assert r['result'] == {'outcome': 'all'} and r['rev'] == 4 and r['undo'] == {'available': False}
    p = env.store.get('pex')
    assert p['name'] == make_sample()['name'] and p['stories']['fa']['title'] == 'Theirs'
    assert _run(env, 'pex', 'undo', client=C2)['result'] == {'outcome': 'all'}
    assert env.store.get('pex')['stories']['fa']['title'] == make_sample()['stories']['fa']['title']


def test_undo_in_part_and_none(env):
    _example(env)
    _run(env, 'pex', 'edit_story', sid='fa', title='A1', author='B1')
    _run(env, 'pex', 'edit_story', client=C2, sid='fa', author='B2')
    r = _run(env, 'pex', 'undo')
    assert r['result'] == {'outcome': 'part'}
    s = env.store.get('pex')['stories']['fa']
    assert s['title'] == make_sample()['stories']['fa']['title'] and s['author'] == 'B2'
    # a job write replaced what the step changed: nothing is undone, nothing written, the step is used up
    _run(env, 'pex', 'save_beat', **_beat(env.store.get('pex'), 'o1', 'e1', title='Mine'))
    env.store.update('pex', lambda p: p['stories']['o1'].update(an={**p['stories']['o1']['an'], 'events': []},
                                                                analyzedAt=REANALYSED), job='j9',
                     job_kind='analyse')
    rev = env.store.get('pex')['rev']
    env.events.clear()
    r = _run(env, 'pex', 'undo')
    assert r == {'pid': 'pex', 'rev': rev, 'result': {'outcome': 'none'}, 'undo': {'available': False}}
    assert env.events == []
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'empty'}


def test_undo_of_remove_keeps_a_fanfic_added_since(env):
    _example(env)
    _run(env, 'pex', 'remove_fanfic', sid='fa')
    sid = _run(env, 'pex', 'add_fanfic', client=C2, title='New')['result']['sid']
    _run(env, 'pex', 'remove_fanfic', client=C2, sid='fc')
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'all'}
    assert env.store.get('pex')['ficIds'] == ['fa', 'fb', sid]


def _analysis_lands(env, pid, sid):
    """What jobrun stores for an analysis of story sid's current text (the example's beats of fa, read at
    REANALYSED), and records in store.job_writes."""
    def fn(p):
        p['stories'][sid].update(an=hydrate(make_sample())['stories']['fa']['an'], engine='quick', model=None,
                                 analyzedAt=REANALYSED)
        env.store.job_writes.analysed(pid, p['stories'][sid], p['stories'][sid]['text'])
        if sid == p['originalId']:
            for f in map(p['stories'].get, p['ficIds']):
                if f['al']:
                    f['al']['stale'] = True
        else:
            p['stories'][sid]['al'] = None
    env.store.update(pid, fn, job='j9', job_kind='analyse')


def _comparison_lands(env, pid, sid):
    def fn(p):
        p['stories'][sid]['al'] = hydrate(make_sample())['stories']['fb']['al']
        env.store.job_writes.compared(pid, p['stories'][sid])
    env.store.update(pid, fn, job='j9', job_kind='compare')


def test_undo_of_add_fanfic_after_its_analysis_and_comparison_landed(env):
    _example(env)
    _run(env, 'pex', 'rename', name='Mine')
    sid = _run(env, 'pex', 'add_fanfic', title='T', text='Romeo meets Juliet.',
               analyse={'eng': 'quick'})['result']['sid']
    _analysis_lands(env, 'pex', sid)
    _comparison_lands(env, 'pex', sid)
    env.queue.calls.clear()
    env.queue.lock_free.clear()
    r = _run(env, 'pex', 'undo')
    assert r['result'] == {'outcome': 'all'} and r['undo'] == {'available': True}
    p = env.store.get('pex')
    assert sid not in p['stories'] and p['ficIds'] == ['fa', 'fb', 'fc'] and p['name'] == 'Mine'
    # its live jobs are cancelled after the lock, as remove_fanfic does
    assert env.queue.calls == [('cancel_where', 'pex', sid)] and env.queue.lock_free == [True]
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'all'}           # the next step is the rename
    assert env.store.get('pex')['name'] == make_sample()['name']


def test_undo_of_copy_fanfic_after_its_comparison_landed(env):
    _example(env)
    sid = _run(env, 'pex', 'copy_fanfic', fromPid='example', fromSid='fb')['result']['sid']
    _comparison_lands(env, 'pex', sid)
    env.queue.calls.clear()
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'all'}
    p = env.store.get('pex')
    assert sid not in p['stories'] and p['ficIds'] == ['fa', 'fb', 'fc']
    assert env.queue.calls == [('cancel_where', 'pex', sid)]


def test_undo_of_an_add_is_blocked_by_a_title_changed_since(env):
    _example(env)
    sid = _run(env, 'pex', 'add_fanfic', title='T', text='Romeo meets Juliet.',
               analyse={'eng': 'quick'})['result']['sid']
    _analysis_lands(env, 'pex', sid)
    _run(env, 'pex', 'edit_story', client=C2, sid=sid, title='Theirs')
    env.queue.calls.clear()
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'none'}
    p = env.store.get('pex')
    assert p['stories'][sid]['title'] == 'Theirs' and sid in p['ficIds'] and env.queue.calls == []


def test_undo_of_remove_fanfic_after_the_original_was_analysed_again(env):
    _example(env)
    _run(env, 'pex', 'remove_fanfic', sid='fb')
    _analysis_lands(env, 'pex', 'o1')
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'all'}
    p = env.store.get('pex')
    assert p['ficIds'] == ['fa', 'fb', 'fc']
    assert p['stories']['fb']['al'] == {**hydrate(make_sample())['stories']['fb']['al'], 'stale': True}
    assert project_view(p)['scores'] == {'fa': None, 'fb': None, 'fc': None}     # stale comparisons have no score


def test_undo_of_a_text_edit_after_its_reanalysis(env):
    _example(env)
    _run(env, 'pex', 'edit_story', sid='fb', text='Juliet runs away to Mantua.', analyse={'eng': 'quick'})
    _analysis_lands(env, 'pex', 'fb')
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'all'}
    s = env.store.get('pex')['stories']['fb']
    assert s['text'] == make_sample()['stories']['fb']['text'] and s['analyzedAt'] == REANALYSED
    assert s['textEdited'] > s['analyzedAt']          # the page shows "The text was edited after the last analysis."


def test_a_failed_undo_write_keeps_the_step(env, monkeypatch):
    _example(env)
    _run(env, 'pex', 'rename', name='Mine')

    def full(path, data):
        raise OSError(errno.ENOSPC, 'No space left on device')
    real = store_mod.atomic_write
    monkeypatch.setattr(store_mod, 'atomic_write', full)
    assert _error(_run, env, 'pex', 'undo')[:2] == (500, 'write_failed')
    assert env.undo.available(C1, 'pex')
    monkeypatch.setattr(store_mod, 'atomic_write', real)
    assert _run(env, 'pex', 'undo')['result'] == {'outcome': 'all'}


def test_undo_keeps_twenty_steps(env):
    _example(env)
    for n in range(25):
        _run(env, 'pex', 'rename', name=f'Name {n}')
    outcomes = [_run(env, 'pex', 'undo')['result']['outcome'] for _ in range(21)]
    assert outcomes == ['all'] * 20 + ['empty']
    assert env.store.get('pex')['name'] == 'Name 4'


# ---------------------------------------------------------------- new project, import, delete

def test_create_project(env):
    _example(env)
    _run(env, 'pex', 'rename', name='Mine')
    r = env.ops.create_project(C1, {'name': ' ', 'title': ' Romeo\n ', 'author': 'W', 'text': 'a\r\nb'})
    sid = r['result']['sid']
    pid = r['pid']
    assert r['rev'] == 1 and r['undo'] == {'available': False} and 'job' not in r
    assert not env.undo.available(C1, 'pex')      # creating a project drops this client's undo history
    p = env.store.get(pid)
    assert list(serialize(p)) == ['id', 'name', 'created', 'updated', 'originalId', 'ficIds', 'hidden', 'stories']
    assert p['name'] == 'Romeo: fanfic comparison' and p['originalId'] == sid and p['ficIds'] == []
    assert p['created'] <= p['updated']
    assert p['stories'] == {sid: {'id': sid, 'role': 'original', 'title': 'Romeo', 'author': 'W', 'engine': None,
                                  'model': None, 'analyzedAt': None, 'textEdited': None, 'an': None, 'al': None,
                                  'text': 'a\nb'}}
    assert env.events[-1]['changed'] == [sid] and env.events[-1]['by'] == C1


def test_create_project_names_and_checks(env):
    r = env.ops.create_project(C1, {'title': 'x' * 85})
    assert r['project']['name'] == 'x' * 85 + ': fan'
    r = env.ops.create_project(C1, {'title': 'x' * 88})
    assert r['project']['name'] == 'x' * 88 + ':'                     # cut at 90, then trimmed
    assert env.ops.create_project(C1, {'title': 't', 'name': '😀' * 45})['project']['name'] == '😀' * 45
    assert _error(env.ops.create_project, C1, {'title': 't', 'name': 'n' * 91}) == \
        (400, 'invalid', 'The project name can be at most 90 characters.')
    assert _error(env.ops.create_project, C1, {'title': '', 'name': 'n' * 91})[1] == 'title_required'
    assert _error(env.ops.create_project, C1, {'title': 't', 'text': ' ', 'analyse': {}})[1] == 'text_required'
    assert _error(env.ops.create_project, 'bad', {'title': 't'})[2] == 'Missing client id.'
    r = env.ops.create_project(C1, {'title': 't', 'text': 'words', 'analyse': {'eng': 'quick'}})
    assert r['job']['pid'] == r['pid']
    assert env.queue.calls == [('enqueue', C1, r['pid'], 'analyse', r['result']['sid'],
                                {'eng': 'quick', 'model': None, 'deep': False, 'remember': False, 'quiet': False})]


def _file_text(project, **extra):
    return js_json({'format': 'canon-beat-mapper', 'version': 1, 'exported': 'x', 'project': project, **extra}, 1)


def test_import_keeps_a_free_id(env):
    p = serialize(hydrate(make_sample()))
    p['id'] = 'pmine'
    p['name'] = 'Mine'
    del p['created']
    _run(env, 'example', 'rename', name='x')
    before = now_ms()
    r = env.ops.import_file(C1, _file_text(p))
    assert r['pid'] == 'pmine' and r['rev'] == 1
    assert r['result'] == {'name': 'Mine', 'reId': False, 'fixed': 0}
    assert r['undo'] == {'available': False} and not env.undo.available(C1, r['pid'])
    got = env.store.get('pmine')
    assert ms_from_iso(got['created']) >= before - 1 and ms_from_iso(got['updated']) >= before - 1


def test_import_re_ids(env):
    _example(env, 'ptaken')
    for pid in ('ptaken', 'example', 'a/b', None):
        p = serialize(hydrate(make_sample()))
        p['id'] = pid
        r = env.ops.import_file(None, _file_text(p))
        assert r['pid'] not in (pid, 'example') and r['result']['reId'] is True
        assert r['result']['name'] == make_sample()['name'] + ' (imported)'
        assert env.store.get(r['pid'])['created'] == make_sample()['created']
    p = serialize(hydrate(make_sample()))
    p['id'] = 'ptaken'
    p['name'] = 'n' * 85
    r = env.ops.import_file(None, _file_text(p))
    assert r['result']['name'] == 'n' * 79 + ' (imported)' and u16len(r['result']['name']) == 90
    p['id'] = 'pnew'
    for name, want in ((5, 'Untitled project'), ('  ', 'Untitled project'), ('m' * 95, 'm' * 90)):
        p['name'] = name
        p['id'] = 'p' + str(len(env.store.list()))
        assert env.ops.import_file(None, _file_text(p))['result']['name'] == want


def test_import_repairs_and_refusals(env):
    p = serialize(hydrate(make_sample()))
    p['id'] = 'pfix'
    p['stories']['fa']['al']['chars'][0]['status'] = 'weird'
    p['ficIds'].append('nope')
    r = env.ops.import_file(None, _file_text(p))
    assert r['result']['fixed'] == 2 and r['project']['ficIds'] == ['fa', 'fb', 'fc']
    assert _error(env.ops.import_file, None, 'nope') == (400, 'invalid', 'That file is not a project file.')
    assert _error(env.ops.import_file, None, '{"format": "x"}')[2] == 'That file is not a Canon Beat Mapper project.'
    deep = _file_text(p).replace('"project": {', '"project": {"deep": ' + '[' * 3000 + ']' * 3000 + ',', 1)
    assert _error(env.ops.import_file, None, deep) == (400, 'invalid', 'That file is not a project file.')
    assert _error(env.ops.import_file, 'bad', _file_text(p))[2] == 'Missing client id.'


def test_import_repairs_numbers_beyond_the_double_range(env):
    p = serialize(hydrate(make_sample()))
    p['id'] = 'pbig'
    p['stories']['o1']['an']['events'][0]['pos'] = 'BIG'
    r = env.ops.import_file(None, _file_text(p).replace('"BIG"', '1' + '0' * 400))
    assert r['pid'] == 'pbig' and r['result']['fixed'] == 1
    assert len(env.store.get('pbig')['stories']['o1']['an']['events']) == len(p['stories']['o1']['an']['events']) - 1


def test_import_re_ids_when_the_id_is_taken_meanwhile(env, monkeypatch):
    _example(env, 'ptaken')
    monkeypatch.setattr(env.store, 'exists', lambda pid: False)
    p = serialize(hydrate(make_sample()))
    p['id'] = 'ptaken'
    r = env.ops.import_file(None, _file_text(p))
    assert r['pid'] != 'ptaken' and r['result']['reId'] is True and r['result']['name'].endswith(' (imported)')


def test_delete_project(env):
    _example(env)
    _run(env, 'pex', 'rename', name='Mine')
    pid = _run(env, 'example', 'rename', client=C2, name='x')['pid']
    assert _error(env.ops.delete_project, 'example', C1) == (400, 'invalid', 'The example cannot be deleted.')
    env.events.clear()
    assert env.ops.delete_project('pex', C1) == {'pid': 'pex', 'deleted': True, 'cancelled': 2}
    assert env.queue.calls == [('cancel_where', 'pex', None)]
    assert not env.store.exists('pex') and not env.undo.available(C1, 'pex')
    assert env.events[0]['deleted'] is True and env.events[0]['by'] == C1
    with pytest.raises(Gone):
        env.ops.delete_project('pex', C1)
    with pytest.raises(Gone):
        _run(env, 'pex', 'rename', name='again')
    env.ops.delete_project(pid, C1)
    assert env.ops.resolve('example', C2) is None
