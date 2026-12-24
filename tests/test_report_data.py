"""Comparison report data (REPORT.md 2.1, 2.16, 5.2): the example against Appendix A and the edge projects of 8.1."""
from __future__ import annotations

import copy
import json
import math

import pytest

from canon_beat_mapper.report.data import (build_report_data, canon_by_id, closeness_mean, compared_fics, fic_by_id,
                                           lnds, out_of_order, theme_key, w2_of)
from tests.conftest import GOLDEN_DIR
from tests.test_report_projects import example_project, project_zero_events, rel_project

GOLDEN = GOLDEN_DIR / 'report' / 'example-data.json'


@pytest.fixture(scope='module')
def ex():
    return build_report_data(example_project())


def nums(d, ids):
    c = canon_by_id(d)
    return [c[k]['num'] for k in ids]


def without_score(d):
    d = copy.deepcopy(d)
    for F in d['fics']:
        F.pop('score', None)
    return d


def test_example_matches_golden(ex):
    assert json.loads(json.dumps(without_score(ex))) == json.loads(GOLDEN.read_text(encoding='utf-8'))


def test_example_order_and_counts(ex):
    assert [F['id'] for F in ex['fics']] == ['fa', 'fb', 'fc'] == ex['compared']
    assert [F['label'] for F in ex['fics']] == ['Wake Before Dawn', "The Nurse's Tale", 'Rival Roasters']
    assert [round(F['score']['overall'] * 100) for F in ex['fics']] == [76, 72, 66]
    assert (ex['N'], ex['M']) == (24, 12)
    assert sum(w2_of(e['weight']) for e in ex['canon']) == 67


def test_example_pairs(ex):
    got = [(P['a'], P['b'], round(P['agree'], 4), P['same'], P['an'], nums(ex, P['diffs'][:3])) for P in ex['pairs']]
    assert got == [('fa', 'fb', 0.5821, 8, 280, [10, 22, 1]), ('fa', 'fc', 0.7791, 15, 148, [16, 2, 19]),
                   ('fb', 'fc', 0.5761, 8, 284, [22, 2, 13])]


def test_example_disagreement(ex):
    got = [(n, round(x['d'], 4), x['dn']) for n, x in zip(nums(ex, [x['id'] for x in ex['disagree']]), ex['disagree'])]
    want = [(n, 0.6667, 20) for n in (10, 16, 22, 1, 2, 13, 7, 19)] + [(21, 0.4667, 14)] + \
        [(n, 0.4, 12) for n in (3, 15, 18, 23)] + [(n, 0.2667, 8) for n in (6, 8, 11, 17, 24)] + [(20, 0.2, 6)]
    assert got == want
    assert ex['shown_disagree'] == 13


def test_example_consensus(ex):
    c = ex['consensus']
    assert nums(ex, c['all_keep']) == [4, 6, 8, 11, 12, 14, 17, 24]
    assert nums(ex, c['all_drop']) == [5, 9]
    assert [(n, f) for n, (_, f) in zip(nums(ex, [k for k, _ in c['only_one']]), c['only_one'])] == [
        (2, 'fc'), (3, 'fb'), (7, 'fb'), (13, 'fb'), (15, 'fb'), (19, 'fa'), (21, 'fb'), (22, 'fb'), (23, 'fa')]


def test_example_moved_and_timing(ex):
    want = {'fa': ('e13', 20, 21, 20.4375, -20.4375, 15, 0, 'e10'), 'fb': ('e4', 6, 7, 4.5333, -4.4, 13, 1, 'e17'),
            'fc': ('e13', 20, 21, 2.7143, 0.5714, 4, 8, 'e8')}
    c = canon_by_id(ex)
    for fid, (beat, num, ref, drift, mean, earlier, later, big) in want.items():
        F = fic_by_id(ex, fid)
        assert len(F['moved']) == 1
        m = F['moved'][0]
        assert (m['beat'], c[m['o']]['num'], c[m['ref']]['num'], m['phrase'], m['dist'], m['again']) == (
            beat, num, ref, 'now comes after', 1, False)
        t = F['timing']
        assert (round(t['drift'], 4), round(t['mean_shift'], 4), t['earlier'], t['later'], t['biggest']) == (
            drift, mean, earlier, later, big)
        assert t['drift'] == F['score']['drift']


