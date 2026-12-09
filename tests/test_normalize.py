"""normalize: the canonical project form (story_body, serialize, hydrate), the project-file checks, and the repairs and
re-ids of an imported project (design 2.9)."""
import copy

import pytest

from canon_beat_mapper.errors import ApiError
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.exports import build_export
from canon_beat_mapper.jscompat import js_json
from canon_beat_mapper.model import CST, SAFE_ID
from canon_beat_mapper.normalize import (NOT_A_FILE, NOT_A_PROJECT, STORY_KEYS, check_project_file, hydrate,
                                         normalize_import, read_project_file, serialize, story_body)
from canon_beat_mapper.payload import project_view


def _file(project):
    return {'format': 'canon-beat-mapper', 'version': 1, 'project': project}


def _project():
    """A small clean project: an original with three events and two characters, one compared fanfic."""
    o_an = {'summary': 's', 'logline': 'l', 'themes': ['love'],
            'chars': [{'id': 'c1', 'name': 'Ann', 'role': 'protagonist', 'arc': '', 'aliases': [], 'traits': ['kind'],
                       'motives': []},
                      {'id': 'c2', 'name': 'Bob', 'role': 'supporting', 'arc': '', 'aliases': [], 'traits': [],
                       'motives': []}],
            'events': [{'id': f'e{i}', 'title': f'T{i}', 'summary': '', 'chars': ['c1'],
                        'drivers': [{'c': 'c1', 'why': 'w'}], 'outcome': '', 'weight': 'major', 'fn': 'Setup',
                        'pos': i * 10} for i in (1, 2, 3)]}
    f_an = copy.deepcopy(o_an)
    al = {'beats': {'e1': {'o': 'e1', 'rel': 'same', 'sim': .9, 'note': ''},
                    'e2': {'o': None, 'rel': 'new', 'sim': 0, 'note': ''}},
          'omitted': {'e2': '', 'e3': 'gone'},
          'chars': [{'o': 'c1', 'f': 'c1', 'status': 'faithful', 'kept': [], 'lost': [], 'added': [],
                     'traitSim': 1, 'motiveSim': 1, 'note': ''},
                    {'o': 'c2', 'f': None, 'status': 'absent', 'kept': [], 'lost': [], 'added': [],
                     'traitSim': 0, 'motiveSim': 0, 'note': ''}],
          'charMap': {'c1': 'c1'}, 'themes': {'shared': ['love'], 'dropped': [], 'added': []},
          'divergence': '', 'verdict': '', 'engine': 'quick'}
    return {'id': 'pclean', 'name': 'Clean', 'created': '2026-01-01T00:00:00.000Z',
            'updated': '2026-01-02T00:00:00.000Z', 'originalId': 'o', 'ficIds': ['f'], 'hidden': [],
            'stories': {'o': {'id': 'o', 'role': 'original', 'title': 'O', 'author': '', 'engine': 'quick',
                              'model': None, 'analyzedAt': '2026-01-01T00:00:00.000Z', 'textEdited': None,
                              'an': o_an, 'al': None, 'text': 'one two'},
                        'f': {'id': 'f', 'role': 'fanfic', 'title': 'F', 'author': 'A', 'engine': 'quick',
                              'model': None, 'analyzedAt': '2026-01-01T00:00:00.000Z', 'textEdited': None,
                              'an': f_an, 'al': al, 'text': 'three'}}}


def _assert_clean(p):
    """Every id passes SAFE_ID and every reference resolves."""
    stories = p['stories']
    assert all(SAFE_ID.match(k) and s['id'] == k for k, s in stories.items())
    assert stories[p['originalId']]['role'] == 'original'
    assert all(stories[i]['role'] == 'fanfic' for i in p['ficIds'])
    assert all(i in stories for i in p['hidden'])
    o = stories[p['originalId']]
    canon = {e['id'] for e in o['an']['events']} if o['an'] else set()
    canon_chars = {c['id'] for c in o['an']['chars']} if o['an'] else set()
    for s in stories.values():
        if not s['an']:
            continue
        own = {e['id'] for e in s['an']['events']}
        chars = {c['id'] for c in s['an']['chars']}
        assert all(SAFE_ID.match(i) for i in own | chars)
        for e in s['an']['events']:
            assert set(e['chars']) <= chars and {d['c'] for d in e['drivers']} <= chars
        if s['al']:
            assert set(s['al']['beats']) <= own
            assert {b['o'] for b in s['al']['beats'].values() if b['o']} <= canon
            assert set(s['al']['omitted']) <= canon
            for c in s['al']['chars']:
                assert c['o'] is None or c['o'] in canon_chars
                assert c['f'] is None or c['f'] in chars
                assert c['status'] in CST
            assert set(s['al']['charMap']) <= chars and set(s['al']['charMap'].values()) <= canon_chars


