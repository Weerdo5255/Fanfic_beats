"""Settings: the shell environment, the .env file and the defaults, merged into one config (server.md 4-5).

Precedence: known keys set (non-empty) in the shell at startup, except HOST and PORT; then the .env file, re-read
whenever it changes; then DEFAULTS. --port and --host beat all three. The .env file is never loaded into os.environ.
"""
from __future__ import annotations

import ipaddress
import logging
import math
import os
import re
import secrets
import threading
from collections.abc import Callable, Mapping
from typing import Any, NamedTuple
from urllib.parse import unquote_to_bytes

from .errors import ApiError
from .jscompat import JS_WS, UNDEF, js_lower, js_num, js_str, js_trim, js_trim_start, js_truthy, lone_to_fffd
from .model import EFFORTS

log = logging.getLogger(__name__)

DEFAULTS: dict[str, str] = {
    'PORT': '8787',
    'HOST': '127.0.0.1',
    'ALLOWED_HOSTS': '',
    'ANTHROPIC_API_KEY': '',
    'ANTHROPIC_MODEL': 'claude-opus-5-5',
    'ANTHROPIC_EFFORT': 'high',
    'ANTHROPIC_MAX_TOKENS': '64000',
    'ANTHROPIC_BASE_URL': '',
    'ANTHROPIC_CONCURRENCY': '4',
    'OLLAMA_HOST': 'http://127.0.0.1:11434',
    'OLLAMA_MODEL': '',
    'OLLAMA_API_KEY': '',
    'OLLAMA_NUM_CTX': '16384',
    'OLLAMA_CONCURRENCY': '1',
    'OLLAMA_KEEP_ALIVE': '10m',
    'OLLAMA_IDLE_TIMEOUT_SEC': '900',
    'CBM_DATA_DIR': '',
}
KNOWN_KEYS: tuple[str, ...] = tuple(DEFAULTS)
PROVIDERS = ('anthropic', 'ollama')
MODEL_RE = re.compile(r'[\w.:/@+-]{0,120}', re.ASCII)
KEY_RE = re.compile(r'[\x21-\x7e]{8,400}')

_PKG_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'env.example')

# JavaScript's \s and '.', which differ from Python's.
_S = '[' + JS_WS + ']'
_DOT = '[^\n\r\u2028\u2029]'


# ---------------------------------------------------------------- JS Number()

_DECIMAL = re.compile(r'[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
_RADIX = re.compile(r'0(?:[xX]([0-9a-fA-F]+)|[oO]([0-7]+)|[bB]([01]+))')


def _big(n: int) -> float:
    try:
        return float(n)
    except OverflowError:
        return math.inf if n > 0 else -math.inf


def js_number(v: Any) -> float:
    """Number(v) for JSON values and strings: '0x10', '1e3', '+5', '5.0', '.5e1', ' 7 ' and 'Infinity' convert,
    '' and null give 0, '1_000', '12abc' and objects give NaN, an array goes through its string form."""
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, int):
        return _big(v)
    if isinstance(v, float):
        return v
    if v is None:
        return 0.0
    if isinstance(v, (list, tuple)):
        return js_number(js_str(v))
    if not isinstance(v, str):
        return math.nan
    t = js_trim(v)
    if not t:
        return 0.0
    if t in ('Infinity', '+Infinity', '-Infinity'):
        return -math.inf if t[0] == '-' else math.inf
    m = _RADIX.fullmatch(t)
    if m:
        hx, oc, bi = m.groups()
        return _big(int(hx, 16) if hx else int(oc, 8) if oc else int(bi, 2))
    return float(t) if _DECIMAL.fullmatch(t) else math.nan


def int_in(v: Any, lo: int, hi: int, dflt: int) -> int:
    """server.md 4.3: the number in v (JS Number() rules) if it is a whole number in [lo, hi], else dflt."""
    t = js_trim(js_str(v))
    n = js_number(t) if t else math.nan
    return int(n) if math.isfinite(n) and n == int(n) and lo <= n <= hi else dflt