def test_example_characters_themes_additions(ex):
    fa, fb, fc = (fic_by_id(ex, k) for k in ('fa', 'fb', 'fc'))
    merc = next(r for r in fa['charrows'] if r['name'] == 'Mercutio')
    assert (merc['traitSim'], merc['motiveSim']) == (0.7, 0.5)
    assert [r['name'] for r in fa['charrows'] if r['state'] == 'absent'] == ['The Nurse']
    assert [c['fname'] for c in fa['newchars']] == ['Balthasar']
    assert [c['fname'] for c in fb['newchars']] == ['Lady Capulet', 'Susan']
    assert [(r['name'], r['fname']) for r in fc['charrows'] if r['renamed']] == [
        ('Friar Laurence', 'Larry'), ('The Nurse', 'Nell'), ('Lord Capulet', 'Mr Capulet')]
    rows = {t['label']: (t['canon'], t['cells']) for t in ex['themes']}
    assert rows['love'] == (True, {'fa': 'kept', 'fb': 'kept', 'fc': 'kept'})
    assert rows['death'] == (True, {'fa': 'dropped', 'fb': 'unlisted', 'fc': 'dropped'})
    assert rows['mercy'] == (False, {'fa': 'added', 'fb': 'unlisted', 'fc': 'unlisted'})
    assert ex['additions'] == [['fa', 'e14'], ['fb', 'e16'], ['fb', 'e1'], ['fc', 'e15']]


def test_example_closeness(ex):
    assert [round(closeness_mean(fic_by_id(ex, k)), 4) for k in ('fa', 'fb', 'fc')] == [0.7919, 0.7567, 0.5371]
    c = {e['num']: e['id'] for e in ex['canon']}
    fa, fc = fic_by_id(ex, 'fa'), fic_by_id(ex, 'fc')
    assert (fa['rel'][c[20]], fa['sim'][c[20]], fa['sim'][c[21]]) == ('inverted', 0.5, 0.55)
    assert (fc['sim'][c[20]], fc['sim'][c[21]]) == (0.35, 0.35)


# ---------------------------------------------------------------- LNDS (2.16)

@pytest.mark.parametrize('s,kept', [([5, 1], {0}), ([1, 3, 2], {0, 1}), ([0, 2, 1, 3], {0, 1, 3}),
                                    ([2, 2, 1], {0, 1}), ([3, 1, 2], {1, 2}), ([0, 5, 0], {0, 1})])
def test_lnds(s, kept):
    assert lnds(s) == kept


@pytest.mark.parametrize('s,want', [
    ([5, 1], [(1, 0, 'now comes after', 4)]), ([1, 3, 2], [(2, 1, 'now comes after', 1)]),
    ([0, 2, 1, 3], [(2, 1, 'now comes after', 1)]), ([2, 2, 1], [(2, 1, 'now comes after', 1)]),
    ([3, 1, 2], [(0, 1, 'now comes before', 2)]), ([0, 5, 0], [(2, 1, 'now comes after', 5)])])
def test_out_of_order_phrases(s, want):
    assert [(m['i'], m['ref'], m['phrase'], m['dist']) for m in out_of_order(s)] == want


def test_out_of_order_listed_by_distance():
    assert [(m['i'], m['phrase'], m['dist']) for m in out_of_order([0, 9, 1, 2, 8, 3])] == [
        (1, 'now comes before', 8), (5, 'now comes after', 5)]


