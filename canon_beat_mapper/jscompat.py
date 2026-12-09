"""JavaScript behaviour in one place.

The browser version computed ids, timestamps, numbers as text, JSON and string lengths the JavaScript way. Python
must produce the same bytes, so every module uses these helpers instead of its own: rounding, number formatting,
UTF-16 string lengths and slices, the JavaScript whitespace set, `JSON.stringify` and the small helpers of the page.

Strings come in two forms. A normal Python str holds code points. A "JS string" (from `to_js`) holds UTF-16 code
units, with each astral character split into its two surrogates, so that `len`, slicing and regexes count like
JavaScript. Helpers take normal strings unless their docstring says otherwise.
"""
from __future__ import annotations

import calendar
import json
import math
import re
import struct
import sys
import time
from array import array
from typing import Any


class _Undefined:
    """JavaScript `undefined`, distinct from None (`null`)."""

    __slots__ = ()

    def __repr__(self) -> str:
        return 'UNDEF'

    def __bool__(self) -> bool:
        return False


UNDEF: Any = _Undefined()

# JavaScript's whitespace (WhiteSpace and LineTerminator) as a regex class body. Python's \s and str.strip() differ:
# they add \x1c-\x1f and \x85 and lack U+FEFF.
JS_WS = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(map(chr, range(0x2000, 0x200b)))
             + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_WS_RUN = re.compile('[' + JS_WS + ']+')
_NON_WS_RUN = re.compile('[^' + JS_WS + ']+')
_SURR = re.compile('[\ud800-\udfff]')
_ASTRAL = re.compile('[\U00010000-\U0010ffff]')


# ---------------------------------------------------------------- numbers

def js_round(x: float) -> float:
    """Math.round: halves go up (towards +infinity). Finite results are ints; NaN and infinities pass through."""
    if x != x or x in (math.inf, -math.inf):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def js_min(*xs: float) -> float:
    """Math.min: NaN if any argument is NaN; Infinity with no arguments."""
    if any(x != x for x in xs):
        return math.nan
    return min(xs) if xs else math.inf


def js_max(*xs: float) -> float:
    """Math.max: NaN if any argument is NaN; -Infinity with no arguments."""
    if any(x != x for x in xs):
        return math.nan
    return max(xs) if xs else -math.inf


def clamp(v: float, a: float, b: float) -> float:
    """Math.max(a, Math.min(b, v)), NaN in gives NaN out."""
    return js_max(a, js_min(b, v))


# fdlibm __ieee754_log, which V8 uses for Math.log. Python's math.log (C libm) differs in the last bit for about 8%
# of the arguments the quick engine produces, e.g. Math.log(3) = 1.0986122886681096, math.log(3) = 1.0986122886681098.
_LN2_HI = 6.93147180369123816490e-01
_LN2_LO = 1.90821492927058770002e-10
_TWO54 = 1.80143985094819840000e+16
_LG1 = 6.666666666666735130e-01
_LG2 = 3.999999999940941908e-01
_LG3 = 2.857142874366239149e-01
_LG4 = 2.222219843214978396e-01
_LG5 = 1.818357216161805012e-01
_LG6 = 1.531383769920937332e-01
_LG7 = 1.479819860511658591e-01


def _words(x: float) -> tuple[int, int]:
    b = struct.unpack('<Q', struct.pack('<d', x))[0]
    hi = (b >> 32) & 0xffffffff
    if hi >= 0x80000000:
        hi -= 0x100000000
    return hi, b & 0xffffffff


def _set_hi(x: float, hi: int) -> float:
    b = struct.unpack('<Q', struct.pack('<d', x))[0]
    b = ((hi & 0xffffffff) << 32) | (b & 0xffffffff)
    return struct.unpack('<d', struct.pack('<Q', b))[0]


