"""The numbers behind each graph (REPORT.md 2.5-2.13 "Table / CSV" and 5.4): one Table per graph, written as an HTML
table under the graph and as a CSV file in the bundle. A graph in an empty state (2.15) has a header-only table, with
the same head as a full one (one column per compared fanfic).
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from ..jscompat import esc, js_num
from ..mapsvg import pct
from ..model import REL
from .data import KEEPS, MATCHED, canon_by_id, closeness_mean, compared_fics
from .summary import pos_text, pts
from .svg import clean, n

EMPTY = {
    'E0': 'There are no fanfics in this project yet.',
    'E1': 'Nothing to show yet: no fanfic has been compared with the original.',
    'E2': "The original's analysis has no beats.",
    'E3': 'The comparisons list no characters.',
    'E4': 'The original and the comparisons list no themes.',
    'E5': 'Compare at least two fanfics to see how they differ from each other.',
    'E6': 'The fanfics treat every canon beat the same way.',
}
# each graph's "Empty:" list, in the order the codes are tried
EMPTY_LISTS = {1: ('E0',), 2: ('E0', 'E1', 'E2'), 3: ('E0', 'E1', 'E2'), 4: ('E0', 'E1', 'E2'),
               5: ('E0', 'E1', 'E2'), 6: ('E0', 'E1', 'E3'), 7: ('E0', 'E1', 'E4'), 8: ('E0', 'E1', 'E2', 'E5'),
               9: ('E0', 'E1', 'E2', 'E5', 'E6')}
NUMERIC = ('int', 'ratio', 'pos', 'points')


def _holds(d: dict, code: str) -> bool:
    t, n_ = len(d['fics']), len(d['compared'])
    if code == 'E0':
        return t == 0
    if code == 'E1':
        return t > 0 and n_ == 0
    if code == 'E2':
        return d['N'] == 0
    if code == 'E3':
        return not d['chars'] and not any(F['newchars'] for F in compared_fics(d))
    if code == 'E4':
        return not d['themes']
    if code == 'E5':
        return n_ < 2
    if code == 'E6':
        return not d['disagree']
    raise ValueError(code)


def empty_code(d: dict, nn: int) -> str | None:
    """The empty-state code of graph nn (2.15), or None when it has something to draw."""
    return next((c for c in EMPTY_LISTS[nn] if _holds(d, c)), None)


@dataclass(frozen=True)
class Table:
    nn: int
    head: list[str]
    kinds: list[str]   # per column: 'text' | 'int' | 'ratio' | 'pos' | 'points'
    rows: list[list]   # values: str, int, float, or None


def _labels(d: dict) -> list[str]:
    return [F['label'] for F in compared_fics(d)]


def _wname(w: Any) -> str:
    return w if isinstance(w, str) else ''


def table_scores(d: dict) -> Table:
    head = ['Fanfic', 'Author', 'State', 'Similarity', 'Beats kept', 'Order', 'Motives', 'Characters', 'From canon',
            'Timing shift', 'Major beats kept', 'First departure']
    kinds = ['text'] * 3 + ['ratio'] * 6 + ['points', 'text', 'text']
    rows = []
    if not empty_code(d, 1):
        canon = canon_by_id(d)
        for F in d['fics']:
            if F['state'] != 'compared':
                rows.append([F['label'], F['author'], F['state_label']] + [None] * 9)
                continue
            s = F['score']
            div = s.get('div')
            dep = 'none'
            if div is not None:
                e = canon[div['id']]
                dep = f'{e["num"]}. {e["title"]} ({REL[s["divRel"]]["label"].lower()})'
            rows.append([F['label'], F['author'], F['state_label'], s['overall'], s['retention'], s['order'],
                         s['motives'], s['chars'], 1 - s['invention'], s['drift'], f'{s["majK"]} of {s["majT"]}',
                         dep])
    return Table(1, head, kinds, rows)


def table_fates(d: dict) -> Table:
    head = ['Fanfic', 'Same', 'Altered', 'Inverted', 'Dropped', 'New', 'Canon beats', 'Fanfic beats']
    rows = []
    if not empty_code(d, 2):
        for F in compared_fics(d):
            c = F['score']['counts']
            rows.append([F['label'], c['same'], c['altered'], c['inverted'], c['omitted'], c['new'],
                         F['score']['total'], F['score']['nf']])
    return Table(2, head, ['text'] + ['int'] * 7, rows)


def table_coverage(d: dict) -> Table:
    empty = empty_code(d, 3)
    labels = _labels(d)
    head = ['#', 'Canon beat', 'Weight', 'Position'] + labels + ['Kept by']
    kinds = ['int', 'text', 'text', 'pos'] + ['text'] * len(labels) + ['int']
    rows = []
    if not empty:
        comp = compared_fics(d)
        for e in d['canon']:
            rels = [F['rel'][e['id']] for F in comp]
            rows.append([e['num'], e['title'], _wname(e['weight']), e['pos']] + [REL[r]['label'] for r in rels]
                        + [sum(1 for r in rels if r in KEEPS)])
    return Table(3, head, kinds, rows)


def table_timing(d: dict) -> Table:
    head = ['Fanfic', 'Fanfic beat', 'Position in fanfic', 'Canon beat', 'Position in original', 'Shift', 'Relation',
            'Out of order']
    kinds = ['text', 'text', 'pos', 'text', 'pos', 'points', 'text', 'text']
    rows = []
    if not empty_code(d, 4):
        canon = canon_by_id(d)
        for F in compared_fics(d):
            for b in F['beats']:
                if b['kind'] == 'matched':
                    e = canon[b['o']]
                    rows.append([F['label'], b['title'], b['pos'], f'{e["num"]}. {e["title"]}', e['pos'], b['shift'],
                                 REL.get(b['rel'], REL['same'])['label'], 'yes' if b['moved'] else None])
                else:
                    rows.append([F['label'], b['title'], b['pos'], None, None, None, REL['new']['label'], None])
    return Table(4, head, kinds, rows)


def table_closeness(d: dict) -> Table:
    empty = empty_code(d, 5)
    labels = _labels(d)
    head = ['#', 'Canon beat', 'Weight'] + labels
    kinds = ['int', 'text', 'text'] + ['ratio'] * len(labels)
    rows = []
    if not empty:
        comp = compared_fics(d)
        for e in d['canon']:
            cells = []
            for F in comp:
                if F['rel'][e['id']] not in MATCHED:
                    cells.append('dropped')
                else:
                    v = F['sim'].get(e['id'])
                    cells.append('no score' if v is None else v)
            rows.append([e['num'], e['title'], _wname(e['weight'])] + cells)
        rows.append([None, 'Mean', None] + [closeness_mean(F) for F in comp])
    return Table(5, head, kinds, rows)


def table_characters(d: dict) -> Table:
    head = ['Fanfic', 'Canon character', 'Role', 'In the fanfic', 'Status', 'Traits match', 'Motives match',
            'Traits kept', 'Traits lost', 'Traits added', 'Note']
    kinds = ['text'] * 5 + ['ratio', 'ratio'] + ['text'] * 4
    rows = []
    if not empty_code(d, 6):
        for F in compared_fics(d):
            for r in F['charrows']:
                pres = r['state'] == 'present'
                rows.append([F['label'], r['name'], r['role'], r['fname'], r['status_label'],
                             r['traitSim'] if pres else None, r['motiveSim'] if pres else None,
                             ', '.join(r['kept']), ', '.join(r['lost']), ', '.join(r['added']), r['note']])
            for c in F['newchars']:
                rows.append([F['label'], '(new)', None, c['fname'], 'New', None, None, '', '', ', '.join(c['added']),
                             c['note']])
    return Table(6, head, kinds, rows)


CELL_WORD = {'kept': 'Kept', 'dropped': 'Dropped', 'added': 'Added', 'unlisted': None}


def theme_count(row: dict, fids: list[str]) -> int:
    """Graph 7's count: fanfics that keep an original theme, or whose cell is 'added' for any other theme."""
    want = 'kept' if row['canon'] else 'added'
    return sum(1 for f in fids if row['cells'][f] == want)


