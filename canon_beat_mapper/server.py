"""The HTTP layer (design 5.1, 6.1; server.md 6): the threaded server, the request guards, request bodies, JSON
answers, the page's files and the NDJSON writer. The routes themselves are in api.py."""
from __future__ import annotations

import errno
import logging
import os
import re
import selectors
import socket
import socketserver
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

from . import __version__, api
from .errors import ApiError, redact
from .jscompat import JS_WS, js_json, js_lower
from .settings import parse_url

if TYPE_CHECKING:
    from .app import App

log = logging.getLogger(__name__)

MIB = 1 << 20
IDLE_TIMEOUT_S = 120          # a keep-alive connection with no request for this long is closed
DRAIN_CHUNK = 64 * 1024
LLM_PING_S = 10.0             # /api/llm writes a ping line after this long without a line
WATCH_EVERY_S = 0.25          # how often the /api/llm watcher looks for a closed client

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
HTML = 'text/html; charset=utf-8'
JS = 'text/javascript; charset=utf-8'
STATIC = {'/': ('index.html', HTML), '/index.html': ('index.html', HTML), '/app/base.js': ('app/base.js', JS),
          '/app/net.js': ('app/net.js', JS), '/app/view.js': ('app/view.js', JS),
          '/app/dialogs.js': ('app/dialogs.js', JS), '/app/main.js': ('app/main.js', JS)}
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' "
       "https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
LOOPBACK_NAMES = ('localhost', '127.0.0.1', '::1')
_BAD_HOST = re.compile('[' + JS_WS + r'@/\\?#]')

# User-visible texts are kept on one line each, so that the string inventory finds them (design 10.3).
HOST_REFUSED = 'This server only answers requests addressed to localhost. To use another hostname, add it to ALLOWED_HOSTS in .env.'
CROSS_ORIGIN = 'Cross-origin requests are not allowed.'


class _Abandon(Exception):
    """Ends the connection without an answer (a body past the drain caps, a broken body, a client that left)."""


# ---------------------------------------------------------------- the server

class Server(ThreadingHTTPServer):
    """The program's HTTP server: HTTP/1.1, one daemon thread per connection, dual-stack when bound to '::'."""
    daemon_threads = True
    allow_reuse_address = os.name != 'nt'   # on Windows SO_REUSEADDR would let a second server bind a used port
    allow_reuse_port = False                # SO_REUSEPORT would let a second server share the port
    request_queue_size = 64

    def __init__(self, app: App, host: str, port: int) -> None:
        """Binds and listens; OSError (or socket.gaierror for an unknown name) when that fails."""
        self.app = app
        self.host = host
        family, _, _, _, addr = socket.getaddrinfo(host or None, port, type=socket.SOCK_STREAM,
                                                   flags=socket.AI_PASSIVE)[0]
        self.address_family = family
        super().__init__(addr, Handler)

    def server_bind(self) -> None:
        if self.address_family == socket.AF_INET6 and self.host == '::':
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        socketserver.TCPServer.server_bind(self)    # not HTTPServer's: socket.getfqdn() can take seconds
        self.server_name = self.host
        self.server_port = self.server_address[1]

    def handle_error(self, request: Any, client_address: Any) -> None:
        # A client that drops a kept-alive connection while it waits for the next request (a tab closed or reloaded,
        # a browser resetting an idle socket) is not an error: no traceback, as Node's server prints none. Anything
        # else keeps socketserver's report.
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


# ---------------------------------------------------------------- paths and hosts

def norm_path(target: str) -> tuple[str, dict]:
    """The request target as the WHATWG URL parser sees it (server.md 6.1 step 4): the pathname (dot segments
    resolved, backslashes as slashes, not percent-decoded) and the query parameters (first value of each)."""
    target = target.split('#', 1)[0]
    raw_path, _, query = target.partition('?')
    url = parse_url('http://localhost' + (raw_path if raw_path.startswith('/') else '/' + raw_path))
    path = url.pathname if url is not None else ''      # '' matches nothing: 404
    params: dict[str, str] = {}
    for k, v in parse_qsl(query, keep_blank_values=True):
        params.setdefault(k, v)
    return path, params


def hostname_of(host: str) -> str | None:
    """The hostname in a Host header, lowercased, without port or IPv6 brackets; None when malformed."""
    if not host or _BAD_HOST.search(host):
        return None
    url = parse_url('http://' + host)
    if url is None or not url.hostname:
        return None
    name = url.hostname
    if name.startswith('[') and name.endswith(']'):
        name = name[1:-1]
    return js_lower(name)


