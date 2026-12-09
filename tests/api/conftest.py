"""The API test harness (design 11.2): the mock Claude API and mock Ollama on free ports, a temp `.env` and data
folder, and the program run as a subprocess (`python -m canon_beat_mapper serve`) with the lock checker on.

Test HTTP clients use `http.client`, which ignores proxy variables. Every server here binds port 0; the port is read
from the running line it prints.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from canon_beat_mapper.model import rid
from canon_beat_mapper.providers.anthropic import sdk_available
from tests.mocks.base import Mock
from tests.mocks.mock_anthropic import start_mock_anthropic
from tests.mocks.mock_ollama import start_mock_ollama

REPO = Path(__file__).resolve().parents[2]
STRIPPED = re.compile(r'(ANTHROPIC_|OLLAMA_|CBM_).*|PORT|HOST|ALLOWED_HOSTS')
RUNNING = re.compile(r'Canon Beat Mapper is running at http://\S+?:(\d+)/')
START_S = 15.0
STORY = ('Romeo meets Juliet at a feast. Juliet falls for Romeo at once. Tybalt sees Romeo and swears revenge. '
         'Romeo and Juliet marry in secret. Tybalt kills Mercutio in a fight. Romeo kills Tybalt and is banished. '
         'Juliet takes a potion to fake her death. Romeo finds Juliet and drinks poison. '
         'Juliet wakes and stabs herself.')
EXTRACT = f'You are a story analyst. Reply with only JSON.\n\nTITLE: Romeo and Juliet\nSTORY TEXT:\n<<<\n{STORY}\n>>>'
SCHEMA = {'type': 'object', 'properties': {'summary': {'type': 'string'}, 'events': {'type': 'array'}},
          'required': ['summary', 'events'], 'additionalProperties': True}
needs_sdk = pytest.mark.skipif(not sdk_available(), reason='needs the anthropic package')


def env_text(claude_url: str, ollama_url: str) -> str:
    """The `.env` of server.md 15.2."""
    return '\n'.join(['# Canon Beat Mapper test settings', '# a comment that must survive',
                      'FOO=bar # an unknown key with a comment', '', f'ANTHROPIC_BASE_URL={claude_url}',
                      'ANTHROPIC_API_KEY=test-key', f'export OLLAMA_HOST={ollama_url}', 'OLLAMA_MODEL=mock-llm:1b',
                      'UNRELATED="keep me"', ''])


def new_client() -> str:
    return 'client' + rid()


def wait_for(cond: Callable[[], Any], timeout: float = 10.0, what: str = 'the condition') -> Any:
    """Polls cond() until it returns something truthy, and returns that."""
    deadline = time.monotonic() + timeout
    while True:
        v = cond()
        if v:
            return v
        if time.monotonic() > deadline:
            raise AssertionError(f'timed out waiting for {what}')
        time.sleep(0.02)


class Resp:
    """A complete HTTP answer."""

    def __init__(self, status: int, headers: http.client.HTTPMessage, body: bytes) -> None:
        self.status, self.headers, self.body = status, headers, body
        self.text = body.decode('utf-8', 'replace')
        try:
            self.json: Any = json.loads(self.text)
        except ValueError:
            self.json = None

    @property
    def code(self) -> str | None:
        """The error code of an error answer."""
        return self.json['error']['code'] if isinstance(self.json, dict) and 'error' in self.json else None

    @property
    def message(self) -> str | None:
        return self.json['error']['message'] if self.code else None

    def __repr__(self) -> str:
        return f'<Resp {self.status} {self.text[:300]}>'


def encode(body: Any, headers: dict) -> bytes | None:
    """Request body bytes: bytes and str as they are, anything else as JSON."""
    if body is None or isinstance(body, bytes):
        return body
    if isinstance(body, str):
        return body.encode('utf-8')
    headers.setdefault('Content-Type', 'application/json')
    return json.dumps(body).encode('utf-8')


class Events:
    """An open /api/events stream, read line by line on a thread."""

    def __init__(self, port: int, client: str, headers: dict | None = None) -> None:
        self.conn = http.client.HTTPConnection('127.0.0.1', port, timeout=120)
        self.conn.request('GET', f'/api/events?client={client}', headers={'x-cbm': '1', **(headers or {})})
        self.resp = self.conn.getresponse()
        self.status, self.headers = self.resp.status, self.resp.headers
        self.lines: list[dict] = []
        self.ended = threading.Event()
        self._cv = threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            while raw := self.resp.readline():
                ev = json.loads(raw)
                with self._cv:
                    self.lines.append(ev)
                    self._cv.notify_all()
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            with self._cv:
                self.ended.set()
                self._cv.notify_all()

    def wait(self, pred: Callable[[dict], bool] | str, timeout: float = 10.0, start: int = 0) -> dict:
        """The first line at index >= start that matches pred (a predicate or an event type)."""
        test = (lambda e: e['type'] == pred) if isinstance(pred, str) else pred
        deadline = time.monotonic() + timeout
        with self._cv:
            i = start
            while True:
                while i < len(self.lines):
                    if test(self.lines[i]):
                        return self.lines[i]
                    i += 1
                left = deadline - time.monotonic()
                if left <= 0 or self.ended.is_set():
                    raise AssertionError(f'no matching event; got {[e["type"] for e in self.lines[start:]]}')
                self._cv.wait(left)

    def of(self, type_: str) -> list[dict]:
        with self._cv:
            return [e for e in self.lines if e['type'] == type_]

    def mark(self) -> int:
        """The index the next line will have."""
        with self._cv:
            return len(self.lines)

    def close(self) -> None:
        """Closes the stream (the server sees the client leave) and waits for the reader."""
        try:
            self.conn.sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass
        self.ended.wait(5)
        self.conn.close()


class Server:
    """The program as a subprocess."""

    def __init__(self, workdir: Path, env_file: Path, data: Path, extra_env: dict | None = None,
                 args: tuple[str, ...] = ()) -> None:
        self.workdir, self.env_file, self.data = workdir, env_file, data
        self.extra_env, self.args = extra_env or {}, args
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.out_path = workdir / f'server-{rid()}.log'

    def child_env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not STRIPPED.fullmatch(k)}
        for d in ('acfg', 'home'):
            (self.workdir / d).mkdir(exist_ok=True)
        env.update(ANTHROPIC_CONFIG_DIR=str(self.workdir / 'acfg'), HOME=str(self.workdir / 'home'),
                   NO_PROXY='127.0.0.1,localhost,::1', PYTHONUNBUFFERED='1', CBM_TEST='1', CBM_LOCKCHECK='1')
        for k, v in self.extra_env.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        return env

    def start(self) -> Server:
        """Starts (or restarts) the program and waits until it answers."""
        cmd = [sys.executable, '-m', 'canon_beat_mapper', 'serve', '--port', '0', '--env', str(self.env_file),
               '--data', str(self.data), *self.args]
        seen = len(self.output())          # a restart appends to the same log
        self.port = 0
        with open(self.out_path, 'ab') as out:
            self.proc = subprocess.Popen(cmd, cwd=REPO, env=self.child_env(), stdout=out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + START_S
        while not self.port:
            if self.proc.poll() is not None:
                raise AssertionError(f'the server exited with {self.proc.returncode}:\n{self.output()}')
            if time.monotonic() > deadline:
                raise AssertionError(f'the server did not start:\n{self.output()}')
            m = RUNNING.search(self.output()[seen:])
            if m:
                self.port = int(m[1])
            else:
                time.sleep(0.1)
        while True:
            try:
                if self.get('/api/config', timeout=5).status == 200:
                    return self
            except OSError:
                pass
            if self.proc.poll() is not None or time.monotonic() > deadline:
                raise AssertionError(f'the server does not answer:\n{self.output()}')
            time.sleep(0.1)

    def output(self) -> str:
        try:
            return self.out_path.read_text('utf-8', 'replace')
        except FileNotFoundError:
            return ''

    def request(self, method: str, path: str, body: Any = None, *, headers: dict | None = None, cbm: bool = True,
                timeout: float = 30) -> Resp:
        h = {'x-cbm': '1'} if cbm else {}
        h.update(headers or {})
        data = encode(body, h)
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=timeout)
        try:
            conn.request(method, path, body=data, headers=h)
            r = conn.getresponse()
            return Resp(r.status, r.headers, r.read())
        finally:
            conn.close()

    def get(self, path: str, **kw: Any) -> Resp:
        return self.request('GET', path, **kw)

    def post(self, path: str, body: Any = None, **kw: Any) -> Resp:
        return self.request('POST', path, {} if body is None else body, **kw)

    def ok(self, method: str, path: str, body: Any = None, **kw: Any) -> Any:
        """The JSON of a 200 answer (fails otherwise)."""
        r = self.request(method, path, body, **kw)
        assert r.status == 200, r
        return r.json

    def events(self, client: str, **kw: Any) -> Events:
        return Events(self.port, client, **kw)

    def llm(self, body: dict, on_line: Callable[[dict, http.client.HTTPConnection], bool] | None = None,
            timeout: float = 30) -> dict:
        """POST /api/llm: {status, headers, lines, last}. on_line may return True to stop reading (the request is
        then closed: {aborted: True})."""
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=timeout)
        h = {'x-cbm': '1'}
        try:
            conn.request('POST', '/api/llm', body=encode(body, h), headers=h)
            r = conn.getresponse()
            out = {'status': r.status, 'headers': r.headers, 'lines': [], 'last': None, 'aborted': False}
            if r.status != 200:
                out['json'] = json.loads(r.read())
                return out
            while raw := r.readline():
                line = json.loads(raw)
                out['lines'].append(line)
                out['last'] = line
                if on_line and on_line(line, conn):
                    conn.sock.shutdown(socket.SHUT_RDWR)
                    out['aborted'] = True
                    break
            return out
        finally:
            conn.close()

    def stop(self, sig: int = signal.SIGTERM, timeout: float = 10) -> int:
        """Signals the server and waits for it; its exit code."""
        assert self.proc is not None
        if self.proc.poll() is None:
            self.proc.send_signal(sig)
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise AssertionError(f'the server did not stop:\n{self.output()}') from None

    def check_locks(self) -> None:
        assert 'Lock rule broken' not in self.output(), self.output()


@pytest.fixture(scope='module')
def mocks() -> Iterator[tuple[Mock, Mock]]:
    """(mock Claude API, mock Ollama), on free ports."""
    claude, ollama = start_mock_anthropic(0), start_mock_ollama(0)
    yield claude, ollama
    claude.close()
    ollama.close()


@pytest.fixture(scope='module')
def make_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Callable[..., Server]]:
    """make_server(env_text=None, extra_env=None, args=(), data=None) -> a started Server in its own folder.
    Servers still running at the end of the module are stopped; none may have broken a lock rule."""
    started: list[Server] = []

    def make(env: str | None = None, extra_env: dict | None = None, args: tuple[str, ...] = (),
             data: Path | None = None) -> Server:
        workdir = tmp_path_factory.mktemp('srv')
        env_file = workdir / '.env'
        if env is not None:
            env_file.write_text(env, 'utf-8')
            env_file.chmod(0o644)
        srv = Server(workdir, env_file, data or workdir / 'data', extra_env, args)
        started.append(srv)
        return srv.start()

    yield make
    for srv in started:
        if srv.proc is not None and srv.proc.poll() is None:
            srv.stop()
        srv.check_locks()


@pytest.fixture(scope='module')
def server(mocks: tuple[Mock, Mock], make_server: Callable[..., Server]) -> Server:
    """One server for the module, with the .env of server.md 15.2 and an empty data folder."""
    claude, ollama = mocks
    return make_server(env_text(claude.url, ollama.url))


@pytest.fixture
def client() -> str:
    return new_client()
