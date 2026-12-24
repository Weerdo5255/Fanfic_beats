"""Comparison report tables and CSV (REPORT.md 2.5-2.13 "Table / CSV", 4.4, 5.4)."""
from __future__ import annotations

import csv
import io

import pytest

from canon_beat_mapper.report.data import build_report_data
from canon_beat_mapper.report.tables import (TABLES, csv_cell, empty_code, table_agreement, table_closeness,
                                             table_coverage, table_disagreement, table_scores, table_timing, to_csv,
                                             to_html)
from tests.test_report_projects import example_project, project_none_compared, project_special

LABELS = ['Wake Before Dawn', "The Nurse's Tale", 'Rival Roasters']
HEADS = {
    1: ['Fanfic', 'Author', 'State', 'Similarity', 'Beats kept', 'Order', 'Motives', 'Characters', 'From canon',
        'Timing shift', 'Major beats kept', 'First departure'],
    2: ['Fanfic', 'Same', 'Altered', 'Inverted', 'Dropped', 'New', 'Canon beats', 'Fanfic beats'],
    3: ['#', 'Canon beat', 'Weight', 'Position'] + LABELS + ['Kept by'],
    4: ['Fanfic', 'Fanfic beat', 'Position in fanfic', 'Canon beat', 'Position in original', 'Shift', 'Relation',
        'Out of order'],
    5: ['#', 'Canon beat', 'Weight'] + LABELS,
    6: ['Fanfic', 'Canon character', 'Role', 'In the fanfic', 'Status', 'Traits match', 'Motives match',
        'Traits kept', 'Traits lost', 'Traits added', 'Note'],
    7: ['Theme', 'In the original'] + LABELS + ['How many'],
    8: ['Fanfic A', 'Fanfic B', 'Agreement', 'Beats treated the same way', 'Canon beats', 'Differ most at'],
    9: ['#', 'Canon beat', 'Weight', 'Disagreement'] + LABELS,
}
KINDS = {
    1: ['text', 'text', 'text'] + ['ratio'] * 6 + ['points', 'text', 'text'],
    2: ['text'] + ['int'] * 7,
    3: ['int', 'text', 'text', 'pos', 'text', 'text', 'text', 'int'],
    4: ['text', 'text', 'pos', 'text', 'pos', 'points', 'text', 'text'],
    5: ['int', 'text', 'text', 'ratio', 'ratio', 'ratio'],
    6: ['text'] * 5 + ['ratio', 'ratio'] + ['text'] * 4,
    7: ['text', 'text', 'text', 'text', 'text', 'int'],
    8: ['text', 'text', 'ratio', 'int', 'int', 'text'],
    9: ['int', 'text', 'text', 'ratio', 'text', 'text', 'text'],
}


@pytest.fixture(scope='module')
def ex():
    return build_report_data(example_project())


def test_heads_and_kinds(ex):
    for nn, fn in enumerate(TABLES, 1):
        tb = fn(ex)
        assert tb.nn == nn
        assert tb.head == HEADS[nn], nn
        assert tb.kinds == KINDS[nn], nn
        assert all(len(r) == len(tb.head) for r in tb.rows), nn


def test_example_rows(ex):
    s = table_scores(ex)
    assert s.rows[0][:3] == ['Wake Before Dawn', 'lark_and_nightingale', 'Compared']
    assert s.rows[0][-2:] == ['10 of 12', "21. Romeo's suicide (inverted)"]
    assert len(table_coverage(ex).rows) == 24
    assert len(table_disagreement(ex).rows) == 19
    assert table_closeness(ex).rows[-1][:2] == [None, 'Mean'] or table_closeness(ex).rows[-1][1] == 'Mean'
    ag = table_agreement(ex)
    assert [r[:2] for r in ag.rows] == [[LABELS[0], LABELS[1]], [LABELS[0], LABELS[2]], [LABELS[1], LABELS[2]]]
    assert ag.rows[0][5] == '10. Mercutio killed; 22. Juliet\'s suicide; 1. Street brawl'
    tm = table_timing(ex)
    assert {r[7] for r in tm.rows} <= {'yes', None, ''}


def test_csv_ratio_format_and_lines(ex):
    text = to_csv(table_scores(ex))
    assert not text.endswith('\n') and '\r' not in text and not text.startswith('\ufeff')
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == HEADS[1]
    assert rows[1][3] == '0.7600' or rows[1][3].startswith('0.7')
    assert all(len(r[3].split('.')[1]) == 4 for r in rows[1:])