def table_themes(d: dict) -> Table:
    empty = empty_code(d, 7)
    labels = _labels(d)
    head = ['Theme', 'In the original'] + labels + ['How many']
    kinds = ['text', 'text'] + ['text'] * len(labels) + ['int']
    rows = []
    if not empty:
        fids = d['compared']
        for row in d['themes']:
            rows.append([row['label'], 'yes' if row['canon'] else None] + [CELL_WORD[row['cells'][f]] for f in fids]
                        + [theme_count(row, fids)])
    return Table(7, head, kinds, rows)


def table_agreement(d: dict) -> Table:
    head = ['Fanfic A', 'Fanfic B', 'Agreement', 'Beats treated the same way', 'Canon beats', 'Differ most at']
    rows = []
    if not empty_code(d, 8):
        canon = canon_by_id(d)
        lab = {F['id']: F['label'] for F in d['fics']}
        for pr in d['pairs']:
            diffs = '; '.join(f'{canon[c]["num"]}. {canon[c]["title"]}' for c in pr['diffs'][:3])
            rows.append([lab[pr['a']], lab[pr['b']], pr['agree'], pr['same'], d['N'], diffs])
    return Table(8, head, ['text', 'text', 'ratio', 'int', 'int', 'text'], rows)


def table_disagreement(d: dict) -> Table:
    empty = empty_code(d, 9)
    labels = _labels(d)
    head = ['#', 'Canon beat', 'Weight', 'Disagreement'] + labels
    kinds = ['int', 'text', 'text', 'ratio'] + ['text'] * len(labels)
    rows = []
    if not empty:
        canon = canon_by_id(d)
        comp = compared_fics(d)
        for x in d['disagree']:
            e = canon[x['id']]
            rows.append([e['num'], e['title'], _wname(e['weight']), x['d']] + [REL[F['rel'][e['id']]]['label']
                                                                                for F in comp])
    return Table(9, head, kinds, rows)


