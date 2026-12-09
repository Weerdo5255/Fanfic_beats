"""The edit operations of the page (design 5.4), new project, import and delete, the example map with its
materialization (D2), and undo (5.5).

Every op validates its arguments first, then changes the stored project under its lock through ProjectStore.update,
and runs its follow-up (cancelling or queueing jobs) after that lock is released. An op addressed to 'example' runs
under the client's lock: it goes to the project this client already made from the example, or it is applied to a
fresh copy of the example that is then stored as a new project.
"""
from __future__ import annotations

import copy
import math
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .errors import ApiError
from .example import EXAMPLE_ID, make_sample
from .jscompat import js_trim, js_trim_end, js_truthy, now_iso, u16len, u16slice
from .model import CLIENT_ID, NAME_MAX, SAFE_ID, WEIGHTS, al_fp, an_fp, new_beat_id, new_id, orig
from .normalize import NOT_A_FILE, hydrate, normalize_import, read_project_file, serialize
from .payload import answer, project_view
from .store import Gone, IdTaken, ProjectStore
from .undo import UndoStore, apply_undo, diff_project

if TYPE_CHECKING:
    from .engines import Engines
    from .queue import JobQueue

STORY_GONE = 'That text is no longer in this project.'
SOURCE_GONE = 'Could not load that fanfic.'
STALE = ('That text was analysed again, or this beat or its match was removed, while the dialog was open, so the '
         'beat was not changed. Open it again.')
NAME_TOO_LONG = 'The project name can be at most 90 characters.'
INVALID_BEAT = 'Invalid beat.'
UNTITLED = 'Untitled project'
IMPORTED = ' (imported)'
FN_MAX = 80
MATCH_RELS = ('same', 'altered', 'inverted')

_NEWLINES = re.compile('[\r\n]')


def _invalid(message: str) -> ApiError:
    return ApiError(400, 'invalid', message)


def _title_required() -> ApiError:
    return ApiError(400, 'title_required', 'Give it a title.')


def _text_required() -> ApiError:
    return ApiError(400, 'text_required', 'Paste or load the text to analyse.')


def _stale() -> ApiError:
    return ApiError(409, 'stale', STALE)


def line(v: str) -> str:
    """A single-line field as a browser's <input> gives it: CR and LF removed, then trimmed."""
    return js_trim(_NEWLINES.sub('', v))


def multiline(v: str) -> str:
    """A multi-line field as a browser's <textarea> gives it: CRLF and lone CR turned into LF."""
    return v.replace('\r\n', '\n').replace('\r', '\n')


def _cut(s: str, n: int) -> str:
    """s cut to n UTF-16 units, without the white space the cut leaves at its end."""
    return s if u16len(s) <= n else js_trim_end(u16slice(s, 0, n))


def _check_client(client: Any) -> None:
    if not (isinstance(client, str) and CLIENT_ID.match(client)):
        raise _invalid('Missing client id.')


def _opt_str(args: dict, name: str) -> str | None:
    v = args.get(name)
    if v is not None and not isinstance(v, str):
        raise _invalid(f'"{name}" must be a string.')
    return v


def _req_str(args: dict, name: str) -> str:
    v = _opt_str(args, name)
    if v is None:
        raise _invalid(f'"{name}" must be a string.')
    return v


def _opt_bool(args: dict, name: str) -> bool:
    v = args.get(name)
    if v is not None and not isinstance(v, bool):
        raise _invalid(f'"{name}" must be true or false.')
    return bool(v)


def _analyse(args: dict) -> dict | None:
    """The `analyse` argument as enqueue keywords ({eng, model, deep, remember}), or None when it is not sent."""
    v = args.get('analyse')
    if v is None:
        return None
    if not isinstance(v, dict):
        raise _invalid('"analyse" must be an object.')
    return {'eng': _opt_str(v, 'eng'), 'model': _opt_str(v, 'model'), 'deep': _opt_bool(v, 'deep'),
            'remember': _opt_bool(v, 'remember')}


def fix_omitted(p: dict, f: dict) -> None:
    """The page's fixOmitted: f's `omitted` lists exactly the canon beats no beat of f is matched to. Notes of beats
    that stay omitted are kept; newly omitted beats get '' and come last, in canon order."""
    o = orig(p)
    al = f.get('al')
    if not o or not js_truthy(o.get('an')) or not js_truthy(al):
        return
    used = {b.get('o') for b in al['beats'].values() if b.get('o')}
    om = al.setdefault('omitted', {})
    ids = {e['id'] for e in o['an']['events']}
    for k in list(om):
        if k in used or k not in ids:
            del om[k]
    for e in o['an']['events']:
        if e['id'] not in used and e['id'] not in om:
            om[e['id']] = ''


