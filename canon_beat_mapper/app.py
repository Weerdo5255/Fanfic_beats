"""The program: builds the settings, stores, queue, event hub and engines, wires them together, and starts and stops
them in the order of design 2.11 and 4.12. With CBM_TEST=1 and CBM_LOCKCHECK=1 every lock is wrapped in a checker of
the lock rules of design 3.7."""
from __future__ import annotations

import errno
import logging
import os
import signal
import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Iterator, Mapping
from concurrent import futures
from contextlib import contextmanager
from typing import Any

from . import providers
from .api import EVENTS_PING_S
from .engines import Engines
from .events import EventHub, Scheduler
from .jscompat import now_iso, u16slice
from .ops import Ops
from .queue import JobQueue
from .server import Server
from .settings import PROVIDERS, Settings
from .store import DataDir, DataDirBusy, Prefs, ProjectStore
from .undo import UndoStore

log = logging.getLogger(__name__)

STOP_WAIT_S = 2.0            # how long shutdown waits for jobs and streams before it leaves anyway
JANITOR_EVERY_S = 60.0       # client expiry
REFRESH_EVERY_S = 60.0       # probe refresh while a page is connected
PROJECTS_DELAY_S = 0.2
CONFIG_DELAY_S = 0.2
CMD = 'python -m canon_beat_mapper'
NO_SDK_LINE = 'Claude API: not available. Install the anthropic package (pip install anthropic)'


class StartError(Exception):
    """The program cannot start: the message is printed and the process exits 1."""


def cant_use_data(path: str, e: OSError) -> str:
    """The one line of a data folder that cannot be created, read or written (design 9.4)."""
    return f"Can't use the data folder {path}: {e.strerror or e}."


def venv_hint() -> str | None:
    """The line after NO_SDK_LINE when this Python is not a virtual environment but the Canon Beat Mapper folder
    has a .venv (the README's environment, which has the anthropic package): None otherwise."""
    if sys.prefix != sys.base_prefix:
        return None
    if not os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.venv')):
        return None
    py = '.venv\\Scripts\\python' if os.name == 'nt' else '.venv/bin/python'
    return f'If you installed it in .venv, start the program with {py} -m canon_beat_mapper, or activate .venv first.'


def _is_loopback(host: str) -> bool:
    return host in ('localhost', '::1') or host.startswith('127.')


def _url_host(host: str) -> str:
    return f'[{host}]' if ':' in host else host