TABLES = (table_scores, table_fates, table_coverage, table_timing, table_closeness, table_characters, table_themes,
          table_agreement, table_disagreement)


# ---------------------------------------------------------------- writing

# The formula guard (4.4, OWASP "CSV injection"): a spreadsheet runs a cell that starts with = + - or @ as a formula,
# and one that trims leading blanks or drops invisible characters on import sees the sign first, so those are skipped
# before the sign is looked for. A tab or carriage return as the first character is guarded whatever follows. A text
# that starts with the apostrophe itself gets one more, so two texts never give the same cell ('=a' and "'=a").
# Every text cell is quoted, which keeps it one cell for a spreadsheet that splits on commas and on other characters
# too (LibreOffice's default: comma, semicolon and tab). One that does not split on commas (semicolon or tab only, as
# Excel does in many locales) cannot see where a quoted cell starts, so it may start a new cell after any ';' or tab
# and a new row after any line break inside one: there the same guard is put right after that character.
_GUARD_FIRST = frozenset('\t\r')
_FORMULA_SIGNS = frozenset('=+-@')
_SPLITS = frozenset(';\t\r\n')
_HAS_SPLIT = re.compile('[;\t\r\n]')
# blank or invisible: whitespace (str.isspace), controls (Cc), the Unicode default-ignorable code points (the BOM,
# zero width space and joiners, word joiner, soft hyphen, direction marks, Hangul fillers, variation selectors,
# tags); any other format character (Cf) as well, in _invisible
_INVISIBLE = re.compile('[\\s\x00-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f'
                        '\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8'
                        '\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]')


def _invisible(ch: str) -> bool:
    return _INVISIBLE.match(ch) is not None or unicodedata.category(ch) == 'Cf'