def test_repeat_out_of_order_is_again():
    p = example_project()
    f = p['stories']['fa']
    first = f['an']['events'][0]                  # e1, matched to canon e1 at 3%
    rep = dict(first, id='e99', pos=99.5, weight='minor', title='The brawl again')
    f['an']['events'].append(rep)
    f['al']['beats']['e99'] = {'o': first['id'] and f['al']['beats'][first['id']]['o'], 'rel': 'altered',
                               'sim': 0.2, 'note': ''}
    F = fic_by_id(build_report_data(p), 'fa')
    m = next(x for x in F['moved'] if x['beat'] == 'e99')
    assert m['again'] is True and m['phrase'] == 'now comes after'
    row = next(b for b in F['beats'] if b['id'] == 'e99')
    assert row['kind'] == 'matched' and row['is_best'] is False and row['moved'] is True
    assert F['timing']['drift'] == F['score']['drift']


# ---------------------------------------------------------------- edge projects

def test_states_labels_and_compared():
    p = example_project()
    p['stories']['fa']['al']['stale'] = True
    p['stories']['fb']['al'] = None
    p['stories']['fc']['an'] = None
    d = build_report_data(p)
    assert d['compared'] == []
    assert [(F['id'], F['state'], F['state_label']) for F in d['fics']] == [
        ('fa', 'stale', 'Needs comparing again'), ('fb', 'not_compared', 'Not compared yet'),
        ('fc', 'not_analysed', 'Not analysed yet')]
    assert d['pairs'] == [] and d['disagree'] == [] and all(t['cells'] == {} for t in d['themes'])
    assert all('score' not in F for F in d['fics'])


def test_match_to_unknown_canon_id_counts_as_new():
    p = example_project()
    f = p['stories']['fa']
    bid = f['an']['events'][0]['id']
    f['al']['beats'][bid]['o'] = 'nope'
    F = fic_by_id(build_report_data(p), 'fa')
    row = next(b for b in F['beats'] if b['id'] == bid)
    assert (row['kind'], row['o'], row['num'], row['rel']) == ('new', None, None, 'new')


def test_two_beats_on_one_canon_beat():
    p = example_project()
    f = p['stories']['fa']
    b0 = f['an']['events'][2]
    o = f['al']['beats'][b0['id']]['o']
    f['an']['events'].append(dict(b0, id='e98', pos=b0['pos'] + 3))
    f['al']['beats']['e98'] = {'o': o, 'rel': 'inverted', 'sim': 0.1, 'note': ''}
    F = fic_by_id(build_report_data(p), 'fa')
    assert F['best'][o] == b0['id']
    assert F['rel'][o] == f['al']['beats'][b0['id']]['rel']
    assert F['sim'][o] == f['al']['beats'][b0['id']]['sim']
    rows = [b for b in F['beats'] if b['o'] == o]
    assert [b['id'] for b in rows] == [b0['id'], 'e98'] and [b['is_best'] for b in rows] == [True, False]
    assert F['timing']['drift'] == F['score']['drift']


@pytest.mark.parametrize('raw,want', [('missing', None), (None, None), (True, None), (math.nan, None),
                                      ('0.5', None), (1.4, 1.0), (-0.2, 0.0), (0.35, 0.35)])
def test_sim_values(raw, want):
    p = example_project()
    f = p['stories']['fa']
    bid = f['an']['events'][0]['id']
    if raw == 'missing':
        del f['al']['beats'][bid]['sim']
    else:
        f['al']['beats'][bid]['sim'] = raw
    F = fic_by_id(build_report_data(p), 'fa')
    o = f['al']['beats'][bid]['o']
    assert F['sim'][o] == want
    assert next(b for b in F['beats'] if b['id'] == bid)['sim'] == want


def test_positions_clamped_for_x_raw_for_shift():
    p = example_project()
    f = p['stories']['fa']
    f['an']['events'][0]['pos'] = -5
    f['an']['events'][-1]['pos'] = 130
    d = build_report_data(p)
    F = fic_by_id(d, 'fa')
    a, z = F['beats'][0], F['beats'][-1]
    assert (a['x'], a['pos']) == (0, -5) and (z['x'], z['pos']) == (100, 130)
    c = canon_by_id(d)
    if a['kind'] == 'matched':
        assert a['shift'] == -5 - c[a['o']]['pos']