# ---------------------------------------------------------------- .env text

_ESCAPES = {'n': '\n', 'r': '\r', 't': '\t'}
LINE_RE = re.compile(f'({_S}*)(export{_S}+)?([A-Za-z_][A-Za-z0-9_]*){_S}*=({_DOT}*)')
_TAIL = re.compile(f'{_S}+#')
_COMMENT = re.compile(f'{_S}+#{_DOT}*\\Z')
_NEEDS_QUOTES = re.compile('[' + JS_WS + '#"\'\\\\]')
_EOL = re.compile(r'\r?\n')


def _split_value(rest: str) -> tuple[str, str]:
    """The text after 'KEY=' as (value, trailing ' # comment'), server.md 5.2."""
    v = js_trim_start(rest)
    lead = len(rest) - len(v)

    def tail(s: str) -> str:
        return s if _TAIL.match(s) else ''

    if v.startswith('"'):
        out = []
        i = 1
        while i < len(v):
            c = v[i]
            if c == '\\' and i + 1 < len(v):
                i += 1
                out.append(_ESCAPES.get(v[i], v[i]))
            elif c == '"':
                return ''.join(out), tail(v[i + 1:])
            else:
                out.append(c)
            i += 1
        # no closing quote: read it as an unquoted value below
    elif v.startswith("'"):
        end = v.find("'", 1)
        if end > 0:
            return v[1:end], tail(v[end + 1:])
    if lead > 0 and v.startswith('#'):
        return '', rest
    m = _COMMENT.search(v)
    return (js_trim(v[:m.start()]), m.group()) if m else (js_trim(v), '')


def parse_env(text: str) -> dict[str, str]:
    """KEY=value, export KEY=value, quotes and inline comments; later lines win; other lines are ignored."""
    out: dict[str, str] = {}
    for line in _EOL.split(text):
        m = LINE_RE.fullmatch(line)
        if m:
            out[m[3]] = _split_value(m[4])[0]
    return out


def format_env_value(v: str) -> str:
    """The value as written after 'KEY=', quoted when needed, so that parse_env reads it back unchanged."""
    v = js_str(v)
    if not _NEEDS_QUOTES.search(v):
        return v
    return '"' + (v.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '\\r')
                  .replace('\t', '\\t')) + '"'


def update_env_text(text: str, updates: dict[str, str]) -> str:
    """Sets keys in .env text: every KEY= line of an updated key is rewritten in place (indentation, `export` and an
    inline comment kept), missing keys are appended, everything else is kept (server.md 5.4)."""
    eol = '\r\n' if '\r\n' in text else '\n'
    lines = _EOL.split(text) if text else []
    if lines and lines[-1] == '':
        lines.pop()
    done = set()
    out = []
    for line in lines:
        m = LINE_RE.fullmatch(line)
        if not m or m[3] not in updates:
            out.append(line)
            continue
        done.add(m[3])
        out.append(f'{m[1]}{m[2] or ""}{m[3]}={format_env_value(updates[m[3]])}{_split_value(m[4])[1]}')
    out += [f'{k}={format_env_value(v)}' for k, v in updates.items() if k not in done]
    return eol.join(out) + eol


# ---------------------------------------------------------------- URLs (the WHATWG URL parser, for what is used here)

_SPECIAL = {'http': '80', 'https': '443', 'ws': '80', 'wss': '443', 'ftp': '21', 'file': ''}
_SCHEME = re.compile(r'[A-Za-z][A-Za-z0-9+.-]*:')
_FORBIDDEN_HOST = set('\0\t\n\r #/:<>?@[\\]^|')
_FORBIDDEN_DOMAIN = _FORBIDDEN_HOST | {chr(i) for i in range(0x20)} | {'%', '\x7f'}
_C0_SET = frozenset(chr(i) for i in range(0x20))
_PATH_SET = _C0_SET | set(' "#<>?`{}')
_USERINFO_SET = _PATH_SET | set('/:;=@[\\]|')
_DOTS = re.compile(r'[.\u3002\uff0e\uff61]')