def _formula_sign(ch: str) -> bool:
    """= + - @, or a character whose compatibility (NFKC) form starts with one. With Unicode 15.1 (Python 3.13) those
    are U+207A U+207C U+208A U+208C (superscript and subscript plus and equals), U+2A75 U+2A76 (two and three
    consecutive equals signs), U+FB29 (Hebrew alternative plus sign), U+FE62 U+FE63 U+FE66 U+FE6B (small forms) and
    U+FF0B U+FF0D U+FF1D U+FF20 (full-width); REPORT.md 4.4 lists the same (test_tables checks it)."""
    return ch in _FORMULA_SIGNS or unicodedata.normalize('NFKC', ch)[:1] in _FORMULA_SIGNS


def _guards(ch: str) -> bool:
    """A formula sign, or the apostrophe (guarded too, so that the guard never makes two texts the same)."""
    return ch == "'" or _formula_sign(ch)


def _guard_splits(s: str) -> str:
    """s with an apostrophe right after each ';', tab, carriage return and line feed whose following text, past blank
    or invisible characters and double quotes, starts with a formula sign or an apostrophe (one pass from the end)."""
    out = []
    lead = ''              # the first character after the current one that is not blank, invisible or '"'
    for ch in reversed(s):
        if ch in _SPLITS and lead and _guards(lead):
            out.append("'")
        out.append(ch)
        if ch != '"' and not _invisible(ch):
            lead = ch
    return ''.join(reversed(out))


def formula_guard(s: str) -> str:
    """A CSV text cell guarded against formulas (4.4). An apostrophe goes in front when its first character is a tab
    or a carriage return, or its first character that is not blank or invisible is a formula sign or an apostrophe;
    and right after each ';', tab, carriage return and line feed in it whose following text, past blank or invisible
    characters and double quotes, starts with one of those. Any other text is unchanged. For CSV only: the HTML report,
    summary.md and the SVGs show text as is."""
    out = _guard_splits(s) if _HAS_SPLIT.search(s) else s
    if s[:1] in _GUARD_FIRST:
        return "'" + out
    for ch in s:
        if _guards(ch):
            return "'" + out
        if not _invisible(ch):
            break
    return out


def csv_cell(s: str) -> str:
    """A text cell as written (after the formula guard): in double quotes, with each quote doubled, so that a
    spreadsheet that splits on commas and other characters too (semicolon, tab, space, ...) keeps it one cell; an
    empty text is left empty, as None."""
    return '"' + s.replace('"', '""') + '"' if s else ''


def _csv_value(v: Any, kind: str) -> str:
    """A cell as written: a text cell guarded, then quoted; a number formatted by its column's kind, never guarded
    nor quoted (so a negative number stays a number); None empty."""
    if v is None:
        return ''
    if isinstance(v, str):
        return csv_cell(formula_guard(v))
    if kind == 'ratio':
        return f'{v:.4f}'
    if kind in ('pos', 'points'):
        return n(v) if math.isfinite(v) else ''      # a sum of huge hand-edited positions can overflow
    return js_num(v)


def to_csv(tb: Table) -> str:
    """One header row, then the rows; '\\n' line ends, no BOM, no trailing newline. Every text cell, header cells
    included, has the formula guard and is quoted; cells written from numbers are neither."""
    lines = [','.join(csv_cell(formula_guard(h)) for h in tb.head)]
    for r in tb.rows:
        lines.append(','.join(_csv_value(v, k) for v, k in zip(r, tb.kinds)))
    return '\n'.join(lines)


def html_value(v: Any, kind: str) -> str:
    """A cell as the HTML table shows it (plain text): ratios as percentages, positions with '%', points rounded."""
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if kind == 'ratio':
        return pct(v)
    if kind == 'pos':
        return pos_text(v)
    if kind == 'points':
        return pts(v)
    return js_num(v)


def to_html(tb: Table) -> str:
    def cls(k: str) -> str:
        return ' class="n"' if k in NUMERIC else ''
    head = ''.join(f'<th{cls(k)}>{esc(clean(h))}</th>' for h, k in zip(tb.head, tb.kinds))
    body = ''.join('<tr>' + ''.join(f'<td{cls(k)}>{esc(clean(html_value(v, k)))}</td>' for v, k in zip(r, tb.kinds))
                   + '</tr>' for r in tb.rows)
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'