class App:
    """One running program: every store, the queue, the event hub, the engines and the HTTP server."""

    def __init__(self, env_path: str, cli: dict, data_dir: str | None, *,
                 shell_env: Mapping[str, str] = os.environ) -> None:
        """`cli` holds the command-line values: port, host (both may be None) and open (open the page once
        listening). Nothing is started here."""
        self.cli = cli
        self.data_dir_arg = data_dir
        self.shell_env = shell_env
        self.settings = Settings(env_path, {'port': cli.get('port'), 'host': cli.get('host')}, shell_env)
        test = shell_env.get('CBM_TEST') == '1'
        self.lockcheck = test and shell_env.get('CBM_LOCKCHECK') == '1'
        self.events_ping_s = EVENTS_PING_S
        if test and shell_env.get('CBM_TEST_PING_S'):
            self.events_ping_s = float(shell_env['CBM_TEST_PING_S'])
        self.started = now_iso()
        self.stopping = False
        self.stop_event = threading.Event()
        self.signal: str | None = None      # the name of the first SIGINT/SIGTERM
        self.llm_calls: set[providers.CancelToken] = set()   # open /api/llm requests, cancelled on shutdown
        self.server: Server | None = None
        self._serve_thread: threading.Thread | None = None

    # ------------------------------------------------------------ start

    def start(self) -> None:
        """Takes the data folder, builds everything, listens, starts the queue, the timers and the first probes,
        serves, and prints the startup lines. StartError when the folder is in use, cannot be created or written,
        or the port cannot be bound. On the main thread the signal handlers come first, so a signal during startup is
        a clean shutdown too."""
        if threading.current_thread() is threading.main_thread():
            install_signal_handlers(self)
        cfg = self.settings.config(force=True)
        path = self.settings.data_dir(self.data_dir_arg)
        try:
            self.data = DataDir(path)
        except OSError as e:
            raise StartError(cant_use_data(path, e)) from None
        try:
            self.data.lock(f'pid={os.getpid()} port={cfg["port"]} started={self.started}')
        except DataDirBusy as e:
            raise StartError(f'Another Canon Beat Mapper server is using {self.data.path} ({e.owner_info}). '
                             'Stop it first, or use --data to pick another folder.') from None
        except OSError as e:
            raise StartError(cant_use_data(self.data.path, e)) from None
        try:
            self._build()
            self.server = self._listen(cfg)
        except BaseException:
            self.data.unlock()
            raise
        self.queue.start()
        self.sched.every(JANITOR_EVERY_S, self.hub.expire)
        self.sched.every(REFRESH_EVERY_S, self._refresh_probes)
        self.sched.start()
        probes = [self.engines.probe(p) for p in PROVIDERS]
        self._serve_thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.1},
                                              name='http', daemon=True)
        self._serve_thread.start()
        self._startup_lines(cfg, probes)

    def _build(self) -> None:
        """The objects of startup step 3, wired together (nothing is started)."""
        lk = self._checked if self.lockcheck else None
        self.sched = Scheduler(lk('leaf', 'scheduler') if lk else None)
        self.hub = EventHub(self.sched, lk('leaf', 'hub') if lk else None)
        self.store = ProjectStore(self.data, self._project_event)
        self.prefs = Prefs(self.data)
        self.undo = UndoStore()
        self.engines = Engines(self.settings, self.prefs, self._config_changed)
        self.queue = JobQueue(self.data, self.store, self.engines, self.settings, self.prefs, self.hub)
        self.ops = Ops(self.store, self.undo, self.queue, self.engines)
        self.settings.on_change = lambda provs: self.sched.call_soon(lambda: self.engines.settings_changed(provs))
        self.hub.on_expire += [self.undo.drop_client, self.ops.forget_client]
        if self.lockcheck:
            _install_lock_checks(self)

    def _project_event(self, ev: dict) -> None:
        """ProjectStore.notify: the `project` event now (under the project lock, so in rev order) and a coalesced
        `projects` list."""
        self.hub.publish('project', ev)
        self.hub.coalesce('projects', PROJECTS_DELAY_S, lambda: ('projects', {'list': self.store.list()}))

    def _config_changed(self) -> None:
        self.hub.coalesce('config', CONFIG_DELAY_S, lambda: ('config', self.engines.config_payload()))

    def _refresh_probes(self) -> None:
        if self.hub.has_streams():
            self.engines.refresh_stale()

    def _listen(self, cfg: dict) -> Server:
        host, port = cfg['host'], cfg['port']
        try:
            return Server(self, host, port)
        except socket.gaierror:
            raise StartError(f"Can't listen on HOST={host}: this machine has no such address. Use 127.0.0.1.") from None
        except OSError as e:
            if e.errno == errno.EADDRINUSE:
                msg = (f'Port {port} is already in use on {host}. Stop the other program, or pick another port, '
                       f'e.g.: {CMD} --port {port + 1} (or set PORT in .env)')
            elif e.errno == errno.EACCES:
                msg = f'Not allowed to listen on port {port}. Pick a port above 1024, e.g.: {CMD} --port 8787'
            elif e.errno == errno.EADDRNOTAVAIL:
                msg = f"Can't listen on HOST={host}: this machine has no such address. Use 127.0.0.1."
            else:
                msg = f'Server error: {e.strerror or e}'
            raise StartError(msg) from None

    def url(self) -> str:
        """The page's address as the running line prints it."""
        host = self.settings.config()['host']
        every = host in ('0.0.0.0', '::')
        return f'http://{"127.0.0.1" if every else _url_host(host)}:{self.server.server_port}/'

    def _startup_lines(self, cfg: dict, probes: list) -> None:
        host, port = cfg['host'], self.server.server_port
        every = host in ('0.0.0.0', '::')
        print(f'Canon Beat Mapper is running at {self.url()}{" (listening on all interfaces)" if every else ""}',
              flush=True)
        if not _is_loopback(host):
            print(f'Warning: HOST={host} is not a loopback address. Anyone who can reach this machine on port {port} '
                  'can use the page and spend your API key.'
                  + (" Other devices also need this machine's name or address in ALLOWED_HOSTS." if every else ''),
                  file=sys.stderr, flush=True)
        while futures.wait(probes, 0.1).not_done:
            if self.stop_event.is_set():
                return      # a signal came: the shutdown follows at once, without the probes' lines
        c = self.engines.config_payload()
        a, o, pa, po = cfg['anthropic'], cfg['ollama'], c['anthropic'], c['ollama']
        if pa['sdk']:
            if pa['ready']:
                key = f', key …{u16slice(a["apiKey"], -4)}' if a['apiKey'] else ', signed in without a key'
                print(f'Claude API: ready (model {a["model"]}{", effort " + a["effort"] if a["effort"] else ""}{key})')
            else:
                print(f'Claude API: not ready. {pa["error"]}')
        if po['ready']:
            n = len(po['models'])
            print(f'Ollama: ready at {o["host"]}{" (version " + po["version"] + ")" if po["version"] else ""}, '
                  f'{n} model{"" if n == 1 else "s"}; {"using " + o["model"] if o["model"] else "no model chosen yet"}')
        else:
            print(f'Ollama: not available. {po["error"]}')
        print(f'Data folder: {self.data.path}')
        if not pa['sdk']:
            print(NO_SDK_LINE)
            hint = venv_hint()
            if hint:
                print(hint)
        sys.stdout.flush()
        if self.cli.get('open'):
            webbrowser.open(self.url())

    # ------------------------------------------------------------ stop

    def stop(self) -> bool:
        """Shutdown (design 2.11, 4.12): stop serving, store running jobs as queued and cancel them, end every
        stream, stop the timers, and wait up to 2 s for jobs and streams. Returns whether they all ended."""
        deadline = time.monotonic() + STOP_WAIT_S
        self.stopping = True
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        for token in list(self.llm_calls):
            token.cancel()
        self.queue.stop(STOP_WAIT_S)
        self.hub.close_all()
        self.sched.stop()
        while time.monotonic() < deadline and (self.hub.has_streams() or self.llm_calls):
            time.sleep(0.02)
        return not (self.hub.has_streams() or self.llm_calls or _workers_alive())

    # ------------------------------------------------------------ lock checks (tests only)

    def _checked(self, kind: str, name: str, inner: Any = None) -> CheckedLock:
        return CheckedLock(inner if inner is not None else threading.Lock(), kind, name)