class Url(NamedTuple):
    """The parts of a parsed URL that this program reads (WHATWG names; hostname keeps an IPv6 address's brackets)."""
    scheme: str
    username: str
    password: str
    hostname: str
    port: str
    pathname: str

    @property
    def origin(self) -> str:
        if self.scheme in _SPECIAL and self.scheme != 'file':
            return f'{self.scheme}://{self.hostname}' + (f':{self.port}' if self.port else '')
        return 'null'


def _pct(s: str, encode: frozenset | set) -> str:
    out = []
    for c in s:
        if c in encode or c > '\x7e':
            out.extend(f'%{b:02X}' for b in c.encode('utf-8', 'replace'))
        else:
            out.append(c)
    return ''.join(out)


def _ipv4_number(p: str) -> int | None:
    if not p:
        return None
    if p[:2] in ('0x', '0X'):
        p, digits, base = p[2:], '0123456789abcdefABCDEF', 16
    elif len(p) > 1 and p[0] == '0':
        p, digits, base = p[1:], '01234567', 8
    else:
        digits, base = '0123456789', 10
    if not p:
        return 0
    return int(p, base) if all(c in digits for c in p) else None


def _ends_in_number(host: str) -> bool:
    parts = host.split('.')
    if parts[-1] == '':
        if len(parts) == 1:
            return False
        parts.pop()
    last = parts[-1]
    return bool(last) and (last.isascii() and last.isdigit() or _ipv4_number(last) is not None)


def _ipv4(host: str) -> str | None:
    parts = host.split('.')
    if parts[-1] == '' and len(parts) > 1:
        parts.pop()
    if len(parts) > 4:
        return None
    nums = [_ipv4_number(p) for p in parts]
    if any(n is None for n in nums) or any(n > 255 for n in nums[:-1]) or nums[-1] >= 256 ** (5 - len(nums)):
        return None
    v = nums[-1] + sum(n * 256 ** (3 - i) for i, n in enumerate(nums[:-1]))
    return '.'.join(str(v >> s & 255) for s in (24, 16, 8, 0))


def _ipv6(inner: str) -> str | None:
    if '%' in inner:
        return None
    try:
        packed = ipaddress.IPv6Address(inner).packed
    except ValueError:
        return None
    pieces = [packed[i] << 8 | packed[i + 1] for i in range(0, 16, 2)]
    best, best_len, i = -1, 1, 0
    while i < 8:
        j = i
        while j < 8 and pieces[j] == 0:
            j += 1
        if j - i > best_len:
            best, best_len = i, j - i
        i = j + 1
    if best < 0:
        return '[' + ':'.join(f'{p:x}' for p in pieces) + ']'
    head = ':'.join(f'{p:x}' for p in pieces[:best])
    rest = ':'.join(f'{p:x}' for p in pieces[best + best_len:])
    return f'[{head}::{rest}]'


def _domain_to_ascii(s: str) -> str | None:
    labels = _DOTS.split(s)
    out = []
    for label in labels:
        if label.isascii():
            label = label.lower()
            if label.startswith('xn--'):
                try:
                    label[4:].encode('ascii').decode('punycode').encode('idna')
                except UnicodeError:
                    return None
        else:
            try:
                label = label.encode('idna').decode('ascii')
            except UnicodeError:
                return None
        out.append(label)
    return '.'.join(out)


def _host(raw: str, special: bool) -> str | None:
    if raw.startswith('['):
        return _ipv6(raw[1:-1]) if raw.endswith(']') else None
    if not special:
        return None if any(c in _FORBIDDEN_HOST - {'%'} for c in raw) else _pct(raw, _C0_SET)
    domain = _domain_to_ascii(unquote_to_bytes(raw).decode('utf-8', 'replace'))
    if not domain or any(c in _FORBIDDEN_DOMAIN for c in domain):
        return None
    return _ipv4(domain) if _ends_in_number(domain) else domain