def js_log(x: float) -> float:
    """Math.log, bit-identical to V8 (a line-by-line port of fdlibm e_log.c)."""
    x = float(x)
    hx, lx = _words(x)
    k = 0
    if hx < 0x00100000:
        if ((hx & 0x7fffffff) | lx) == 0:
            return -math.inf
        if hx < 0:
            return math.nan
        k -= 54
        x *= _TWO54
        hx, _ = _words(x)
    if hx >= 0x7ff00000:
        return x + x
    k += (hx >> 20) - 1023
    hx &= 0x000fffff
    i = (hx + 0x95f64) & 0x100000
    x = _set_hi(x, hx | (i ^ 0x3ff00000))
    k += i >> 20
    f = x - 1.0
    if (0x000fffff & (2 + hx)) < 3:
        if f == 0.0:
            if k == 0:
                return 0.0
            dk = float(k)
            return dk * _LN2_HI + dk * _LN2_LO
        r = f * f * (0.5 - 0.33333333333333333 * f)
        if k == 0:
            return f - r
        dk = float(k)
        return dk * _LN2_HI - ((r - dk * _LN2_LO) - f)
    s = f / (2.0 + f)
    dk = float(k)
    z = s * s
    i = hx - 0x6147a
    w = z * z
    j = 0x6b851 - hx
    t1 = w * (_LG2 + w * (_LG4 + w * _LG6))
    t2 = z * (_LG1 + w * (_LG3 + w * (_LG5 + w * _LG7)))
    i |= j
    r = t2 + t1
    if i > 0:
        hfsq = 0.5 * f * f
        if k == 0:
            return f - (hfsq - s * (hfsq + r))
        return dk * _LN2_HI - ((hfsq - (s * (hfsq + r) + dk * _LN2_LO)) - f)
    if k == 0:
        return f - s * (f - r)
    return dk * _LN2_HI - ((s * (f - r) - dk * _LN2_LO) - f)


# Integers below this in magnitude are exact as doubles; JavaScript writes larger ones with the double's digits.
_SAFE_INT = 2 ** 53


def _int_float(v: int) -> float:
    """float(v), with an infinity where the integer is beyond the double range (as a JavaScript number would be)."""
    try:
        return float(v)
    except OverflowError:
        return math.inf if v > 0 else -math.inf


