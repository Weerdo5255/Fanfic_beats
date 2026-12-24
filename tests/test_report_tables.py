"""Comparison report tables and CSV, with the CSV formula guard (REPORT.md 2.5-2.13 "Table / CSV", 4.4, 5.4)."""
from __future__ import annotations

import csv
import io
import re
import zipfile

import pytest

from canon_beat_mapper.report.data import build_report_data
from canon_beat_mapper.report.tables import (TABLES, csv_cell, empty_code, formula_guard, table_agreement,
                                             table_closeness, table_coverage, table_disagreement, table_fates,
                                             table_scores, table_timing, to_csv, to_html)
from tests.test_report_projects import (FORMULA_SIGNS, example_project, project_formula_signs, project_none_compared,
                                        project_special)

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
        '"A","B","C","D"\n0.7600,12.35,-39,3'
    assert to_csv(Table(1, ['A'], ['ratio'], [[None], ['dropped']])) == '"A"\n\n"dropped"'


@pytest.mark.parametrize('cell,want', [('plain', '"plain"'), ('a"b', '"a""b"'), ('a,b', '"a,b"'), ('a\nb', '"a\nb"'),
                                       ('a\rb', '"a\rb"'), ('a\r\nb', '"a\r\nb"'), ('a;b', '"a;b"'),
                                       ('a\tb', '"a\tb"'), ('a b', '"a b"'), ('"', '""""'), ('', '')])
def test_csv_quoting(cell, want):
    """A text cell is always quoted (4.4); an empty one is left empty."""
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


# ---------------------------------------------------------------- the formula guard (4.4)

NUMBER = re.compile(r'-?\d+(\.\d+)?')


def _rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text, newline='')))


@pytest.mark.parametrize('sign', FORMULA_SIGNS)
def test_formula_guard_puts_an_apostrophe_before_each_sign(sign):
    for s in (sign, sign + 'SUM(A1:A9)', sign + 'cmd|calc', sign + '1', sign + ' x'):
        assert formula_guard(s) == "'" + s
    assert formula_guard('x' + sign) == 'x' + sign and formula_guard('a' + sign + 'b') == 'a' + sign + 'b'


@pytest.mark.parametrize('s', ['-', '-5', '-1.5', '--', '- a list item', '+44 20 7946 0958', '@someone',
                               '=HYPERLINK("http://example.com","x")'])
def test_formula_guard_on_texts_that_start_with_a_sign(s):
    assert formula_guard(s) == "'" + s


@pytest.mark.parametrize('lead', [' ', '  ', '\u00a0', '\u3000', '\u2003', '\n', '\x0b', '\x0c', '\x1f', '\x85',
                                  '\ufeff', '\u200b', '\u200c', '\u200d', '\u2060', '\u200e', '\u200f', '\u061c',
                                  '\u00ad', '\u180e', '\u3164', '\ufe0f', '\U000e0020', ' \ufeff\u200b\t'])
def test_formula_guard_looks_past_blank_and_invisible_characters(lead):
    for sign in ('=', '+', '-', '@', '\uff1d', '\uff20'):
        inner = "'" if lead[-1] in '\t\n' else ''           # the sign after a tab or line break is guarded too
        assert formula_guard(lead + sign + 'x') == "'" + lead + inner + sign + 'x'
    assert formula_guard(lead + 'x') == (("'" + lead + 'x') if lead[0] in '\t\r' else lead + 'x')
    assert formula_guard(lead) == lead


@pytest.mark.parametrize('s', ['\ufe66x', '\ufe62x', '\ufe63x', '\ufe6bx', '\u207a1', '\u207c1', '\u208a1',
                               '\u208c1'])
def test_formula_guard_covers_other_compatibility_forms(s):
    assert formula_guard(s) == "'" + s


@pytest.mark.parametrize('s', ['', 'plain', 'Street brawl', '10 of 12', "21. Romeo's suicide (inverted)", '(new)',
                               'a-b', 'x=y', ' x', '\nx', "x'=y", '"=quoted"', '\u2212x', '\u2013x', '#',
                               'dropped', 'no score', '\ufffd=x'])
