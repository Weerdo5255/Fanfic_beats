"""The job queue (design section 4, queue.md): one global queue of analyses and comparisons for every project.

Jobs are plain dicts (the record of design 4.1, key order kept) in a list sorted by (ord, id). The queue lock (an
RLock) guards the list and every record; job bodies run on one worker thread per running job (jobrun.py) and report
through JobCtx, which takes the same lock. jobs.json holds every record, checkpoints included: a snapshot is taken
under the queue lock and written after it is released, under a separate file lock, so no queue operation waits for
serialisation or fsync and an older snapshot never overwrites a newer one.

Lock rules (design 3.7): the queue lock is never held together with a project lock, and while it is held nothing
calls Engines, Settings, providers, the store, a cancel closer or the jobs.json write. Closers of cancelled jobs
run (through CancelToken.cancel) after the lock is released.
"""
from __future__ import annotations

import logging
import math
import os
import threading
import time
from typing import TYPE_CHECKING, Any

from .errors import ApiError, LlmError, err_msg, redact, retryable
from .jobrun import JobCtx, run_job
from .jscompat import js_json, js_trim, js_truthy, now_iso, now_ms, parse_json, trunc
from .model import ENGINES, SERVER_ENGINES, fics, new_id, orig
from .providers import CancelToken
from .store import atomic_write

if TYPE_CHECKING:
    from .engines import Engines
    from .events import EventHub
    from .settings import Settings
    from .store import DataDir, Prefs, ProjectStore

log = logging.getLogger(__name__)

FORMAT = 'canon-beat-mapper-jobs'
VERSION = 1
KINDS = ('analyse', 'compare')
LIVE = frozenset({'queued', 'running', 'waiting'})
FINISHED = frozenset({'done', 'failed', 'cancelled'})
COMMANDS = ('cancel', 'retry', 'now', 'remove', 'up', 'down')
BULK = ('unanalysed', 'compare-all')
RETRY_DELAYS_MS = (30_000, 120_000, 300_000)      # indexed by attempts - 1; a fourth failure is final
JOBS_DELAY_S = 0.1
PROGRESS_DELAY_S = 0.25
BAD_ENGINE = 'That engine is not available here. Choose another engine.'
UNKNOWN_STATE = 'This job was stored in an unknown state.'

# The job record (design 4.1) in its stored key order, with the value of each field in a new job.
_FIELDS: dict[str, Any] = {
    'id': '', 'kind': '', 'pid': '', 'pname': '', 'sid': '', 'stitle': '', 'role': 'fanfic', 'oid': '', 'eng': '',
    'model': '', 'deep': False, 'status': 'queued', 'ord': 0, 'created': None, 'started': None, 'finished': None,
    'step': '', 'sub': '', 'prog': None, 'chars': 0, 'error': None, 'errCode': None, 'note': '', 'attempts': 0,
    'retryAt': 0, 'cp': None, 'phase': '', 'usage': None, 'modelUsed': ''}
_STR = ('pname', 'stitle', 'role', 'oid', 'eng', 'model', 'step', 'sub', 'note', 'modelUsed')
_STR_OR_NONE = ('created', 'started', 'finished', 'error', 'errCode')
_DICT_OR_NONE = ('prog', 'cp', 'usage')
_INT = ('chars', 'attempts', 'retryAt')


def is_live(j: dict) -> bool:
    """Whether a job is queued, running or waiting to retry."""
    return j['status'] in LIVE


def _key(j: dict) -> tuple:
    return j['ord'], j['id']


def _index(lst: list, j: dict) -> int:
    """The position of the record j in lst (by identity), -1 if absent."""
    return next((i for i, k in enumerate(lst) if k is j), -1)


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _bad_engine() -> ApiError:
    return ApiError(400, 'bad_engine', BAD_ENGINE)