def test_csv_ratio_exact():
    from canon_beat_mapper.report.tables import Table
    assert to_csv(Table(1, ['A', 'B', 'C', 'D'], ['ratio', 'pos', 'points', 'int'], [[0.76, 12.345, -39.0, 3]])) == \
        'A,B,C,D\n0.7600,12.35,-39,3'
    assert to_csv(Table(1, ['A'], ['ratio'], [[None], ['dropped']])) == 'A\n\ndropped'


@pytest.mark.parametrize('cell,want', [('plain', 'plain'), ('a"b', '"a""b"'), ('a,b', '"a,b"'), ('a\nb', '"a\nb"'),
                                       ('a\rb', '"a\rb"'), ('a\r\nb', '"a\r\nb"')])
def test_csv_quoting(cell, want):
    assert csv_cell(cell) == want


def test_empty_tables_are_header_only():
    d = build_report_data(project_none_compared())
    for nn, fn in enumerate(TABLES, 1):
        if nn == 1:
            continue
        assert empty_code(d, nn) == 'E1'
        tb = fn(d)
        assert tb.rows == [], nn
        assert to_csv(tb) == ','.join(csv_cell(h) for h in tb.head)


def test_html_escaping():
    d = build_report_data(project_special())
    for nn, fn in enumerate(TABLES, 1):
        h = to_html(fn(d))
        assert '<b>' not in h and '\x01' not in h      # lone surrogates: build_report_html maps them to U+FFFD
        assert h.startswith('<table><thead><tr>') and h.endswith('</tbody></table>')
    h = to_html(table_scores(d))
    assert '&lt;b&gt;&amp;&quot;&#39;' in h
    assert '<th class="n">Similarity</th>' in h and '<td class="n">' in h


def test_csv_of_special_project_round_trips():
    d = build_report_data(project_special())
    text = to_csv(table_scores(d))
    rows = list(csv.reader(io.StringIO(text, newline='')))
    assert rows[1][0].startswith('Fic <b>&"\' |*_#~ https://example.com/x?a=1&b=2 line\nbreak')


def _copies_of_fa():
    """The example with fb and fc replaced by copies of fa (ids, titles and authors kept): every D is 0 (E6)."""
    import copy as _copy
    p = example_project()
    for fid in ('fb', 'fc'):
        s = _copy.deepcopy(p['stories']['fa'])
        s.update(id=fid, title=p['stories'][fid]['title'], author=p['stories'][fid]['author'])
        p['stories'][fid] = s
    return p


def test_empty_tables_keep_the_fanfic_columns():
    """An empty graph's CSV has the same head as a full one: one column per compared fanfic (2.4, 4.4)."""
    from tests.test_report_projects import project_one_compared, project_zero_events
    no_themes = example_project()
    no_themes['stories']['o1']['an']['themes'] = []
    for fid in ('fa', 'fb', 'fc'):
        no_themes['stories'][fid]['al']['themes'] = {'shared': [], 'dropped': [], 'added': []}
    cases = [(project_zero_events(), 'E2', {3: HEADS[3], 5: HEADS[5], 9: HEADS[9]}),
             (no_themes, 'E4', {7: HEADS[7]}),
             (project_one_compared(), 'E5', {9: ['#', 'Canon beat', 'Weight', 'Disagreement', 'Wake Before Dawn']}),
             (_copies_of_fa(), 'E6', {9: HEADS[9]})]
    for p, code, heads in cases:
        d = build_report_data(p)
        for nn, head in heads.items():
            assert empty_code(d, nn) == code, (code, nn)
            tb = TABLES[nn - 1](d)
            assert tb.head == head and tb.rows == [] and len(tb.kinds) == len(head), (code, nn)
            assert to_csv(tb) == ','.join(csv_cell(h) for h in head)


def test_huge_positions_in_tables():
    from tests.test_report_projects import project_big_positions
    d = build_report_data(project_big_positions())
    tb = table_scores(d)
    row = next(r for r in tb.rows if r[0] == 'Wake Before Dawn')
    assert row[9] == float('inf')                                    # drift, as score_fic gives it
    assert to_csv(tb).split('\n')[1].split(',')[9] == ''             # a non-finite number is left empty
    assert '<td class="n">over 999999</td>' in to_html(tb)
    h = to_html(table_timing(d))
    assert 'over 999999%' in h and 'Infinity' not in h and 'e+' not in h