def _has_event(s: dict | None, eid: str) -> bool:
    return bool(s) and js_truthy(s.get('an')) and any(e['id'] == eid for e in s['an']['events'])


def _beat_story(p: dict, sid: str, eid: str | None, base: dict) -> dict:
    """The story of a beat edit after the staleness rules 1-4 of design 5.5; 409 stale when one fails."""
    s = p['stories'].get(sid)
    if (not isinstance(s, dict) or not js_truthy(s.get('an')) or an_fp(s) != base['anFp']
            or (base['alFp'] != '' and an_fp(orig(p)) != base['origAnFp'])
            or (eid and not _has_event(s, eid))):
        raise _stale()
    return s


def _is_pos(v: Any) -> bool:
    """An integer 0..100, also written as an integral float (37.0)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if isinstance(v, float) and not (math.isfinite(v) and v.is_integer()):
        return False
    return 0 <= v <= 100


def _beat_base(a: dict) -> dict:
    base = a.get('base')
    if not (isinstance(base, dict) and all(isinstance(base.get(k), str) for k in ('anFp', 'origAnFp', 'alFp'))):
        raise _invalid(INVALID_BEAT)
    return base


def _match(v: Any) -> dict | None:
    """The `match` argument with its text fields normalised, or None when it is not sent."""
    if v is None:
        return None
    if not (isinstance(v, dict) and (v.get('o') is None or isinstance(v.get('o'), str))
            and isinstance(v.get('rel'), str) and isinstance(v.get('note'), str)):
        raise _invalid(INVALID_BEAT)
    rel = line(v['rel'])
    if rel not in MATCH_RELS:
        raise _invalid(INVALID_BEAT)
    return {'o': v.get('o') or None, 'rel': rel, 'note': line(v['note'])}


@dataclass
class _Plan:
    """One validated op: `apply(p)` changes the project in place and returns the op's result; `follow(pid, p,
    result)` runs after the project lock is released and returns extra answer keys (job, jobError).
    `materialize_unchanged` False: on the example, an op that changes nothing does not store it."""
    apply: Callable[[dict], Any]
    follow: Callable[[str, dict, Any], dict] | None = None
    undoable: bool = True
    materialize_unchanged: bool = True


@dataclass
class _ClientLock:
    """A client's lock and the number of requests that hold it or wait for it."""
    lock: threading.Lock
    users: int = 0


class Ops:
    """The edit operations, new project, import and delete, with undo and the example map (client -> pid)."""

    def __init__(self, store: ProjectStore, undo: UndoStore, queue: JobQueue | None, engines: Engines | None) -> None:
        self.store = store
        self.undo = undo
        self.queue = queue
        self.engines = engines
        self._map: dict[str, str] = {}
        self._clients: dict[str, _ClientLock] = {}
        self._map_lock = threading.Lock()
        self._builders: dict[str, Callable[[str, dict], _Plan]] = {
            'rename': self._rename, 'toggle_lane': self._toggle_lane, 'add_fanfic': self._add_fanfic,
            'edit_story': self._edit_story, 'copy_fanfic': self._copy_fanfic, 'remove_fanfic': self._remove_fanfic,
            'save_beat': self._save_beat, 'delete_beat': self._delete_beat}

    # ------------------------------------------------------------ the example map

    @contextmanager
    def client_lock(self, client: str) -> Iterator[None]:
        """The client's lock, held around every request of this client that names the example, so that two of them
        never both materialize it. The lock exists while someone holds or waits for it."""
        with self._map_lock:
            cl = self._clients.get(client)
            if cl is None:
                cl = self._clients[client] = _ClientLock(threading.Lock())
            cl.users += 1
        try:
            with cl.lock:
                yield
        finally:
            with self._map_lock:
                cl.users -= 1
                if not cl.users:
                    del self._clients[client]

    def resolve(self, pid: str, client: str) -> str | None:
        """pid itself unless it is the example; for the example, the project this client made from it while that
        project exists, else None (the example itself)."""
        if pid != EXAMPLE_ID:
            return pid
        with self._map_lock:
            mapped = self._map.get(client)
        return mapped if mapped and self.store.exists(mapped) else None

    def _create(self, p: dict, client: str) -> dict:
        """store.create, with a new id while the one p has is taken."""
        while True:
            try:
                return self.store.create(p, by=client)
            except IdTaken:
                p['id'] = self.store.new_pid()

    def _store_example(self, client: str, p: dict) -> dict:
        """Stores p, a copy of the example that an op may have changed, as a new project (new id, created now) and
        maps the client to it. Returns the stored project."""
        p['id'] = self.store.new_pid()
        p['created'] = now_iso()
        project = self._create(p, client)
        with self._map_lock:
            self._map[client] = project['id']
        return project

    def materialize(self, client: str, prepare: Callable[[dict], Any] | None = None) -> tuple[str, dict, Any]:
        """Stores a fresh copy of the example as a new project, after prepare(p) changed it (an error there stores
        nothing), and maps the client to it. The caller holds client_lock(client). Returns (pid, view, result of
        prepare)."""
        p = hydrate(make_sample())
        result = prepare(p) if prepare else None
        project = self._store_example(client, p)
        return project['id'], project_view(project), result

    def resolve_or_materialize(self, pid: str, client: str,
                               check: Callable[[dict], None] | None = None) -> tuple[str, dict | None]:
        """For enqueue and bulk: (pid, None) when resolve() gives a project; else check(example) (a refusal raises
        and nothing is stored), then materialize: (new pid, its view). The caller holds client_lock(client) when pid
        is the example."""
        real = self.resolve(pid, client)
        if real is not None:
            return real, None
        if check:
            check(hydrate(make_sample()))
        new_pid, view, _ = self.materialize(client)
        return new_pid, view

    def forget_client(self, client: str) -> None:
        """Drops the client's example map entry (the client expired, or it opened the example again)."""
        with self._map_lock:
            self._map.pop(client, None)

    # ------------------------------------------------------------ running an op

    def run(self, pid: str, name: str, client: str, args: dict) -> dict:
        """Runs op `name` on project pid for this client and gives the op answer (design 5.3)."""
        _check_client(client)
        if name == 'undo':
            plan = None
        elif name in self._builders:
            plan = self._builders[name](client, args)
        else:
            raise _invalid('Unknown operation.')
        if pid != EXAMPLE_ID:
            return self._run_on(pid, plan, client)
        with self.client_lock(client):
            real = self.resolve(pid, client)
            if real is not None:
                return self._run_on(real, plan, client)
            if plan is None:
                return {'pid': EXAMPLE_ID, 'rev': 0, 'result': {'outcome': 'empty'}, 'undo': {'available': False}}
            return self._run_example(plan, client)

    def _run_on(self, pid: str, plan: _Plan | None, client: str) -> dict:
        return self._undo(pid, client) if plan is None else self._run_stored(pid, plan, client)

    def _finish(self, pid: str, project: dict, plan: _Plan, client: str, result: Any, changed: bool) -> dict:
        extra = plan.follow(pid, project, result) if plan.follow else {}
        out = answer(project, client, self.undo, result=result, project=changed)
        out.update(extra)
        return out

    def _run_stored(self, pid: str, plan: _Plan, client: str) -> dict:
        with self.store.lock(pid):
            up = self.store.update(pid, plan.apply, by=client)
            if plan.undoable and not up.diff.empty():
                self.undo.push(client, pid, up.diff)
        return self._finish(pid, up.project, plan, client, up.result, not up.diff.empty())

    def _run_example(self, plan: _Plan, client: str) -> dict:
        """Applies the op to a fresh copy of the example and stores the result as this client's project; the undo
        step is the op's change to the example. An op error stores nothing."""
        p = hydrate(make_sample())
        result = plan.apply(p)
        diff = diff_project(hydrate(make_sample()), hydrate(serialize(p)))
        if diff.empty() and not plan.materialize_unchanged:
            return answer(p, client, self.undo, result=result, project=False)
        project = self._store_example(client, p)
        if plan.undoable and not diff.empty():
            self.undo.push(client, project['id'], diff)
        return self._finish(project['id'], project, plan, client, result, True)

    def _undo(self, pid: str, client: str) -> dict:
        """The op 'undo': takes the client's newest step back on the stored project (design 5.5). The step is used
        up whatever the outcome, unless the write fails. The live jobs of a story the undo removed are cancelled, as
        remove_fanfic does."""
        popped = []

        def fn(p: dict) -> str:
            step = self.undo.pop(client, pid)
            if step is None:
                return 'empty'
            popped.append(step)
            return apply_undo(p, step, self.store.job_writes)

        with self.store.lock(pid):
            try:
                up = self.store.update(pid, fn, by=client)
            except ApiError:
                if popped:
                    self.undo.push(client, pid, popped[0])
                raise
        for sid, (_, after) in up.diff.stories.items():
            if after is None:
                self.queue.cancel_where(pid, sid)
        return answer(up.project, client, self.undo, result={'outcome': up.result}, project=not up.diff.empty())

    def _enqueue(self, client: str, pid: str, kind: str, sid: str, **kw: Any) -> dict:
        """{'job': ...} or, when the queue refuses, {'jobError': {code, message}} (the op itself stands)."""
        try:
            return {'job': self.queue.enqueue(client, pid, kind, sid, **kw)}
        except ApiError as e:
            return {'jobError': {'code': e.code, 'message': e.message}}

    def _analyse_after(self, client: str, analyse: dict | None) -> Callable[[str, dict, Any], dict] | None:
        if analyse is None:
            return None
        return lambda pid, p, result: self._enqueue(client, pid, 'analyse', result['sid'], **analyse)

    # ------------------------------------------------------------ the ops (each validates, then returns its plan)

    def _rename(self, client: str, a: dict) -> _Plan:
        name = line(_req_str(a, 'name'))
        if u16len(name) > NAME_MAX:
            raise _invalid(NAME_TOO_LONG)

        def apply(p: dict) -> dict:
            if name and name != p.get('name'):
                p['name'] = name
            return {'name': p.get('name')}
        # the page's name field ignores a blank or unchanged name before anything else, the example included
        return _Plan(apply, materialize_unchanged=False)

    def _toggle_lane(self, client: str, a: dict) -> _Plan:
        sid = _req_str(a, 'sid')

        def apply(p: dict) -> dict:
            if sid not in p['ficIds']:
                raise ApiError(410, 'gone', STORY_GONE)
            hidden = p.get('hidden') or []
            now_hidden = sid not in hidden
            p['hidden'] = [x for x in hidden if x != sid] + ([sid] if now_hidden else [])
            return {'sid': sid, 'hidden': now_hidden}
        return _Plan(apply, undoable=False)

    def _add_fanfic(self, client: str, a: dict) -> _Plan:
        title = line(_opt_str(a, 'title') or '')
        author = line(_opt_str(a, 'author') or '')
        text = multiline(_opt_str(a, 'text') or '')
        analyse = _analyse(a)
        if not title:
            raise _title_required()
        if analyse and not js_trim(text):
            raise _text_required()

        def apply(p: dict) -> dict:
            sid = new_id('s', p['stories'])
            p['stories'][sid] = {'id': sid, 'role': 'fanfic', 'title': title, 'author': author, 'text': text,
                                 'engine': None, 'analyzedAt': None, 'an': None, 'al': None}
            p['ficIds'].append(sid)
            return {'sid': sid}
        return _Plan(apply, self._analyse_after(client, analyse))

    def _edit_story(self, client: str, a: dict) -> _Plan:
        sid = _req_str(a, 'sid')
        title, author, text = (_opt_str(a, k) for k in ('title', 'author', 'text'))
        title = None if title is None else line(title)
        author = None if author is None else line(author)
        text = None if text is None else multiline(text)
        analyse = _analyse(a)

        def apply(p: dict) -> dict:
            s = p['stories'].get(sid)
            if not isinstance(s, dict):
                raise ApiError(410, 'gone', STORY_GONE)
            if title == '':
                raise _title_required()
            if analyse and not js_trim(s.get('text', '') if text is None else text):
                raise _text_required()
            changed = text is not None and text != s.get('text')
            if title is not None:
                s['title'] = title
            if author is not None:
                s['author'] = author
            if text is not None:
                s['text'] = text
            if changed:
                s['textEdited'] = now_iso()
            return {'sid': sid, 'textChanged': changed}
        return _Plan(apply, self._analyse_after(client, analyse))

    def _source(self, from_pid: str, from_sid: str) -> dict:
        """The fanfic copy_fanfic copies, read without any lock."""
        if from_pid == EXAMPLE_ID:
            stories = hydrate(make_sample())['stories']
        else:
            try:
                stories = self.store.get(from_pid)['stories']
            except Gone:
                raise ApiError(410, 'gone', SOURCE_GONE) from None
        s = stories.get(from_sid)
        if not isinstance(s, dict) or s.get('role') != 'fanfic':
            raise ApiError(410, 'gone', SOURCE_GONE)
        return s

    def _copy_fanfic(self, client: str, a: dict) -> _Plan:
        src = self._source(_req_str(a, 'fromPid'), _req_str(a, 'fromSid'))

        def apply(p: dict) -> dict:
            c = copy.deepcopy(src)
            sid = new_id('s', p['stories'])
            c['id'] = sid
            c['role'] = 'fanfic'
            c['al'] = None
            p['stories'][sid] = c
            p['ficIds'].append(sid)
            return {'sid': sid, 'title': c.get('title')}

        def follow(pid: str, p: dict, result: dict) -> dict:
            c = p['stories'].get(result['sid'])
            o = orig(p)
            if not (c and js_truthy(c.get('an')) and o and js_truthy(o.get('an'))):
                return {}
            eng = 'quick' if c.get('engine') == 'quick' else self.engines.default_engine()
            return self._enqueue(client, pid, 'compare', result['sid'], eng=eng)
        return _Plan(apply, follow)

    def _remove_fanfic(self, client: str, a: dict) -> _Plan:
        sid = _req_str(a, 'sid')

        def apply(p: dict) -> dict:
            if sid not in p['ficIds']:
                raise ApiError(410, 'gone', STORY_GONE)
            p['ficIds'] = [x for x in p['ficIds'] if x != sid]
            del p['stories'][sid]
            return {'sid': sid}

        def follow(pid: str, p: dict, result: dict) -> dict:
            result['cancelled'] = self.queue.cancel_where(pid, sid)
            return {}
        return _Plan(apply, follow)

    def _save_beat(self, client: str, a: dict) -> _Plan:
        sid, eid, title, summary, fn, pos = (a.get(k) for k in ('sid', 'eid', 'title', 'summary', 'fn', 'pos'))
        weight = a.get('weight')
        base = _beat_base(a)
        match = _match(a.get('match'))
        if not (isinstance(sid, str) and (eid is None or isinstance(eid, str)) and isinstance(title, str)
                and isinstance(summary, str) and isinstance(weight, str) and weight in WEIGHTS
                and isinstance(fn, str) and js_trim(fn) and u16len(fn) <= FN_MAX and _is_pos(pos)
                and (match is not None or base['alFp'] == '')):
            raise _invalid(INVALID_BEAT)
        title = line(title)
        summary = js_trim(multiline(summary))
        pos = int(pos)

        def apply(p: dict) -> dict:
            s = _beat_story(p, sid, eid, base)
            if base['alFp'] != '' and match['o'] and not _has_event(orig(p), match['o']):
                raise _stale()          # rule 5: the chosen canon beat was deleted (only a shown match box counts)
            if not title:
                raise _title_required()
            events = s['an']['events']
            e = next((x for x in events if x['id'] == eid), None) if eid else None
            if e is None:
                e = {'id': new_beat_id(events), 'chars': [], 'drivers': [], 'outcome': ''}
                events.append(e)
            e['title'] = title
            e['summary'] = summary
            e['weight'] = weight
            e['fn'] = fn
            e['pos'] = pos
            events.sort(key=lambda x: x['pos'])
            al = s.get('al')
            match_ok = (s.get('role') == 'fanfic' and js_truthy(al) and not al.get('stale')
                        and base['alFp'] != '' and al_fp(s) == base['alFp'])
            if match_ok:
                o = match['o']
                prev = al['beats'].get(e['id']) or {}
                if o:
                    entry = {'o': o, 'rel': match['rel']}
                    if prev.get('o') != o:
                        entry['sim'] = .6
                    elif 'sim' in prev:
                        entry['sim'] = prev['sim']
                    entry['note'] = match['note']
                else:
                    entry = {'o': None, 'rel': 'new', 'sim': 0, 'note': match['note']}
                al['beats'][e['id']] = entry
                fix_omitted(p, s)
            if s.get('role') == 'original':
                for f in map(p['stories'].get, p['ficIds']):
                    if f and js_truthy(f.get('al')) and not f['al'].get('stale'):
                        fix_omitted(p, f)
            return {'eid': e['id'], 'matchSkipped': base['alFp'] != '' and not match_ok}
        return _Plan(apply)

    def _delete_beat(self, client: str, a: dict) -> _Plan:
        sid, eid = a.get('sid'), a.get('eid')
        base = _beat_base(a)
        if not (isinstance(sid, str) and isinstance(eid, str) and eid):
            raise _invalid(INVALID_BEAT)

        def apply(p: dict) -> dict:
            s = _beat_story(p, sid, eid, base)
            s['an']['events'] = [e for e in s['an']['events'] if e['id'] != eid]
            if s.get('role') == 'original':
                for f in map(p['stories'].get, p['ficIds']):
                    if not f or not js_truthy(f.get('al')) or f['al'].get('stale'):
                        continue
                    for b in f['al']['beats'].values():
                        if b.get('o') == eid:
                            b['o'] = None
                            b['rel'] = 'new'
                            b['note'] = 'Its canon beat was deleted.'
                    fix_omitted(p, f)
            elif js_truthy(s.get('al')):
                s['al']['beats'].pop(eid, None)         # also on a stale comparison, as the page did
                fix_omitted(p, s)
            return {'eid': eid}
        return _Plan(apply)

    # ------------------------------------------------------------ new project, import, delete

    def create_project(self, client: str, args: dict) -> dict:
        """A new project with one original story (dialogs.md 5.1), then the optional analysis. The client's undo
        stacks are dropped, as opening a project does."""
        _check_client(client)
        name, title, author = (line(_opt_str(args, k) or '') for k in ('name', 'title', 'author'))
        text = multiline(_opt_str(args, 'text') or '')
        analyse = _analyse(args)
        if not title:
            raise _title_required()
        if analyse and not js_trim(text):
            raise _text_required()
        if u16len(name) > NAME_MAX:
            raise _invalid(NAME_TOO_LONG)
        sid = new_id('s')
        now = now_iso()
        p = {'id': self.store.new_pid(), 'name': name or _cut(f'{title}: fanfic comparison', NAME_MAX),
             'created': now, 'updated': now, 'originalId': sid, 'ficIds': [], 'hidden': [],
             'stories': {sid: {'id': sid, 'role': 'original', 'title': title, 'author': author, 'text': text,
                               'engine': None, 'analyzedAt': None, 'an': None, 'al': None}}}
        project = self._create(p, client)
        self.undo.drop_client(client)
        out = answer(project, client, self.undo, result={'sid': sid})
        if analyse:
            out.update(self._enqueue(client, project['id'], 'analyse', sid, **analyse))
        return out

    def import_file(self, client: str | None, text: str) -> dict:
        """Stores a project file's text as a new project (design route 15): checked and repaired, with its own id
        when that is free and safe, else a new id and ' (imported)' after the name. `client` is None for the
        command line; otherwise that client's undo stacks are dropped."""
        if client is not None:
            _check_client(client)
        try:
            p, fixed = normalize_import(read_project_file(text))
        except RecursionError:          # parsed, but nested too deeply to repair: no project file is like that
            raise _invalid(NOT_A_FILE) from None
        name = p.get('name')
        name = name if isinstance(name, str) and js_trim(name) else UNTITLED
        pid = p.get('id')
        re_id = not (isinstance(pid, str) and SAFE_ID.match(pid) and pid != EXAMPLE_ID and not self.store.exists(pid))
        if not isinstance(p.get('created'), str):
            p['created'] = now_iso()
        while True:
            if re_id:
                p['id'] = self.store.new_pid()
                p['name'] = _cut(name, NAME_MAX - u16len(IMPORTED)) + IMPORTED
            else:
                p['name'] = _cut(name, NAME_MAX)
            try:
                project = self.store.create(p, by=client)
                break
            except IdTaken:
                re_id = True
        if client is not None:
            self.undo.drop_client(client)
        return answer(project, client, self.undo, result={'name': project['name'], 'reId': re_id, 'fixed': fixed})

    def delete_project(self, pid: str, client: str) -> dict:
        """Cancels the project's jobs, deletes its file and forgets its undo stacks and example-map entries."""
        _check_client(client)
        if pid == EXAMPLE_ID:
            raise _invalid('The example cannot be deleted.')
        cancelled = self.queue.cancel_where(pid)
        self.store.delete(pid, by=client)
        self.undo.drop_project(pid)
        with self._map_lock:
            for c in [c for c, mapped in self._map.items() if mapped == pid]:
                del self._map[c]
        return {'pid': pid, 'deleted': True, 'cancelled': cancelled}