def test_formula_guard_leaves_other_text_alone(s):
    assert formula_guard(s) == s


def test_csv_numbers_are_never_guarded():
    from canon_beat_mapper.report.tables import Table
    tb = Table(4, ['Ratio', 'Pos', 'Shift', 'Count', 'Text'], ['ratio', 'pos', 'points', 'int', 'text'],
               [[-0.25, -12.345, -39.0, -3, '-3'], [0.5, -0.0001, -0.4, 0, '-'], [None, None, float('-inf'), -1, None]])
    assert to_csv(tb) == ('"Ratio","Pos","Shift","Count","Text"\n'
                          '-0.2500,-12.35,-39,-3,"\'-3"\n0.5000,0,-0.4,0,"\'-"\n,,,-1,')
    rows = _rows(to_csv(tb))
    assert [r[:4] for r in rows[1:]] == [['-0.2500', '-12.35', '-39', '-3'], ['0.5000', '0', '-0.4', '0'],
                                         ['', '', '', '-1']]


@pytest.mark.parametrize('s,want', [('=a,b', '"\'=a,b"'), ('-a"b', '"\'-a""b"'), ('+a\nb', '"\'+a\nb"'),
                                    ('@a\rb', '"\'@a\rb"'), ('\rx', '"\'\rx"'), ('\r\n=x', '"\'\r\'\n\'=x"'),
                                    ('\tx', '"\'\tx"'), ('\t,', '"\'\t,"'), (' =x,"y"', '"\' =x,""y"""'),
                                    ('\uff1d"', '"\'\uff1d"""'), ('-', '"\'-"'), ("'=a", '"\'\'=a"')])
def test_csv_guard_comes_before_quoting(s, want):
    from canon_beat_mapper.report.tables import Table
    text = to_csv(Table(2, [s, 'N'], ['text', 'int'], [[s, -2]]))
    assert text == f'{want},"N"\n{want},-2'
    assert _rows(text) == [[formula_guard(s), 'N'], [formula_guard(s), '-2']] and formula_guard(s).startswith("'")


@pytest.mark.parametrize('sign', FORMULA_SIGNS)
def test_csv_guard_on_every_user_text(sign):
    """A title, a fanfic label (a header cell too), a canon and a fanfic beat title, a character name, role, traits
    and note, a theme and an author starting with each sign: each CSV cell has the apostrophe; numbers do not."""
    d = build_report_data(project_formula_signs(sign))
    csvs = {tb.nn: _rows(to_csv(tb)) for tb in (fn(d) for fn in TABLES)}
    g = ["'" + sign + x for x in LABELS]
    assert [r[0] for r in csvs[1][1:]] == g and csvs[1][1][1] == "'" + sign + 'lark_and_nightingale'
    assert [r[0] for r in csvs[2][1:]] == g
    assert csvs[3][0] == HEADS[3][:4] + g + ['Kept by'] and csvs[3][1][1] == "'" + sign + 'Street brawl'
    assert csvs[4][1][:2] == [g[0], "'" + sign + 'Brawl in the square']
    assert csvs[5][0] == HEADS[5][:3] + g and csvs[5][1][1] == "'" + sign + 'Street brawl'
    row = csvs[6][1]
    assert row[:3] == [g[0], "'" + sign + 'Romeo', "'" + sign + 'protagonist']
    assert row[7] == "'" + sign + 'impulsive, passionate'
    assert row[10] == "'" + sign + 'Still wants Juliet above all, but now refuses to kill again.'
    assert csvs[7][0] == HEADS[7][:2] + g + ['How many']
    themes = [r[0] for r in csvs[7][1:]]
    assert "'" + sign + 'love' in themes and "'" + sign + 'mercy' in themes
    assert [r[:2] for r in csvs[8][1:]] == [[g[0], g[1]], [g[0], g[2]], [g[1], g[2]]]
    assert csvs[9][0] == HEADS[9][:4] + g and "'" + sign + 'Street brawl' in [r[1] for r in csvs[9][1:]]
    for nn, rows in csvs.items():
        for r in rows:
            for c in r:
                if c[:1] in FORMULA_SIGNS:
                    assert NUMBER.fullmatch(c), (nn, c)        # only a number may start with a sign
    shifts = [r[5] for r in csvs[4][1:] if r[5]]
    assert any(c.startswith('-') for c in shifts) and all(NUMBER.fullmatch(c) for c in shifts)