def _workers_alive() -> bool:
    """Whether a job worker thread is still running (the queue names them job-<id>)."""
    return any(t.name.startswith('job-') and t.is_alive() for t in threading.enumerate())


# ---------------------------------------------------------------- the lock checker of design 3.7

_held = threading.local()


def _stack() -> list:
    st = getattr(_held, 'stack', None)
    if st is None:
        st = _held.stack = []
    return st


def _broken(message: str) -> None:
    log.error('Lock rule broken: %s', message, stack_info=True)
    raise AssertionError(f'Lock rule broken: {message}')


def _check(kind: str, name: str, me: object) -> None:
    """Raises AssertionError when taking a lock of this kind now would break rule 1 or 2 of design 3.7."""
    held = [x for x in _stack() if x is not me]
    if not held:
        return
    top = ', '.join(x.name for x in held)
    if any(x.kind in ('leaf', 'jobsfile') for x in held):
        _broken(f'{name} taken while holding {top} (nothing may be called while a leaf lock is held)')
    if kind == 'client':
        _broken(f'{name} taken while holding {top} (it must be the outermost lock)')
    # design 4.6 holds the client lock until an enqueue on the example has written jobs.json
    if kind == 'jobsfile' and any(x.kind != 'client' for x in held):
        _broken(f'{name} taken while holding {top} (it is taken with no lock held but a client lock)')
    if kind == 'project' and any(x.kind == 'queue' for x in held):
        _broken(f'{name} taken while holding {top} (never a project lock under the queue lock)')
    if kind == 'queue' and any(x.kind == 'project' for x in held):
        _broken(f'{name} taken while holding {top} (never the queue lock under a project lock)')


