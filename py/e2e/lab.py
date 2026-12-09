"""Test lab for the browser walkthrough (integrator, part 2).

Runs the mock Claude API (9591) and the mock Ollama (9592) in this process, the program as a subprocess on 9590, and
a control server on 9593 that the Node Playwright scripts call:

  POST /start   {fresh?: bool, data?: str}   start the program (fresh: new empty data folder)
  POST /stop    {sig?: "INT"|"KILL"}        stop it; answers {code, seconds}
  POST /restart {}                           stop (SIGINT) and start on the same data folder
  POST /delay   {claude?: ms, ollama?: ms}   delay before each streamed chunk
  POST /fail    {which, status, times?, path?, headers?}
  POST /header_delay {which, seconds}
  GET  /state                                {running, data, port, counts}
  GET  /log                                  the program's output so far
  POST /quit                                 stop everything

Usage: /home/user/.venvs/cbm/bin/python lab.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path('/home/user/cbm_py')
sys.path.insert(0, str(REPO))

from tests.mocks.mock_anthropic import start_mock_anthropic  # noqa: E402
from tests.mocks.mock_ollama import start_mock_ollama  # noqa: E402

PORT, CPORT, OPORT, CTL = 9590, 9591, 9592, 9593
PY = '/home/user/.venvs/cbm/bin/python'
STRIPPED = re.compile(r'(ANTHROPIC_|OLLAMA_|CBM_).*|PORT|HOST|ALLOWED_HOSTS|(?i:.*_proxy)')
WORK = Path(tempfile.mkdtemp(prefix='cbm-lab-'))

claude = start_mock_anthropic(CPORT, 0)
ollama = start_mock_ollama(OPORT, 0)
MOCKS = {'claude': claude, 'ollama': ollama}


class Program:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.data = WORK / 'data0'
        self.n = 0
        self.log = WORK / 'server.log'
        self.env_file = WORK / 'env' / '.env'
        self.env_file.parent.mkdir(parents=True, exist_ok=True)
        self.write_env()

    def write_env(self) -> None:
        self.env_file.write_text('\n'.join([
            '# lab settings', f'ANTHROPIC_BASE_URL={claude.url}', 'ANTHROPIC_API_KEY=test-key',
            f'OLLAMA_HOST={ollama.url}', 'OLLAMA_MODEL=mock-llm:1b', '']), 'utf-8')

    def output(self) -> str:
        return self.log.read_text('utf-8', 'replace') if self.log.exists() else ''

    def running(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def start(self, fresh: bool = False, data: str | None = None) -> dict:
        if self.running():
            if not (fresh or data):
                return {'ok': True, 'already': True}
            self.stop()
        if data:
            self.data = Path(data)
        elif fresh:
            self.write_env()
            self.n += 1
            self.data = WORK / f'data{self.n}'
        env = {k: v for k, v in os.environ.items() if not STRIPPED.fullmatch(k)}
        (WORK / 'home').mkdir(exist_ok=True)
        env.update(HOME=str(WORK / 'home'), ANTHROPIC_CONFIG_DIR=str(WORK / 'home' / 'acfg'), PYTHONUNBUFFERED='1',
                   CBM_TEST='1', CBM_LOCKCHECK='1', NO_PROXY='127.0.0.1,localhost')
        seen = len(self.output())
        with open(self.log, 'ab') as out:
            self.proc = subprocess.Popen([PY, '-m', 'canon_beat_mapper', 'serve', '--port', str(PORT), '--env',
                                          str(self.env_file), '--data', str(self.data)], cwd=REPO, env=env,
                                         stdout=out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if 'is running at' in self.output()[seen:]:
                return {'ok': True, 'data': str(self.data)}
            if self.proc.poll() is not None:
                break
            time.sleep(0.05)
        return {'ok': False, 'log': self.output()[seen:]}

    def stop(self, sig: str = 'INT') -> dict:
        if not self.running():
            return {'ok': True, 'code': None}
        t = time.monotonic()
        self.proc.send_signal(signal.SIGKILL if sig == 'KILL' else signal.SIGINT)
        try:
            code = self.proc.wait(15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            code = self.proc.wait()
        return {'ok': True, 'code': code, 'seconds': round(time.monotonic() - t, 2)}


prog = Program()


class Ctl(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a) -> None:
        pass

    def reply(self, obj, status: int = 200) -> None:
        body = (obj if isinstance(obj, str) else json.dumps(obj)).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json' if not isinstance(obj, str) else 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == '/state':
            return self.reply({'running': prog.running(), 'data': str(prog.data), 'port': PORT,
                               'counts': {k: m.requests() for k, m in MOCKS.items()}})
        if self.path == '/log':
            return self.reply(prog.output())
        self.reply({'error': 'no'}, 404)

    def do_POST(self) -> None:
        n = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(n) or b'{}') if n else {}
        p = self.path
        if p == '/start':
            return self.reply(prog.start(bool(body.get('fresh')), body.get('data')))
        if p == '/stop':
            return self.reply(prog.stop(body.get('sig', 'INT')))
        if p == '/restart':
            r = prog.stop()
            return self.reply({**prog.start(), 'stopped': r})
        if p == '/delay':
            for k in ('claude', 'ollama'):
                if k in body:
                    MOCKS[k].set_delay(float(body[k]))
            return self.reply({'ok': True})
        if p == '/fail':
            MOCKS[body['which']].fail_next(int(body['status']), int(body.get('times', 1)), path=body.get('path'),
                                           headers=body.get('headers'))
            return self.reply({'ok': True})
        if p == '/header_delay':
            MOCKS[body['which']].set_header_delay(float(body['seconds']))
            return self.reply({'ok': True})
        if p == '/quit':
            self.reply({'ok': True})
            threading.Thread(target=shutdown, daemon=True).start()
            return
        self.reply({'error': 'no'}, 404)


ctl = ThreadingHTTPServer(('127.0.0.1', CTL), Ctl)
ctl.daemon_threads = True


def shutdown() -> None:
    prog.stop()
    claude.close()
    ollama.close()
    ctl.shutdown()


if __name__ == '__main__':
    print(f'lab: work folder {WORK}; control on {CTL}', flush=True)
    try:
        ctl.serve_forever(poll_interval=0.1)
    finally:
        prog.stop()
        shutil.rmtree(WORK, ignore_errors=True)
