"""Data on disk: the data folder and its lock, project files, the preferences file, and atomic writes.

Every project is one file, data/projects/<pid>.json, in the project-file format plus `rev`. Every write to a project
goes through ProjectStore.update (or create/delete) under that project's lock; readers take no lock, because an
atomic replace lets them see the old or the new file, never a mix. Project data is never cached: each read goes to
the file. Only the project list keeps a stat-keyed cache of names and dates.
"""
from __future__ import annotations

import copy
import errno
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, NamedTuple

from .errors import ApiError
from .example import EXAMPLE_ID
from .jscompat import js_json, now_iso, parse_json
from .model import ENGINES, SAFE_ID, new_id
from .normalize import hydrate, serialize
from .undo import Diff, JobWrites, diff_project

log = logging.getLogger(__name__)

FORMAT = 'canon-beat-mapper'
VERSION = 1
TMP_MAX_AGE_S = 3600

_FULL = {errno.ENOSPC} | ({errno.EDQUOT} if hasattr(errno, 'EDQUOT') else set())
# Windows locks a byte range; locking one byte far past the text keeps the holder's info readable by others.
_WIN_LOCK_AT = 1 << 30


def save_err(e: OSError) -> str:
    """The text of a failed write: 'Storage is full. …' for a full disk or quota, else the error's own text."""
    if getattr(e, 'errno', None) in _FULL:
        return 'Storage is full. Delete old projects or save a project file.'
    return str(e) or 'unknown error'


def _replace(tmp: str, path: str) -> None:
    # On Windows a reader that has the target open makes os.replace fail for a moment.
    for attempt in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if os.name != 'nt' or attempt == 9:
                raise
            time.sleep(0.02)


