"""The numbers behind each graph (REPORT.md 2.5-2.13 "Table / CSV" and 5.4): one Table per graph, written as an HTML
table under the graph and as a CSV file in the bundle. A graph in an empty state (2.15) has a header-only table, with
the same head as a full one (one column per compared fanfic).
"""
from __future__ import annotations

import math
import re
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

def _csv_value(v: Any, kind: str) -> str:
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if kind == 'ratio':
        return f'{v:.4f}'
    if kind in ('pos', 'points'):
        return n(v) if math.isfinite(v) else ''      # a sum of huge hand-edited positions can overflow
    return js_num(v)


_CR = re.compile('\r')


def csv_cell(s: str) -> str:
    """exports.csv_cell, which also quotes a cell holding a carriage return."""
    from ..exports import csv_cell as base
    out = base(s)
    if _CR.search(s) and not out.startswith('"'):
        out = '"' + s.replace('"', '""') + '"'
    return out


def to_csv(tb: Table) -> str:
    """One header row, then the rows; '\\n' line ends, no BOM, no trailing newline."""
    lines = [','.join(csv_cell(h) for h in tb.head)]
    for r in tb.rows:
        lines.append(','.join(csv_cell(_csv_value(v, k)) for v, k in zip(r, tb.kinds)))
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