def test_beat_matrix_has_no_formula_guard():
    """exports.build_csv and exports.csv_cell keep the browser version's bytes (DESIGN 9.1): no apostrophe."""
    from canon_beat_mapper import exports
    for s in ('=1+1', '-', '-5', '+x', '@x', '\tx', '\uff1dx'):
        assert exports.csv_cell(s) == s
    for sign in FORMULA_SIGNS:
        data, _, _ = exports.build_export(project_formula_signs(sign), 'csv', date_text='24 December 2026',
                                          now_iso='2026-12-24T00:00:00.000Z')
        text = data.decode()
        assert sign + 'Street brawl' in text and "'" + sign not in text


# ---------------------------------------------------------------- review findings on the guard (4.4)

def _spreadsheet_fields(text: str, seps: str, quotes: str) -> list[list[str]]:
    """The cells a spreadsheet's CSV import makes of `text` when it splits on every character of `seps` (LibreOffice's
    default is comma, semicolon and tab; Excel in many locales splits on ';' only) and starts a row at each line break
    outside quotes. A field that starts with '"' is quoted ('""' is a quote): with quotes='lo' it ends, as in
    LibreOffice, only at a quote followed by a separator or a line end (any other lone quote is kept); with 'rfc' at
    the first lone quote, the rest up to the next separator kept as it is (a lenient RFC 4180 reader, as Python's csv);
    with 'none' quotes are ordinary characters."""
    rows, row, i, n_ = [], [], 0, len(text)
    ends = seps + '\r\n'
    while True:
        buf = []
        if quotes != 'none' and text[i:i + 1] == '"':
            i += 1
            while i < n_:
                if text[i] == '"':
                    if text[i + 1:i + 2] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    if quotes == 'rfc' or i + 1 == n_ or text[i + 1] in ends:
                        i += 1
                        break
                buf.append(text[i])
                i += 1
        while i < n_ and text[i] not in ends:
            buf.append(text[i])
            i += 1
        row.append(''.join(buf))
        if i >= n_:
            rows.append(row)
            return rows
        if text[i] in '\r\n':
            rows.append(row)
            row = []
            i += 2 if text[i:i + 2] == '\r\n' else 1
        else:
            i += 1


def _runs_as_formula(cell: str) -> bool:
    """A cell a spreadsheet would read as a formula: it starts with a tab or a carriage return, or its first character
    that is not blank or invisible is a formula sign; and it is not a number."""
    from canon_beat_mapper.report.tables import _formula_sign, _invisible
    if NUMBER.fullmatch(cell):
        return False
    if cell[:1] in ('\t', '\r'):
        return True
    for ch in cell:
        if _formula_sign(ch):
            return True
        if not _invisible(ch):
            return False
    return False


# (separators, quote handling): imports that split on commas, honouring the quotes as LibreOffice or a lenient reader
# does; and on ';' or tab only (no commas), where the quotes no longer line up with the cells, also ignoring them
IMPORTS = ([(seps, q) for seps in (',', ',;\t', ',; \t|:', ', ', ',|') for q in ('lo', 'rfc')]
           + [(seps, q) for seps in (';', '\t', ';\t') for q in ('lo', 'rfc', 'none')])


