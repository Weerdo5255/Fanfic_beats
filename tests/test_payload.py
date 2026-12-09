"""payload: the project view (design 7), the op answer shape (5.3) and the copy picker's list of fanfics."""
import copy
import os
import time

from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json, js_trim, u16len, word_count
from canon_beat_mapper.model import al_fp, an_fp
from canon_beat_mapper.normalize import hydrate, serialize
from canon_beat_mapper.payload import answer, fanfics, project_view
from canon_beat_mapper.store import DataDir, ProjectStore
from canon_beat_mapper.undo import Diff, UndoStore

STORY_VIEW_KEYS = ['id', 'role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al',
                   'words', 'chars', 'hasText', 'anFp', 'alFp']


def _no_text_key(v):
    if isinstance(v, dict):
        return 'text' not in v and all(_no_text_key(x) for x in v.values())
    if isinstance(v, list):
        return all(_no_text_key(x) for x in v)
    return True


def test_view_of_the_example(golden):
    p = hydrate(make_sample())
    before = copy.deepcopy(p)
    v = project_view(p, sample=True)
    assert p == before
    assert list(v) == ['id', 'name', 'created', 'updated', 'originalId', 'ficIds', 'hidden', 'stories', 'rev',
                       'sample', 'scores', 'verdicts']
    assert v['rev'] == 0 and v['sample'] is True
    stored = serialize(p)
    assert {k: v[k] for k in ('id', 'name', 'created', 'updated', 'originalId', 'ficIds', 'hidden')} == \
        {k: stored[k] for k in ('id', 'name', 'created', 'updated', 'originalId', 'ficIds', 'hidden')}
    assert list(v['stories']) == list(stored['stories'])
    for sid, sv in v['stories'].items():
        s = stored['stories'][sid]
        assert list(sv) == STORY_VIEW_KEYS
        assert sv['words'] == word_count(s['text']) and sv['chars'] == u16len(s['text']) > 0
        assert sv['hasText'] is (js_trim(s['text']) != '')
        assert sv['anFp'] == an_fp(s) != '' and sv['alFp'] == al_fp(s)
        assert {k: sv[k] for k in STORY_VIEW_KEYS[:10]} == {k: s[k] for k in STORY_VIEW_KEYS[:10]}
    assert v['stories']['o1']['alFp'] == '' and v['stories']['fa']['alFp'].startswith('c')
    assert _no_text_key(v)
    assert js_json(v['scores']) == js_json(golden('core/core_example_scores.json'))
    assert list(v['verdicts']) == ['fa', 'fb', 'fc']
    assert all(v['verdicts'][fid] == p['stories'][fid]['al']['verdict'] != '' for fid in v['verdicts'])


def test_view_scores_and_verdicts_follow_the_project():
    p = hydrate(make_sample())
    p['stories']['fb']['al'] = None
    p['stories']['fc']['al']['verdict'] = ''
    p['stories']['fa']['text'] = '  '
    p['ficIds'] = ['fc', 'fb']
    v = project_view(p)
    assert v['sample'] is False and list(v['scores']) == ['fc', 'fb'] and v['scores']['fb'] is None
    assert v['verdicts']['fb'] == '' and v['verdicts']['fc'].startswith('Reads as ')
    assert v['stories']['fa']['hasText'] is False and v['stories']['fa']['words'] == 0
    p['stories']['o1']['an'] = None
    v = project_view(p)
    assert v['scores'] == {'fc': None, 'fb': None} and v['stories']['o1']['anFp'] == ''


def test_answer():
    undo = UndoStore()
    p = hydrate(make_sample())
    p['id'] = 'pone'
    p['rev'] = 3
    a = answer(p, 'clientaaaa01', undo, result={'sid': 'x'})
    assert list(a) == ['pid', 'rev', 'project', 'result', 'undo']
    assert a['pid'] == 'pone' and a['rev'] == 3 and a['project']['rev'] == 3 and a['undo'] == {'available': False}
    undo.push('clientaaaa01', 'pone', Diff(fields={'name': ('a', 'b')}))
    assert answer(p, 'clientaaaa01', undo, project=False) == {'pid': 'pone', 'rev': 3, 'undo': {'available': True}}
    assert answer(p, None, undo, project=False)['undo'] == {'available': False}
    ex = answer(hydrate(make_sample()), None, undo, sample=True)
    assert ex['pid'] == 'example' and ex['rev'] == 0 and ex['project']['sample'] is True


def test_fanfics(tmp_data):
    store = ProjectStore(DataDir(str(tmp_data)), lambda ev: None)
    a = hydrate(make_sample())
    a.update(id='pa', name='A')
    a['stories']['fb']['an'] = None
    store.create(a)
    b = hydrate(make_sample())
    b.update(id='pb', name='B')
    store.create(b)
    with open(os.path.join(store.data.projects, 'pbroken.json'), 'w', encoding='utf-8') as f:
        f.write('{')
    sample = make_sample()
    titles = [sample['stories'][fid]['title'] for fid in sample['ficIds']]

    got = fanfics(store, 'pb')
    assert [(x['pid'], x['sid']) for x in got] == [('pa', 'fa'), ('pa', 'fb'), ('pa', 'fc'), ('example', 'fa'),
                                                   ('example', 'fb'), ('example', 'fc')]
    assert got[0] == {'pid': 'pa', 'pname': 'A', 'sid': 'fa', 'title': titles[0],
                      'author': sample['stories']['fa']['author'], 'analysed': True}
    assert got[1]['analysed'] is False
    assert got[3]['pname'] == 'Example project' and got[3]['analysed'] is True
    got = fanfics(store, 'example')
    assert {x['pid'] for x in got} == {'pa', 'pb'} and len(got) == 6
    assert len(fanfics(store, None)) == 9


def test_a_20_mib_project_is_stored_and_viewed_in_reasonable_time(tmp_data):
    """Not a benchmark: catches a write or view that is quadratic in the text size."""
    store = ProjectStore(DataDir(str(tmp_data)), lambda ev: None)
    p = hydrate(make_sample())
    p['id'] = 'pbig'
    p['stories']['fa']['text'] = ('word ' * 200 + '\n') * 20_800     # about 20 MiB
    t0 = time.perf_counter()
    store.create(p)
    store.update('pbig', lambda q: q.update(name='Renamed'))
    got = store.get('pbig')
    v = project_view(got)
    took = time.perf_counter() - t0
    assert v['stories']['fa']['words'] == 200 * 20_800 and got['name'] == 'Renamed'
    assert took < 30, f'store and view of a 20 MiB project took {took:.1f} s'
