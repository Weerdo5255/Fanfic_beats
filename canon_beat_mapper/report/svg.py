"""SVG building blocks of the report's graphs (REPORT.md 2.3 and 2.4): colours, numbers, text, marks, legends and
the root element. Every coloured element carries a `k-*` class and its light colour as a presentation attribute, so
the CSS (light, dark, print) recolours it and a viewer without CSS shows the light version.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable
from typing import Any

from ..jscompat import esc, from_js, js_str, js_trim_end, js_truthy, to_js, u16len
from ..mapsvg import FONT
from ..textmeasure import DEFAULT_MEASURE, Measure

# ---------------------------------------------------------------- colours (2.3)

VARS_LIGHT = {
    'bg': '#ffffff', 'ink': '#121418', 'mut': '#5a606a', 'line': '#e4e6ea', 'rail': '#b9bec6',
    'same': '#1f6fd1', 'alt': '#c98500', 'inv': '#d42a5b', 'om': '#9aa0a8',
    'q1': '#84b9f3', 'q2': '#519ced', 'q3': '#2370cd', 'q4': '#1757ac', 'q5': '#0e3d7e',
    'tr': '#519ced', 'mo': '#1757ac',
    'same-t': '#ffffff', 'alt-t': '#ffffff', 'inv-t': '#ffffff',
    'q1t': '#121418', 'q2t': '#ffffff', 'q3t': '#ffffff', 'q4t': '#ffffff', 'q5t': '#ffffff',
}
VARS_DARK = {
    'bg': '#14161c', 'ink': '#eceef2', 'mut': '#a3a9b3', 'line': '#2b2f38', 'rail': '#4a505b',
    'same': '#3d8ff0', 'alt': '#c48a0e', 'inv': '#ea5a86', 'om': '#6b717a',
    'q1': '#1757ac', 'q2': '#2370cd', 'q3': '#338ced', 'q4': '#6aabf1', 'q5': '#b6d5f8',
    'tr': '#1b64be', 'mo': '#519ced',
    'same-t': '#ffffff', 'alt-t': '#ffffff', 'inv-t': '#ffffff',
    'q1t': '#ffffff', 'q2t': '#ffffff', 'q3t': '#ffffff', 'q4t': '#121418', 'q5t': '#121418',
}
TEXTURE_INK = '#7a1834'

# class -> {property: CSS variable (or a fixed colour)}
_CLASS_PROPS: dict[str, dict[str, str]] = {
    'k-bg': {'fill': 'bg'}, 'k-ink': {'fill': 'ink'}, 'k-mut': {'fill': 'mut'}, 'k-new': {'fill': 'ink'},
    'k-grid': {'stroke': 'line'}, 'k-base': {'stroke': 'rail'},
    'k-same': {'fill': 'same'}, 'k-alt': {'fill': 'alt'}, 'k-inv': {'fill': 'inv'},
    'k-om': {'stroke': 'om'}, 'k-hb': {'fill': 'bg'}, 'k-hl': {'stroke': 'om'}, 'k-il': {'stroke': TEXTURE_INK},
    **{f'k-q{i}': {'fill': f'q{i}'} for i in range(1, 6)},
    **{f'k-q{i}t': {'fill': f'q{i}t'} for i in range(1, 6)},
    'k-same-t': {'fill': 'same-t'}, 'k-alt-t': {'fill': 'alt-t'}, 'k-inv-t': {'fill': 'inv-t'},
    'k-tr': {'fill': 'tr'}, 'k-mo': {'fill': 'mo'}, 'k-trk': {'fill': 'line'},
    'k-nos': {'fill': 'bg', 'stroke': 'rail'}, 'k-ring': {'stroke': 'bg'}, 'k-halo': {'stroke': 'bg'},
}


def _resolve(table: dict[str, str]) -> dict[str, dict[str, str]]:
    return {cls: {prop: (v if v.startswith('#') else table[v]) for prop, v in props.items()}
            for cls, props in _CLASS_PROPS.items()}


LIGHT = _resolve(VARS_LIGHT)
DARK = _resolve(VARS_DARK)


def _css_vars(table: dict[str, str]) -> str:
    return ';'.join(f'--{k}:{v}' for k, v in table.items())


def _class_rules() -> str:
    out = []
    for cls, props in _CLASS_PROPS.items():
        body = ';'.join(f'{prop}:{v if v.startswith("#") else f"var(--{v})"}' for prop, v in props.items())
        if cls == 'k-halo':
            body += ';stroke-width:4px;paint-order:stroke;stroke-linejoin:round'
        out.append(f'.{cls}{{{body}}}')
    return ''.join(out)


CHART_CSS = (_class_rules() + '.k-tick{font-variant-numeric:tabular-nums}.k-m:hover>:not(title){opacity:.8}'
             '@media print{.k-ti{display:inline}}'
             '@media (forced-colors:active){.k-chart{forced-color-adjust:none}.k-ti{display:inline}}')
LIGHT_VARS_CSS = _css_vars(VARS_LIGHT)
DARK_VARS_CSS = _css_vars(VARS_DARK)
STANDALONE_CSS = (f':root{{{LIGHT_VARS_CSS}}}@media (prefers-color-scheme:dark){{:root{{{DARK_VARS_CSS}}}}}'
                  + CHART_CSS)

# ---------------------------------------------------------------- numbers and text

_XML_BAD = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')
ALLOWED_TYPE = ((12, 400), (12, 600), (13, 400), (13, 600), (15, 600), (15, 800))
WIDTH_FACTOR = 1.1


def n(x: Any) -> str:
    """A number for an attribute: rounded to 2 places, '0' for zero, no '.0' on whole numbers. Never NaN or inf."""
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return '0'
    r = round(x, 2)
    if r == 0:
        return '0'
    if r == int(r):
        return str(int(r))
    return repr(float(r))


def clean(s: Any) -> str:
    """XML-invalid characters become U+FFFD."""
    s = s if isinstance(s, str) else js_str(s)
    return _XML_BAD.sub('\ufffd', s)


def text(s: Any) -> str:
    """Text content or an attribute value: cleaned, then escaped."""
    return esc(clean(s))


# a run of regional indicators, then what a cut in UTF-16 units can leave dangling (a lone surrogate or the U+FFFD
# that mapsvg.export_svg writes for one, a zero width joiner), right before a '…'
_HALF_BEFORE_ELLIPSIS = re.compile('(\\s*)([\U0001F1E6-\U0001F1FF]*)([\ud800-\udfff\ufffd\u200d]*)\u2026')


def _mend(m: re.Match) -> str:
    ws, ri, junk = m.group(1), m.group(2), m.group(3)
    if not junk and len(ri) % 2 == 0:
        return m.group(0)
    ri = ri[:len(ri) - len(ri) % 2]               # an odd run ends in the first half of a flag
    return (ws + ri if ri else '') + '\u2026'


def mend_cuts(s: str) -> str:
    """s with every half character that a cut in UTF-16 units (textmeasure.fit_text, the timeline map's fitting) left
    right before a '…' removed: a lone surrogate or the U+FFFD written for one, a dangling zero width joiner, the
    unpaired regional indicator that ends a run, and then the whitespace before the '…' (2.14). Text without such a
    cut is unchanged."""
    return _HALF_BEFORE_ELLIPSIS.sub(_mend, s)


class CachedMeasure:
    """A measure that remembers each (text, size, weight) width within one export."""

    def __init__(self, tw: Measure) -> None:
        self.tw = tw
        self.memo: dict[tuple[str, float, int], float] = {}

    def __call__(self, s: str, size: float = 13, wt: int = 600) -> float:
        k = (s, size, wt)
        v = self.memo.get(k)
        if v is None:
            v = self.memo[k] = self.tw(s, size, wt)
        return v


def cached(tw: Measure | None) -> Measure:
    tw = tw or DEFAULT_MEASURE
    return tw if isinstance(tw, CachedMeasure) else CachedMeasure(tw)


def width(tw: Measure, s: str, size: float, wt: int) -> float:
    """The width a text gets in the report: the table width times 1.1 (Arial and its twins measure within 8%)."""
    return tw(s, size, wt) * WIDTH_FACTOR


def _joins_previous(ch: str) -> bool:
    """True when no character boundary may come right before ch: combining and spacing marks, the zero width joiner,
    variation selectors, emoji skin tones, tag characters and the keycap mark."""
    o = ord(ch)
    return (o == 0x200D or 0xFE00 <= o <= 0xFE0F or 0xE0100 <= o <= 0xE01EF or 0x1F3FB <= o <= 0x1F3FF
            or 0xE0020 <= o <= 0xE007F or o == 0x20E3 or unicodedata.category(ch) in ('Mn', 'Me', 'Mc'))


def cut_points(s: str) -> list[int]:
    """The indexes (in code points, 0 and len(s) included) where s may be cut without splitting a character as the
    reader sees it: never inside a surrogate pair (s holds code points), before a joining mark (_joins_previous),
    right after a zero width joiner, or between the two regional indicators of a flag (paired from the start of
    each run)."""
    out = [0]
    ri = 0                                     # regional indicators right before index i
    for i in range(1, len(s)):
        prev, ch = s[i - 1], s[i]
        ri = ri + 1 if 0x1F1E6 <= ord(prev) <= 0x1F1FF else 0
        if _joins_previous(ch) or prev == '\u200d':
            continue
        if 0x1F1E6 <= ord(ch) <= 0x1F1FF and ri % 2:
            continue
        out.append(i)
    if s:
        out.append(len(s))
    return out


def fit(tw: Measure, s: str, max_w: float, size: float, wt: int) -> str:
    """s, or its longest prefix plus '…' that fits in max_w px (by width()); '' when nothing fits (2.3). As the
    page's fitText (trailing whitespace removed before the '…'; '' when one UTF-16 unit or less would remain), but
    the cut falls only on a character boundary (cut_points), so an emoji, a flag or a letter with its accent is
    never split."""
    if not isinstance(s, str):
        s = js_str(s) if js_truthy(s) else ''
    mx = max_w / WIDTH_FACTOR
    if tw(s, size, wt) <= mx:
        return s
    s = from_js(s)                             # surrogate pairs as code points
    cuts = cut_points(s)[:-1]
    lo, hi = 0, len(cuts) - 1
    while lo < hi:
        mid = (lo + hi + 1) >> 1
        if tw(s[:cuts[mid]] + '\u2026', size, wt) <= mx:
            lo = mid
        else:
            hi = mid - 1
    head = s[:cuts[lo]] if cuts else ''
    return from_js(js_trim_end(to_js(head))) + '\u2026' if u16len(head) > 1 else ''


def label_suffix(F: dict) -> str:
    """The part of a fanfic label that tells it apart from an equal title (2.1): ' (by {author})', ' ({k})' or ''."""
    label, title = F['label'], F['title']
    return label[len(title):] if label != title and label.startswith(title) else ''


def fit_label(tw: Measure, F: dict, max_w: float, size: float, wt: int) -> str:
    """A fanfic label fitted to max_w keeping its suffix (2.4): the title is shortened and ' (by …)' or ' (2)' stays
    whole, as long as at least one letter and the '…' fit beside it; otherwise the label is fitted as one text."""
    label = clean(F['label'])
    suffix = clean(label_suffix(F))
    if width(tw, label, size, wt) <= max_w or not suffix:
        return fit(tw, label, max_w, size, wt)
    head = fit(tw, clean(F['title']), max_w - width(tw, suffix, size, wt), size, wt)
    return head + suffix if head else fit(tw, label, max_w, size, wt)


def fit_labels(tw: Measure, fics: list[dict], max_w: float, size: float, wt: int,
               number: dict[str, int] | None = None) -> dict[str, str]:
    """fit_label for each fanfic of one chart part, by fanfic id. Two different fanfics never show the same text:
    when fitting makes two equal, each of them gets its place in the graph's list (`number`, 1-based; default the
    order of `fics`) in front, `{k}. `, and is fitted again into what is left (2.4)."""
    number = number or {F['id']: i + 1 for i, F in enumerate(fics)}
    out = {F['id']: fit_label(tw, F, max_w, size, wt) for F in fics}
    seen: dict[str, list[str]] = {}
    for F in fics:
        seen.setdefault(out[F['id']], []).append(F['id'])
    byid = {F['id']: F for F in fics}
    for ids in seen.values():
        if len(ids) < 2:
            continue
        for fid in ids:
            pre = f'{number[fid]}. '
            out[fid] = pre + fit_label(tw, byid[fid], max_w - width(tw, pre, size, wt), size, wt)
    return out


def wrap_lines(tw: Measure, s: str, max_w: float, size: float, wt: int) -> list[str]:
    """s broken at spaces into lines that each fit max_w (by width()); a single word wider than max_w is fitted."""
    lines: list[str] = []
    cur = ''
    for word in s.split(' '):
        nxt = f'{cur} {word}' if cur else word
        if not cur or width(tw, nxt, size, wt) <= max_w:
            cur = nxt
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return [ln if width(tw, ln, size, wt) <= max_w else fit(tw, ln, max_w, size, wt) for ln in lines]


def _attrs(cls: str) -> str:
    """The presentation attributes of a class list, light values."""
    out = []
    for c in cls.split():
        for prop, v in LIGHT.get(c, {}).items():
            out.append(f' {prop}="{v}"')
        if c == 'k-halo':
            out.append(' stroke-width="4" paint-order="stroke" stroke-linejoin="round"')
    return ''.join(out)


def t(x: float, y: float, s: str, size: int, wt: int, cls: str = 'k-ink', anchor: str | None = None,
      extra: str = '') -> str:
    """A <text>; `s` is plain text (cleaned and escaped here)."""
    a = f' text-anchor="{anchor}"' if anchor else ''
    return (f'<text class="{cls}" x="{n(x)}" y="{n(y)}" font-size="{size}" font-weight="{wt}"{a}{extra}'
            f'{_attrs(cls)}>{text(s)}</text>')


def tfit(tw: Measure, x: float, y: float, s: str, max_w: float, size: int, wt: int, cls: str = 'k-ink',
         anchor: str | None = None) -> str:
    """A <text> fitted to max_w: clean, fit, then escape."""
    return t(x, y, fit(tw, clean(s), max_w, size, wt), size, wt, cls, anchor)


def rect(x: float, y: float, w: float, h: float, cls: str, rx: float = 0, extra: str = '') -> str:
    r = f' rx="{n(min(rx, w / 2, h / 2))}"' if rx else ''
    return (f'<rect class="{cls}" x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}"{r}{extra}'
            f'{_attrs(cls)}/>')


def line(x1: float, y1: float, x2: float, y2: float, cls: str = 'k-grid') -> str:
    return (f'<line class="{cls}" x1="{n(x1)}" y1="{n(y1)}" x2="{n(x2)}" y2="{n(y2)}"{_attrs(cls)} '
            f'stroke-width="1"/>')


def circle(cx: float, cy: float, r: float, cls: str, ring: bool = False) -> str:
    rg = ' stroke-width="2"' if ring else ''
    return f'<circle class="{cls}" cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}"{_attrs(cls)}{rg}/>'


def path(d: str, cls: str, ring: bool = False) -> str:
    rg = ' stroke-width="2"' if ring else ''
    return f'<path class="{cls}" d="{d}"{_attrs(cls)}{rg}/>'


def hit(x: float, y: float, w: float, h: float) -> str:
    """An invisible hit area around a mark: a circle r 12 around a mark smaller than 24px both ways, else the mark's
    box padded to at least 24x24."""
    if w < 24 and h < 24:
        return f'<circle cx="{n(x + w / 2)}" cy="{n(y + h / 2)}" r="12" fill="#000" fill-opacity="0"/>'
    if w < 24:
        x, w = x - (24 - w) / 2, 24
    if h < 24:
        y, h = y - (24 - h) / 2, 24
    return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" fill="#000" fill-opacity="0"/>'


def mark(title: str, inner: str, box: tuple[float, float, float, float] | None = None,
         cell: tuple[float, float, float, float] | None = None, area: str | None = None) -> str:
    """A data mark with its tooltip; `box` (x, y, w, h) adds a hit area when the mark is under 24px either way.
    A mark in a grid passes its `cell` (the mark plus its share of the gaps): the hit area is then that cell, so
    it never reaches into a neighbour, whose later hit area would otherwise steal the pointer and show the wrong
    tooltip. A scattered mark passes its own hit `area` markup (hit_polygon), or '' for none."""
    h = ''
    if area is not None:
        h = area
    elif box and (box[2] < 24 or box[3] < 24):
        h = (f'<rect x="{n(cell[0])}" y="{n(cell[1])}" width="{n(cell[2])}" height="{n(cell[3])}" '
             'fill="#000" fill-opacity="0"/>') if cell else hit(*box)
    return f'<g class="k-m"><title>{text(title)}</title>{h}{inner}</g>'


# ---------------------------------------------------------------- marks

def patterns(cid: str) -> str:
    """The dropped hatch (45°) and the inverted texture (135°) of one chart root."""
    return (f'<pattern id="{cid}-h" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<rect class="k-hb" width="6" height="6" fill="{VARS_LIGHT["bg"]}"/><line class="k-hl" x1="0" y1="0" '
            f'x2="0" y2="6" stroke="{VARS_LIGHT["om"]}" stroke-width="2"/></pattern>'
            f'<pattern id="{cid}-i" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">'
            f'<line class="k-il" x1="0" y1="0" x2="0" y2="6" stroke="{TEXTURE_INK}" stroke-width="2"/></pattern>')


def dropped_rect(cid: str, x: float, y: float, w: float, h: float, rx: float = 0) -> str:
    """A dropped mark: the hatch with a 1px outline, inset by 0.5px so the outline stays inside the cell."""
    w2, h2 = max(0.0, w - 1), max(0.0, h - 1)
    r = f' rx="{n(min(max(0, rx - 0.5), w2 / 2, h2 / 2))}"' if rx else ''
    return (f'<rect class="k-om" x="{n(x + 0.5)}" y="{n(y + 0.5)}" width="{n(w2)}" height="{n(h2)}"{r} '
            f'fill="url(#{cid}-h)" stroke="{VARS_LIGHT["om"]}" stroke-width="1"/>')


_ATTR = re.compile(r'\s(class|fill|stroke|stroke-width)="[^"]*"')


def inv_overlay(cid: str, shape: str) -> str:
    """The hidden texture overlay with the same geometry as an inverted fill (a <rect> or <path>)."""
    m = re.match(r'<(rect|path)\b(.*?)/>\Z', shape)
    if not m:
        raise ValueError('inv_overlay needs one <rect> or <path>')
    geo = _ATTR.sub('', m.group(2))
    return f'<{m.group(1)} class="k-ti" display="none"{geo} fill="url(#{cid}-i)"/>'


def diamond(cx: float, cy: float, r: float, cls: str, ring: bool = False) -> str:
    d = f'M{n(cx)},{n(cy - r)} L{n(cx + r)},{n(cy)} L{n(cx)},{n(cy + r)} L{n(cx - r)},{n(cy)} Z'
    return path(d, cls, ring)


def tri_down(cx: float, cy: float, k: float, cls: str, ring: bool = False) -> str:
    d = (f'M{n(cx - 5 * k)},{n(cy - 4 * k)} L{n(cx + 5 * k)},{n(cy - 4 * k)} L{n(cx)},{n(cy + 5 * k)} Z')
    return path(d, cls, ring)


def bar_path(x: float, y: float, w: float, h: float, r: float) -> str:
    """The `d` of a bar square at its left and rounded at its right end (radius clamped to half the bar)."""
    r = min(r, w / 2, h / 2)
    if r <= 0:
        return f'M{n(x)},{n(y)} H{n(x + w)} V{n(y + h)} H{n(x)} Z'
    return (f'M{n(x)},{n(y)} H{n(x + w - r)} A{n(r)},{n(r)} 0 0 1 {n(x + w)},{n(y + r)} V{n(y + h - r)} '
            f'A{n(r)},{n(r)} 0 0 1 {n(x + w - r)},{n(y + h)} H{n(x)} Z')


def dropped_mini(x: float, y: float) -> str:
    """A small dropped mark (graph 4's 6x6 strip): the 1px outline, inset 0.5px, and one hatch line corner to corner
    (lower left to upper right, the hatch's direction), the same at every x. A 6px pattern tile would show a
    different piece of the hatch in each so small a square, often none."""
    return (f'<path class="k-om" d="M{n(x + 0.5)},{n(y + 0.5)}h5v5h-5zm0,5l5-5" fill="none" '
            f'stroke="{VARS_LIGHT["om"]}" stroke-width="1"/>')


# an octagon around a circle of radius 12 (its corners at 12 / cos(22.5°)), so a hit area is at least 24px across
_SIDES = 8
_POLY_R = 12 / math.cos(math.pi / _SIDES)
_POLY = [(math.cos(2 * math.pi * k / _SIDES) * _POLY_R, math.sin(2 * math.pi * k / _SIDES) * _POLY_R)
         for k in range(_SIDES)]


def _tenths(v: int) -> str:
    """A number given in tenths, written short: 12.3, -4, 0.5."""
    sign = '-' if v < 0 else ''
    a, b = divmod(abs(v), 10)
    return f'{sign}{a}' + (f'.{b}' if b else '')


def _poly_d(poly: list[tuple[float, float]]) -> str:
    """The `d` of a closed polygon, short: the first corner absolute, then relative steps, to 0.1px (hit areas only;
    a big project has thousands of them)."""
    pts = [(round(x * 10), round(y * 10)) for x, y in poly]
    out = f'M{_tenths(pts[0][0])},{_tenths(pts[0][1])}l'
    prev = pts[0]
    first = True
    for x, y in pts[1:]:
        dx, dy = x - prev[0], y - prev[1]
        if not dx and not dy:
            continue
        sx, sy = _tenths(dx), _tenths(dy)
        out += ('' if first or sx.startswith('-') else ' ') + sx + ('' if sy.startswith('-') else ',') + sy
        first = False
        prev = (x, y)
    return out + 'z'


def _clip(poly: list[tuple[float, float]], a: float, b: float, c: float) -> list[tuple[float, float]]:
    """The part of a convex polygon where a x + b y <= c (Sutherland-Hodgman, one edge)."""
    out = []
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        fp, fq = a * p[0] + b * p[1] - c, a * q[0] + b * q[1] - c
        if fp <= 0:
            out.append(p)
        if (fp < 0 < fq) or (fq < 0 < fp):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def hit_polygons(centres: list[tuple[float, float]]) -> list[str]:
    """Nearest-mark hit areas for scattered marks under 24px, in drawing order: each mark gets the octagon around its
    centre cut down to the points nearer to it than to any other centre (a Voronoi cell clipped to about r 12), as a
    transparent <path>; a mark with no other centre within 26px keeps the plain circle r 12. So the pointer always
    shows the nearest mark's tooltip, and no hit area covers another mark's centre. Of two marks at the same centre
    the one drawn later keeps the spot and the earlier gets '' (no area)."""
    out = []
    for i, (cx, cy) in enumerate(centres):
        poly = [(cx + dx, cy + dy) for dx, dy in _POLY]
        clipped = False
        for j, (ox, oy) in enumerate(centres):
            if j == i:
                continue
            dx, dy = ox - cx, oy - cy
            dd = dx * dx + dy * dy
            if dd > 4 * _POLY_R * _POLY_R:
                continue
            if dd < 1e-12:
                if j > i:
                    poly = []
                    break
                continue
            # keep the points p with (p - mid) . (o - c) <= 0
            poly = _clip(poly, dx, dy, dx * (cx + ox) / 2 + dy * (cy + oy) / 2)
            clipped = True
            if not poly:
                break
        if len(poly) < 3:
            out.append('')
        elif not clipped:
            out.append(f'<circle cx="{n(cx)}" cy="{n(cy)}" r="12" fill="#000" fill-opacity="0"/>')
        else:
            out.append(f'<path d="{_poly_d(poly)}" fill="#000" fill-opacity="0"/>')
    return out


def corner(x2: float, y1: float, cls: str) -> str:
    """Graph 5's corner mark in the top right corner of a cell (follows its 2px rounded corner)."""
    return path(f'M{n(x2 - 7)},{n(y1)} H{n(x2 - 2)} A2,2 0 0 1 {n(x2)},{n(y1 + 2)} V{n(y1 + 7)} Z', cls)


def rot_header(cx: float, hb: float, label: str, tw: Measure, fitted: str | None = None) -> str:
    """A column header rotated by -45°, fitted to 150px (`fitted`: a text already fitted, such as fit_labels gives)."""
    s = fitted if fitted is not None else fit(tw, clean(label), 150, 12, 600)
    return (f'<text class="k-ink" font-size="12" font-weight="600" transform="translate({n(cx + 4)},{n(hb - 6)}) '
            f'rotate(-45)"{_attrs("k-ink")}>{esc(s)}</text>')


def nice_step(ok: Callable[[int], bool]) -> int:
    """The first of 1, 2, 5, 10, 20, 50, … for which ok(step) holds."""
    k = 1
    while True:
        for m in (1, 2, 5):
            if ok(m * k):
                return m * k
        k *= 10


def bin_of(r: float) -> int:
    """The bin (1-5) of a ratio: the bin of the percentage that is printed."""
    from ..jscompat import js_round
    return min(4, int(js_round(r * 100)) // 20) + 1


BIN_LABELS = ('0\u201319%', '20\u201339%', '40\u201359%', '60\u201379%', '80\u2013100%')


# ---------------------------------------------------------------- legend

def sw_fill(cls: str) -> Callable[[float], str]:
    return lambda x: rect(x, 6, 12, 12, cls, 2)


def sw_inverted(cid: str) -> Callable[[float], str]:
    def draw(x: float) -> str:
        r = rect(x, 6, 12, 12, 'k-inv', 2)
        return r + inv_overlay(cid, r)
    return draw


def sw_dropped(cid: str) -> Callable[[float], str]:
    return lambda x: dropped_rect(cid, x, 6, 12, 12, 2)


def legend(items: list[tuple[str, Callable[[float], str] | None]], tw: Measure) -> tuple[str, float]:
    """A legend row at the top of a body: items (label, swatch drawer) or (text, None). Returns (markup, right end)."""
    x = 16.0
    out = []
    end = x
    for label, draw in items:
        if draw is None:
            out.append(t(x, 16, label, 12, 400, 'k-mut'))
            end = x + width(tw, label, 12, 400)
        else:
            out.append(draw(x))
            out.append(t(x + 18, 16, label, 12, 400, 'k-mut'))
            end = x + 18 + width(tw, label, 12, 400)
        x = end + 16
    return ''.join(out), end


# ---------------------------------------------------------------- root

HEADER_LINE = 16      # line pitch of a standalone header's subtitle


def header_lines(chart: Any) -> tuple[str, ...]:
    """The subtitle lines of a standalone header: the chart's own (charts.py fits them with the report's measure),
    else the subtitle wrapped to W - 32 at 12/400 with DEFAULT_MEASURE."""
    return tuple(getattr(chart, 'ssub', ()) or ()) or tuple(
        wrap_lines(DEFAULT_MEASURE, clean(chart.subtitle), chart.w - 32, 12, 400))


def header_height(chart: Any) -> float:
    """The standalone header: 56px with a one-line subtitle, 16px more per further line (2.4)."""
    return 56 + HEADER_LINE * (len(header_lines(chart)) - 1)


def wrap(chart: Any, standalone: bool) -> str:
    """The <svg> root of a chart part: inline (for report.html) or standalone (a file of the bundle, with its own
    style and a title header whose subtitle is wrapped, never cut)."""
    cid, W = chart.cid, chart.w
    ssub = header_lines(chart) if standalone else ()
    head = 56 + HEADER_LINE * (len(ssub) - 1) if standalone else 0
    H = chart.h + head
    style = '' if standalone else f' style="max-width:{n(W)}px;min-width:{n(min(W, 640))}px"'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" class="k-chart"{style} width="{n(W)}" height="{n(H)}" '
           f'viewBox="0 0 {n(W)} {n(H)}" font-family="{FONT}" role="img" aria-labelledby="{cid}-t {cid}-d">'
           f'<title id="{cid}-t">{text(chart.title)}</title><desc id="{cid}-d">{text(chart.subtitle)}</desc>']
    if standalone:
        out.append(f'<style>{STANDALONE_CSS}</style>')
    out.append(f'<defs>{patterns(cid)}</defs><rect class="k-bg" width="{n(W)}" height="{n(H)}" '
               f'fill="{VARS_LIGHT["bg"]}"/>')
    if standalone:
        stitle = getattr(chart, 'stitle', '') or fit(DEFAULT_MEASURE, clean(chart.title), W - 32, 15, 800)
        out.append(t(16, 26, stitle, 15, 800, 'k-ink')
                   + ''.join(t(16, 44 + HEADER_LINE * i, ln, 12, 400, 'k-mut') for i, ln in enumerate(ssub))
                   + f'<g transform="translate(0,{n(head)})">{chart.body}</g>')
    else:
        out.append(chart.body)
    out.append('</svg>')
    return ''.join(out)