@pytest.mark.parametrize('seps,quotes', IMPORTS)
def test_no_formula_after_a_separator_inside_a_text_cell(seps, quotes):
    """Finding: a ';' or a tab inside an unquoted text cell let a spreadsheet that splits on it start a new cell with
    the '=' after it. Every text cell is quoted now, and a sign after a ';', tab or line break inside one gets the
    apostrophe too, so no such import of the bundle (from build_export, as the CLI and the route give it) makes a
    formula."""
    from canon_beat_mapper import exports
    from tests.test_report_projects import SEPARATOR_FORMULAS, project_separator_formulas
    data, _, _ = exports.build_export(project_separator_formulas(), 'reportzip', date_text='24 December 2026',
                                      now_iso='2026-12-24T00:00:00.000Z')
    z = zipfile.ZipFile(io.BytesIO(data))
    csvs = {name: z.read(name).decode('utf-8') for name in z.namelist() if name.endswith('.csv')}
    assert len(csvs) == 9
    every = ''
    for name, text in csvs.items():
        for r in _spreadsheet_fields(text, seps, quotes):
            for cell in r:
                assert not _runs_as_formula(cell), (name, cell)
        assert _spreadsheet_fields(text, ',', 'rfc') == _rows(text), name      # the model reads them as csv does
        every += '\x00'.join('\x00'.join(r) for r in _rows(text))
    for v in SEPARATOR_FORMULAS.values():                                       # every attack text is in a cell
        assert formula_guard(v) in every, v


@pytest.mark.parametrize('s', ['a;=1+1', 'a\t=1+1', 'a =1+1', 'a|=1', 'a:@x', 'plain', 'Street brawl', '1. a; 2. b',
                               '#', 'dropped'])
def test_every_text_cell_is_quoted(s):
    from canon_beat_mapper.report.tables import Table
    want = '"' + formula_guard(s) + '"'
    text = to_csv(Table(2, [s, 'N'], ['text', 'int'], [[s, 3], ['', 4], [None, None]]))
    assert text == f'{want},"N"\n{want},3\n,4\n,'


@pytest.mark.parametrize('s,want', [('a;=1+1', "a;'=1+1"), ('a; -b', "a;' -b"), ('a\t+1', "a\t'+1"),
                                    ('a\n@b', "a\n'@b"), ('a\r=b', "a\r'=b"), ('a\r\n=b', "a\r'\n'=b"),
                                    ("a;'b", "a;''b"), ('a;"=b', 'a;\'"=b'), ('a; ""\u200b-b', 'a;\' ""\u200b-b'),
                                    (';;=1', ";;'=1"), ('a;\uff1d1', "a;'\uff1d1"), ('=a;=b', "'=a;'=b"),
                                    ('\t=x', "'\t'=x"), ('a;\t=1', "a;'\t'=1"),
                                    ('a;b', 'a;b'), ('a; b', 'a; b'), ('1. A; 2. B', '1. A; 2. B'), ('a;', 'a;'),
                                    (';', ';'), ('a\nb', 'a\nb'), ('a\r\nb', 'a\r\nb'), ('a,=b', 'a,=b'),
                                    ('a =b', 'a =b'), ('a;x=b', 'a;x=b'), ('a;\u2212b', 'a;\u2212b')])
def test_formula_guard_after_a_split_inside_a_text(s, want):
    """A spreadsheet that does not split on commas may start a cell after any ';' or tab and a row after any line
    break inside a quoted cell; the text there gets the apostrophe as a cell start does (also past double quotes)."""
    assert formula_guard(s) == want


def test_differ_most_at_cells_are_one_cell():
    """Graph 8's '; '-joined beats stay in one cell when a spreadsheet splits on ';' (and on commas)."""
    text = to_csv(table_agreement(build_report_data(example_project())))
    rows = _spreadsheet_fields(text, ',;\t', 'lo')
    assert rows[1][5] == "10. Mercutio killed; 22. Juliet's suicide; 1. Street brawl"
    assert {len(r) for r in rows} == {6}


@pytest.mark.parametrize('a,b', [('=Juliet', "'=Juliet"), ('-x', "'-x"), ('\tx', "'\tx"), (' =x', "' =x"),
                                 ('\u200b=x', "'\u200b=x"), ('\uff1dx', "'\uff1dx"), ('x;=y', "x;'=y")])
