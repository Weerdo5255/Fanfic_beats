"""What the two mock servers share: a threaded HTTP server on 127.0.0.1, request records, delays that notice a client
going away, failures on demand, and chunked streaming."""
from __future__ import annotations

import json
import select
import socket
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from canon_beat_mapper.jscompat import js_json


class Mock:
    """A running mock server. Settings apply to the requests that arrive after the call."""

    def __init__(self, handler: type[BaseHTTPRequestHandler], port: int, delay_ms: float) -> None:
        self.lock = threading.Lock()
        self.delay_ms = delay_ms
        self.stall: tuple[int, float] = (0, 0.0)
        self.header_delay = 0.0
        self.fails: deque[tuple[str, int, dict]] = deque()
        self.counts: dict[str, int] = {}
        self.stream_requests = 0
        self.records: list[dict] = []
        self._sockets: set[socket.socket] = set()
        mock = self

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def get_request(self) -> tuple[socket.socket, Any]:
                conn, addr = super().get_request()
                with mock.lock:
                    mock._sockets.add(conn)
                return conn, addr

            def shutdown_request(self, request: Any) -> None:
                with mock.lock:
                    mock._sockets.discard(request)
                super().shutdown_request(request)

        self.server = Server(('127.0.0.1', port), handler)
        self.server.mock = self   # type: ignore[attr-defined]
        self.port = self.server.server_address[1]
        self.url = f'http://127.0.0.1:{self.port}'
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05},
                                        name=f'mock-{self.port}', daemon=True)
        self._thread.start()

    def last(self) -> dict | None:
        """The record of the last streamed request: {body, headers, query, aborted, finished}."""
        with self.lock:
            return self.records[-1] if self.records else None

    def requests(self) -> int:
        """How many streamed requests (messages or chat) arrived."""
        with self.lock:
            return self.stream_requests

    def count(self, path: str) -> int:
        """How many requests arrived for a path (any method)."""
        with self.lock:
            return self.counts.get(path, 0)

    def set_delay(self, ms: float) -> None:
        """Wait before each streamed chunk."""
        self.delay_ms = ms

    def set_stall(self, after: int, seconds: float) -> None:
        """Send `after` streamed chunks, then nothing for `seconds` before the rest (0 seconds: no stall)."""
        self.stall = (after, seconds)

    def set_header_delay(self, seconds: float) -> None:
        """Read the request, then wait before sending the status line."""
        self.header_delay = seconds

    def fail_next(self, status: int, times: int = 1, *, path: str | None = None, headers: dict | None = None) -> None:
        """Answer the next `times` requests for `path` (default: the streamed route) with an error status."""
        with self.lock:
            for _ in range(times):
                self.fails.append((path or self.server.RequestHandlerClass.STREAM_PATH, status, headers or {}))

    def take_failure(self, path: str) -> tuple[int, dict] | None:
        with self.lock:
            for f in self.fails:
                if f[0] == path:
                    self.fails.remove(f)
                    return f[1], f[2]
        return None

    def close(self) -> None:
        """Stops the server and drops every open connection."""
        self.server.shutdown()
        with self.lock:
            socks = list(self._sockets)
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.server.server_close()


class Handler(BaseHTTPRequestHandler):
    """Request plumbing for the mocks: body, records, pauses that see a closed client, JSON and chunked writes."""

    protocol_version = 'HTTP/1.1'
    STREAM_PATH = ''

    @property
    def mock(self) -> Mock:
        return self.server.mock   # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        self._dispatch('GET')

    def do_POST(self) -> None:
        self._dispatch('POST')

    def _dispatch(self, method: str) -> None:
        url = urlsplit(self.path)
        self.url_path, self.query = url.path, dict(parse_qsl(url.query))
        n = int(self.headers.get('content-length') or 0)
        self.raw = self.rfile.read(n) if n else b''
        with self.mock.lock:
            self.mock.counts[self.url_path] = self.mock.counts.get(self.url_path, 0) + 1
        if self.mock.header_delay and not self.pause(self.mock.header_delay, None):
            self.close_connection = True
            return
        self.route(method)

    def route(self, method: str) -> None:
        raise NotImplementedError

    def record(self, body: Any) -> dict:
        rec = {'body': body, 'headers': {k.lower(): v for k, v in self.headers.items()}, 'query': self.query,
               'aborted': False, 'finished': False}
        with self.mock.lock:
            self.mock.records.append(rec)
            self.mock.stream_requests += 1
        return rec

    def peer_closed(self, timeout: float) -> bool:
        """Waits up to timeout; True when the client closed its side of the connection."""
        try:
            ready, _, _ = select.select([self.connection], [], [], timeout)
            if not ready:
                return False
            if self.connection.recv(1, socket.MSG_PEEK) == b'':
                return True
        except OSError:
            return True
        time.sleep(timeout)   # the client sent more (a pipelined request): not a close
        return False

    def pause(self, seconds: float, rec: dict | None) -> bool:
        """Sleeps, watching the client every 0.1 s; False (and rec aborted) when it went away."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if self.peer_closed(min(0.1, left)):
                if rec is not None:
                    rec['aborted'] = True
                self.close_connection = True
                return False
        return True

    def send_json(self, status: int, obj: Any, headers: dict | None = None) -> None:
        data = js_json(obj).encode('utf-8')
        self.send_response(status)
        for k, v in {'Content-Type': 'application/json; charset=utf-8', **(headers or {})}.items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def start_chunked(self, content_type: str, headers: dict | None = None) -> None:
        self.send_response(200)
        for k, v in {'Content-Type': content_type, **(headers or {})}.items():
            self.send_header(k, v)
        self.send_header('Transfer-Encoding', 'chunked')
        self.end_headers()

    def chunk(self, data: bytes, rec: dict) -> bool:
        """Writes one chunk; False (and rec aborted) when the client is gone."""
        try:
            self.wfile.write(b'%x\r\n%s\r\n' % (len(data), data))
            self.wfile.flush()
            return True
        except OSError:
            rec['aborted'] = True
            self.close_connection = True
            return False

    def end_chunked(self, rec: dict) -> None:
        try:
            self.wfile.write(b'0\r\n\r\n')
            self.wfile.flush()
            rec['finished'] = True
        except OSError:
            rec['aborted'] = True
            self.close_connection = True

    def stream(self, pieces: list[tuple[bytes, bool]], rec: dict) -> bool:
        """Sends (data, is_delta) pieces; the mock's delay and stall count deltas only. False when the client went
        away."""
        after, stall_s = self.mock.stall
        deltas = 0
        for data, is_delta in pieces:
            if is_delta:
                if stall_s and deltas == after and not self.pause(stall_s, rec):
                    return False
                if self.mock.delay_ms and not self.pause(self.mock.delay_ms / 1000, rec):
                    return False
                deltas += 1
            if not self.chunk(data, rec):
                return False
        return True

    def json_body(self) -> Any:
        return json.loads(self.raw.decode('utf-8'))


def serve_forever(mock: Mock, banner: str) -> None:
    """Standalone use: print the banner and serve until Ctrl+C."""
    print(banner, flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        mock.close()