# ---------------------------------------------------------------- canonical form

def test_serialize_of_hydrated_make_sample_is_the_serialized_fixture(golden):
    raw = golden('core/core_example_makeSample.json')
    assert raw.pop('sample') is True
    serialized = golden('core/core_example_serialized.json')
    assert js_json(serialize(hydrate(raw)), 1) == js_json(serialized, 1)
    assert js_json(serialize(hydrate(serialized)), 1) == js_json(serialized, 1)


def test_story_body_defaults_and_key_order():
    s = {'text': None, 'an': 0, 'title': 'T', 'role': 'fanfic', 'author': None, 'engine': '', 'extra': 1, 'al': {}}
    body = story_body(s)
    assert list(body) == ['role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al',
                          'text']
    assert body == {'role': 'fanfic', 'title': 'T', 'author': '', 'engine': None, 'model': None, 'analyzedAt': None,
                    'textEdited': None, 'an': None, 'al': {}, 'text': ''}
    assert 'text' not in story_body({'id': 'x', 'text': 'abc'}, with_text=False)
    assert tuple(story_body({k: 'v' for k in STORY_KEYS})) == STORY_KEYS


def test_serialize_keys_stories_by_their_id_in_js_key_order():
    p = {'name': 'n', 'id': 'p', 'originalId': '10', 'ficIds': ('b',), 'rev': 4, 'sample': False,
         'stories': {'k1': {'id': 'b', 'role': 'fanfic', 'title': 'B'}, 'k2': {'id': '10', 'role': 'original'},
                     'k3': {'id': '2', 'role': 'fanfic'}, 'k4': {'id': 'a', 'role': 'fanfic'}}}
    out = serialize(p)
    assert list(out) == ['id', 'name', 'originalId', 'ficIds', 'hidden', 'stories']
    assert out['ficIds'] == ['b'] and out['hidden'] == []
    assert list(out['stories']) == ['2', '10', 'b', 'a']           # array-index keys first, as in JS objects
    assert out['stories']['b']['title'] == 'B'


def test_hydrate_copies_and_fills_defaults():
    raw = {'id': 'p', 'hidden': None, 'ficIds': ['a', 'gone', 7, 'b'],
           'stories': {'a': {'id': 'a', 'text': None, 'n': float('nan')}, 'b': {'id': 'b', 'author': 0},
                       'c': None}}
    before = copy.deepcopy(raw)
    p = hydrate(raw)
    assert p['hidden'] == [] and p['ficIds'] == ['a', 'b']
    assert p['stories']['a'] == {'id': 'a', 'text': '', 'n': None, 'author': ''}
    assert p['stories']['b'] == {'id': 'b', 'author': '', 'text': ''}
    assert js_json(raw) == js_json(before)
    assert hydrate({'stories': {}, 'ficIds': 'x'})['ficIds'] == []


# ---------------------------------------------------------------- project-file checks

@pytest.mark.parametrize('data, message', [
    ([], NOT_A_FILE), ('x', NOT_A_FILE), (None, NOT_A_FILE),
    ({'project': {'stories': {'o': {}}, 'originalId': 'o'}}, NOT_A_PROJECT),
    ({'format': 'canon-beat-mapper', 'project': {'stories': None, 'originalId': 'o'}}, NOT_A_PROJECT),
    ({'format': 'canon-beat-mapper', 'project': {'stories': {'o': {}}}}, NOT_A_PROJECT),
    ({'format': 'canon-beat-mapper', 'project': []}, NOT_A_PROJECT),
])
def test_check_project_file_refusals(data, message):
    with pytest.raises(ApiError) as e:
        check_project_file(data)
    assert (e.value.status, e.value.code, e.value.message) == (400, 'invalid', message)


def test_read_project_file():
    text = js_json(_file(_project()))
    assert read_project_file(text)['id'] == 'pclean'
    assert read_project_file('\ufeff' + text)['id'] == 'pclean'
    for bad in ('', '{', 'NaN', '{"a": Infinity}', '[' * 100_000):
        with pytest.raises(ApiError) as e:
            read_project_file(bad)
        assert e.value.message == NOT_A_FILE