def _fsync_dir(d: str) -> None:
    if os.name == 'nt':
        return
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write(path: str, data: bytes) -> None:
    """Writes `<dir>/.<name>.<8 hex>.tmp`, flushes and fsyncs it, replaces `path` with it, then fsyncs the folder.
    On any failure the temp file is removed and `path` is unchanged."""
    d, name = os.path.split(os.path.abspath(path))
    tmp = os.path.join(d, f'.{name}.{secrets.token_hex(4)}.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o666)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    _fsync_dir(d)


# ---------------------------------------------------------------- the data folder and its lock

class DataDirBusy(Exception):
    """Another process holds the data folder's lock; `owner_info` is what it wrote into .lock."""

    def __init__(self, owner_info: str) -> None:
        super().__init__(owner_info)
        self.owner_info = owner_info


def _try_lock(fd: int) -> bool:
    if os.name == 'nt':
        import msvcrt
        os.lseek(fd, _WIN_LOCK_AT, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
    import fcntl
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fd: int) -> None:
    if os.name == 'nt':
        import msvcrt
        os.lseek(fd, _WIN_LOCK_AT, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


class DataDir:
    """The data folder: projects/, jobs.json, prefs.json and the .lock that allows one server per folder."""

    def __init__(self, path: str) -> None:
        self.path = os.path.abspath(path)
        self.projects = os.path.join(self.path, 'projects')
        self.lock_path = os.path.join(self.path, '.lock')
        os.makedirs(self.projects, exist_ok=True)
        self._fd: int | None = None
        self._remove_old_temps()

    def _remove_old_temps(self) -> None:
        cutoff = time.time() - TMP_MAX_AGE_S
        for d in (self.path, self.projects):
            for name in os.listdir(d):
                if name.startswith('.') and name.endswith('.tmp'):
                    path = os.path.join(d, name)
                    try:
                        if os.stat(path).st_mtime < cutoff:
                            os.remove(path)
                    except OSError:
                        pass

    def _lock_text(self) -> str:
        try:
            with open(self.lock_path, encoding='utf-8', errors='replace') as f:
                return f.read().strip('\0 \r\n')
        except OSError:
            return ''

    def lock(self, info: str) -> None:
        """Takes the folder's lock for this process and writes `info` into .lock; DataDirBusy if it is held."""
        if self._fd is not None:
            return
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o644)
        if not _try_lock(fd):
            os.close(fd)
            raise DataDirBusy(self._lock_text())
        os.ftruncate(fd, 0)
        os.write(fd, info.encode('utf-8'))
        self._fd = fd

    def unlock(self) -> None:
        """Releases the lock taken by lock()."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            os.ftruncate(fd, 0)
            _unlock(fd)
        finally:
            os.close(fd)

    def holder(self) -> str | None:
        """What .lock says when another process (or another DataDir) holds the lock; None when it is free or ours."""
        if self._fd is not None:
            return None
        try:
            fd = os.open(self.lock_path, os.O_RDWR)
        except FileNotFoundError:
            return None
        try:
            if _try_lock(fd):
                _unlock(fd)
                return None
            return self._lock_text()
        finally:
            os.close(fd)


# ---------------------------------------------------------------- projects

class Gone(ApiError):
    """410 gone: the project does not exist (deleted, or never stored)."""

    def __init__(self) -> None:
        super().__init__(410, 'gone', 'That project was deleted.')


class IdTaken(Exception):
    """create() was given the id of a project that already has a file."""


class _BadFile(Exception):
    """A project file that cannot be used; the argument is the reason shown after 'Could not read <path>: '."""


class _NewerFile(Exception):
    """A project file written by a newer version of the program."""


class Update(NamedTuple):
    """What ProjectStore.update did: fn's return value, the diff, the rev now stored, and the project after the
    write (the unchanged project when the diff is empty), in the form get() returns. The diff's records are those of
    `project`, so treat it as read-only."""
    result: Any
    diff: Diff
    rev: int
    project: dict


def _shape_ok(project: dict) -> bool:
    """Whether a parsed project has the shape the program writes, as far as reading it relies on: every story an
    object keyed by its id, its texts strings, its analysis and comparison objects, and the id lists lists."""
    for key, s in project['stories'].items():
        if not (isinstance(s, dict) and s.get('id') == key):
            return False
        if any(s.get(k) is not None and not isinstance(s[k], str) for k in ('title', 'author', 'text')):
            return False
        if any(s.get(k) is not None and not isinstance(s[k], dict) for k in ('an', 'al')):
            return False
    return (all(project.get(k) is None or isinstance(project[k], list) for k in ('ficIds', 'hidden'))
            and (project.get('originalId') is None or isinstance(project['originalId'], str)))


def _parse_file(data: bytes, pid: str) -> tuple[dict, int]:
    """(project, rev) of a stored project file; _BadFile or _NewerFile when it cannot be used."""
    try:
        obj = parse_json(data.decode('utf-8'))
    except ValueError as e:              # also UnicodeDecodeError
        raise _BadFile(str(e)) from None
    except RecursionError:
        raise _BadFile('it is nested too deeply') from None
    if not (isinstance(obj, dict) and obj.get('format') == FORMAT and isinstance(obj.get('project'), dict)):
        raise _BadFile('it is not a Canon Beat Mapper project file')
    version = obj.get('version')
    if isinstance(version, int) and not isinstance(version, bool) and version > VERSION:
        raise _NewerFile()
    project = obj['project']
    if version != VERSION or not isinstance(project.get('stories'), dict):
        raise _BadFile('it is not a Canon Beat Mapper project file')
    if project.get('id') != pid:
        raise _BadFile(f'the project inside it is not {pid}')
    if not _shape_ok(project):
        raise _BadFile('its project data is not in the expected shape')
    rev = obj.get('rev')
    return project, rev if isinstance(rev, int) and not isinstance(rev, bool) else 0


class ProjectStore:
    """Project files in data/projects, one per project, with a per-project lock for every write.

    `notify(event)` is called with the `project` event of every write and delete, while the project's lock is
    held (so events of one project go out in rev order); it must only queue work. `job_writes` is where jobs record
    what they stored, for undo (design 5.5).
    """

    def __init__(self, data: DataDir, notify: Callable[[dict], None]) -> None:
        self.data = data
        self.notify = notify
        self.job_writes = JobWrites()
        self._locks: dict[str, AbstractContextManager] = {}
        self._locks_lock = threading.Lock()
        self._list_cache: dict[str, tuple[tuple, dict | None]] = {}
        self._list_lock = threading.Lock()

    def lock(self, pid: str) -> AbstractContextManager:
        """The project's lock: a re-entrant lock, created on first use, for a `with` statement."""
        with self._locks_lock:
            lk = self._locks.get(pid)
            if lk is None:
                lk = self._locks[pid] = threading.RLock()
            return lk

    def _path(self, pid: str) -> str:
        if not (isinstance(pid, str) and SAFE_ID.match(pid)) or pid == EXAMPLE_ID:
            raise Gone()
        return os.path.join(self.data.projects, pid + '.json')

    def exists(self, pid: str) -> bool:
        """Whether a stored project has this id."""
        try:
            return os.path.isfile(self._path(pid))
        except Gone:
            return False

    def get(self, pid: str) -> dict:
        """The stored project, read from its file now and hydrated, with `rev` added. Gone when there is no such
        project; ApiError 500 read_failed when its file cannot be used."""
        path = self._path(pid)
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except FileNotFoundError:
            raise Gone() from None
        except OSError as e:
            raise ApiError(500, 'read_failed', f'Could not read {path}: {e.strerror or e}.') from None
        try:
            project, rev = _parse_file(data, pid)
        except _NewerFile:
            raise ApiError(500, 'read_failed',
                           'That project was saved by a newer version of Canon Beat Mapper.') from None
        except _BadFile as e:
            raise ApiError(500, 'read_failed', f'Could not read {path}: {e}.') from None
        p = hydrate(project)
        p['rev'] = rev
        return p

    def _list_entry(self, name: str, path: str) -> dict | None:
        pid = name[:-len('.json')]
        try:
            if not SAFE_ID.match(pid) or pid == EXAMPLE_ID:
                raise _BadFile('its name is not a project id')
            with open(path, 'rb') as f:
                project, _ = _parse_file(f.read(), pid)
        except _NewerFile:
            log.warning('Skipped %s: it was saved by a newer version of Canon Beat Mapper.', path)
            return None
        except (_BadFile, OSError) as e:
            log.warning('Skipped %s: %s.', path, e)
            return None
        fic_ids = project.get('ficIds')
        return {'id': pid, 'name': project.get('name'), 'updated': project.get('updated'),
                'nf': len(fic_ids) if isinstance(fic_ids, list) else 0}

    def list(self) -> list[dict]:
        """[{id, name, updated, nf}] of every stored project, newest `updated` first, ties by id, a missing
        `updated` last. Files that cannot be used are skipped (logged once per change of the file)."""
        with self._list_lock:
            cache = dict(self._list_cache)
        fresh: dict[str, tuple[tuple, dict | None]] = {}
        for name in os.listdir(self.data.projects):
            if not name.endswith('.json'):
                continue
            path = os.path.join(self.data.projects, name)
            try:
                st = os.stat(path)
            except OSError:
                continue
            key = (st.st_mtime_ns, st.st_size, st.st_ino)
            old = cache.get(name)
            fresh[name] = old if old and old[0] == key else (key, self._list_entry(name, path))
        with self._list_lock:
            self._list_cache = fresh
        out = sorted((dict(e) for _, e in fresh.values() if e), key=lambda e: e['id'])
        dated = [e for e in out if isinstance(e['updated'], str)]
        dated.sort(key=lambda e: e['updated'], reverse=True)       # stable: equal dates stay in id order
        return dated + [e for e in out if not isinstance(e['updated'], str)]

    def new_pid(self) -> str:
        """'p' + rid() that no project file has."""
        return new_id('p', {n[:-len('.json')] for n in os.listdir(self.data.projects) if n.endswith('.json')})

    def _write(self, pid: str, stored: dict, rev: int, now: str) -> None:
        body = {'format': FORMAT, 'version': VERSION, 'exported': now, 'rev': rev, 'project': stored}
        try:
            atomic_write(self._path(pid), js_json(body, 1).encode('utf-8'))
        except OSError as e:
            raise ApiError(500, 'write_failed', save_err(e)) from e

    def _notify(self, event: dict) -> None:
        try:
            self.notify(event)
        except Exception:
            # the write is already on disk; a failed event must not turn it into an error answer
            log.exception('Could not send the project event %s', event)

    @staticmethod
    def _event(pid: str, rev: int, updated: Any, changed: list[str], **extra: Any) -> dict:
        ev = {'pid': pid, 'rev': rev, 'updated': updated, 'changed': changed}
        ev.update((k, v) for k, v in extra.items() if v)
        return ev

    def create(self, p: dict, *, by: str | None = None) -> dict:
        """Stores a new project with rev 1 and `updated` now, sends its `project` event (every story changed) and
        returns it as get() would. IdTaken when a file already has its id."""
        pid = p['id']
        with self.lock(pid):
            if os.path.exists(self._path(pid)):
                raise IdTaken(pid)
            now = now_iso()
            project = hydrate(serialize({**p, 'updated': now}))
            self._write(pid, serialize(project), 1, now)
            project['rev'] = 1
            self._notify(self._event(pid, 1, now, list(project['stories']), by=by))
            return project

    def update(self, pid: str, fn: Callable[[dict], Any], *, by: str | None = None, job: str | None = None,
               job_kind: str | None = None) -> Update:
        """Under the project's lock: read the project, let fn(p) change it in place (fn may raise before changing
        anything), and if anything changed, write it with rev + 1 and `updated` now and send its `project` event.
        Gone when the project does not exist; ApiError 500 write_failed when the file cannot be written (it then
        stays as it was)."""
        with self.lock(pid):
            p = self.get(pid)
            before = copy.deepcopy(p)
            result = fn(p)
            now = now_iso()
            p['updated'] = now
            after = hydrate(serialize(p))           # the canonical form: what is written is what get() returns
            diff = diff_project(before, after)
            if diff.empty():
                return Update(result, diff, before['rev'], before)
            rev = before['rev'] + 1
            self._write(pid, serialize(after), rev, now)
            after['rev'] = rev
            self._notify(self._event(pid, rev, now, diff.changed_sids(), by=by, job=job, jobKind=job_kind))
            return Update(result, diff, rev, after)

    def delete(self, pid: str, *, by: str | None = None) -> None:
        """Removes the project's file under its lock and sends a `project` event with `deleted: true`. Gone when
        there is no such project."""
        with self.lock(pid):
            path = self._path(pid)
            rev, updated = 0, None
            try:
                with open(path, 'rb') as f:
                    project, rev = _parse_file(f.read(), pid)
                updated = project.get('updated')
            except FileNotFoundError:
                raise Gone() from None
            except (OSError, _BadFile, _NewerFile):
                pass                     # an unreadable file can still be deleted
            try:
                os.remove(path)
            except FileNotFoundError:
                raise Gone() from None
            except OSError as e:
                raise ApiError(500, 'write_failed', save_err(e)) from e
            _fsync_dir(self.data.projects)
            self._notify(self._event(pid, rev, updated, [], deleted=True, by=by))


# ---------------------------------------------------------------- preferences

def _norm_prefs(d: Any) -> dict:
    """prefs.json in its one valid shape: unknown keys dropped, bad values replaced by the defaults."""
    d = d if isinstance(d, dict) else {}
    models = d.get('models') if isinstance(d.get('models'), dict) else {}
    queue = d.get('queue') if isinstance(d.get('queue'), dict) else {}
    conc = queue.get('conc')
    if isinstance(conc, (int, float)) and not isinstance(conc, bool) and conc == conc:
        conc = int(min(3, max(1, conc)))          # clamped first, so an infinite value gives 3 (or 1)
    else:
        conc = 1
    paused = queue.get('paused')
    return {'engine': d.get('engine') if d.get('engine') in ENGINES else '',
            'models': {e: models[e] if isinstance(models.get(e), str) else '' for e in ('api', 'ollama')},
            'queue': {'paused': paused if isinstance(paused, bool) else False, 'conc': conc}}


class Prefs:
    """data/prefs.json: the remembered engine and models, and the queue's pause and concurrency.

    `update(fn)` is the only way to change it: one read-modify-write under the prefs lock, so concurrent changes
    never drop each other.
    """

    def __init__(self, data: DataDir) -> None:
        self.path = os.path.join(data.path, 'prefs.json')
        self._lock = threading.Lock()
        raw: Any = None
        try:
            with open(self.path, encoding='utf-8') as f:
                raw = parse_json(f.read())
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError) as e:
            log.warning('Could not read %s (%s); using the default preferences.', self.path, e)
        self._value = _norm_prefs(raw)

    def get(self) -> dict:
        """A copy of the current preferences."""
        with self._lock:
            return copy.deepcopy(self._value)

    def update(self, fn: Callable[[dict], None]) -> bool:
        """fn changes a copy in place; the normalised result is written and kept if it differs. Returns whether
        it changed. ApiError 500 write_failed when the file cannot be written (nothing changes then)."""
        with self._lock:
            new = copy.deepcopy(self._value)
            fn(new)
            new = _norm_prefs(new)
            if new == self._value:
                return False
            try:
                atomic_write(self.path, js_json(new).encode('utf-8'))
            except OSError as e:
                raise ApiError(500, 'write_failed', save_err(e)) from e
            self._value = new
            return True

    def set(self, **changes: Any) -> bool:
        """update() that replaces whole top-level keys."""
        return self.update(lambda d: d.update(changes))