def test_theme_keys_merge():
    assert theme_key(' Love ') == theme_key('love') == theme_key('LOVE') == 'love'
    assert theme_key('young   love') == 'young love'
    p = example_project()
    p['stories']['fa']['al']['themes']['shared'] = ['Love', 'feud', 'family']
    p['stories']['fb']['al']['themes']['shared'] = [' love ', 'feud', 'fate', 'family']
    d = build_report_data(p)
    rows = [t for t in d['themes'] if t['key'] == 'love']
    assert len(rows) == 1 and rows[0]['label'] == 'love' and rows[0]['cells']['fa'] == 'kept'
    assert rows[0]['cells']['fb'] == 'kept'


def test_character_rows_edge_cases():
    p = example_project()
    f = p['stories']['fa']
    o = p['stories']['o1']
    chars = f['al']['chars']
    romeo = o['an']['chars'][0]['id']
    f['al']['chars'] = [a for a in chars if a.get('o') != romeo]                       # Romeo: no entry
    jul = next(a for a in f['al']['chars'] if a.get('o') == o['an']['chars'][1]['id'])
    jul.pop('f', None)                                                                    # Juliet: no f
    f['al']['chars'].append({'o': None, 'f': 'ghost', 'status': 'new', 'traitSim': 0, 'motiveSim': 0,
                             'kept': [], 'lost': [], 'added': [], 'note': ''})           # new, f not in chars
    f['al']['chars'].append({'o': 'c404', 'f': 'c99', 'status': 'new', 'traitSim': 0, 'motiveSim': 0,
                             'kept': [], 'lost': [], 'added': [], 'note': ''})           # o not a canon id
    F = fic_by_id(build_report_data(p), 'fa')
    rows = {r['o']: r for r in F['charrows']}
    assert (rows[romeo]['state'], rows[romeo]['status_label']) == ('unlisted', 'Not listed')
    assert rows[o['an']['chars'][1]['id']]['state'] == 'absent'
    ghost = next(c for c in F['newchars'] if c['f'] == 'ghost')
    assert ghost['fname'] is None
    assert any(c['f'] == 'c99' for c in F['newchars'])


def test_zero_event_original():
    d = build_report_data(project_zero_events())
    assert d['N'] == 0 and len(d['compared']) == 3
    assert all(P['agree'] is None and P['an'] is None for P in d['pairs'])
    assert d['disagree'] == [] and d['shown_disagree'] == 0
    assert d['consensus'] == {'all_keep': [], 'all_drop': [], 'only_one': []}
    assert all(b['kind'] == 'new' for F in compared_fics(d) for b in F['beats'])


def _dup_titles(authors):
    p = example_project()
    for k, a in zip(('fa', 'fb', 'fc'), authors):
        p['stories'][k]['title'] = 'Juliet'
        p['stories'][k]['author'] = a
    return {F['id']: F['label'] for F in build_report_data(p)['fics']}


def test_labels_for_equal_titles():
    assert _dup_titles(['ann', 'bea', 'cy']) == {'fa': 'Juliet (by ann)', 'fb': 'Juliet (by bea)',
                                                 'fc': 'Juliet (by cy)'}
    assert _dup_titles(['ann', 'ann', 'cy']) == {'fa': 'Juliet', 'fb': 'Juliet (2)', 'fc': 'Juliet (3)'}
    assert _dup_titles(['', 'bea', 'cy']) == {'fa': 'Juliet', 'fb': 'Juliet (2)', 'fc': 'Juliet (3)'}


def test_integer_ties_rank_by_weight_then_number():
    """X = (same, same, same, dropped) and Y = (same, inverted, inverted, dropped) both give dn 30, while their float
    sums give 0.5 and 0.49999999999999994: the order is by -w2, then canon number, never by the float."""
    X, Y = ('same', 'same', 'same', None), ('same', 'inverted', 'inverted', None)
    cols = [X, Y, Y, X]                           # canon beats 1..4: minor X, major Y, minor Y, minor X
    rels = [[c[k] for c in cols] for k in range(4)]
    d = build_report_data(rel_project(['minor', 'major', 'minor', 'minor'], rels))
    assert len(d['compared']) == 4
    assert [(x['id'], x['dn']) for x in d['disagree']] == [('e2', 30), ('e1', 30), ('e3', 30), ('e4', 30)]
    assert len({x['d'] for x in d['disagree']}) == 1
    vals = {'same': 1, 'inverted': .3, None: 0}
    naive = []
    for c in (X, Y):
        acc = 0.0                                 # a plain loop (sum() compensates since Python 3.12)
        for a in range(4):
            for b in range(a + 1, 4):
                acc += abs(vals[c[a]] - vals[c[b]])
        naive.append(acc / 6)
    assert naive == [0.5, 0.49999999999999994]