# ---------------------------------------------------------------- import repairs

def test_a_clean_project_is_not_changed():
    for raw in (_project(), make_sample()):
        p, n = normalize_import(copy.deepcopy(raw))
        assert n == 0
        assert js_json(serialize(p)) == js_json(serialize(hydrate(raw)))


def test_refusals():
    p = _project()
    p['stories'] = [1]
    with pytest.raises(ApiError) as e:
        normalize_import(p)
    assert e.value.message == NOT_A_PROJECT
    p = _project()
    p['originalId'] = 'f'                         # names a fanfic
    with pytest.raises(ApiError):
        normalize_import(p)
    p = _project()
    p['originalId'] = 'nope'
    with pytest.raises(ApiError):
        normalize_import(p)


def test_story_repairs():
    raw = _project()
    st = raw['stories']
    st['o']['role'] = 'boss'                      # -> original (it is originalId)
    st['f']['role'] = None                        # -> fanfic
    st['f']['title'] = 5
    st['f']['engine'] = 3
    st['f']['textEdited'] = ['x']
    st['bad'] = 'not a story'
    st['noid'] = {'role': 'fanfic', 'title': 'N', 'an': [1], 'al': {'beats': {}}}
    p, n = normalize_import(raw)
    s = p['stories']
    assert s['o']['role'] == 'original' and s['f']['role'] == 'fanfic'
    assert s['f']['title'] == '' and s['f']['engine'] is None and s['f']['textEdited'] is None
    assert 'bad' not in s
    assert s['noid']['id'] == 'noid' and s['noid']['an'] is None and s['noid']['al'] is None
    # role x2, title, engine, textEdited, dropped story, missing id, an, al without an
    assert n == 9
    _assert_clean(p)


def test_fic_ids_and_hidden_repairs():
    raw = _project()
    raw['stories']['g'] = {'id': 'g', 'role': 'fanfic', 'title': 'G'}
    raw['ficIds'] = ['f', 'f', 'o', 'nope', 3, 'g']
    raw['hidden'] = ['g', 4, None]
    p, n = normalize_import(raw)
    assert p['ficIds'] == ['f', 'g'] and p['hidden'] == ['g']
    assert n == 6                                 # duplicate, original, missing, number; two hidden items
    raw = _project()
    raw['ficIds'] = 'f'
    p, n = normalize_import(raw)
    assert p['ficIds'] == [] and n == 1


def test_malformed_events_are_dropped_and_kept_ones_repaired():
    raw = _project()
    events = raw['stories']['o']['an']['events']
    events += [{'id': 'e1', 'pos': 5},                       # duplicate id
               {'id': '', 'pos': 5}, {'id': 'x', 'pos': True}, {'id': 'y', 'pos': float('inf')},
               {'id': 'z'}, 'nope',
               {'id': 'k', 'pos': 50, 'title': None, 'chars': ['c1', 5], 'drivers': [{'c': 'c1'}, {'c': 'c1', 'why': ''}],
                'weight': 'huge'}]
    p, n = normalize_import(raw)
    kept = p['stories']['o']['an']['events']
    assert [e['id'] for e in kept] == ['e1', 'e2', 'e3', 'k']
    k = kept[-1]
    assert (k['title'], k['summary'], k['fn'], k['outcome']) == ('', '', '', '')
    assert k['chars'] == ['c1'] and k['drivers'] == [{'c': 'c1', 'why': ''}] and k['weight'] == 'minor'
    # six dropped events; title, summary, fn, outcome, one char item, one driver, weight
    assert n == 6 + 4 + 1 + 1 + 1
    _assert_clean(p)


def test_numbers_beyond_the_double_range_are_repaired():
    # JSON.parse reads these literals as infinities, which hydrate turns into null
    raw = _project()
    raw['stories']['f']['an']['events'][2]['pos'] = 'BIG'
    raw['stories']['f']['al']['beats']['e1']['sim'] = 'BIG'
    raw['stories']['f']['al']['chars'][0]['traitSim'] = 'BIG'
    text = js_json(_file(raw)).replace('"BIG"', '-1' + '0' * 400, 1).replace('"BIG"', '1' + '0' * 5000)
    p, n = normalize_import(read_project_file(text))
    f = p['stories']['f']
    assert [e['id'] for e in f['an']['events']] == ['e1', 'e2']
    assert f['al']['beats']['e1']['sim'] == 0 and f['al']['chars'][0]['traitSim'] == 0
    assert n == 3
    _assert_clean(p)