def _path(raw: str, special: bool) -> str:
    segs = re.split(r'[/\\]' if special else '/', raw)[1:]
    out: list[str] = []
    for n, seg in enumerate(segs):
        last = n == len(segs) - 1
        low = seg.lower()
        if low in ('..', '.%2e', '%2e.', '%2e%2e'):
            if out:
                out.pop()
            if last:
                out.append('')
        elif low in ('.', '%2e'):
            if last:
                out.append('')
        else:
            out.append(_pct(seg, _PATH_SET))
    return '/' + '/'.join(out)


def parse_url(s: str) -> Url | None:
    """new URL(s) without a base: the parts, or None where the WHATWG parser fails. Covers absolute URLs with an
    authority (special schemes fully; other schemes as far as this program reads them)."""
    s = re.sub('[\t\n\r]', '', s.strip(''.join(map(chr, range(0x21)))))
    m = _SCHEME.match(s)
    if not m:
        return None
    scheme = m.group()[:-1].lower()
    rest = s[m.end():]
    special = scheme in _SPECIAL
    if scheme == 'file':
        if not re.match(r'[/\\]{2}', rest):
            return Url(scheme, '', '', '', '', _path('/' + rest.lstrip('/\\'), True))
        rest = rest[2:]
    elif special:
        rest = rest.lstrip('/\\')
    elif rest.startswith('//'):
        rest = rest[2:]
    else:
        return Url(scheme, '', '', '', '', _pct(re.split('[?#]', rest)[0], _C0_SET))
    end = re.search(r'[/?#\\]' if special else '[/?#]', rest)
    auth, rest = (rest[:end.start()], rest[end.start():]) if end else (rest, '')
    user = password = ''
    if '@' in auth and scheme != 'file':
        info, _, auth = auth.rpartition('@')
        if not auth:
            return None
        u, _, pw = info.partition(':')
        user, password = _pct(u, _USERINFO_SET), _pct(pw, _USERINFO_SET)
    hostpart, port, inside = auth, '', False
    for i, c in enumerate(auth):
        if c == '[':
            inside = True
        elif c == ']':
            inside = False
        elif c == ':' and not inside:
            hostpart, port = auth[:i], auth[i + 1:]
            break
    if port:
        if not port.isascii() or not port.isdigit() or int(port) > 65535:
            return None
        port = str(int(port))
        if port == _SPECIAL.get(scheme):
            port = ''
    if scheme == 'file':
        if port or any(c in _FORBIDDEN_HOST for c in auth.strip('[]')):
            return None
        hostname = _host(hostpart, True) if hostpart else ''
        if hostname is None:
            return None
        hostname = '' if hostname == 'localhost' else hostname
    elif special:
        hostname = _host(hostpart, True) if hostpart else None
        if not hostname:
            return None
    else:
        hostname = _host(hostpart, False)
        if hostname is None:
            return None
    raw_path = re.split('[?#]', rest)[0]
    pathname = _path(raw_path, special) if raw_path or special else ''
    return Url(scheme, user, password, hostname, port, pathname)


def normalize_ollama_host(raw: Any) -> str:
    """'host:port', '0.0.0.0' or a URL -> a base URL with a scheme and no trailing slash (server.md 11.1)."""
    s = js_trim(js_str(raw)) if js_truthy(raw) else ''
    s = s or DEFAULTS['OLLAMA_HOST']
    has_scheme = re.match(r'[a-z][a-z0-9+.-]*://', s, re.I | re.ASCII) is not None
    u = parse_url(s if has_scheme else 'http://' + s)
    if u is None:
        return s.rstrip('/')
    if not has_scheme and not u.port:
        u = u._replace(port='11434')
    if u.hostname == '0.0.0.0':
        u = u._replace(hostname='127.0.0.1')
    elif u.hostname == '[::]':
        u = u._replace(hostname='[::1]')
    return (u.origin + u.pathname).rstrip('/')