def host_allowed(host: str, cfg: dict) -> bool:
    """The DNS-rebinding guard (server.md 6.2): loopback names, ALLOWED_HOSTS, and the configured HOST unless it
    binds every interface."""
    name = hostname_of(host)
    if not name:
        return False
    if name in LOOPBACK_NAMES or name in cfg['allowedHosts']:
        return True
    own = js_lower(cfg['host'])
    return own not in ('0.0.0.0', '::') and name == own


# ---------------------------------------------------------------- request bodies

class _Body:
    """The request body as it is read off the connection: Content-Length or chunked framing."""

    def __init__(self, rfile: Any, length: int, chunked: bool) -> None:
        self.rfile = rfile
        self.left = length          # Content-Length: bytes still to read
        self.chunked = chunked
        self.chunk_left = 0         # chunked: bytes still to read of the current chunk
        self.done = not chunked and length == 0

    def read(self, n: int) -> bytes:
        """Up to n bytes of the body; b'' at its end. _Abandon when the framing is broken or the client left."""
        if self.done:
            return b''
        if not self.chunked:
            data = self.rfile.read(min(n, self.left))
            if not data:
                raise _Abandon()
            self.left -= len(data)
            self.done = self.left == 0
            return data
        if self.chunk_left == 0:
            size = self._chunk_size()
            if size == 0:
                self._trailers()
                self.done = True
                return b''
            self.chunk_left = size
        data = self.rfile.read(min(n, self.chunk_left))
        if not data:
            raise _Abandon()
        self.chunk_left -= len(data)
        if self.chunk_left == 0 and self.rfile.readline(3) not in (b'\r\n', b'\n'):
            raise _Abandon()
        return data

    def _chunk_size(self) -> int:
        line = self.rfile.readline(1024)
        size = line.split(b';', 1)[0].strip()
        if not line.endswith(b'\n') or not size or size.strip(b'0123456789abcdefABCDEF'):
            raise _Abandon()
        return int(size, 16)

    def _trailers(self) -> None:
        while True:
            line = self.rfile.readline(65537)
            if not line.endswith(b'\n'):
                raise _Abandon()
            if line in (b'\r\n', b'\n'):
                return


def _too_large(limit: int) -> ApiError:
    return ApiError(413, 'too_large', f'The request body is larger than {limit // MIB} MB.', {'Connection': 'close'})


def read_body(handler: Handler, limit: int) -> bytes:
    """The whole request body. Past `limit` the rest is drained and ApiError 413 too_large is raised (the answer
    closes the connection); past the drain caps the connection is closed without an answer."""
    body = handler.body
    if body is None:
        handler.body_state = 'read'
        return b''
    if not body.chunked and body.left > limit:
        _drain_or_abandon(handler)
        raise _too_large(limit)
    parts: list[bytes] = []
    size = 0
    while True:
        data = body.read(DRAIN_CHUNK)
        if not data:
            break
        size += len(data)
        if size > limit:
            _drain_or_abandon(handler)
            raise _too_large(limit)
        parts.append(data)
    handler.body_state = 'read'
    return b''.join(parts)


def drain_body(handler: Handler, cap_bytes: int = 1 << 30, cap_s: float = 30.0) -> bool:
    """Reads and discards the rest of the request body; False when it passes cap_bytes or takes over cap_s."""
    body = handler.body
    handler.body_state = 'read'
    if body is None:
        return True
    deadline = time.monotonic() + cap_s
    total = 0
    try:
        while not body.done:
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            handler.connection.settimeout(left)
            total += len(body.read(DRAIN_CHUNK))
            if total > cap_bytes:
                return False
    except (_Abandon, OSError):
        return False
    finally:
        handler.connection.settimeout(handler.timeout)
    return True


def _drain_or_abandon(handler: Handler) -> None:
    if not drain_body(handler):
        raise _Abandon()


# ---------------------------------------------------------------- answers

def _keys(handler: Handler) -> list[str]:
    cfg = handler.server.app.settings.config()
    return [cfg['anthropic']['apiKey'], cfg['ollama']['apiKey']]


def _early_answer(handler: Handler, headers: dict) -> None:
    """An answer sent while the request body is still on the connection: drain it first (else its bytes would be
    read as the next request), then close the connection after the answer (design 5.1)."""
    if handler.body_state == 'unread':
        _drain_or_abandon(handler)
        headers['Connection'] = 'close'
    if headers.get('Connection') == 'close':
        handler.close_connection = True