def test_analysis_and_character_coercions():
    raw = _project()
    an = raw['stories']['o']['an']
    an['summary'] = None
    an['themes'] = 'x'
    an['chars'][0]['traits'] = None
    an['chars'][1]['role'] = 7
    an['chars'] += [{'id': 'c1', 'name': 'Dup'}, {'id': 'c9', 'name': ''}, {'id': 3, 'name': 'N'}, 'x']
    al = raw['stories']['f']['al']
    al['chars'][0].update(status='weird', kept='str', traitSim='0.5', motiveSim=7, note=None)
    al['chars'].append({'o': None, 'f': None})
    al['chars'].append({'o': 5, 'f': 'c2', 'status': 'faithful', 'kept': [], 'lost': [], 'added': [],
                        'traitSim': -1, 'motiveSim': True, 'note': ''})
    al['charMap'] = {'c1': 1, 'c2': 'c2'}
    p, n = normalize_import(raw)
    an = p['stories']['o']['an']
    assert an['summary'] == '' and an['themes'] == []
    assert an['chars'][0]['traits'] == [] and an['chars'][1]['role'] == 'supporting'
    assert [c['id'] for c in an['chars']] == ['c1', 'c2']
    chars = p['stories']['f']['al']['chars']
    assert chars[0] == {'o': 'c1', 'f': 'c1', 'status': 'changed', 'kept': [], 'lost': [], 'added': [],
                        'traitSim': 0, 'motiveSim': 1, 'note': ''}
    assert len(chars) == 3
    assert chars[2]['o'] is None and chars[2]['status'] == 'faithful'
    assert chars[2]['traitSim'] == 0 and chars[2]['motiveSim'] == 0
    assert p['stories']['f']['al']['charMap'] == {'c2': 'c2'}
    # an: summary, themes, traits, role, four dropped chars; al.chars[0]: status, kept, traitSim, motiveSim, note;
    # both-null entry (o, f, dropped); third entry: o, traitSim, motiveSim; charMap value
    assert n == 2 + 2 + 4 + 5 + 1 + 3 + 1
    _assert_clean(p)
    project_view(p)                               # scores and verdicts can be computed on the repaired project


def test_comparison_repairs():
    raw = _project()
    al = raw['stories']['f']['al']
    al['beats'].update({'e3': {'o': 'e2', 'rel': 'weird'}, 'x': 'nope',
                        'e2': {'o': None, 'rel': 'same', 'sim': 'a', 'note': 4},
                        'e1': {'rel': 'new'}})
    al['omitted'] = {'e2': 5, 'e3': ''}
    al['themes'] = []
    al['divergence'] = None
    al['engine'] = 4
    al['stale'] = 'yes'
    p, n = normalize_import(raw)
    al = p['stories']['f']['al']
    assert al['beats'] == {'e1': {'rel': 'new', 'o': None, 'note': ''},
                           'e2': {'o': None, 'rel': 'new', 'sim': 0, 'note': ''}}
    assert al['omitted'] == {'e2': '', 'e3': ''}
    assert al['themes'] == {'shared': [], 'dropped': [], 'added': []}
    assert al['divergence'] == '' and al['engine'] == 'claude' and 'stale' not in al
    # two dropped beats; e2: rel, sim, note; e1: o, note; omitted value; themes; divergence; engine; stale
    assert n == 2 + 3 + 2 + 1 + 1 + 1 + 1 + 1
    raw = _project()
    raw['stories']['f']['al']['stale'] = True
    p, n = normalize_import(raw)
    assert p['stories']['f']['al']['stale'] is True and n == 0


def test_unsafe_story_ids_are_replaced_with_every_reference():
    raw = _project()
    st = raw['stories']
    st['a|b'] = dict(st.pop('o'), id='a|b')
    st['x/y'] = dict(st.pop('f'), id='x/y')
    raw['originalId'] = 'a|b'
    raw['ficIds'] = ['x/y']
    raw['hidden'] = ['x/y']
    p, n = normalize_import(raw)
    assert n == 2
    o_id, f_id = list(p['stories'])
    assert p['originalId'] == o_id and p['ficIds'] == [f_id] and p['hidden'] == [f_id]
    assert o_id.startswith('s') and f_id.startswith('s')
    assert p['stories'][o_id]['title'] == 'O' and p['stories'][f_id]['title'] == 'F'
    _assert_clean(p)