# ---------------------------------------------------------------- the config object

def _strip_brackets(h: str) -> str:
    m = re.fullmatch(fr'\[({_DOT}*)\]', h)
    return m[1] if m else h


def _allowed_host(h: str) -> str:
    if h.startswith('['):
        return _strip_brackets(re.sub(r':[0-9]+\Z', '', h))
    parts = h.split(':')
    return parts[0] if len(parts) == 2 else h


def build_config(file_vars: Mapping[str, str], shell: Mapping[str, str], cli: Mapping[str, Any]) -> dict:
    """The config object of server.md 4.1 from the .env values, the shell snapshot and the --port/--host values."""
    def get(k: str) -> str:
        v = shell.get(k, file_vars.get(k, DEFAULTS[k]))
        return js_trim(js_str(v))

    effort = js_lower(get('ANTHROPIC_EFFORT'))
    keep_alive = get('OLLAMA_KEEP_ALIVE') or DEFAULTS['OLLAMA_KEEP_ALIVE']
    idle_raw = get('OLLAMA_IDLE_TIMEOUT_SEC')
    idle = js_number(idle_raw) if idle_raw else math.nan
    host = cli.get('host')
    return {
        'port': cli['port'] if cli.get('port') is not None else int_in(get('PORT'), 0, 65535, 8787),
        'host': _strip_brackets(host if host is not None else get('HOST') or DEFAULTS['HOST']),
        'allowedHosts': [_allowed_host(h) for h in (js_lower(js_trim(x)) for x in get('ALLOWED_HOSTS').split(','))
                         if h],
        'anthropic': {
            'apiKey': get('ANTHROPIC_API_KEY'),
            'model': get('ANTHROPIC_MODEL') or DEFAULTS['ANTHROPIC_MODEL'],
            'effort': effort if effort == '' or effort in EFFORTS else DEFAULTS['ANTHROPIC_EFFORT'],
            'maxTokens': int_in(get('ANTHROPIC_MAX_TOKENS'), 1, 10_000_000, 64000),
            'baseUrl': get('ANTHROPIC_BASE_URL'),
            'concurrency': int_in(get('ANTHROPIC_CONCURRENCY'), 1, 64, 4),
        },
        'ollama': {
            'host': normalize_ollama_host(get('OLLAMA_HOST')),
            'model': get('OLLAMA_MODEL'),
            'apiKey': get('OLLAMA_API_KEY'),
            'numCtx': int_in(get('OLLAMA_NUM_CTX'), 256, 10_000_000, 16384),
            'concurrency': int_in(get('OLLAMA_CONCURRENCY'), 1, 64, 1),
            # Ollama reads a bare number as seconds, and a string as a Go duration.
            'keepAlive': js_number(keep_alive) if re.fullmatch(r'-?[0-9]+', keep_alive) else keep_alive,
            'idleTimeoutMs': idle * 1000 if math.isfinite(idle) and idle >= 0 else 900_000,
        },
        'dataDir': get('CBM_DATA_DIR'),
    }