def test_guarded_labels_stay_apart(a, b):
    """Finding: '=Juliet' was written "'=Juliet", the same as the fanfic label "'=Juliet". An apostrophe where the
    guard would put one gets one more, so two labels never give the same CSV cell."""
    p = example_project()
    p['stories']['fa']['title'], p['stories']['fb']['title'] = a, b
    d = build_report_data(p)
    assert [F['label'] for F in d['fics']] == [a, b, 'Rival Roasters']
    for fn in TABLES:
        rows = _rows(to_csv(fn(d)))
        if fn is table_coverage:
            assert rows[0][4:7] == [formula_guard(a), formula_guard(b), 'Rival Roasters']
        if fn in (table_scores, table_fates, table_coverage, table_closeness, table_disagreement):
            assert len(set(rows[0])) == len(rows[0]), fn.__name__
        if fn in (table_scores, table_fates):
            assert [r[0] for r in rows[1:]] == [formula_guard(a), formula_guard(b), 'Rival Roasters'], fn.__name__
            assert len({r[0] for r in rows[1:]}) == 3


def _unguard(g: str) -> str:
    """The inverse of formula_guard: drop the apostrophe at the start and the one right after each ';', tab, CR, LF."""
    if g.startswith("'"):
        g = g[1:]
    out, i = [], 0
    while i < len(g):
        out.append(g[i])
        if g[i] in ';\t\r\n' and g[i + 1:i + 2] == "'":
            i += 1
        i += 1
    return ''.join(out)


def test_formula_guard_is_one_to_one():
    texts = ['', 'x', "'", "''", "'" * 3, '=x', "'=x", "''=x", ' =x', "' =x", " '=x", "'' =x", '\u200b=x',
             "\u200b'=x", "'\u200b=x", '\t', "'\t", '\tx', "'\tx", '\r', "'\r", '-', "'-", "''-", "'Tis", "''Tis", ' ',
             "' ", '\uff1d', "'\uff1d", '\ufeff@x', "'\ufeff@x", "\ufeff'@x", 'a;=b', "a;'=b", "a;''=b", 'a;b', "a;'b",
             ";'", ";''", '\t=x', "\t'=x", "'\t'=x", 'a\r\n=b', "a\r'\n=b", "a\r\n'=b", "a\r'\n'=b", 'a;"=b',
             'a;\'"=b', ';;=1', ";';=1", ";;'=1", ";';'=1"]
    out = [formula_guard(s) for s in texts]
    assert len(set(out)) == len(texts)
    for s, g in zip(texts, out):
        assert _unguard(g) == s, (s, g)
    assert formula_guard("'=x") == "''=x" and formula_guard("'Tis") == "''Tis" and formula_guard(" 'x") == "' 'x"
    assert formula_guard("\u200b'x") == "'\u200b'x" and formula_guard("x'") == "x'" and formula_guard("\uff07x") == \
        "\uff07x"


def test_report_md_names_every_compatibility_sign():
    """Finding: REPORT.md 4.4 listed the full-width, small, superscript and subscript signs as if complete, but the
    guard also covers U+2A75, U+2A76 and U+FB29. 4.4 must name exactly the characters other than = + - @ that the
    guard reads as a formula sign."""
    import sys
    from pathlib import Path
    from canon_beat_mapper.report.tables import _formula_sign
    guarded = {c for c in range(sys.maxunicode + 1)
               if not 0xD800 <= c <= 0xDFFF and chr(c) not in '=+-@' and _formula_sign(chr(c))}
    assert {0xFF1D, 0xFF0B, 0xFF0D, 0xFF20, 0x2A75, 0x2A76, 0xFB29} <= guarded
    spec = (Path(__file__).parent.parent / 'docs' / 'port' / 'REPORT.md').read_text(encoding='utf-8')
    item = re.search(r'\n- its first character that is not blank or invisible is .*?(?=\n- |\n\n)', spec, re.S)
    assert item, 'the formula-sign item of REPORT.md 4.4'
    part = re.split(r'NFKC\s+form\s+starts\s+with\s+one\s+of\s+them', item.group(0), maxsplit=1)[1]
    named = {int(h, 16) for h in re.findall(r'U\+([0-9A-F]{4,6})', part)}
    assert named == guarded, (sorted(map(hex, guarded - named)), sorted(map(hex, named - guarded)))
