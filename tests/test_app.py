"""App start and stop: a signal that comes while the startup probes still run shuts the program down cleanly
(server.md 3.3), as at any later time; a data folder that cannot be used is a StartError; the .venv hint (design
9.4)."""
from __future__ import annotations

import errno
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
STRIPPED = re.compile(r'(ANTHROPIC_|OLLAMA_|CBM_).*|PORT|HOST|ALLOWED_HOSTS')
RUNNING = re.compile(r'Canon Beat Mapper is running at http://\S+?:(\d+)/')


@pytest.mark.skipif(not hasattr(signal, 'SIGTERM') or os.name != 'posix', reason='needs POSIX signals')
@pytest.mark.parametrize('sig', [signal.SIGINT, signal.SIGTERM])
def test_signal_during_the_startup_probes_shuts_down_cleanly(tmp_path: Path, sig: signal.Signals):
    silent = socket.socket()          # takes connections and never answers, so both probes wait for their timeouts
    silent.bind(('127.0.0.1', 0))
    silent.listen(8)
    url = f'http://127.0.0.1:{silent.getsockname()[1]}'
    env_file = tmp_path / '.env'
    env_file.write_text(f'ANTHROPIC_BASE_URL={url}\nANTHROPIC_API_KEY=test-key\nOLLAMA_HOST={url}\n', 'utf-8')
    env = {k: v for k, v in os.environ.items() if not STRIPPED.fullmatch(k)}
    env.update(ANTHROPIC_CONFIG_DIR=str(tmp_path), HOME=str(tmp_path), NO_PROXY='127.0.0.1', PYTHONUNBUFFERED='1')
    log = tmp_path / 'server.log'
    with open(log, 'wb') as out:
        proc = subprocess.Popen([sys.executable, '-m', 'canon_beat_mapper', 'serve', '--port', '0', '--env',
                                 str(env_file), '--data', str(tmp_path / 'data')],
                                cwd=REPO, env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 15
        while not RUNNING.search(log.read_text('utf-8')):
            assert proc.poll() is None and time.monotonic() < deadline, log.read_text('utf-8')
            time.sleep(0.05)
        time.sleep(0.5)
        assert 'Data folder:' not in log.read_text('utf-8')       # the probes are still running
        t0 = time.monotonic()
        proc.send_signal(sig)
        assert proc.wait(10) == 0, log.read_text('utf-8')
        assert time.monotonic() - t0 < 4
        text = log.read_text('utf-8')
        assert f'{sig.name}: shutting down.' in text and 'Traceback' not in text, text
        assert 'Data folder:' not in text                         # no status lines once a signal came
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        silent.close()


def test_venv_hint(monkeypatch, tmp_path: Path):
    """The .venv line after the no-SDK line (design 9.4): only for a Python that is not a virtual environment, and
    only when the Canon Beat Mapper folder has a .venv."""
    from canon_beat_mapper import app
    pkg = tmp_path / 'canon_beat_mapper'
    pkg.mkdir()
    monkeypatch.setattr(app, '__file__', str(pkg / 'app.py'))
    monkeypatch.setattr(sys, 'base_prefix', sys.prefix)
    assert app.venv_hint() is None                                  # no .venv in the folder
    (tmp_path / '.venv').mkdir()
    py = '.venv\\Scripts\\python' if os.name == 'nt' else '.venv/bin/python'
    assert app.venv_hint() == (f'If you installed it in .venv, start the program with {py} -m canon_beat_mapper, '
                               'or activate .venv first.')
    monkeypatch.setattr(sys, 'base_prefix', sys.prefix + '-base')     # running in a virtual environment
    assert app.venv_hint() is None


def test_a_data_folder_that_cannot_be_used_is_a_start_error(tmp_path: Path):
    """App.start refuses a data folder that cannot be created with the one line of design 9.4 (cli prints it)."""
    from canon_beat_mapper.app import App, StartError
    file = tmp_path / 'a-file'
    file.write_text('', 'utf-8')
    a = App(str(tmp_path / '.env'), {'port': 0}, str(file), shell_env={})
    handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, getattr(signal, 'SIGTERM', signal.SIGINT))}
    try:
        with pytest.raises(StartError) as e:
            a.start()                   # on the main thread it installs its signal handlers: put pytest's back
    finally:
        for s, h in handlers.items():
            signal.signal(s, h)
    assert str(e.value) == f"Can't use the data folder {file}: {os.strerror(errno.ENOTDIR)}."
    assert a.server is None