def _labels_of(rows):
    """Labels for fanfics with the given (title, author) rows (the example's three, then copies)."""
    from tests.test_report_projects import _retitle
    d = build_report_data(_retitle(example_project(), rows))
    return [fic_by_id(d, fid)['label'] for fid in ['fa', 'fb', 'fc'] + [f'fx{k}' for k in range(3, len(rows))]]


def test_labels_are_unique_across_title_groups():
    """A generated label never takes another fanfic's title or label (2.1)."""
    assert _labels_of([('Juliet', 'ann'), ('Juliet', 'bob'), ('Juliet (by ann)', 'zed')]) == [
        'Juliet', 'Juliet (2)', 'Juliet (by ann)']
    assert _labels_of([('Juliet', 'ann'), ('Juliet', 'bob'), ('Juliet', 'ann'), ('Juliet (2)', 'dee')]) == [
        'Juliet', 'Juliet (3)', 'Juliet (4)', 'Juliet (2)']
    assert _labels_of([('Rival Roasters', ''), ('Rival Roasters', ''), ('Rival Roasters (2)', '')]) == [
        'Rival Roasters', 'Rival Roasters (3)', 'Rival Roasters (2)']
    assert _labels_of([('X', 'A'), ('X', 'B'), ('X (by A)', 'C')]) == ['X', 'X (2)', 'X (by A)']
    assert _labels_of([('', ''), ('', ''), ('Untitled fanfic (2)', '')]) == [
        'Untitled fanfic', 'Untitled fanfic (3)', 'Untitled fanfic (2)']
    assert _labels_of([('X', ''), ('X', ''), ('X (2)', ''), ('X (2)', '')]) == ['X', 'X (3)', 'X (2)', 'X (2) (2)']
    from canon_beat_mapper.report.tables import TABLES
    from tests.test_report_projects import _retitle
    for rows in ([('Juliet', 'ann'), ('Juliet', 'bob'), ('Juliet (by ann)', 'zed')],
                 [('A', 'x'), ('A', 'y'), ('A (by x)', 'p'), ('A (by x)', 'q')],
                 [('Juliet', 'ann'), ('Juliet', 'bob'), ('Juliet', 'ann'), ('Juliet (2)', 'dee')]):
        got = _labels_of(rows)
        assert len(set(got)) == len(got), got
        d = build_report_data(_retitle(example_project(), rows))
        for nn in (3, 5, 7, 9):                                   # tables with one column per fanfic
            head = TABLES[nn - 1](d).head
            assert len(set(head)) == len(head), (nn, head)