def send_bytes(handler: Handler, status: int, data: bytes, headers: dict) -> None:
    """Sends a complete answer (headers only for HEAD), after the early-answer rule."""
    headers = dict(headers)
    _early_answer(handler, headers)
    handler.send_response(status)
    for k, v in headers.items():
        handler.send_header(k, v)
    handler.send_header('Content-Length', str(len(data)))
    handler.end_headers()
    if handler.command != 'HEAD':
        handler.wfile.write(data)
    handler.wfile.flush()


def send_json(handler: Handler, status: int, obj: Any, headers: dict | None = None) -> None:
    """A JSON answer (compact, keys redacted) with the common headers."""
    data = redact(js_json(obj), _keys(handler)).encode('utf-8')
    send_bytes(handler, status, data, {'Content-Type': 'application/json; charset=utf-8',
                                       'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                       **(headers or {})})


def send_api_error(handler: Handler, e: ApiError) -> None:
    """The error envelope {"error": {code, message}} with the error's status and headers."""
    send_json(handler, e.status, {'error': {'code': e.code, 'message': e.message}}, e.headers)


# ---------------------------------------------------------------- NDJSON streams

class NdjsonStream:
    """A chunked NDJSON answer (server.md 7.3, design 6.1). With `on_close`, a watcher thread polls the socket for
    EOF every 0.25 s and then calls on_close (it also writes a ping line after 10 s without a line); without it,
    the owner checks `peer_closed()` itself."""

    def __init__(self, handler: Handler, on_close: Callable[[], None] | None) -> None:
        self.handler = handler
        self.on_close = on_close
        self._lock = threading.Lock()
        self.ended = False
        self.closed = False
        headers = {'Content-Type': 'application/x-ndjson; charset=utf-8', 'Cache-Control': 'no-store',
                   'X-Content-Type-Options': 'nosniff', 'X-Accel-Buffering': 'no', 'Transfer-Encoding': 'chunked'}
        _early_answer(handler, headers)
        handler.send_response(200)
        for k, v in headers.items():
            handler.send_header(k, v)
        handler.end_headers()
        handler.wfile.flush()
        handler.streaming = True
        try:
            handler.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.last_write = time.monotonic()
        if on_close is not None:
            threading.Thread(target=self._watch, name='ndjson-watch', daemon=True).start()

    def send(self, obj: dict) -> bool:
        """Writes one line; False once the stream ended or the client is gone."""
        return self.write_line(js_json(obj))

    def write_line(self, line: str) -> bool:
        """Writes one line of JSON text (redacted here)."""
        data = (redact(line, _keys(self.handler)) + '\n').encode('utf-8')
        with self._lock:
            if self.ended or self.closed:
                return False
            try:
                self.handler.wfile.write(b'%x\r\n%s\r\n' % (len(data), data))
                self.handler.wfile.flush()
            except OSError:
                self.closed = True
                return False
            self.last_write = time.monotonic()
            return True

    def end(self) -> None:
        """Ends the stream (the final chunk). Idempotent."""
        with self._lock:
            if self.ended:
                return
            self.ended = True
            if not self.closed:
                try:
                    self.handler.wfile.write(b'0\r\n\r\n')
                    self.handler.wfile.flush()
                except OSError:
                    self.closed = True
        if self.closed:
            self.handler.close_connection = True

    def peer_closed(self) -> bool:
        """Whether the client closed its side (readable, and a peek reads nothing)."""
        sock = self.handler.connection
        try:
            # a selector, not select.select(), which fails for descriptors above 1023
            with selectors.DefaultSelector() as sel:
                sel.register(sock, selectors.EVENT_READ)
                if not sel.select(0):
                    return False
            return sock.recv(1, socket.MSG_PEEK) == b''
        except (OSError, ValueError):
            return True

    def _watch(self) -> None:
        while not self.ended:
            time.sleep(WATCH_EVERY_S)
            if self.ended:
                return
            if self.closed or self.peer_closed():
                with self._lock:
                    self.closed = True
                if self.on_close is not None:
                    self.on_close()
                return
            if time.monotonic() - self.last_write >= LLM_PING_S:
                self.send({'type': 'ping'})


# ---------------------------------------------------------------- the handler

class Handler(BaseHTTPRequestHandler):
    """One connection; every request goes through handle_request()."""
    protocol_version = 'HTTP/1.1'
    default_request_version = 'HTTP/1.0'    # so even an answer to a garbled request line has a status line
    server_version = f'CanonBeatMapper/{__version__}'
    sys_version = ''
    timeout = IDLE_TIMEOUT_S
    server: Server
    body_state = 'none'
    body: _Body | None = None
    body_limit = 0
    streaming = False

    def __getattr__(self, name: str) -> Any:
        # Every method (do_GET, do_PATCH, do_BREW...) gets the same treatment, so unknown methods get the JSON
        # 404/405 of the route table instead of http.server's 501 page.
        if name.startswith('do_'):
            return self.handle_request
        raise AttributeError(name)

    def log_message(self, format: str, *args: Any) -> None:
        log.debug('%s %s', self.address_string(), format % args)

    def version_string(self) -> str:
        return self.server_version

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        # http.server's own refusals (a malformed request line or headers, bad body framing) get the JSON envelope
        # instead of its HTML page; the request cannot be trusted, so the connection closes.
        self.body_state = 'none'
        try:
            send_json(self, code, {'error': {'code': 'invalid', 'message': message or 'Bad request.'}},
                      {'Connection': 'close'})
        except OSError:
            self.close_connection = True

    def handle_request(self) -> None:
        self.body_state, self.body, self.streaming = 'none', None, False
        if self.server.app.stopping:            # the program is shutting down: no new work on open connections
            self.close_connection = True
            return
        try:
            if not self._frame_body():
                return
            self._route()
        except (_Abandon, BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            # the client left or stalled: nothing to answer
            self.close_connection = True
        except ApiError as e:
            self._answer_error(e)
        except Exception as e:
            log.exception('Error in %s %s', self.command, self.path)
            self._answer_error(ApiError(500, 'internal', f'Internal error: {str(e) or type(e).__name__}'))

    def _answer_error(self, e: ApiError) -> None:
        if self.streaming:      # the headers went out: all that is left is to drop the connection
            self.close_connection = True
            return
        try:
            send_api_error(self, e)
        except (_Abandon, OSError):
            self.close_connection = True

    def _frame_body(self) -> bool:
        """Sets up reading the request body; False (after a 400 that closes the connection) when its framing is
        ambiguous."""
        te = self.headers.get_all('Transfer-Encoding') or []
        cl = self.headers.get_all('Content-Length') or []
        codings = [c.strip().lower() for v in te for c in v.split(',') if c.strip()]
        if codings:
            if codings[-1] != 'chunked' or cl:
                self.send_error(400, 'Bad request framing')
                return False
            self.body = _Body(self.rfile, 0, True)
        elif cl:
            values = {v.strip() for v in cl}
            value = values.pop() if len(values) == 1 else ''
            if not (value.isascii() and value.isdigit()):
                self.send_error(400, 'Bad Content-Length')
                return False
            if int(value) > 0:
                self.body = _Body(self.rfile, int(value), False)
        if self.body is not None:
            self.body_state = 'unread'
        return True

    def _route(self) -> None:
        app = self.server.app
        cfg = app.settings.config()
        host = self.headers.get('Host') or ''
        if not host_allowed(host, cfg):
            raise ApiError(403, 'forbidden', HOST_REFUSED)
        if self.command == 'OPTIONS':
            raise ApiError(403, 'forbidden', CROSS_ORIGIN)
        path, query = norm_path(self.path)
        if path.startswith('/api/'):
            if self.headers.get('x-cbm') != '1':
                raise ApiError(403, 'forbidden', 'Missing X-CBM header.')
            origin = self.headers.get('Origin')
            if origin is not None and js_lower(origin) not in (f'http://{js_lower(host)}', f'https://{js_lower(host)}'):
                raise ApiError(403, 'forbidden', CROSS_ORIGIN)
            site = self.headers.get('Sec-Fetch-Site')
            if site is not None and site not in ('same-origin', 'none'):
                raise ApiError(403, 'forbidden', 'Cross-site requests are not allowed.')
            api.dispatch(app, self, self.command, path, query)
        elif path in STATIC:
            if self.command not in ('GET', 'HEAD'):
                raise ApiError(405, 'method_not_allowed', 'Use GET.', {'Allow': 'GET, HEAD'})
            self._serve_file(*STATIC[path])
        else:
            raise ApiError(404, 'not_found', 'Not found.')

    def _serve_file(self, name: str, content_type: str) -> None:
        """A file of the page, read from the package on each request (edits show on reload)."""
        path = os.path.join(WEB_DIR, *name.split('/'))
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except OSError as e:
            if e.errno not in (errno.ENOENT, errno.EISDIR, errno.ENOTDIR):
                raise
            raise ApiError(404, 'not_found', f'{name} was not found in the package ({path}).') from None
        headers = {'Content-Type': content_type, 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff',
                   'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}
        if content_type == HTML:
            headers['Content-Security-Policy'] = CSP
        send_bytes(self, 200, data, headers)