def test_unsafe_event_ids_are_replaced_with_every_reference():
    raw = _project()
    o, f = raw['stories']['o'], raw['stories']['f']
    o['an']['events'][0]['id'] = 'e 1'            # canon event: fanfic's beats `o` and omitted keys follow it
    o['an']['events'][2]['id'] = 'e|3'
    f['al']['beats']['e1']['o'] = 'e 1'
    f['al']['omitted'] = {'e2': '', 'e|3': 'gone'}
    f['an']['events'][1]['id'] = 'f 2'            # fanfic event: its own beats key follows it
    f['al']['beats'] = {('f 2' if k == 'e2' else k): v for k, v in f['al']['beats'].items()}
    p, n = normalize_import(raw)
    assert n == 3
    canon = [e['id'] for e in p['stories']['o']['an']['events']]
    assert canon[1] == 'e2' and all(SAFE_ID.match(i) for i in canon)
    al = p['stories']['f']['al']
    assert al['beats'][next(iter(al['beats']))]['o'] == canon[0]
    assert list(al['omitted']) == ['e2', canon[2]] and al['omitted'][canon[2]] == 'gone'
    fic_ids = [e['id'] for e in p['stories']['f']['an']['events']]
    assert list(al['beats']) == [fic_ids[0], fic_ids[1]] and fic_ids[1] != 'f 2'
    _assert_clean(p)


def test_unsafe_character_ids_are_replaced_with_every_reference():
    raw = _project()
    o, f = raw['stories']['o'], raw['stories']['f']
    o['an']['chars'][1]['id'] = 'c 2'             # canon character: every comparison's `o` and charMap values
    o['an']['chars'].append(dict(o['an']['chars'][0], id='c2', name='Cy'))
    for e in o['an']['events']:
        e['chars'] = ['c1', 'c 2']
        e['drivers'] = [{'c': 'c 2', 'why': 'w'}]
    f['al']['chars'][1]['o'] = 'c 2'
    f['an']['chars'][0]['id'] = 'x/1'             # fanfic character: its own comparison's `f` and charMap keys
    for e in f['an']['events']:
        e['chars'] = ['x/1']
        e['drivers'] = [{'c': 'x/1', 'why': 'w'}]
    f['al']['chars'][0]['f'] = 'x/1'
    f['al']['charMap'] = {'x/1': 'c 2'}
    p, n = normalize_import(raw)
    assert n == 2
    o, f = p['stories']['o'], p['stories']['f']
    assert [c['id'] for c in o['an']['chars']] == ['c1', 'c3', 'c2']    # the first free number
    assert o['an']['events'][0]['chars'] == ['c1', 'c3'] and o['an']['events'][0]['drivers'][0]['c'] == 'c3'
    assert [c['id'] for c in f['an']['chars']] == ['c1', 'c2']
    assert f['an']['events'][0]['chars'] == ['c1'] and f['an']['events'][0]['drivers'][0]['c'] == 'c1'
    assert f['al']['chars'][0]['f'] == 'c1' and f['al']['chars'][1]['o'] == 'c3'
    assert f['al']['charMap'] == {'c1': 'c3'}
    _assert_clean(p)


def test_the_design_fixture_cases_together():
    raw = _project()
    st = raw['stories']
    st['a|b'] = dict(st.pop('o'), id='a|b')
    st['x/y'] = dict(st.pop('f'), id='x/y')
    raw.update(originalId='a|b', ficIds=['x/y'])
    st['a|b']['an']['events'][0]['id'] = 'e 1'
    al = st['x/y']['al']
    al['beats']['e1']['o'] = 'e 1'
    al['chars'][0].update(status='weird', kept='str', traitSim='0.5')
    al['charMap'] = {'c1': 3}
    st['a|b']['an']['chars'][0]['traits'] = None
    p, n = normalize_import(raw)
    assert n == 2 + 1 + 3 + 1 + 1
    _assert_clean(p)
    view = project_view(p)
    assert js_json(view)                          # renders as JSON
    for kind in ('csv', 'md', 'html', 'svg', 'json'):
        body, _, _ = build_export(p, kind, date_text='9 December 2026', now_iso='2026-12-09T00:00:00.000Z')
        assert body
