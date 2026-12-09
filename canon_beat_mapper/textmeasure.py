"""Text widths for the exported beat map.

The page measures map labels with a canvas in the Overpass web font. Python has no canvas, so it reads a table that
Chrome measured (data/overpass-metrics.json): per-character advances and pair kerning for the six size/weight pairs
the map uses. Latin text measures as Chrome does, to the last bit or within 5e-5 px; this matters because widths
decide label truncation and rows, and land in the SVG as coordinates.
"""
from __future__ import annotations

import threading
import unicodedata
from collections.abc import Callable
from importlib import resources
from pathlib import Path

from .jscompat import from_js, js_num, js_str, js_trim_end, js_truthy, parse_json, to_js

# tw(text, size, weight) -> width in px
Measure = Callable[[str, float, int], float]

# Width of an astral character (an emoji, drawn with a fallback font), in em, as Chrome on Linux measures it.
_ASTRAL_EM = 1.2477
_FILE = 'overpass-metrics.json'


class TableMeasure:
    """tw(s, size, wt) from the metrics table. Characters the table lacks use fallbacks calibrated on Chrome: an
    astral character 1.2477 em, an East Asian wide character 1 em, anything else the width of U+FFFD. The table is
    read on the first call; after that the object is read-only and safe to share between threads."""

    def __init__(self, path: str | None = None) -> None:
        self._path = path
        self._combos: dict | None = None
        self._lock = threading.Lock()

    def _table(self, size: float, wt: int) -> dict:
        if self._combos is None:
            with self._lock:
                if self._combos is None:
                    src = Path(self._path) if self._path else resources.files(__package__) / 'data' / _FILE
                    self._combos = parse_json(src.read_text(encoding='utf-8'))['combos']
        try:
            return self._combos[f'{js_num(size)}|{js_num(wt)}']
        except KeyError:
            # Another font would silently change label fitting; measure the pair in Chrome and add it instead.
            raise ValueError(f'No text widths for weight {js_num(wt)} at {js_num(size)} px.') from None

    def __call__(self, s: str, size: float = 13, wt: int = 600) -> float:
        t = self._table(size, wt)
        adv, kern = t['adv'], t['kern']
        u = to_js(s)
        w, prev, i = 0.0, None, 0
        while i < len(u):
            ch = u[i]
            if '\ud800' <= ch <= '\udbff' and i + 1 < len(u) and '\udc00' <= u[i + 1] <= '\udfff':
                w += size * _ASTRAL_EM
                prev, i = None, i + 2
                continue
            a = adv.get(ch)
            if a is None:
                if not '\ud800' <= ch <= '\udfff' and unicodedata.east_asian_width(ch) in ('W', 'F'):
                    w += float(size)
                else:
                    # U+FFFD is not an Overpass glyph, so its Chrome width is among the probed fallback characters
                    w += t['probe']['\ufffd']
                prev = None
            else:
                w += a
                if prev is not None:
                    w += kern.get(prev + ch, 0.0)
                prev = ch
            i += 1
        return w


DEFAULT_MEASURE = TableMeasure()


def fit_text(tw: Measure, s: object, mx: float, size: float = 13, wt: int = 600) -> str:
    """The page's fitText: s if it fits in mx px; else the longest prefix (in UTF-16 units) that fits with '…'
    appended, trailing whitespace removed before the '…'; '' when one unit or less would remain. A cut inside a
    surrogate pair keeps the lone half, as JavaScript does: it is measured, so dropping it would move labels."""
    s = js_str(s) if js_truthy(s) else ''
    if tw(s, size, wt) <= mx:
        return s
    u = to_js(s)
    lo, hi = 0, len(u)
    while lo < hi:
        mid = (lo + hi + 1) >> 1
        if tw(from_js(u[:mid]) + '…', size, wt) <= mx:
            lo = mid
        else:
            hi = mid - 1
    return from_js(js_trim_end(u[:lo])) + '…' if lo > 1 else ''
