"""The report's nine graphs (REPORT.md 2.5-2.13) as SVG bodies. Each chart function takes build_report_data's dict
and a text measure and returns a list of Chart parts (empty in an empty state); svg.wrap makes the root element.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..jscompat import js_round
from ..mapsvg import pct
from ..model import REL
from ..textmeasure import Measure
from . import svg as S
from .data import KEEPS, MATCHED, closeness_mean, compared_fics
from .summary import Q, end_dot, plural, points, pos_text
from .tables import (empty_code, table_agreement, table_characters, table_closeness, table_coverage,
                     table_disagreement, table_fates, table_scores, table_themes, table_timing, theme_count)

TITLES = {
    1: 'How close each fanfic is to the original',
    2: 'Canon beats kept, changed and dropped',
    3: 'Canon beat by beat',
    4: "Where the canon's beats land",
    5: 'Similarity of the matched beats',
    6: 'Characters, fanfic by fanfic',
    7: 'Themes kept, dropped and added',
    8: 'How alike the fanfics are',
    9: 'Where the fanfics disagree most',
}
_SUBTITLES = {
    1: 'Overall similarity and its parts, from 0 to 100%. Longer bars are closer to the original.',
    2: ("Each bar splits the original's {beats} by what the fanfic does with them. The right column counts the beats "
        'each fanfic adds, on the same scale.'),
    3: 'One row per beat of the original, one column per fanfic. Bold rows are major beats; gray rows are small details.',
    4: ('Each dot is a fanfic beat matched to a canon beat. On the diagonal it happens at the same point in both '
        'stories; above it, later in the fanfic; below it, earlier.'),
    5: ("How closely each fanfic's version matches each canon beat, as the comparison judged it. A corner mark means "
        'the fanfic turns the beat around.'),
    6: "How well each character's traits and motives survive, from 0 to 100%.",
    7: 'The original\'s themes first, then themes only the fanfics have.',
    8: "Agreement: how similarly two fanfics treat the canon's beats, from 0 to 100%.",
    9: ('The canon beats the fanfics treat most differently, with what each one does. Bold rows are major beats; gray '
        'rows are small details.'),
}
REL_CLASS = {'same': 'k-same', 'altered': 'k-alt', 'inverted': 'k-inv'}
REL_T_CLASS = {'same': 'k-same-t', 'altered': 'k-alt-t', 'inverted': 'k-inv-t'}
CELL_PHRASE = {'same': 'keeps it the same', 'altered': 'alters it', 'inverted': 'turns it around',
               'omitted': 'drops it'}
EN = '\u2013'


def subtitle(d: dict, nn: int) -> str:
    return _SUBTITLES[nn].format(beats=plural(d['N'], 'beat'))


@dataclass(frozen=True)
class Chart:
    nn: int            # 1..9
    name: str          # 'scores', 'beat-fates', …
    cid: str
    part: int          # 1-based
    parts: int
    title: str         # part title: graph title plus the part suffix
    subtitle: str
    w: float
    h: float           # body height (without the standalone header)
    body: str          # the markup inside the root, after <defs> and the bg rect
    stitle: str = ''   # title fitted for the standalone header (svg.wrap)
    ssub: tuple[str, ...] = ()   # the subtitle wrapped to W - 32 for the standalone header (never cut)


Builder = Callable[[str, Any], tuple[str, float, float]]


def _parts(d: dict, nn: int, name: str, specs: list[tuple[str, Any]], build: Builder, tw: Measure) -> list[Chart]:
    """Charts from part specs (title suffix, data): assigns the cids, builds each body."""
    k = len(specs)
    sub = subtitle(d, nn)
    out = []
    for i, (suffix, spec) in enumerate(specs):
        cid = f'c{nn:02d}' if k == 1 else f'c{nn:02d}-{i + 1}'
        body, w, h = build(cid, spec)
        title = TITLES[nn] + suffix
        out.append(Chart(nn, name, cid, i + 1, k, title, sub, w, h, body,
                         S.fit(tw, S.clean(title), w - 32, 15, 800),
                         tuple(S.wrap_lines(tw, S.clean(sub), w - 32, 12, 400))))
    return out


def _chunks(xs: list, size: int) -> list[tuple[int, list]]:
    """(index of the first item, items) per chunk."""
    return [(i, xs[i:i + size]) for i in range(0, len(xs), size)] or [(0, [])]


def _range(a0: int, items: list, total: int, word: str) -> str:
    return f'{word} {a0 + 1}{EN}{a0 + len(items)} of {total}'


def _cw(cols: int) -> int:
    return 28 if cols <= 12 else 22 if cols <= 16 else 20


def _width(own: float, legend_end: float) -> float:
    return max(own, math.ceil(legend_end) + 16)


def _rel_legend(cid: str) -> list:
    return [('Same beat', S.sw_fill('k-same')), ('Altered', S.sw_fill('k-alt')), ('Inverted', S.sw_inverted(cid)),
            ('Dropped', S.sw_dropped(cid))]


def _numbers(fics: list[dict]) -> dict[str, int]:
    """Each fanfic's 1-based place in a graph's list (the prefix fit_labels uses when fitted labels would clash)."""
    return {F['id']: i + 1 for i, F in enumerate(fics)}


def _beat(F: dict, bid: str) -> dict:
    return next(b for b in F['beats'] if b['id'] == bid)


def _style(e: dict) -> tuple[int, str]:
    """Weight style of a canon beat title: (font weight, class)."""
    if e['major']:
        return 600, 'k-ink'
    if e['weight'] == 'detail':
        return 400, 'k-mut'
    return 400, 'k-ink'


def _beat_row_label(tw: Measure, e: dict, y: float, num_x: float, title_x: float, title_w: float) -> str:
    wt, cls = _style(e)
    out = S.t(num_x, y + 15, str(e['num']), 12, 600, 'k-mut', 'end')
    out += S.tfit(tw, title_x, y + 15, e['title'], title_w, 13, wt, cls)
    if e['major']:
        out += S.rect(4, y + 5, 3, 12, 'k-ink', 1.5)
    return out


def _rel_cell(cid: str, F: dict, e: dict, x: float, y: float, w: float, h: float, rx: float) -> str:
    """A relation cell of graphs 3 and 9 with its tooltip (1px gap each side, 2px above and below: a 22px row)."""
    r = F['rel'][e['id']]
    tip = f'Beat {e["num"]}, {e["title"]}: {Q(F["label"])} {CELL_PHRASE[r]}'
    if r in MATCHED:
        shape = S.rect(x, y, w, h, REL_CLASS[r], rx)
        if r == 'inverted':
            shape += S.inv_overlay(cid, shape)
        b = _beat(F, F['best'][e['id']])
        sim = F['sim'].get(e['id'])
        tip += f' (as {Q(b["title"])}, ' + (f'{pct(sim)} similar)' if sim is not None else 'no similarity score)')
    else:
        shape = S.dropped_rect(cid, x, y, w, h, rx)
        note = F['omit_note'].get(e['id'])
        if note:
            tip = end_dot(f'{tip}: {note}')
    return S.mark(tip, shape, (x, y, w, h), (x - 1, y - 2, w + 2, h + 4))


# ---------------------------------------------------------------- graph 1: scores

PANELS = (('Similarity', 'overall', 212, 'similarity'), ('Beats kept', 'retention', 320, 'beats kept'),
          ('Order', 'order', 428, 'order kept'), ('Motives', 'motives', 536, 'motives match'),
          ('Characters', 'chars', 644, 'characters match'), ('From canon', None, 752, 'beats from the canon'))


def _score_value(s: dict, key: str | None) -> float:
    return 1 - s['invention'] if key is None else s[key]


def chart_scores(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 1):
        return []
    tw = S.cached(tw)
    t_all = len(d['fics'])
    chunks = _chunks(d['fics'], 24)
    specs = [(f' ({_range(a, rows, t_all, "fanfics")})' if len(chunks) > 1 else '', rows) for a, rows in chunks]

    number = _numbers(d['fics'])

    def build(cid: str, rows: list) -> tuple[str, float, float]:
        out = [S.t(px, 16, head, 12, 600, 'k-mut') for head, _, px, _ in PANELS]
        names = S.fit_labels(tw, rows, 184, 13, 600, number)
        for i, F in enumerate(rows):
            y = 28 + 36 * i
            cy = y + 18
            if i:
                out.append(S.line(16, y, 864, y))
            # without a sub-line the label sits on the row's centre line, level with its meters
            out.append(S.t(16, cy - 2 if F['author'] else cy + 4, names[F['id']], 13, 600))
            if F['author']:
                out.append(S.tfit(tw, 16, cy + 13, f'by {F["author"]}', 184, 12, 400, 'k-mut'))
            if F['state'] != 'compared':
                out.append(S.t(212, cy + 4, F['state_label'], 13, 400, 'k-mut'))
                continue
            for head, key, px, mname in PANELS:
                v = _score_value(F['score'], key)
                inner = S.rect(px, cy - 5, 60, 10, 'k-trk', 5)
                if v > 0:
                    inner += S.rect(px, cy - 5, max(2, 60 * min(1, v)), 10, 'k-ink', 5)
                # the figure starts 4px after its own track (the next track is at least 7.5px away)
                inner += S.t(px + 64, cy + 4, pct(v), 13 if key == 'overall' else 12, 600, 'k-ink k-tick')
                out.append(S.mark(f'{F["label"]}: {mname} {pct(v)}', inner, (px, cy - 5, 100, 10)))
        return ''.join(out), 880, 28 + 36 * len(rows) + 8

    return _parts(d, 1, 'scores', specs, build, tw)


# ---------------------------------------------------------------- graph 2: beat fates

FATE_PHRASE = {'same': 'kept the same', 'altered': 'altered', 'inverted': 'inverted', 'omitted': 'dropped'}


def _dropped_path(cid: str, d: str) -> str:
    return f'<path class="k-om" d="{d}" fill="url(#{cid}-h)" stroke="{S.VARS_LIGHT["om"]}" stroke-width="1"/>'


def chart_fates(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 2):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    n, N = len(comp), d['N']
    R = max(1, max(F['score']['counts']['new'] for F in comp))
    s = min(452 / N, 572 / (N + R), 444 / R)
    xr = 212 + max(N * s, 128) + 40
    step = S.nice_step(lambda st: N / st <= 6 and st * s >= 28)
    step_r = S.nice_step(lambda st: R / st <= 4 and st * s >= 28)
    chunks = _chunks(comp, 24)
    specs = [(f' ({_range(a, rows, n, "fanfics")})' if len(chunks) > 1 else '', rows) for a, rows in chunks]

    def X(c: float) -> float:
        return 212 + s * c

    number = _numbers(comp)

    def build(cid: str, rows: list) -> tuple[str, float, float]:
        leg, lend = S.legend(_rel_legend(cid) + [('New in fic', S.sw_fill('k-new'))], tw)
        names = S.fit_labels(tw, rows, 184, 13, 600, number)
        bottom = 52 + 36 * len(rows)
        grid, ticks = [], []
        for t in range(0, N + 1, step):
            grid.append(S.line(X(t), 52, X(t), bottom))
            ticks.append(S.t(X(t), bottom + 14, str(t), 12, 400, 'k-mut k-tick', 'middle'))
        for t in range(0, R + 1, step_r):
            grid.append(S.line(xr + s * t, 52, xr + s * t, bottom))
            ticks.append(S.t(xr + s * t, bottom + 14, str(t), 12, 400, 'k-mut k-tick', 'middle'))
        out = grid + [leg, S.t(212, 44, f'Canon beats ({N})', 12, 600, 'k-mut'), S.t(xr, 44, 'New beats', 12, 600,
                                                                                    'k-mut')]
        for i, F in enumerate(rows):
            y = 52 + 36 * i
            out.append(S.t(16, y + 22, names[F['id']], 13, 600))
            c = F['score']['counts']
            segs = [(r, c[r]) for r in ('same', 'altered', 'inverted', 'omitted') if c[r] > 0]
            start = 0
            for k, (r, cnt) in enumerate(segs):
                last = k == len(segs) - 1
                x1 = X(start)
                w = max(1, X(start + cnt) - x1 - (0 if last else 2))
                if r == 'omitted':
                    shape = (_dropped_path(cid, S.bar_path(x1 + 0.5, y + 10.5, w - 1, 15, 3.5)) if last
                             else S.dropped_rect(cid, x1, y + 10, w, 16))
                    lcls = 'k-ink k-halo'
                else:
                    shape = (S.path(S.bar_path(x1, y + 10, w, 16, 4), REL_CLASS[r]) if last
                             else S.rect(x1, y + 10, w, 16, REL_CLASS[r]))
                    if r == 'inverted':
                        shape += S.inv_overlay(cid, shape)
                    lcls = REL_T_CLASS[r]
                label = str(cnt)
                if w >= S.width(tw, label, 12, 600) + 8:
                    shape += S.t(x1 + w / 2, y + 22, label, 12, 600, lcls, 'middle')
                tip = f'{F["label"]}: {cnt} of {plural(N, "canon beat")} {FATE_PHRASE[r]} ({pct(cnt / N)})'
                out.append(S.mark(tip, shape, (x1, y + 10, w, 16)))
                start += cnt
            nw, nf = c['new'], F['score']['nf']
            tip = f'{F["label"]}: {plural(nw, "new beat")}' + (
                f' ({pct(F["score"]["invention"])} of its {plural(nf, "beat")})' if nf else '')
            if nw > 0:
                inner = S.path(S.bar_path(xr, y + 10, nw * s, 16, 4), 'k-new')
                inner += S.t(xr + nw * s + 6, y + 22, str(nw), 12, 600, 'k-ink')
                out.append(S.mark(tip, inner, (xr, y + 10, nw * s, 16)))
            else:
                out.append(S.mark(tip, S.t(xr + 6, y + 22, '0', 12, 600, 'k-ink'), (xr, y + 10, 20, 16)))
        out += ticks
        return ''.join(out), _width(880, lend), bottom + 24

    return _parts(d, 2, 'beat-fates', specs, build, tw)


# ---------------------------------------------------------------- graph 3: canon coverage

def _col_groups(comp: list) -> list[tuple[int, list]]:
    return _chunks(comp, 20)


def chart_coverage(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 3):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    n, N = len(comp), d['N']
    groups = _col_groups(comp)
    rchunks = _chunks(d['canon'], 36)
    specs = []
    for ga, cols in groups:
        for ra, rows in rchunks:
            suffix = (f' ({_range(ra, rows, N, "beats")})' if len(rchunks) > 1 else '') + \
                     (f' ({_range(ga, cols, n, "fanfics")})' if len(groups) > 1 else '')
            specs.append((suffix, (cols, rows)))
    number = _numbers(comp)

    def build(cid: str, spec: tuple) -> tuple[str, float, float]:
        cols, rows = spec
        cw = _cw(len(cols))
        x0 = 280
        xk = x0 + cw * len(cols) + 8
        leg, lend = S.legend(_rel_legend(cid), tw)
        out = [leg]
        heads = S.fit_labels(tw, cols, 150, 12, 600, number)
        for j, F in enumerate(cols):
            out.append(S.rot_header(x0 + cw * j + cw / 2, 152, F['label'], tw, heads[F['id']]))
        out.append(S.rot_header(xk + 6, 152, 'Kept by', tw))
        for r, e in enumerate(rows):
            y = 156 + 22 * r
            out.append(_beat_row_label(tw, e, y, 40, 48, 224))
            for j, F in enumerate(cols):
                out.append(_rel_cell(cid, F, e, x0 + cw * j + 1, y + 2, cw - 2, 18, 3))
            k = sum(1 for F in cols if F['rel'][e['id']] in KEEPS)
            out.append(S.t(xk, y + 15, f'{k} of {len(cols)}', 12, 400, 'k-mut'))
        return ''.join(out), _width(max(480, x0 + cw * len(cols) + 104), lend), 156 + 22 * len(rows) + 8

    return _parts(d, 3, 'canon-coverage', specs, build, tw)


# ---------------------------------------------------------------- graph 4: timing and order

def _box(x: float, y: float, s: str, size: int, wt: int, anchor: str, tw: Measure) -> tuple[float, float, float, float]:
    w = S.width(tw, s, size, wt)
    x0 = x if anchor == 'start' else x - w if anchor == 'end' else x - w / 2
    return x0, x0 + w, y - 0.75 * size, y + 0.25 * size


def _overlap(a: tuple, b: tuple) -> bool:
    return min(a[1], b[1]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[2], b[2]) > 0.5


def _sat(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """True when two convex polygons overlap by more than 0.5px (separating axis test)."""
    for poly in (a, b):
        for i, p in enumerate(poly):
            q = poly[(i + 1) % len(poly)]
            ax, ay = q[1] - p[1], p[0] - q[0]
            ln = math.hypot(ax, ay) or 1
            ax, ay = ax / ln, ay / ln
            pa = [x * ax + y * ay for x, y in a]
            pb = [x * ax + y * ay for x, y in b]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= 0.5:
                return False
    return True


def _rect_poly(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


SAME_TIMING = 'same timing'


def _same_timing_spots() -> list[tuple[int, int]]:
    """Where the `same timing` label may go, (x %, y %) of its baseline start, in the order tried: 8 points above the
    diagonal, then 12 below, 14 above, 18 below, 20 above, 24 below; at each distance starting at x 62, 30, 14 and
    46 (above) or y 60, 28, 12 and 44 (below), wherever the label (26 points along each axis) stays in the plot."""
    out = []
    for above, below in ((8, 12), (14, 18), (20, 24)):
        out += [(x, x + above) for x in (62, 30, 14, 46) if x + above + 26 <= 100]
        out += [(y + below, y) for y in (60, 28, 12, 44) if y + below + 26 <= 100]
    return out


# the first spot that no mark or direct label covers wins; none free leaves the label out (2.8)
SAME_TIMING_SPOTS = tuple(_same_timing_spots())


def same_timing_quad(lx: float, ly: float, w: float) -> list[tuple[float, float]]:
    """The box of the `same timing` text (width w, 12px) rotated by -45° about its start (lx, ly), 2px margin."""
    c = math.sqrt(0.5)
    return [(lx + c * x + c * y, ly - c * x + c * y) for x, y in ((-2, -11), (w + 2, -11), (w + 2, 5), (-2, 5))]


def _timing_panel(cid: str, d: dict, F: dict, k: int, first: bool, title: str, tw: Measure) -> tuple[str, bool]:
    """One panel of graph 4 (markup, whether it has a direct label)."""
    px = 8 + 288 * (k % 3)
    py = 32 + 296 * (k // 3)

    def X(p: float) -> float:
        return px + 58 + 1.98 * p

    def Y(p: float) -> float:
        return py + 256 - 1.98 * p

    canon = {e['id']: e for e in d['canon']}
    M = [b for b in F['beats'] if b['kind'] == 'matched']
    new = [b for b in F['beats'] if b['kind'] == 'new']
    out = [S.t(px + 8, py + 14, title, 13, 600)]
    if M:
        drift = F['timing']['drift']
        off = f'On average {points(drift)} off' if len(M) > 1 else f'{points(drift)} off'
        out.append(S.tfit(tw, px + 8, py + 30, f'{off} \u00b7 {plural(len(F["moved"]), "beat")} out of order', 272,
                          12, 400, 'k-mut'))
    out.append(S.t(px + 52, py + 46, 'Dropped', 12, 400, 'k-mut', 'end'))

    # every mark of the panel, in drawing order: (centre, tooltip, shape, box with its ring)
    marks: list[tuple[tuple[float, float], str, str, tuple[float, float, float, float]]] = []
    for e in d['canon']:
        if F['rel'][e['id']] == 'omitted':
            cx = X(e['x'])
            marks.append(((cx, py + 42), f'Beat {e["num"]}, {Q(e["title"])}, at {pos_text(e["pos"])}: dropped',
                          S.dropped_mini(cx - 3, py + 39), (cx - 3, py + 39, cx + 3, py + 45)))
    n_dropped = len(marks)
    nx = px + 274
    for b in new:
        r = 6.5 if b['major'] else 5
        cy = Y(b['x'])
        marks.append(((nx, cy), f'{Q(b["title"])} at {pos_text(b["pos"])}: new in this fanfic',
                      S.diamond(nx, cy, r, 'k-new k-ring', ring=True),
                      (nx - r - 1, cy - r - 1, nx + r + 1, cy + r + 1)))
    n_marks_before_dots = len(marks)
    for b in sorted(M, key=lambda b: (b['is_best'], b['major'], b['num'])):
        e = canon[b['o']]
        cx, cy = X(e['x']), Y(b['x'])
        rel = b['rel'] if b['rel'] in REL_CLASS else 'same'
        if rel == 'inverted':
            k_ = 1.3 if b['major'] else 1
            shape = S.tri_down(cx, cy, k_, 'k-inv k-ring', ring=True)
            box = (cx - 5 * k_ - 1, cy - 4 * k_ - 1, cx + 5 * k_ + 1, cy + 5 * k_ + 1)
        else:
            r = 5.5 if b['major'] else 4
            shape = S.circle(cx, cy, r, f'{REL_CLASS[rel]} k-ring', ring=True)
            box = (cx - r - 1, cy - r - 1, cx + r + 1, cy + r + 1)
        a = abs(b['pos'] - e['pos'])
        shift = 'same point' if js_round(a) == 0 else f'{points(a)} ' + (
            'earlier' if b['pos'] < e['pos'] else 'later')
        tip = (f'{Q(b["title"])} at {pos_text(b["pos"])} matches beat {e["num"]}, {Q(e["title"])}, at '
               f'{pos_text(e["pos"])} ({REL[rel]["label"]}; {shift})')
        marks.append(((cx, cy), tip, shape, box))
    areas = S.hit_polygons([m[0] for m in marks])
    groups = [S.mark(tip, shape, area=area) for (_, tip, shape, _), area in zip(marks, areas)]

    # direct labels: the biggest shift and the top out-of-order beat
    labels = []
    big = F['timing']['biggest']
    if big is not None:
        b = _beat(F, big)
        if abs(b['shift']) >= 10:
            labels.append(b)
    if F['moved']:
        b = _beat(F, F['moved'][0]['beat'])
        if all(b is not x for x in labels):
            labels.append(b)
    placed = []
    for b in labels:
        cx, cy = X(canon[b['o']]['x']), Y(b['x'])
        s = str(b['num'])
        if cx > px + 230:
            x, anchor = cx - 8, 'end'
        else:
            x, anchor = cx + 8, 'start'
        box = _box(x, cy + 4, s, 12, 600, anchor, tw)
        if placed and _overlap(placed[0][1], box):
            continue
        placed.append((S.t(x, cy + 4, s, 12, 600, 'k-ink k-halo k-dl', None if anchor == 'start' else anchor), box))

    out += groups[:n_dropped]
    for v in (0, 50, 100):
        out.append(S.line(X(0), Y(v), X(100), Y(v)))
        out.append(S.line(X(v), Y(0), X(v), Y(100)))
    for v in (0, 50, 100):
        out.append(S.t(px + 52, Y(v) + 4, str(v), 12, 400, 'k-mut k-tick', 'end'))
    out.append(S.t(X(0), py + 272, '0', 12, 400, 'k-mut k-tick', 'middle'))
    out.append(S.t(X(50), py + 272, '50', 12, 400, 'k-mut k-tick', 'middle'))
    out.append(S.t(X(100), py + 272, '100', 12, 400, 'k-mut k-tick', 'end'))
    out.append(S.line(X(0), Y(0), X(100), Y(100), 'k-base'))
    if first:
        w = S.width(tw, SAME_TIMING, 12, 400)
        busy = [_rect_poly(*m[3]) for m in marks[n_dropped:]] + [_rect_poly(bx[0], bx[2], bx[1], bx[3])
                                                                  for _, bx in placed]
        for sx, sy in SAME_TIMING_SPOTS:
            lx, ly = X(sx), Y(sy)
            quad = same_timing_quad(lx, ly, w)
            if not any(_sat(quad, p) for p in busy):
                out.append(S.t(lx, ly, SAME_TIMING, 12, 400, 'k-mut k-halo',
                               extra=f' transform="rotate(-45 {S.n(lx)} {S.n(ly)})"'))
                break
    out.append(S.line(nx, Y(100), nx, Y(0)))
    out.append(S.t(nx, py + 272, 'New', 12, 400, 'k-mut', 'middle'))
    out += groups[n_dropped:n_marks_before_dots]
    out += groups[n_marks_before_dots:]
    out += [p[0] for p in placed]
    if not M and not new:
        out.append(S.t(X(50), Y(50) + 4, 'No beats to place', 12, 400, 'k-mut', 'middle'))
    return ''.join(out), bool(placed)


def chart_timing(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 4):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    chunks = _chunks(comp, 9)
    specs = [(f' ({_range(a, rows, len(comp), "fanfics")})' if len(chunks) > 1 else '', rows) for a, rows in chunks]
    number = _numbers(comp)

    def build(cid: str, rows: list) -> tuple[str, float, float]:
        names = S.fit_labels(tw, rows, 272, 13, 600, number)
        panels = [_timing_panel(cid, d, F, k, k == 0, names[F['id']], tw) for k, F in enumerate(rows)]
        items = [('Same beat', lambda x: S.circle(x + 6, 12, 4, 'k-same')),
                 ('Altered', lambda x: S.circle(x + 6, 12, 4, 'k-alt')),
                 ('Inverted', lambda x: S.tri_down(x + 6, 12, 1, 'k-inv')),
                 ('New in fic', lambda x: S.diamond(x + 6, 12, 6, 'k-new')),
                 ('Dropped', S.sw_dropped(cid)),
                 ('Bigger dots are major beats', None)]
        if any(lab for _, lab in panels):
            items.append((NUMBERS_NOTE, None))
        leg, lend = S.legend(items, tw)
        prow = (len(rows) + 2) // 3
        H = 32 + 296 * prow + 24
        out = [leg] + [m for m, _ in panels]
        out.append(S.t(16, H - 8, 'Across: position in the original. Up: position in the fanfic. Both in % of the '
                       'story.', 12, 400, 'k-mut'))
        return ''.join(out), _width(880, lend), H

    return _parts(d, 4, 'timing', specs, build, tw)


# the legend's key to graph 4's direct labels (shown when the part has one)
NUMBERS_NOTE = 'Numbers are canon beats'


# ---------------------------------------------------------------- graph 5: closeness

def _nos_swatch(x: float) -> str:
    return S.rect(x + 0.5, 6.5, 11, 11, 'k-nos', 1.5, ' stroke-width="1"') + S.rect(x + 3, 11.25, 6, 1.5, 'k-mut')


def chart_closeness(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 5):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    n, N = len(comp), d['N']
    bchunks = _chunks(d['canon'], 50)
    rchunks = _chunks(comp, 36)
    specs = []
    for ra, rows in rchunks:
        for ba, beats in bchunks:
            suffix = (f' ({_range(ba, beats, N, "beats")})' if len(bchunks) > 1 else '') + \
                     (f' ({_range(ra, rows, n, "fanfics")})' if len(rchunks) > 1 else '')
            specs.append((suffix, (rows, beats)))
    means = {F['id']: closeness_mean(F) for F in comp}
    number = _numbers(comp)

    def build(cid: str, spec: tuple) -> tuple[str, float, float]:
        rows, beats = spec
        nb = len(beats)
        cw = min(24, 600 / nb)
        x0 = 212
        xm = x0 + cw * nb + 8
        items = [(BL, S.sw_fill(f'k-q{i + 1}')) for i, BL in enumerate(S.BIN_LABELS)]
        items += [('Turned around', lambda x: S.rect(x, 6, 12, 12, 'k-q3', 2) + S.corner(x + 12, 6, 'k-q3t')),
                  ('Dropped', S.sw_dropped(cid)), ('No score', _nos_swatch), ('Ticks mark major beats', None)]
        leg, lend = S.legend(items, tw)
        out = [leg]
        wmax = S.width(tw, str(beats[-1]['num']), 12, 400) + 4
        every = 1 if cw >= wmax else 5 if 5 * cw >= wmax else 10
        for c, e in enumerate(beats):
            cx = x0 + cw * c + cw / 2
            if c == 0 or e['num'] % every == 0:
                out.append(S.t(cx, 44, str(e['num']), 12, 400, 'k-mut k-tick', 'middle'))
            if e['major']:
                out.append(S.rect(cx - 1, 48, 2, 6, 'k-ink'))
        out.append(S.t(xm, 44, 'Mean', 12, 600, 'k-mut'))
        names = S.fit_labels(tw, rows, 188, 13, 600, number)
        for i, F in enumerate(rows):
            y = 56 + 24 * i
            out.append(S.t(16, y + 16, names[F['id']], 13, 600))
            for c, e in enumerate(beats):
                x = x0 + cw * c + 1
                w = cw - 2
                cx = x0 + cw * c + cw / 2
                r = F['rel'][e['id']]
                head = f'{Q(F["label"])}, beat {e["num"]} {Q(e["title"])}: '
                if r not in MATCHED:
                    out.append(S.mark(head + 'dropped', S.dropped_rect(cid, x, y + 2, w, 20, 2), (x, y + 2, w, 20),
                                      (x - 1, y, cw, 24)))
                    continue
                v = F['sim'].get(e['id'])
                if v is None:
                    shape = S.rect(x + 0.5, y + 2.5, w - 1, 19, 'k-nos', 1.5, ' stroke-width="1"')
                    shape += S.rect(cx - 3, y + 11.25, 6, 1.5, 'k-mut')
                    if r == 'inverted':
                        shape += S.corner(x + w, y + 2, 'k-mut')
                    tip = head + f'no similarity score ({REL[r]["label"]})'
                else:
                    b = S.bin_of(v)
                    shape = S.rect(x, y + 2, w, 20, f'k-q{b}', 2)
                    if r == 'inverted':
                        shape += S.corner(x + w, y + 2, f'k-q{b}t')
                    tip = head + f'{pct(v)} similar ({REL[r]["label"]})'
                out.append(S.mark(tip, shape, (x, y + 2, w, 20), (x - 1, y, cw, 24)))
            mv = means[F['id']]
            out.append(S.t(xm, y + 16, pct(mv) if mv is not None else '\u2014', 12, 600, 'k-ink'))
        return ''.join(out), _width(880, lend), 56 + 24 * len(rows) + 8

    return _parts(d, 5, 'closeness', specs, build, tw)


# ---------------------------------------------------------------- graph 6: characters

def chart_characters(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 6):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    n, m = len(comp), len(d['chars'])
    groups = _chunks(comp, 6)
    cchunks = _chunks(list(range(m)), 14)
    specs = []
    for ga, cols in groups:
        for ci, (ca, idxs) in enumerate(cchunks):
            halves = ([_range(ga, cols, n, 'fanfics')] if len(groups) > 1 else []) + \
                     ([_range(ca, idxs, m, 'characters')] if len(cchunks) > 1 else [])
            suffix = f' ({", ".join(halves)})' if halves else ''
            specs.append((suffix, (cols, idxs, ci == len(cchunks) - 1)))
    number = _numbers(comp)

    def build(cid: str, spec: tuple) -> tuple[str, float, float]:
        cols, idxs, with_new = spec
        nrows = len(idxs) + (1 if with_new else 0)
        W = max(480, 176 + 116 * len(cols) + 8)
        leg, lend = S.legend([('Traits match', S.sw_fill('k-tr')), ('Motives match', S.sw_fill('k-mo')),
                              ('Absent', S.sw_dropped(cid))], tw)
        W = _width(W, lend)
        out = [leg]
        heads = S.fit_labels(tw, cols, 108, 12, 600, number)
        for j, F in enumerate(cols):
            out.append(S.t(176 + 116 * j + 4, 44, heads[F['id']], 12, 600))
        for r in range(nrows):
            y = 52 + 48 * r
            if r:
                out.append(S.line(16, y, W - 8, y))
            if r < len(idxs):
                c = d['chars'][idxs[r]]
                out.append(S.tfit(tw, 16, y + 20, c['name'], 152, 13, 600))
                if c['role']:
                    out.append(S.tfit(tw, 16, y + 36, c['role'], 152, 12, 400, 'k-mut'))
                for j, F in enumerate(cols):
                    out.append(_char_cell(cid, F, F['charrows'][idxs[r]], 176 + 116 * j, y, tw))
            else:
                out.append(S.t(16, y + 20, 'New characters', 13, 600, 'k-ink'))
                for j, F in enumerate(cols):
                    cx0 = 176 + 116 * j
                    names = [c['fname'] if c['fname'] is not None else 'unnamed' for c in F['newchars']]
                    k = len(names)
                    inner = S.t(cx0 + 4, y + 15, f'{k} new' if k else 'None', 12, 600, 'k-ink' if k else 'k-mut')
                    if k:
                        inner += S.tfit(tw, cx0 + 4, y + 32, ', '.join(names), 108, 12, 400, 'k-mut')
                    tip = f'New in {Q(F["label"])}: {", ".join(names) if names else "none"}'
                    out.append(f'<g class="k-m"><title>{S.text(tip)}</title>{S.hit(cx0, y + 2, 112, 44)}{inner}</g>')
        return ''.join(out), W, 52 + 48 * nrows + 8

    return _parts(d, 6, 'characters', specs, build, tw)


# A character cell (116 x 48): line 1 (status) at y + 15 may use the whole cell, 4px inset ('Changed · as Larry'
# measures 108.05); the traits and motives figures at y + 29 and y + 43, 14px apart, because Chromium's text box is
# [y - 11, y + 3] at 12px and 13px would overlap; each bar centred on its figure's x-height.
LINE1_W = 112


def _char_cell(cid: str, F: dict, r: dict, cx0: float, y: float, tw: Measure) -> str:
    pres = r['state'] == 'present'
    status = r['status_label']
    sw = S.width(tw, status, 12, 600)
    if sw > LINE1_W:
        status = S.fit(tw, S.clean(status), LINE1_W, 12, 600)
        sw = S.width(tw, status, 12, 600)
    inner = S.t(cx0 + 4, y + 15, status, 12, 600, 'k-ink' if pres else 'k-mut')
    if pres and r['renamed']:
        rest = S.fit(tw, S.clean(f' \u00b7 as {r["fname"]}'), LINE1_W - sw, 12, 400)
        if rest:
            inner += S.t(cx0 + 4 + sw, y + 15, rest, 12, 400, 'k-mut')
    tip = f'{r["name"]} in {Q(F["label"])}: {r["status_label"]}'
    if pres and r['renamed']:
        tip += f', as {r["fname"]}'
    if pres:
        inner += S.rect(cx0 + 4, y + 22, 64, 6, 'k-trk', 3)
        if r['traitSim'] > 0:
            inner += S.rect(cx0 + 4, y + 22, max(2, 64 * min(1, r['traitSim'])), 6, 'k-tr', 3)
        inner += S.t(cx0 + 108, y + 29, pct(r['traitSim']), 12, 400, 'k-ink', 'end')
        inner += S.rect(cx0 + 4, y + 36, 64, 6, 'k-trk', 3)
        if r['motiveSim'] > 0:
            inner += S.rect(cx0 + 4, y + 36, max(2, 64 * min(1, r['motiveSim'])), 6, 'k-mo', 3)
        inner += S.t(cx0 + 108, y + 43, pct(r['motiveSim']), 12, 400, 'k-ink', 'end')
        tip += f'. Traits {pct(r["traitSim"])}, motives {pct(r["motiveSim"])}'
    elif r['state'] == 'absent':
        inner += S.dropped_rect(cid, cx0 + 4, y + 24, 64, 12)
    for word, xs in (('Kept', r['kept']), ('Lost', r['lost']), ('Added', r['added'])):
        if xs:
            tip += f'. {word}: {", ".join(xs)}'
    if r['note']:
        tip += f'. {r["note"]}'
    return f'<g class="k-m"><title>{S.text(end_dot(tip))}</title>{S.hit(cx0, y + 2, 112, 44)}{inner}</g>'


# ---------------------------------------------------------------- graph 7: themes

THEME_PHRASE = {'kept': 'keeps it', 'dropped': 'drops it', 'added': 'adds it', 'unlisted': 'does not mention it'}


def chart_themes(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 7):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    n = len(comp)
    rows: list[tuple[str, Any]] = []
    for canon_group, label in ((True, 'From the original'), (False, 'Added by fanfics')):
        g = [t for t in d['themes'] if t['canon'] == canon_group]
        if g:
            rows.append(('group', label))
            rows += [('theme', t) for t in g]
    T = len(rows)
    groups = _col_groups(comp)
    rchunks = _chunks(rows, 36)
    specs = []
    for ga, cols in groups:
        for ra, rs in rchunks:
            suffix = (f' ({_range(ra, rs, T, "rows")})' if len(rchunks) > 1 else '') + \
                     (f' ({_range(ga, cols, n, "fanfics")})' if len(groups) > 1 else '')
            specs.append((suffix, (cols, rs)))
    number = _numbers(comp)

    def build(cid: str, spec: tuple) -> tuple[str, float, float]:
        cols, rs = spec
        cw = _cw(len(cols))
        x0 = 280
        xk = x0 + cw * len(cols) + 8
        leg, lend = S.legend([('Kept', S.sw_fill('k-same')), ('Dropped', S.sw_dropped(cid)),
                              ('Added', lambda x: S.diamond(x + 6, 12, 6, 'k-new')),
                              ('Not mentioned', lambda x: S.circle(x + 6, 12, 1.5, 'k-mut'))], tw)
        W = _width(max(480, x0 + cw * len(cols) + 104), lend)
        out = [leg]
        heads = S.fit_labels(tw, cols, 150, 12, 600, number)
        for j, F in enumerate(cols):
            out.append(S.rot_header(x0 + cw * j + cw / 2, 152, F['label'], tw, heads[F['id']]))
        out.append(S.rot_header(xk + 6, 152, 'How many', tw))
        fids = [F['id'] for F in cols]
        for r, (kind, v) in enumerate(rs):
            y = 156 + 22 * r
            if kind == 'group':
                out.append(S.t(16, y + 15, v, 12, 600, 'k-mut'))
                out.append(S.line(16, y + 21, W - 16, y + 21))
                continue
            out.append(S.tfit(tw, 24, y + 15, v['label'], 248, 13, 400))
            for j, F in enumerate(cols):
                cx = x0 + cw * j + cw / 2
                cell = v['cells'][F['id']]
                if cell == 'kept':
                    shape = S.rect(cx - 7, y + 4, 14, 14, 'k-same', 3)
                elif cell == 'dropped':
                    shape = S.dropped_rect(cid, cx - 7, y + 4, 14, 14, 3)
                elif cell == 'added':
                    shape = S.diamond(cx, y + 11, 7, 'k-new')
                else:
                    shape = S.circle(cx, y + 11, 1.5, 'k-mut')
                out.append(S.mark(f'{v["label"]}: {Q(F["label"])} {THEME_PHRASE[cell]}', shape,
                                  (cx - 7, y + 4, 14, 14), (cx - cw / 2, y, cw, 22)))
            k = theme_count(v, fids)
            out.append(S.t(xk, y + 15, f'{k} of {len(cols)} ' + ('keep' if v['canon'] else 'add'), 12, 400, 'k-mut'))
        return ''.join(out), W, 156 + 22 * len(rs) + 8

    return _parts(d, 7, 'themes', specs, build, tw)


# ---------------------------------------------------------------- graph 8: agreement

def chart_agreement(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 8):
        return []
    comp = compared_fics(d)
    n = len(comp)
    if n < 3:                       # two fanfics: the HTML shows a stat block instead (2.12)
        return []
    tw = S.cached(tw)
    pairs = {(pr['a'], pr['b']): pr for pr in d['pairs']}
    pairs.update({(pr['b'], pr['a']): pr for pr in d['pairs']})
    specs = []
    if n <= 20:
        specs.append(('', (comp[1:], comp[:-1], True, min(56, 560 // (n - 1)))))
    else:
        blocks = _chunks(comp, 20)
        for ai, (a0, ra) in enumerate(blocks):
            for bi, (b0, rb) in enumerate(blocks[:ai + 1]):
                suffix = f' (fanfics {a0 + 1}{EN}{a0 + len(ra)} against {b0 + 1}{EN}{b0 + len(rb)})'
                if ai == bi:
                    specs.append((suffix, (ra[1:], ra[:-1], True, 28)))
                else:
                    specs.append((suffix, (ra, rb, False, 28)))
    order = {F['id']: i for i, F in enumerate(comp)}
    number = _numbers(comp)
    N = d['N']

    def build(cid: str, spec: tuple) -> tuple[str, float, float]:
        rows, cols, tri, cs = spec
        x0, y0 = 212, 156
        leg, lend = S.legend([(BL, S.sw_fill(f'k-q{i + 1}')) for i, BL in enumerate(S.BIN_LABELS)], tw)
        out = [leg]
        heads = S.fit_labels(tw, cols, 150, 12, 600, number)
        names = S.fit_labels(tw, rows, 184, 13, 600, number)
        for j, F in enumerate(cols):
            out.append(S.rot_header(x0 + cs * j + cs / 2, 152, F['label'], tw, heads[F['id']]))
        for i, A in enumerate(rows):
            yc = y0 + cs * i
            out.append(S.t(16, yc + cs / 2 + 4, names[A['id']], 13, 600))
            for j, B in enumerate(cols):
                if tri and order[B['id']] >= order[A['id']]:
                    continue
                pr = pairs[(A['id'], B['id'])]
                b = S.bin_of(pr['agree'])
                x = x0 + cs * j + 1
                shape = S.rect(x, yc + 1, cs - 2, cs - 2, f'k-q{b}', 3)
                if cs >= 36:
                    shape += S.t(x0 + cs * j + cs / 2, yc + cs / 2 + 4, pct(pr['agree']), 12, 600, f'k-q{b}t',
                                 'middle')
                la, lb = (A, B) if pr['a'] == A['id'] else (B, A)
                tip = (f'{Q(la["label"])} and {Q(lb["label"])} agree on {pct(pr["agree"])} of the canon '
                       f'({pr["same"]} of {plural(N, "beat")} treated the same way)')
                out.append(S.mark(tip, shape, (x, yc + 1, cs - 2, cs - 2)))
        return ''.join(out), _width(max(480, x0 + cs * len(cols) + 104), lend), y0 + cs * len(rows) + 8

    return _parts(d, 8, 'agreement', specs, build, tw)


# ---------------------------------------------------------------- graph 9: disagreement

def chart_disagreement(d: dict, tw: Measure) -> list[Chart]:
    if empty_code(d, 9):
        return []
    tw = S.cached(tw)
    comp = compared_fics(d)
    n = len(comp)
    canon = {e['id']: e for e in d['canon']}
    shown = d['disagree'][:d['shown_disagree']]
    groups = _col_groups(comp)
    specs = [(f' ({_range(ga, cols, n, "fanfics")})' if len(groups) > 1 else '', cols) for ga, cols in groups]
    number = _numbers(comp)

    def build(cid: str, cols: list) -> tuple[str, float, float]:
        cw = _cw(len(cols))
        x0 = 376
        leg, lend = S.legend(_rel_legend(cid), tw)
        out = [leg, S.t(228, 148, 'Disagreement', 12, 600, 'k-mut')]
        heads = S.fit_labels(tw, cols, 150, 12, 600, number)
        for j, F in enumerate(cols):
            out.append(S.rot_header(x0 + cw * j + cw / 2, 152, F['label'], tw, heads[F['id']]))
        for r, x in enumerate(shown):
            y = 156 + 22 * r
            e = canon[x['id']]
            out.append(_beat_row_label(tw, e, y, 36, 44, 172))
            bw = max(1, 100 * x['d'])
            inner = S.path(S.bar_path(228, y + 5, bw, 12, 4), 'k-ink')
            inner += S.t(228 + bw + 6, y + 15, pct(x['d']), 12, 600, 'k-ink')
            out.append(S.mark(f'Beat {e["num"]}, {e["title"]}: disagreement {pct(x["d"])}', inner,
                              (228, y + 5, bw, 12)))
            for j, F in enumerate(cols):
                out.append(_rel_cell(cid, F, e, x0 + cw * j + 1, y + 2, cw - 2, 18, 3))
        return ''.join(out), _width(max(480, x0 + cw * len(cols) + 104), lend), 156 + 22 * len(shown) + 8

    return _parts(d, 9, 'disagreement', specs, build, tw)


# (NN, name, chart function, table function), in graph order
CHARTS = (
    (1, 'scores', chart_scores, table_scores),
    (2, 'beat-fates', chart_fates, table_fates),
    (3, 'canon-coverage', chart_coverage, table_coverage),
    (4, 'timing', chart_timing, table_timing),
    (5, 'closeness', chart_closeness, table_closeness),
    (6, 'characters', chart_characters, table_characters),
    (7, 'themes', chart_themes, table_themes),
    (8, 'agreement', chart_agreement, table_agreement),
    (9, 'disagreement', chart_disagreement, table_disagreement),
)