class Settings:
    """The current settings of one server: the .env path, the shell snapshot taken once, and the cached config.

    `on_change(providers)` (set by the app) is called after any change of the config seen by `config()` or `write()`,
    with the providers whose section changed; it is called with no lock held and must only queue work.
    """

    def __init__(self, env_path: str, cli: Mapping[str, Any] | None = None,
                 shell_env: Mapping[str, str] = os.environ) -> None:
        self.env_path = os.path.abspath(env_path)
        self.cli = dict(cli or {})
        self.shell = {k: shell_env[k] for k in KNOWN_KEYS if k not in ('HOST', 'PORT') and shell_env.get(k)}
        self.on_change: Callable[[list[str]], None] | None = None
        self._lock = threading.Lock()
        self._sig: object = None
        self._exists = False
        self._cfg: dict | None = None

    def config(self, force: bool = False) -> dict:
        """The current config (treat it as read-only); the .env file is re-read when its stat signature changed."""
        with self._lock:
            cfg, changed = self._refresh(force)
        self._notify(changed)
        return cfg

    def _refresh(self, force: bool) -> tuple[dict, list[str] | None]:
        try:
            st = os.stat(self.env_path)
            sig: object = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            st, sig = None, 'missing'
        if not force and sig == self._sig and self._cfg is not None:
            return self._cfg, None
        file_vars: dict[str, str] = {}
        if st is not None:
            try:
                with open(self.env_path, encoding='utf-8', errors='replace', newline='') as f:
                    file_vars = parse_env(f.read())
            except OSError as e:
                log.error('Could not read %s: %s', self.env_path, e)
        old, old_exists = self._cfg, self._exists
        self._sig, self._exists = sig, st is not None
        self._cfg = build_config(file_vars, self.shell, self.cli)
        if old is None or (old == self._cfg and old_exists == self._exists):
            return self._cfg, None
        return self._cfg, [p for p in PROVIDERS if old[p] != self._cfg[p]]

    def _notify(self, changed: list[str] | None) -> None:
        if changed is not None and self.on_change is not None:
            self.on_change(changed)

    def env_exists(self) -> bool:
        """Whether the .env file existed when the config was last read."""
        with self._lock:
            return self._exists

    def env_writable(self) -> bool:
        """The .env folder is writable and, when the file exists, so is the file."""
        return os.access(os.path.dirname(self.env_path), os.W_OK) and (
            not self.env_exists() or os.access(self.env_path, os.W_OK))

    def write(self, updates: dict[str, str]) -> None:
        """Sets keys in the .env file atomically (temp file and rename, mode 0600), then re-reads it. A missing file
        starts from the .env.example next to it, else the packaged template. Raises ApiError 500 write_failed."""
        with self._lock:
            try:
                self._write(updates)
            except OSError as e:
                raise ApiError(500, 'write_failed', f'Could not write {self.env_path}: {e}') from e
            _, changed = self._refresh(True)
        self._notify(changed)

    def _write(self, updates: dict[str, str]) -> None:
        folder = os.path.dirname(self.env_path)
        try:
            with open(self.env_path, encoding='utf-8', errors='replace', newline='') as f:
                text = f.read()
        except FileNotFoundError:
            text = ''
            for template in (os.path.join(folder, '.env.example'), _PKG_TEMPLATE):
                try:
                    with open(template, encoding='utf-8', errors='replace', newline='') as f:
                        text = f.read()
                    break
                except OSError:
                    continue
        tmp = os.path.join(folder, f'.{os.path.basename(self.env_path)}.{os.getpid()}.{secrets.token_hex(6)}.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
        try:
            try:
                os.write(fd, lone_to_fffd(update_env_text(text, updates)).encode('utf-8'))
                os.fsync(fd)
            finally:
                os.close(fd)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.env_path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def overridden(self) -> list[str]:
        """Known keys taken from the shell environment, in DEFAULTS order."""
        return [k for k in KNOWN_KEYS if k in self.shell]

    def data_dir(self, cli_data: str | None) -> str:
        """The data folder (section 3.1): --data, else CBM_DATA_DIR (relative to the .env folder), else <.env folder>/data."""
        if cli_data:
            return os.path.abspath(cli_data)
        folder = os.path.dirname(self.env_path)
        return os.path.abspath(os.path.join(folder, self.config()['dataDir'] or 'data'))


# ---------------------------------------------------------------- POST /api/settings

def _bad(msg: str) -> ApiError:
    return ApiError(400, 'invalid', msg)


def _scan(v: Any) -> None:
    if isinstance(v, str) and re.search('[\r\n\0]', v):
        raise _bad('Values may not contain line breaks or NUL characters.')
    if isinstance(v, dict):
        for x in v.values():
            _scan(x)
    elif isinstance(v, list):
        for x in v:
            _scan(x)


def validate_settings(body: dict) -> dict[str, str]:
    """The .env updates a settings request asks for (server.md 6.8.4), in the order they are appended to the file.
    Raises ApiError 400 invalid with the server's messages."""
    _scan(body)
    u: dict[str, str] = {}

    def text(v: Any, name: str) -> str:
        if not isinstance(v, str):
            raise _bad(f'"{name}" must be a string.')
        return js_trim(v)

    def model_name(v: Any, name: str) -> str:
        s = text(v, name)
        if not MODEL_RE.fullmatch(s):
            raise _bad(f'"{name}" is not a valid model name.')
        return s

    def http_url(v: Any, name: str, allow_empty: bool) -> str:
        s = text(v, name)
        if not s and allow_empty:
            return ''
        url = parse_url(s)
        if url is None or url.scheme not in ('http', 'https') or not url.hostname:
            raise _bad(f'"{name}" must be an http:// or https:// URL.')
        if url.username or url.password:
            raise _bad(f'"{name}" may not contain a user name or password.')
        return s.rstrip('/')

    def whole(v: Any, lo: int, hi: int, name: str) -> str:
        n = js_number(v) if isinstance(v, str) and re.fullmatch('[0-9]+', js_trim(v)) else v
        if isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or n != int(n) \
                or not lo <= n <= hi:
            raise _bad(f'"{name}" must be a whole number from {lo} to {hi}.')
        return js_num(n)

    def key(section: dict, env_key: str, name: str) -> None:
        clear = section.get('clearKey', UNDEF)
        if clear is not UNDEF and not isinstance(clear, bool):
            raise _bad(f'"{name}.clearKey" must be true or false.')
        k = section.get('apiKey')
        if clear:
            if js_truthy(k):
                raise _bad(f'Send either "{name}.apiKey" or "{name}.clearKey", not both.')
            u[env_key] = ''
            return
        if k is None or k == '':
            return
        if not isinstance(k, str) or not KEY_RE.fullmatch(k):
            raise _bad(f'"{name}.apiKey" must be 8 to 400 printable characters with no spaces.')
        u[env_key] = k

    a, o = body.get('anthropic', UNDEF), body.get('ollama', UNDEF)
    if a is not UNDEF and not isinstance(a, dict):
        raise _bad('"anthropic" must be an object.')
    if o is not UNDEF and not isinstance(o, dict):
        raise _bad('"ollama" must be an object.')
    if isinstance(a, dict):
        key(a, 'ANTHROPIC_API_KEY', 'anthropic')
        if 'model' in a:
            u['ANTHROPIC_MODEL'] = model_name(a['model'], 'anthropic.model')
        if 'effort' in a:
            if not (isinstance(a['effort'], str) and a['effort'] in ('', *EFFORTS)):
                raise _bad('"anthropic.effort" must be one of: low, medium, high, xhigh, max, or empty.')
            u['ANTHROPIC_EFFORT'] = a['effort']
        if 'baseUrl' in a:
            u['ANTHROPIC_BASE_URL'] = http_url(a['baseUrl'], 'anthropic.baseUrl', True)
    if isinstance(o, dict):
        if 'host' in o:
            u['OLLAMA_HOST'] = http_url(o['host'], 'ollama.host', False)
        if 'model' in o:
            u['OLLAMA_MODEL'] = model_name(o['model'], 'ollama.model')
        key(o, 'OLLAMA_API_KEY', 'ollama')
        if 'numCtx' in o:
            u['OLLAMA_NUM_CTX'] = whole(o['numCtx'], 1024, 1048576, 'ollama.numCtx')
        if 'concurrency' in o:
            u['OLLAMA_CONCURRENCY'] = whole(o['concurrency'], 1, 8, 'ollama.concurrency')
    return u