class JobQueue:
    """The queue: records, order, dependencies, dedup, the pump, commands and jobs.json (design 2.10, 4)."""

    def __init__(self, data: DataDir, store: ProjectStore, engines: Engines, settings: Settings, prefs: Prefs,
                 hub: EventHub) -> None:
        self.store = store
        self.engines = engines
        self.settings = settings
        self.prefs = prefs
        self.hub = hub
        self.path = os.path.join(data.path, 'jobs.json')
        self.lock = threading.RLock()
        self.seq = 0                    # +1 for every jobs/progress payload built
        self.jobs: list[dict] = []      # sorted by (ord, id)
        self.paused = False
        self.conc = 1
        self.ready = False              # set once jobs.json is loaded and recovered
        self.stopping = False
        self._ord_n = 0                 # the per-process counter of new ords
        self._running: dict[str, CancelToken] = {}
        self._threads: dict[str, threading.Thread] = {}
        # ids of running fanfic analyses that stored their beats while the original had none (jobrun.run_analyse)
        self.before_orig: set[str] = set()
        self._cond = threading.Condition(self.lock)
        self._wake_due: int | None = None   # epoch ms of the next timed pump (waiting jobs)
        self._waker: threading.Thread | None = None
        self._wseq = 0
        self._written_seq = 0
        self._file_lock = threading.Lock()

    # ------------------------------------------------------------ start and stop

    def start(self) -> None:
        """Loads jobs.json and prefs, puts jobs that were running back in the queue (their interrupted start does
        not count as an attempt), starts the wake thread and pumps."""
        jobs = self._load()
        queue = self.prefs.get()['queue']
        with self.lock:
            self.paused, self.conc = queue['paused'], queue['conc']
            self.jobs = jobs
            for j in jobs:
                if j['status'] == 'running':
                    j.update(status='queued', step='', sub='', attempts=max(0, j['attempts'] - 1))
            self.ready = True
            self.jobs_changed()
            snap = self._snap()
        self._write(snap)
        self._waker = threading.Thread(target=self._wake_loop, name='queue-wake', daemon=True)
        self._waker.start()
        self.pump()

    def stop(self, timeout: float = 2.0) -> None:
        """Shutdown (design 4.12): no new starts; running jobs are stored as queued with their attempt given back,
        then cancelled. Waits up to `timeout` seconds for the workers."""
        deadline = time.monotonic() + timeout
        with self.lock:
            self.stopping = True
            self._cond.notify_all()
            tokens = []
            for j in self.jobs:
                if j['status'] == 'running':
                    j.update(status='queued', step='', sub='', attempts=max(0, j['attempts'] - 1), finished=None)
                    if j['id'] in self._running:
                        tokens.append(self._running[j['id']])
            threads = list(self._threads.values())
            snap = self._snap()
        self._write(snap)
        for t in tokens:
            t.cancel()
        for th in [*threads, *([self._waker] if self._waker else [])]:
            th.join(max(0.0, deadline - time.monotonic()))

    def _load(self) -> list[dict]:
        """The records of jobs.json (design 3.4): a file that cannot be used is renamed and the queue starts empty."""
        try:
            with open(self.path, 'rb') as f:
                data = f.read()
        except FileNotFoundError:
            return []
        except OSError as e:
            log.error('Could not read %s (%s); the queue starts empty.', self.path, e)
            return []
        try:
            obj = parse_json(data.decode('utf-8'))
            if not (isinstance(obj, dict) and obj.get('format') == FORMAT and obj.get('version') == VERSION
                    and isinstance(obj.get('jobs'), list)):
                raise ValueError('it is not a Canon Beat Mapper job list')
        except (ValueError, RecursionError) as e:
            bad = f'{self.path}.bad-{now_ms()}'
            try:
                os.replace(self.path, bad)
            except OSError:
                bad = self.path
            log.warning('Could not read %s (%s); it is kept as %s and the queue starts empty.', self.path, e, bad)
            return []
        jobs: list[dict] = []
        seen: set[str] = set()
        for r in obj['jobs']:
            j = self._clean(r)
            if j is None or j['id'] in seen:
                log.warning('Dropped a job record of %s that cannot be used.', self.path)
                continue
            seen.add(j['id'])
            jobs.append(j)
        jobs.sort(key=_key)
        return jobs

    def _clean(self, r: Any) -> dict | None:
        """A stored record with every field of design 4.1 (defaults for missing or mistyped ones), or None when it
        has no usable id, pid, sid or kind."""
        if not (isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k] for k in ('id', 'pid', 'sid'))
                and r.get('kind') in KINDS):
            return None
        j = {k: r.get(k, d) for k, d in _FIELDS.items()}
        for k in _STR:
            if not isinstance(j[k], str):
                j[k] = _FIELDS[k]
        for k in _STR_OR_NONE:
            if not (j[k] is None or isinstance(j[k], str)):
                j[k] = None
        for k in _DICT_OR_NONE:
            if not (j[k] is None or isinstance(j[k], dict)):
                j[k] = None
        for k in _INT:
            j[k] = max(0, int(j[k])) if _number(j[k]) else 0
        j['deep'] = j['deep'] is True
        j['phase'] = 'align' if j['phase'] == 'align' else ''
        j['ord'] = j['ord'] if _number(j['ord']) else self._new_ord()
        j['created'] = j['created'] or now_iso()
        if j['status'] not in LIVE | FINISHED:
            j.update(status='failed', error=UNKNOWN_STATE, errCode='error', finished=j['finished'] or now_iso())
        elif is_live(j) and j['eng'] not in ENGINES:
            j.update(status='failed', error=BAD_ENGINE, errCode='bad_engine', finished=now_iso())
        return j

    # ------------------------------------------------------------ views and events

    def snapshot(self) -> dict:
        """The `jobs` payload: {now, seq, paused, conc, jobs: [JobView in (ord, id) order]}, with the next seq."""
        with self.lock:
            self.seq += 1
            return {'now': now_ms(), 'seq': self.seq, 'paused': self.paused, 'conc': self.conc,
                    'jobs': [self.view(j) for j in self.jobs]}

    def view(self, j: dict) -> dict:
        """JobView: the record without its checkpoint, plus `resumable` and `blockedBy` (design 4.1)."""
        with self.lock:
            v = {k: x for k, x in j.items() if k != 'cp'}
            v['resumable'] = js_truthy(j['cp']) or j['phase'] != ''
            b = self._blocked_by(j) if j['status'] in ('queued', 'waiting') else None
            v['blockedBy'] = b['id'] if b else None
            return v

    def jobs_changed(self) -> None:
        """Asks for a `jobs` event (coalesced). Caller holds the lock."""
        self.hub.coalesce('jobs', JOBS_DELAY_S, lambda: ('jobs', self.snapshot()))

    def touch(self, j: dict) -> None:
        """Asks for a `progress` event of j (coalesced per job). Caller holds the lock."""
        jid = j['id']
        self.hub.coalesce('progress:' + jid, PROGRESS_DELAY_S, lambda: self._progress_event(jid))

    def _progress_event(self, jid: str) -> tuple[str, dict] | None:
        with self.lock:
            j = self._by_id(jid)
            if j is None:
                return None
            self.seq += 1
            return 'progress', {'now': now_ms(), 'seq': self.seq, 'id': jid, 'status': j['status'],
                                'step': j['step'], 'sub': j['sub'], 'prog': j['prog'], 'chars': j['chars'],
                                'modelUsed': j['modelUsed'], 'usage': j['usage']}

    # ------------------------------------------------------------ persistence

    def _snap(self) -> tuple[int, list[dict]]:
        """A jobs.json snapshot (shallow copies of the records). Caller holds the lock. Records are never changed
        in place below the top level (cp, prog and usage are replaced, not mutated), so the copies may share them."""
        self._wseq += 1
        return self._wseq, [dict(j) for j in self.jobs]

    def _write(self, snap: tuple[int, list[dict]]) -> None:
        """Writes a snapshot unless a newer one was written already. Called with no lock held. A failed write is
        logged; the queue keeps its state in memory."""
        wseq, records = snap
        with self._file_lock:
            if wseq <= self._written_seq:
                return
            data = js_json({'format': FORMAT, 'version': VERSION, 'jobs': records}).encode('utf-8')
            try:
                atomic_write(self.path, data)
            except OSError as e:
                log.error('Could not write %s: %s', self.path, e)
                return
            self._written_seq = wseq

    def persist(self) -> None:
        """Writes jobs.json now (takes a snapshot under the lock, writes after releasing it)."""
        with self.lock:
            snap = self._snap()
        self._write(snap)

    # ------------------------------------------------------------ records, order, dependencies

    def _by_id(self, jid: str) -> dict | None:
        return next((j for j in self.jobs if j['id'] == jid), None)

    def _new_ord(self) -> int:
        o = now_ms() * 1000 + self._ord_n % 1000
        self._ord_n += 1
        return o

    def _sort(self) -> None:
        self.jobs.sort(key=_key)

    def add_job(self, f: dict) -> tuple[dict, bool]:
        """(job, dup): the queued job with the same kind, pid, sid, engine, model and deep flag, or a new job from
        f {kind, pid, pname, sid, stitle, role, oid, eng, model, deep, ord?}. Caller holds the lock."""
        model, deep = f.get('model') or '', bool(f.get('deep'))
        for j in self.jobs:
            if (j['status'] == 'queued' and j['kind'] == f['kind'] and j['pid'] == f['pid'] and j['sid'] == f['sid']
                    and j['eng'] == f['eng'] and j['model'] == model and j['deep'] == deep):
                return j, True
        j = {**_FIELDS, 'id': new_id('j', {k['id'] for k in self.jobs}), 'kind': f['kind'], 'pid': f['pid'],
             'pname': f['pname'], 'sid': f['sid'], 'stitle': f['stitle'], 'role': f['role'], 'oid': f['oid'],
             'eng': f['eng'], 'model': model, 'deep': deep,
             'ord': f['ord'] if f.get('ord') is not None else self._new_ord(), 'created': now_iso()}
        self.jobs.append(j)
        self._sort()
        return j, False

    def set_order(self, lst: list[dict]) -> None:
        """Renumbers the live jobs `lst` so their ords increase in that order: a job whose ord is not above the one
        before it gets floor(previous) + 1. Caller holds the lock."""
        prev = None
        for j in lst:
            if prev is not None and not j['ord'] > prev:
                j['ord'] = math.floor(prev) + 1
            prev = j['ord']
        self._sort()

    def _blocked_by(self, j: dict) -> dict | None:
        """The first live job on the same text (or, for a comparison, on its original) that j must wait for: any
        running one; for a comparison, any analysis; otherwise one ahead of it, except that an analysis does not
        wait for a comparison that has not started (it replaces the beats that comparison would use)."""
        for k in self.jobs:
            if k is j or not is_live(k) or k['pid'] != j['pid']:
                continue
            if not (k['sid'] == j['sid'] or (j['kind'] == 'compare' and k['sid'] == j['oid'])):
                continue
            if (k['status'] == 'running' or (j['kind'] == 'compare' and k['kind'] == 'analyse')
                    or (_key(k) < _key(j) and not (j['kind'] == 'analyse' and k['kind'] == 'compare'))):
                return k
        return None

    def live_jobs(self, pid: str | None = None) -> list[dict]:
        """The live jobs (of one project, or of all), in queue order. Caller holds the lock."""
        return [j for j in self.jobs if is_live(j) and (pid is None or j['pid'] == pid)]

    def _pending(self, pid: str, sid: str) -> dict | None:
        mine = [j for j in self.jobs if j['pid'] == pid and j['sid'] == sid and is_live(j)]
        return next((j for j in mine if j['status'] == 'running'), mine[0] if mine else None)

    def pending(self, pid: str, sid: str) -> dict | None:
        """The JobView of the job a text is waiting for: its running job, else its first live job, else None."""
        with self.lock:
            j = self._pending(pid, sid)
            return self.view(j) if j else None

    def set_fields(self, j: dict, **fields: Any) -> None:
        """Sets display fields of a job (stitle, note) for the job bodies and asks for a `jobs` event."""
        with self.lock:
            j.update(fields)
            self.jobs_changed()

    def save_checkpoint(self, j: dict, cp: dict | None) -> None:
        """Stores a checkpoint (a copy the caller no longer changes) and writes jobs.json before returning."""
        with self.lock:
            j['cp'] = cp
            self.touch(j)
            snap = self._snap()
        self._write(snap)

    # ------------------------------------------------------------ enqueue

    def check(self, p: dict, kind: str, sid: str) -> None:
        """The enqueue refusals of design 4.6 steps 5-7 against a project (stored or the in-memory example)."""
        s = p['stories'].get(sid)
        if not isinstance(s, dict):
            raise ApiError(410, 'gone', 'That text is no longer in this project.')
        if kind == 'analyse' and not js_trim(s.get('text') or ''):
            raise ApiError(409, 'notext', f'Add the text of “{trunc(s.get("title"), 30)}” first.')
        if kind == 'compare':
            if sid == p.get('originalId'):
                raise ApiError(400, 'invalid', 'The original cannot be compared with itself.')
            o = orig(p)
            if not (o and js_truthy(o.get('an'))):
                raise ApiError(409, 'noorig', 'Analyse the original first.')
            if not js_truthy(s.get('an')):
                raise ApiError(409, 'nofic', 'Analyse this fanfic first.')

    def _engine(self, eng: Any, model: Any) -> tuple[str, str]:
        """The job's engine and model (design 4.6 step 3): the defaults for missing values, '' as quick's model."""
        if eng is None:
            eng = self.engines.default_engine()
        if not (isinstance(eng, str) and eng in ENGINES):
            raise _bad_engine()
        if eng not in SERVER_ENGINES:
            return eng, ''
        if model is None:
            model = self.engines.default_model(eng)
        if not isinstance(model, str):
            raise ApiError(400, 'invalid', '"model" must be a string.')
        return eng, model

    def _new(self, p: dict, kind: str, sid: str, eng: str, model: str, deep: bool) -> tuple[dict, bool]:
        s = p['stories'][sid]
        return self.add_job({'kind': kind, 'pid': p['id'], 'pname': p.get('name'), 'sid': sid,
                             'stitle': s.get('title'), 'role': s.get('role'), 'oid': p.get('originalId'),
                             'eng': eng, 'model': model, 'deep': deep})

    def enqueue(self, client: str, pid: str, kind: str, sid: str, *, eng: str | None = None,
                model: str | None = None, deep: bool = False, remember: bool = False, quiet: bool = False) -> dict:
        """POST /api/jobs for a stored project (design 4.6 steps 3-8): {pid, job, dup, ahead}; ApiError when
        refused. `client` and `quiet` belong to the page's toasts; the queue does not use them."""
        if kind not in KINDS:
            raise ApiError(400, 'invalid', 'Unknown job kind.')
        eng, model = self._engine(eng, model)
        deep = bool(deep) and eng != 'quick'
        if remember and eng != 'quick':
            self.engines.remember(eng, model)
        p = self.store.get(pid)
        self.check(p, kind, sid)
        snap = None
        with self.lock:
            job, dup = self._new(p, kind, sid, eng, model, deep)
            if not dup:
                self.jobs_changed()
                self._pump()
                snap = self._snap()
            out = {'pid': pid, 'job': self.view(job), 'dup': dup,
                   'ahead': sum(1 for k in self.jobs if k is not job and is_live(k) and k['ord'] < job['ord'])}
        if snap:
            self._write(snap)
        return out

    def bulk_items(self, p: dict, which: str) -> list[str]:
        """The texts a bulk request selects (design 4.7), original first, then ficIds order: 'unanalysed' = texts
        with no analysis, some text and no pending job; 'compare-all' = every analysed fanfic (409 noorig when the
        original has no analysis)."""
        if which not in BULK:
            raise ApiError(400, 'invalid', '"which" must be "unanalysed" or "compare-all".')
        o = orig(p)
        if which == 'compare-all':
            if not (o and js_truthy(o.get('an'))):
                raise ApiError(409, 'noorig', 'Analyse the original first.')
            return [f['id'] for f in fics(p) if js_truthy(f.get('an'))]
        with self.lock:
            return [s['id'] for s in [*([o] if o else []), *fics(p)]
                    if not js_truthy(s.get('an')) and js_trim(s.get('text') or '')
                    and self._pending(p['id'], s['id']) is None]

    def bulk(self, client: str, pid: str, which: str, *, eng: str | None = None,
             model: str | None = None) -> dict:
        """POST /api/jobs/bulk for a stored project (design 4.7): every selected text of THIS project is queued
        (P14), refusals skipped, duplicates counted. {pid, n, eng, model, ids}."""
        if which not in BULK:
            raise ApiError(400, 'invalid', '"which" must be "unanalysed" or "compare-all".')
        eng, model = self._engine(eng, model)
        p = self.store.get(pid)
        kind = 'compare' if which == 'compare-all' else 'analyse'
        ids: list[str] = []
        snap = None
        with self.lock:
            added = False
            for sid in self.bulk_items(p, which):
                try:
                    self.check(p, kind, sid)
                except ApiError:
                    continue
                job, dup = self._new(p, kind, sid, eng, model, False)
                ids.append(job['id'])
                added = added or not dup
            if added:
                self.jobs_changed()
                self._pump()
                snap = self._snap()
        if snap:
            self._write(snap)
        return {'pid': pid, 'n': len(ids), 'eng': eng, 'model': model, 'ids': ids}

    # ------------------------------------------------------------ the pump and the workers

    def pump(self) -> None:
        """Starts every job that may run now and arms the wake-up for waiting jobs."""
        with self.lock:
            snap = self._snap() if self._pump() else None
        if snap:
            self._write(snap)

    def _pump(self) -> bool:
        """queue.md 10.3. Caller holds the lock. Marks each started job running before it looks at the next one, so
        a later job on the same text sees it. Returns whether a job was started."""
        if not self.ready or self.stopping:
            return False
        now = now_ms()
        wake = math.inf
        active = sum(1 for j in self.jobs if j['id'] in self._running and j['eng'] != 'quick')
        started = False
        for j in self.jobs:
            if j['status'] == 'waiting' and j['retryAt'] > now:
                wake = min(wake, j['retryAt'])
                continue
            if j['status'] not in ('queued', 'waiting') or self.paused or self._blocked_by(j):
                continue
            if j['eng'] != 'quick':
                if active >= self.conc:
                    continue
                active += 1
            self._start(j)
            started = True
        now = now_ms()
        self._wake_due = now + max(300, int(wake) - now + 50) if wake < math.inf else None
        self._cond.notify_all()
        return started

    def _start(self, j: dict) -> None:
        """The synchronous start of an attempt (runJob's first lines), then its worker thread. Caller holds the
        lock."""
        token = CancelToken()
        self._running[j['id']] = token
        j.update(status='running', started=j['started'] or now_iso(), attempts=j['attempts'] + 1, error=None,
                 errCode=None, retryAt=0, step='Resuming…' if js_truthy(j['cp']) or j['phase'] else 'Starting…',
                 sub='', chars=0)
        self.jobs_changed()
        th = threading.Thread(target=self._work, args=(j, token), name=f'job-{j["id"]}', daemon=True)
        self._threads[j['id']] = th
        th.start()

    def _work(self, j: dict, token: CancelToken) -> None:
        err: Exception | None = None
        try:
            run_job(self, j, JobCtx(self, j, token))
        except Exception as e:
            err = e
        self._finish(j, token, err)

    def _keys(self) -> list[str]:
        cfg = self.settings.config()
        return [cfg['anthropic']['apiKey'], cfg['ollama']['apiKey']]

    def _finish(self, j: dict, token: CancelToken, err: Exception | None) -> None:
        """The end of an attempt (design 4.11): a body that returned is done, even after a late cancel; one that
        raised is cancelled, waiting to retry or failed. While stopping, a raised attempt changes no status."""
        e: LlmError | None = None
        cancelled = False
        text = ''
        if err is not None:
            if isinstance(err, LlmError):
                e = err
            else:
                log.error('Job %s failed with an unexpected error.', j['id'], exc_info=err)
                e = LlmError('error', str(err))
            cancelled = token.is_set() or e.code == 'cancelled'
            if not cancelled:
                text = redact(err_msg(e, j['eng']), self._keys())
        with self.lock:
            self._running.pop(j['id'], None)
            self._threads.pop(j['id'], None)
            self.before_orig.discard(j['id'])
            ended = None
            if e is None:
                j.update(status='done', cp=None, step='', sub='', prog=None)
                ended = 'done'
            elif not self.stopping:
                if cancelled:
                    j['status'] = 'cancelled'
                elif retryable(e.code, e.status) and j['attempts'] <= len(RETRY_DELAYS_MS):
                    j.update(status='waiting', retryAt=now_ms() + RETRY_DELAYS_MS[j['attempts'] - 1], error=text,
                             errCode=e.code)
                else:
                    j.update(status='failed', error=text, errCode=e.code or 'error')
                    ended = 'failed'
            if not is_live(j):
                j['finished'] = now_iso()
            self.jobs_changed()
            if ended:
                self.hub.publish('jobEnded', {'job': self.view(j), 'outcome': ended})
            self._pump()
            snap = self._snap()
        self._write(snap)

    def _wake_loop(self) -> None:
        """Pumps when the earliest waiting job may retry (the wake time _pump sets)."""
        while True:
            with self.lock:
                while True:
                    if self.stopping:
                        return
                    due = self._wake_due
                    if due is not None and due <= now_ms():
                        self._wake_due = None
                        break
                    self._cond.wait(None if due is None else (due - now_ms()) / 1000)
            self.pump()

    # ------------------------------------------------------------ commands

    def command(self, job_id: str, cmd: str) -> dict:
        """A job command (design 4.11, queue.md 10.8): {applied: bool}. ApiError 400 for an unknown command, 404
        for an unknown job."""
        if cmd not in COMMANDS:
            raise ApiError(400, 'invalid', 'Unknown job command.')
        token = None
        snap = None
        with self.lock:
            j = self._by_id(job_id)
            if j is None:
                raise ApiError(404, 'not_found', 'No such job.')
            applied = True
            if cmd == 'cancel' and j['status'] == 'running':
                token = self._running.get(j['id'])
            elif cmd == 'cancel' and is_live(j):
                j.update(status='cancelled', finished=now_iso())
            elif cmd == 'retry' and j['status'] in ('failed', 'cancelled'):
                j.update(status='queued', attempts=0, error=None, errCode=None, finished=None, started=None,
                         retryAt=0, note='')
            elif cmd == 'now' and j['status'] == 'waiting':
                j['retryAt'] = 0
            elif cmd == 'remove' and not is_live(j):
                self.jobs = [x for x in self.jobs if x is not j]
            elif cmd in ('up', 'down') and j['status'] in ('queued', 'waiting'):
                applied = self._move(j, -1 if cmd == 'up' else 1)
            else:
                applied = False
            if applied and token is None:
                self.jobs_changed()
                self._pump()
                snap = self._snap()
        if snap:
            self._write(snap)
        if token:
            token.cancel()
        return {'applied': applied}

    def _move(self, j: dict, step: int) -> bool:
        """Swaps j with the queued or waiting job before (step -1) or after (+1) it; running jobs stay where they
        are. Caller holds the lock."""
        lv = [x for x in self.jobs if x['status'] in ('queued', 'waiting')]
        i = _index(lv, j)
        if not 0 <= i + step < len(lv):
            return False
        k = lv[i + step]
        every = [x for x in self.jobs if is_live(x)]      # the order before the swap
        j['ord'], k['ord'] = k['ord'], j['ord']
        a, b = _index(every, j), _index(every, k)
        every[a], every[b] = k, j
        self.set_order(every)
        return True

    def clear(self) -> dict:
        """Removes every finished job: {removed: n}."""
        with self.lock:
            n = len(self.jobs)
            self.jobs = [j for j in self.jobs if is_live(j)]
            removed = n - len(self.jobs)
            self.jobs_changed()
            snap = self._snap()
        self._write(snap)
        return {'removed': removed}

    def set_queue(self, paused: bool | None, conc: int | None) -> dict:
        """POST /api/queue: pause or resume, and how many model jobs run at once (1-3); both kept in prefs.
        Returns the snapshot. ApiError 500 write_failed when prefs cannot be written (nothing changes then)."""
        snap = None
        with self.lock:
            new_paused = self.paused if paused is None else bool(paused)
            new_conc = self.conc if conc is None else int(min(3, max(1, conc if _number(conc) and conc else 1)))

            def fn(d: dict) -> None:
                d['queue'] = {'paused': new_paused, 'conc': new_conc}
            self.prefs.update(fn)
            self.paused, self.conc = new_paused, new_conc
            self.jobs_changed()
            if self._pump():
                snap = self._snap()
            out = self.snapshot()
        if snap:
            self._write(snap)
        return out

    def cancel_where(self, pid: str, sid: str | None = None) -> int:
        """Cancels every live job of a project (or of one text in it); returns how many."""
        tokens = []
        with self.lock:
            n = 0
            for j in self.jobs:
                if is_live(j) and j['pid'] == pid and (sid is None or j['sid'] == sid):
                    n += 1
                    if j['status'] == 'running':
                        if j['id'] in self._running:
                            tokens.append(self._running[j['id']])
                    else:
                        j.update(status='cancelled', finished=now_iso())
            snap = None
            if n:
                self.jobs_changed()
                self._pump()
                snap = self._snap()
        if snap:
            self._write(snap)
        for t in tokens:
            t.cancel()
        return n
