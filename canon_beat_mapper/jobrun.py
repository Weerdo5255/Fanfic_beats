"""Job bodies (design 4.8-4.9, queue.md 10.4-10.7): JobCtx, through which the pipeline reports progress and stores
checkpoints, and the analysis and comparison jobs.

A body runs on its job's worker thread with no lock held. Project writes go through store.update (under the
project's lock, against the current file); the queue bookkeeping after an analysis takes the queue lock. The two
locks are never held together.
"""
from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from .errors import ApiError, LlmError
from .jscompat import js_trim, js_truthy, now_iso
from .llm import llm_align, llm_extract
from .model import SERVER_ENGINES, edited_after, orig
from .quick import quick_align, quick_extract

if TYPE_CHECKING:
    from collections.abc import Callable

    from .providers import CancelToken
    from .queue import JobQueue


class JobCtx:
    """What the pipeline sees of its job (llm.md 2): engine, model, deep flag, the checkpoint `cp` (the pipeline may
    replace or change it; save() stores a copy), the cancel token, and the progress methods."""

    def __init__(self, q: JobQueue, j: dict, cancel: CancelToken) -> None:
        self._q = q
        self._j = j
        self.eng: str = j['eng']
        self.model: str = j['model']
        self.deep: bool = j['deep']
        self.cp: dict | None = copy.deepcopy(j['cp'])
        self.cancel = cancel
        self.settings = q.settings

    def num_ctx(self) -> int:
        """Ollama's context size from the current settings."""
        return self.settings.config()['ollama']['numCtx']

    def _set(self, fields: dict, clear_waiting: bool = False) -> None:
        with self._q.lock:
            self._j.update(fields)
            # a request that reports its model or its first characters is no longer waiting for the provider
            if clear_waiting and self._j['sub'].startswith('Waiting'):
                self._j['sub'] = ''
            self._q.touch(self._j)

    def step(self, t: str) -> None:
        """A new main progress line; clears the second line and the character count."""
        self._set({'step': t, 'sub': '', 'chars': 0})

    def sub(self, t: str) -> None:
        """The second progress line."""
        self._set({'sub': t})

    def prog(self, i: int, n: int) -> None:
        """The progress bar: i of n done."""
        self._set({'prog': {'i': i, 'n': n}})

    def chars(self, c: int, phase: str | None = None) -> None:
        """Characters of the reply received so far (the phase is not shown)."""
        self._set({'chars': c}, clear_waiting=True)

    def started(self, m: str) -> None:
        """The model the provider reports for the request."""
        self._set({'modelUsed': m} if m and isinstance(m, str) else {}, clear_waiting=True)

    def usage(self, u: dict) -> None:
        """Adds a request's token counts to the job's totals."""
        if not isinstance(u, dict):
            return
        with self._q.lock:
            g = self._j['usage'] or {}
            self._j['usage'] = {'input': _count(g.get('input')) + _count(u.get('input')),
                                'output': _count(g.get('output')) + _count(u.get('output'))}

    def save(self) -> None:
        """Stores a copy of cp in the job and writes jobs.json before returning."""
        self._q.save_checkpoint(self._j, copy.deepcopy(self.cp))

    def check_cancel(self) -> None:
        """Raises LlmError('cancelled') once the job was cancelled."""
        if self.cancel.is_set():
            raise LlmError('cancelled', 'The request was cancelled.')

    def on_cancel(self, fn: Callable[[], None]) -> Callable[[], None]:
        """Registers a closer for a cancel; returns its unregister."""
        return self.cancel.on_cancel(fn)


def _count(v: Any) -> int | float:
    # Number(v) || 0 for the values a provider reports
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else 0


def _join(*notes: str) -> str:
    return '; '.join(n for n in notes if n)


def _store_error(e: ApiError) -> LlmError:
    if e.code == 'gone':
        return LlmError('gone')
    if e.code == 'write_failed':
        return LlmError('save_failed', e.message)
    return LlmError(e.code, e.message)


def _read(q: JobQueue, pid: str) -> dict:
    try:
        return q.store.get(pid)
    except ApiError as e:
        raise _store_error(e) from e


def _write(q: JobQueue, j: dict, fn: Callable[[dict], Any], kind: str) -> Any:
    """store.update for a job's result (design 4.8): a missing project is `gone`, a failed write `save_failed`.
    kind: what the write stores ('analyse' or 'compare', also for the comparison step of an analyse job)."""
    try:
        return q.store.update(j['pid'], fn, job=j['id'], job_kind=kind).result
    except ApiError as e:
        raise _store_error(e) from e