class CheckedLock:
    """A Lock or RLock that checks the lock rules on every acquire and works with threading.Condition."""

    def __init__(self, inner: Any, kind: str, name: str) -> None:
        self._inner = inner
        self.kind = kind
        self.name = name
        self._reentrant = hasattr(inner, '_is_owned')

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if not (self._reentrant and self in _stack()):
            _check(self.kind, self.name, self)
        ok = self._inner.acquire(blocking, timeout)
        if ok:
            _stack().append(self)
        return ok

    def release(self) -> None:
        st = _stack()
        for i in range(len(st) - 1, -1, -1):
            if st[i] is self:
                del st[i]
                break
        self._inner.release()

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, *exc: object) -> None:
        self.release()

    # threading.Condition uses these to release the lock completely while it waits
    def _is_owned(self) -> bool:
        return self in _stack()

    def _release_save(self) -> tuple[Any, int]:
        st = _stack()
        n = st.count(self)
        st[:] = [x for x in st if x is not self]
        if self._reentrant:
            return self._inner._release_save(), n
        self._inner.release()
        return None, n

    def _acquire_restore(self, saved: tuple[Any, int]) -> None:
        state, n = saved
        _check(self.kind, self.name, self)
        if self._reentrant:
            self._inner._acquire_restore(state)
        else:
            self._inner.acquire()
        _stack().extend([self] * n)


class _Mark:
    """Marks a lock that is taken inside code this module cannot wrap (the client lock of Ops)."""

    def __init__(self, kind: str, name: str) -> None:
        self.kind = kind
        self.name = name


def _install_lock_checks(app: App) -> None:
    """Wraps the locks of every object in checked locks. Called before any thread uses them. Not wrapped: the small
    lock inside each CancelToken (one per request; nothing is ever called while it is held)."""
    c = app._checked
    app.settings._lock = c('leaf', 'settings', app.settings._lock)
    store = app.store
    store._locks_lock = c('leaf', 'project lock table', store._locks_lock)
    store._list_lock = c('leaf', 'list cache', store._list_lock)
    store.job_writes._lock = c('leaf', 'job writes', store.job_writes._lock)
    project_lock = store.lock
    wrapped: dict[str, CheckedLock] = {}
    table = threading.Lock()

    def checked_project_lock(pid: str) -> CheckedLock:
        inner = project_lock(pid)
        with table:
            lk = wrapped.get(pid)
            if lk is None or lk._inner is not inner:
                lk = wrapped[pid] = CheckedLock(inner, 'project', f'project lock {pid}')
            return lk
    store.lock = checked_project_lock
    app.prefs._lock = c('leaf', 'prefs', app.prefs._lock)
    app.undo._lock = c('leaf', 'undo', app.undo._lock)
    app.engines._lock = c('leaf', 'engines', app.engines._lock)
    ops = app.ops
    ops._map_lock = c('leaf', 'ops map', ops._map_lock)
    client_lock = ops.client_lock

    @contextmanager
    def checked_client_lock(client: str) -> Iterator[None]:
        mark = _Mark('client', f'client lock {client}')
        _check(mark.kind, mark.name, mark)
        _stack().append(mark)
        try:
            with client_lock(client):
                yield
        finally:
            _stack().remove(mark)
    ops.client_lock = checked_client_lock
    q = app.queue
    q.lock = c('queue', 'queue', q.lock)
    q._cond = threading.Condition(q.lock)
    q._file_lock = c('jobsfile', 'jobs file', q._file_lock)
    for p in PROVIDERS:
        providers.semaphore(app.settings, p)._cond = threading.Condition(c('leaf', f'{p} semaphore'))


def install_signal_handlers(app: App) -> None:
    """SIGINT/SIGTERM handlers (main thread): the first signal sets app.signal and app.stop_event; a second one
    leaves at once with exit code 1 (server.md 3.3)."""
    def handler(signum: int, frame: Any) -> None:
        if app.signal:
            os._exit(1)
        app.signal = signal.Signals(signum).name
        app.stop_event.set()
    signal.signal(signal.SIGINT, handler)
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, handler)


def wait_for_signal(app: App) -> str:
    """Installs the signal handlers (main thread), then waits for the first signal, which may have come already
    during startup; returns its name."""
    install_signal_handlers(app)
    while not app.stop_event.wait(0.5):
        pass
    return app.signal or 'stop'