def js_num(v: float) -> str:
    """Number.prototype.toString: '4', '0.1', '1e+21', '1e-7', 'NaN', 'Infinity'; -0 gives '0'. An int of 2**53 or
    more is written as the double JavaScript would hold for it."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        if -_SAFE_INT < v < _SAFE_INT:
            return str(v)
        v = _int_float(v)
    if v != v:
        return 'NaN'
    if v in (math.inf, -math.inf):
        return 'Infinity' if v > 0 else '-Infinity'
    if v == 0:
        return '0'
    sign = '-' if v < 0 else ''
    # repr gives the shortest round-trip digits, the same digits JavaScript picks; only the layout differs.
    mant, _, exp = repr(abs(v)).partition('e')
    e10 = int(exp) if exp else 0
    ip, _, fp = mant.partition('.')
    if ip.strip('0'):
        n = len(ip.lstrip('0')) + e10
    else:
        n = e10 - (len(fp) - len(fp.lstrip('0')))
    digits = (ip + fp).strip('0')
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + '0' * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + '.' + digits[n:]
    if -6 < n <= 0:
        return sign + '0.' + '0' * -n + digits
    e = n - 1
    return sign + digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e >= 0 else '-') + str(abs(e))


def js_str(v: Any) -> str:
    """String(v), as in template literals: null, undefined, booleans and numbers the JavaScript way; arrays joined
    with ',' (null and undefined items become '')."""
    if isinstance(v, str):
        return v
    if v is None:
        return 'null'
    if v is UNDEF:
        return 'undefined'
    if isinstance(v, (bool, int, float)):
        return js_num(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None or x is UNDEF else js_str(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def js_truthy(v: Any) -> bool:
    """JavaScript truthiness: false for null, undefined, false, 0, NaN and ''; true otherwise (also [] and {})."""
    if v is None or v is UNDEF or v is False or v == '':
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    return True


# ---------------------------------------------------------------- strings

def _split_astral(m: re.Match) -> str:
    o = ord(m.group()) - 0x10000
    return chr(0xD800 + (o >> 10)) + chr(0xDC00 + (o & 0x3FF))


def to_js(s: str) -> str:
    """Astral characters become surrogate pairs: the result holds UTF-16 code units, like a JavaScript string."""
    return s if s.isascii() else _ASTRAL.sub(_split_astral, s)


def from_js(s: str) -> str:
    """Inverse of to_js: valid surrogate pairs are joined again; lone surrogates stay."""
    if not _SURR.search(s):
        return s
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')


def u16len(s: str) -> int:
    """Length in UTF-16 code units (JavaScript `length`)."""
    return len(s) if s.isascii() else len(s.encode('utf-16-le', 'surrogatepass')) // 2


def _is_high(c: str) -> bool:
    return '\ud800' <= c <= '\udbff'


def _is_low(c: str) -> bool:
    return '\udc00' <= c <= '\udfff'


def u16slice(s: str, a: int, b: int | None = None) -> str:
    """s.slice(a, b) on UTF-16 code units (negative indices count from the end). A surrogate pair cut by an end of
    the slice loses its dangling half, where JavaScript would keep a lone surrogate."""
    u = to_js(s)
    start, stop, _ = slice(a, b).indices(len(u))
    if start >= stop:
        return ''
    if start > 0 and _is_low(u[start]) and _is_high(u[start - 1]):
        start += 1
    if stop < len(u) and _is_high(u[stop - 1]) and _is_low(u[stop]):
        stop -= 1
    return from_js(u[start:stop])


def js_trim(s: str) -> str:
    """String.prototype.trim with the JavaScript whitespace set."""
    return s.strip(_WS_CHARS)


def js_trim_start(s: str) -> str:
    """String.prototype.trimStart."""
    return s.lstrip(_WS_CHARS)


def js_trim_end(s: str) -> str:
    """String.prototype.trimEnd."""
    return s.rstrip(_WS_CHARS)


def trunc(s: Any, n: int) -> str:
    """The page's trunc: String(s ?? ''); longer than n UTF-16 units: s.slice(0, n - 1).trimEnd() + '…'. A surrogate
    pair cut by the slice loses its dangling half (JavaScript keeps a lone surrogate there)."""
    s = '' if s is None or s is UNDEF else js_str(s)
    if u16len(s) <= n:
        return s
    u = to_js(s)
    t = js_trim_end(u[:n - 1])
    # trimEnd stops at a surrogate, so a cut pair leaves t ending in its high half, followed in u by the low half
    if t and _is_high(t[-1]) and _is_low(u[len(t)]):
        t = t[:-1]
    return from_js(t) + '…'


def js_lower(s: str) -> str:
    """String.prototype.toLowerCase. Takes a normal or a JS string and returns the same form (astral letters are
    lowered in both)."""
    # A JS string holds no astral characters; one with surrogates must be joined first for lower() to see its letters.
    if _SURR.search(s) and not _ASTRAL.search(s):
        return to_js(from_js(s).lower())
    return s.lower()


def js_split_ws(s: str) -> list[str]:
    """s.split(/\\s+/) with the JavaScript whitespace set."""
    return _WS_RUN.split(s)


def word_count(t: Any) -> int:
    """(String(t || '').match(/\\S+/g) || []).length with the JavaScript whitespace set."""
    t = js_str(t) if js_truthy(t) else ''
    return _NON_WS_RUN.subn('', t)[1]


def lone_to_fffd(s: str) -> str:
    """Lone surrogates become U+FFFD, as when a JavaScript string is written to a text file (a Blob)."""
    if not _SURR.search(s):
        return s
    return _SURR.sub('\ufffd', from_js(s))


# ---------------------------------------------------------------- time

def now_ms() -> int:
    """Date.now(): integer epoch milliseconds."""
    return int(time.time() * 1000)


def iso_from_ms(ms: int) -> str:
    """Date.prototype.toISOString: 'YYYY-MM-DDTHH:MM:SS.mmmZ' (UTC, 3 fraction digits)."""
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(ms // 1000)) + f'.{ms % 1000:03d}Z'


def now_iso() -> str:
    """new Date().toISOString()."""
    return iso_from_ms(now_ms())


_ISO = re.compile(r'(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)\.(\d{3})Z\Z', re.ASCII)


def ms_from_iso(s: Any) -> int | None:
    """Date.parse for the toISOString format (years 1-9999) only; None for anything else. Field ranges follow V8:
    any day 1-31 (February 30 is March 2) and 24:00:00.000 (midnight of the next day) are accepted."""
    m = _ISO.match(s) if isinstance(s, str) else None
    if not m:
        return None
    y, mo, d, h, mi, sec, ms = map(int, m.groups())
    if not (y >= 1 and 1 <= mo <= 12 and 1 <= d <= 31 and mi < 60 and sec < 60
            and (h < 24 or (h == 24 and mi == sec == ms == 0))):
        return None
    return calendar.timegm((y, mo, d, h, mi, sec, 0, 0, 0)) * 1000 + ms


# ---------------------------------------------------------------- ids and hashing

_B36 = '0123456789abcdefghijklmnopqrstuvwxyz'


def base36(n: int) -> str:
    """Number.prototype.toString(36) for an integer."""
    if n < 0:
        return '-' + base36(-n)
    out = ''
    while True:
        n, r = divmod(n, 36)
        out = _B36[r] + out
        if not n:
            return out


def hash_str(s: str) -> str:
    """The page's hashStr: FNV-1a 32-bit over UTF-16 code units, as base36(hash) + ':' + UTF-16 length."""
    units = array('H')
    units.frombytes(s.encode('utf-16-le', 'surrogatepass'))
    if sys.byteorder == 'big':
        units.byteswap()
    h = 2166136261
    for u in units:
        h = ((h ^ u) * 16777619) & 0xFFFFFFFF
    return base36(h) + ':' + str(len(units))


_SLUG_RUN = re.compile('[^a-z0-9]+')
_SLUG_ENDS = re.compile(r'\A-|-\Z')