def run_job(q: JobQueue, j: dict, ctx: JobCtx) -> None:
    """One attempt of a job; raises LlmError when it fails."""
    if j['kind'] == 'analyse':
        run_analyse(q, j, ctx)
    else:
        run_compare(q, j, ctx)


def run_analyse(q: JobQueue, j: dict, ctx: JobCtx) -> None:
    """jobAnalyse (queue.md 10.6): analyse the text and store the analysis; then compare it, or queue the
    comparisons it needs. An analysis already stored (phase 'align') is not done again."""
    if j['phase'] == 'align':
        with q.lock:
            go = _compare_step(q, j, '')
            q.jobs_changed()
        q.persist()
    else:
        read_at = now_iso()      # the analysis is of the text as read now
        s0 = _read(q, j['pid'])['stories'].get(j['sid'])
        if not s0:
            raise LlmError('gone')
        src = {'title': s0['title'], 'text': s0['text']}
        if not js_trim(src['text']):
            raise LlmError('notext')
        q.set_fields(j, stitle=s0['title'])
        if j['eng'] == 'quick':
            ctx.step('Scanning sentences for events and names…')
            an = quick_extract(src['text'])
        else:
            an = llm_extract(src, ctx)
        if not an['events']:
            raise LlmError('empty')
        gaps = (ctx.cp or {}).get('gaps') or []
        gap_note = f"no beats came back for part {', '.join(map(str, gaps))} of the text; check the map" if gaps else ''
        info = _store_analysis(q, j, an, read_at, src['text'])
        with q.lock:
            # one block: nothing else changes the queue between these scans and the inserts
            j.update(phase='align', cp=None, pname=info['pname'] or j['pname'], note=gap_note)
            ctx.cp = None
            if info['role'] == 'original':
                _compare_fics(q, j, info['fics'], gap_note)
                go = False
            elif not info['origReady']:
                j['note'] = _join(gap_note, 'analyse the original to compare it')
                q.before_orig.add(j['id'])     # the original's analysis, if it lands now, compares this one
                go = False
            else:
                go = _compare_step(q, j, gap_note)
            q.jobs_changed()
        q.persist()             # from here on a restart never analyses the text again
        if not info['origReady']:
            go = _orig_came_meanwhile(q, j, gap_note)
    if go:
        run_compare(q, j, ctx)


def _store_analysis(q: JobQueue, j: dict, an: dict, read_at: str, text: str) -> dict:
    """Writes the analysis of `text` into the story (queue.md 8.1), records it in store.job_writes for undo, and
    returns {role, fics, origReady, pname}. When the story's text is no longer that text and no edit since read_at
    says so (an undo put back an older text and its textEdited), textEdited is set after read_at, so the analysis
    shows as made before the last edit."""
    eng = j['eng']
    # read before the write: the write runs under the project lock, which never calls Engines
    model = (j['modelUsed'] or j['model'] or q.engines.server_model(eng) or None) if eng in SERVER_ENGINES else None

    def fn(p: dict) -> dict:
        t = p['stories'].get(j['sid'])
        if not t:
            raise LlmError('gone')
        t.update(an=an, engine=eng, model=model, analyzedAt=read_at)
        q.store.job_writes.analysed(j['pid'], t, text)
        if t.get('text') != text and not (t.get('textEdited') or '') > read_at:
            t['textEdited'] = edited_after(read_at)
        if t['role'] == 'original':
            for fid in p['ficIds']:
                f = p['stories'].get(fid)
                if f and js_truthy(f.get('al')):
                    f['al']['stale'] = True
        else:
            t['al'] = None          # its old matches point at beats that no longer exist
        og = orig(p)
        return {'role': t['role'],
                'fics': [{'id': f['id'], 'title': f['title']} for f in map(p['stories'].get, p['ficIds'])
                         if f and js_truthy(f.get('an'))] if t['role'] == 'original' else [],
                'origReady': bool(og and js_truthy(og.get('an'))), 'pname': p['name']}
    return _write(q, j, fn, 'analyse')


def _orig_came_meanwhile(q: JobQueue, j: dict, gap_note: str) -> bool:
    """A fanfic's beats were stored while the original had none. When the original's analysis has landed since and
    its job left this fanfic alone (this job was live and not yet marked in q.before_orig), the comparison is this
    job's: now, or after the original's live job (_compare_step). True when this job compares now."""
    o = orig(_read(q, j['pid']))
    if not (o and js_truthy(o.get('an'))):
        return False            # the original's job, if one lands later, compares this fanfic (q.before_orig)
    with q.lock:
        if j['id'] not in q.before_orig:
            return False        # the original's job queued the comparison
        q.before_orig.discard(j['id'])
        j['note'] = gap_note
        go = _compare_step(q, j, gap_note)
        q.jobs_changed()
    q.persist()
    return go