def test_themes_the_comparisons_say_the_original_has():
    """A theme a comparison lists as shared or dropped belongs to the original's group even when the original's own
    list does not name it; 'Added by fanfics' holds only themes that `added` lists name, so each of its rows has at
    least one fanfic that adds it, and the cells agree with the stored lists (2.11)."""
    p = example_project()
    p['stories']['o1']['an']['themes'] = ['love', 'feud', 'fate']
    d = build_report_data(p)
    rows = {t['label']: (t['canon'], t['cells']) for t in d['themes']}
    assert [t['label'] for t in d['themes'] if t['canon']] == ['love', 'feud', 'fate', 'family', 'haste', 'death']
    assert rows['family'] == (True, {'fa': 'kept', 'fb': 'kept', 'fc': 'kept'})
    assert rows['haste'] == (True, {'fa': 'dropped', 'fb': 'dropped', 'fc': 'dropped'})
    assert rows['death'] == (True, {'fa': 'dropped', 'fb': 'unlisted', 'fc': 'dropped'})
    for t in d['themes']:
        if not t['canon']:
            assert 'added' in t['cells'].values() and set(t['cells'].values()) <= {'added', 'unlisted'}, t
    for F in compared_fics(d):
        for t in d['themes']:
            cell = t['cells'][F['id']]
            want = ('kept' if t['key'] in {theme_key(x) for x in F['themes']['shared']} else
                    'dropped' if t['key'] in {theme_key(x) for x in F['themes']['dropped']} else
                    'added' if t['key'] in {theme_key(x) for x in F['themes']['added']} else 'unlisted')
            assert cell == want, (F['id'], t['key'])
    p = example_project()
    p['stories']['fa']['al']['themes']['shared'] = ['LOVE', 'mercy']
    rows = {t['key']: t for t in build_report_data(p)['themes']}
    assert rows['mercy']['canon'] is True and rows['mercy']['cells']['fa'] == 'kept'
    assert rows['love']['label'] == 'love' and rows['love']['cells']['fa'] == 'kept'


def test_absent_entry_without_a_canon_character_is_not_a_new_character():
    p = example_project()
    p['stories']['fa']['al']['chars'].append({'o': 'cGHOST', 'f': None, 'status': 'absent', 'traitSim': 0,
                                              'motiveSim': 0, 'kept': [], 'lost': [], 'added': [],
                                              'note': 'A character of an old analysis.'})
    p['stories']['fa']['al']['chars'].append({'o': None, 'f': 'c8', 'status': 'absent', 'traitSim': 0,
                                              'motiveSim': 0, 'kept': [], 'lost': [], 'added': [], 'note': ''})
    d = build_report_data(p)
    F = fic_by_id(d, 'fa')
    assert [c['fname'] for c in F['newchars']] == ['Balthasar']
    from canon_beat_mapper.report.summary import fic_summary
    from canon_beat_mapper.report.tables import table_characters
    assert 'It adds 1 character: Balthasar.' in fic_summary(d, 'fa')['lines']
    assert [r[3] for r in table_characters(d).rows if r[0] == 'Wake Before Dawn' and r[1] == '(new)'] == ['Balthasar']


def test_again_when_the_later_telling_is_the_stronger_match():
    """`again` is about the canon beat being told in its place too, not about which telling is the best match."""
    p = example_project()
    fc = p['stories']['fc']
    b = fc['al']['beats']
    first = next(e for e in fc['an']['events'] if (b.get(e['id']) or {}).get('o') == 'e4')
    b[first['id']]['rel'] = 'altered'
    fc['an']['events'].append(dict(first, id='late4', pos=95, title='The masked ball, told in full at last'))
    fc['an']['events'].sort(key=lambda e: e['pos'])
    b['late4'] = {'o': 'e4', 'rel': 'same', 'sim': .9, 'note': ''}
    F = fic_by_id(build_report_data(p), 'fc')
    m = next(x for x in F['moved'] if x['beat'] == 'late4')
    assert m['again'] is True and m['phrase'] == 'now comes after'
    assert F['best']['e4'] == 'late4'
    rows = {r['id']: r for r in F['beats']}
    assert rows['late4']['is_best'] and rows['late4']['moved'] and not rows[first['id']]['moved']


def test_bidi_controls_are_dropped_from_user_texts():
    p = example_project()
    p['stories']['fa']['title'] = 'Wake \u202eBefore Dawn'
    p['stories']['fa']['author'] = '\u2067lark\u2069'
    p['stories']['fa']['al']['themes']['shared'] = ['lo\u202dve', 'feud', 'family']
    p['stories']['fa']['al']['divergence'] = 'Departs \u202bhere.'
    d = build_report_data(p)
    F = fic_by_id(d, 'fa')
    assert (F['title'], F['label'], F['author']) == ('Wake Before Dawn', 'Wake Before Dawn', 'lark')
    assert F['themes']['shared'][0] == 'love' and F['divergence'] == 'Departs here.'
    text = json.dumps(without_score(d), ensure_ascii=False)
    assert not any(ch in text for ch in '\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')