def slug(s: Any) -> str:
    """The page's slug (export file names): lower case, runs of [^a-z0-9] become '-', one leading and one trailing
    '-' removed, cut to 40 characters; '' becomes 'story'."""
    t = js_str(s) if js_truthy(s) else 'story'
    t = _SLUG_ENDS.sub('', _SLUG_RUN.sub('-', js_lower(t)))
    return t[:40] or 'story'


def esc(s: Any) -> str:
    """The page's esc: String(s ?? '') with & < > " ' replaced by entities (' becomes &#39;, unlike html.escape)."""
    s = '' if s is None or s is UNDEF else js_str(s)
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;').replace("'", '&#39;'))


# ---------------------------------------------------------------- JSON

def _reject_constant(name: str) -> None:
    raise ValueError(f'Unexpected token {name} in JSON')


def _parse_int(s: str) -> int | float:
    """An integer literal as JSON.parse reads it: the nearest double, an infinity beyond the double range. It stays
    an int while that is exact (below 2**53 in magnitude)."""
    if len(s) < 16:
        return int(s)
    f = float(s)
    return int(f) if -_SAFE_INT < f < _SAFE_INT else f


def parse_json(text: str) -> Any:
    """JSON.parse: json.loads without the NaN and Infinity literals; integers read as doubles (see _parse_int);
    escaped lone surrogates stay lone surrogates. Raises ValueError on invalid JSON."""
    return json.loads(text, parse_constant=_reject_constant, parse_int=_parse_int)


def _lone_escape(m: re.Match) -> str:
    return f'\\u{ord(m.group()):04x}'


def _json_str(s: str) -> str:
    # json.dumps writes the escapes JSON.stringify writes (\" \\ \b \f \n \r \t, other controls as lowercase
    # \u00xx) and leaves everything else raw; only lone surrogates need the extra step.
    if _SURR.search(s):
        return _SURR.sub(_lone_escape, json.dumps(from_js(s), ensure_ascii=False))
    return json.dumps(s, ensure_ascii=False)


def _json_value(v: Any, gap: str, ind: str, out: list[str]) -> None:
    if v is None or v is UNDEF:
        out.append('null')
    elif v is True:
        out.append('true')
    elif v is False:
        out.append('false')
    elif isinstance(v, str):
        out.append(_json_str(v))
    elif isinstance(v, (int, float)):
        if isinstance(v, int) and not -_SAFE_INT < v < _SAFE_INT:
            v = _int_float(v)
        out.append(js_num(v) if math.isfinite(v) else 'null')
    elif isinstance(v, dict):
        items = [(k, x) for k, x in v.items() if x is not UNDEF]
        if not items:
            out.append('{}')
            return
        inner = ind + gap
        out.append('{\n' + inner if gap else '{')
        for n, (k, x) in enumerate(items):
            if n:
                out.append(',\n' + inner if gap else ',')
            out.append(_json_str(k if isinstance(k, str) else js_str(k)))
            out.append(': ' if gap else ':')
            _json_value(x, gap, inner, out)
        out.append('\n' + ind + '}' if gap else '}')
    elif isinstance(v, (list, tuple)):
        if not v:
            out.append('[]')
            return
        inner = ind + gap
        out.append('[\n' + inner if gap else '[')
        for n, x in enumerate(v):
            if n:
                out.append(',\n' + inner if gap else ',')
            _json_value(x, gap, inner, out)
        out.append('\n' + ind + ']' if gap else ']')
    else:
        raise TypeError(f'{type(v).__name__} is not JSON serializable')


def js_json(v: Any, indent: int | None = None) -> str:
    """JSON.stringify(v, null, indent), byte for byte: key order kept, numbers as JavaScript writes them (3.0 gives
    '3', NaN and infinities 'null'), non-ASCII raw, lone surrogates escaped, UNDEF skipped in objects and 'null' in
    arrays. indent None (or 0) gives the compact form."""
    out: list[str] = []
    _json_value(v, ' ' * min(10, indent) if indent else '', '', out)
    return ''.join(out)


_ARRAY_INDEX = re.compile(r'(?:0|[1-9][0-9]*)\Z', re.ASCII)


def js_key_order(d: dict) -> dict:
    """The own-key order of a JavaScript object: array-index keys (integers below 2**32 - 1) ascending, then the
    other keys in insertion order."""
    idx = sorted((k for k in d if isinstance(k, str) and _ARRAY_INDEX.match(k) and int(k) < 2 ** 32 - 1), key=int)
    if not idx:
        return dict(d)
    first = set(idx)
    return {**{k: d[k] for k in idx}, **{k: x for k, x in d.items() if k not in first}}