def _compare_fics(q: JobQueue, j: dict, fic_list: list[dict], gap_note: str) -> None:
    """After an original's analysis: queue a comparison of every analysed fanfic that has no live job of its own
    (a running analysis that stored its beats while the original had none does not count: q.before_orig),
    straight after this job, with its engine and model, never deep. Caller holds the queue lock."""
    added = []
    for f in fic_list:
        mine = [k for k in q.live_jobs(j['pid']) if k is not j and k['sid'] == f['id']]
        if any(k['id'] not in q.before_orig for k in mine):
            continue
        q.before_orig.difference_update(k['id'] for k in mine)
        job, dup = q.add_job({'kind': 'compare', 'pid': j['pid'], 'pname': j['pname'], 'sid': f['id'],
                              'stitle': f['title'], 'role': 'fanfic', 'oid': j['sid'], 'eng': j['eng'],
                              'model': j['model'], 'deep': False, 'ord': j['ord']})
        if not dup:
            added.append(job)
    if added:
        ids = {a['id'] for a in added}
        live = [k for k in q.live_jobs() if k['id'] not in ids]
        i = next(n for n, k in enumerate(live) if k is j)
        live[i + 1:i + 1] = added
        q.set_order(live)
        n = len(added)
        j['note'] = _join(gap_note, f'comparing {n} fanfic{"" if n == 1 else "s"} with it next')


def _compare_step(q: JobQueue, j: dict, gap_note: str) -> bool:
    """The comparison step of a fanfic's analysis: True when this job compares now; False when there is nothing to
    compare, a queued comparison of this fanfic will use the new beats, or the original has a live job (then a
    comparison is queued after its last one). Caller holds the queue lock."""
    if j['role'] == 'original' or j['sid'] == j['oid']:
        return False
    live = q.live_jobs(j['pid'])
    if any(k['kind'] == 'compare' and k['sid'] == j['sid'] for k in live):
        j['note'] = _join(gap_note, 'the comparison queued for it uses the new beats')
        return False
    oj = next((k for k in reversed(live) if k is not j and k['sid'] == j['oid']), None)
    if oj is None:
        return True
    # after the original's job: it then runs against the new beats, or the old ones if that job fails or is stopped
    job, dup = q.add_job({'kind': 'compare', 'pid': j['pid'], 'pname': j['pname'], 'sid': j['sid'],
                          'stitle': j['stitle'], 'role': 'fanfic', 'oid': j['oid'], 'eng': j['eng'],
                          'model': j['model'], 'deep': False, 'ord': oj['ord']})
    if not dup:
        order = [k for k in q.live_jobs() if k is not job]
        i = next(n for n, k in enumerate(order) if k is oj)
        order.insert(i + 1, job)
        q.set_order(order)
    j['note'] = _join(gap_note, 'it will be compared when the original is done')
    return False


def run_compare(q: JobQueue, j: dict, ctx: JobCtx) -> None:
    """alignJob (queue.md 10.7): compare the fanfic with the project's current original and store the result,
    marked stale when either text was analysed again meanwhile, and record it in store.job_writes for undo."""
    p = _read(q, j['pid'])
    o, f = orig(p), p['stories'].get(j['sid'])
    if not f:
        raise LlmError('gone')
    if not js_truthy(f.get('an')):
        raise LlmError('nofic')
    if not (o and js_truthy(o.get('an'))):
        raise LlmError('noorig')
    o_sig, f_sig = o.get('analyzedAt'), f.get('analyzedAt')
    q.set_fields(j, stitle=f['title'])
    if j['eng'] == 'quick':
        ctx.step('Matching beats by shared words and ideas…')
        al = quick_align(o['an'], f['an'])
    else:
        al = llm_align({'title': o['title'], 'an': o['an']}, {'title': f['title'], 'an': f['an']}, ctx)
    stale = False

    def fn(p2: dict) -> None:
        nonlocal stale
        o2, f2 = orig(p2), p2['stories'].get(j['sid'])
        if not f2:
            raise LlmError('gone')
        if not o2 or o2.get('analyzedAt') != o_sig or f2.get('analyzedAt') != f_sig:
            al['stale'] = True
            stale = True
        f2['al'] = al
        q.store.job_writes.compared(j['pid'], f2)
    _write(q, j, fn, 'compare')
    if stale:
        q.set_fields(j, note='one of the texts was re-analysed meanwhile, so compare it again')
