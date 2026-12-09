"""Undo: what one project write changed (Diff), undo steps made from it, the per-(client, project) stacks, and what
jobs wrote (JobWrites).

A step records, for each field a write touched, its value before and after. Undo restores a field only while its
current value still equals the step's after-value, so changes made since by another tab or a job are kept. A story the
write added is removed while only jobs changed it since: job results are not undo steps (D11), and an analysis or
comparison of the added story must not keep it, while a hand edit of its beats in any tab does, as a changed title
does. Data an undo puts back is not shown as current once a newer analysis has superseded it: a comparison made
against an analysis of the original that was replaced since is marked stale, and a text put back counts as edited
after the story's analysis unless that analysis was made from the text put back. `textEdited` only dates the text, so
it follows the text's entry instead of having one of its own.
"""
from __future__ import annotations

import copy
import hashlib
import threading
from dataclasses import dataclass, field

from .jscompat import js_json, js_truthy
from .model import an_fp, edited_after, orig

PFIELDS = ('name', 'created', 'originalId', 'hidden')       # project fields with plain before/after entries
SFIELDS = ('role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al', 'text')
JOB_ONLY = ('engine', 'model', 'analyzedAt')    # story fields only analyses write (an and al are also edited by hand)


@dataclass
class Diff:
    """What one write changed. Records are those of the canonical projects compared (not copies)."""
    fields: dict = field(default_factory=dict)       # key -> (before, after) for PFIELDS
    fic_ids: tuple | None = None                     # (before list, after list) when ficIds changed
    stories: dict = field(default_factory=dict)      # sid -> (before record | None, after record | None), in the
                                                     # project-after order, then removed stories
    before_sids: list = field(default_factory=list)  # the story ids of the project before, in order
    orig_fp: str = ''                                # an_fp of the project's original after the write

    def empty(self) -> bool:
        """True when the write changed nothing."""
        return not self.fields and self.fic_ids is None and not self.stories

    def changed_sids(self) -> list[str]:
        """Sids added, removed or with any SFIELDS value changed: those of the project after, then removed ones."""
        return list(self.stories)


def diff_project(before: dict, after: dict) -> Diff:
    """Compares two projects field by field (PFIELDS, ficIds, and SFIELDS of every story)."""
    d = Diff(before_sids=list(before['stories']), orig_fp=an_fp(orig(after)))
    for k in PFIELDS:
        if before.get(k) != after.get(k):
            d.fields[k] = (before.get(k), after.get(k))
    if before['ficIds'] != after['ficIds']:
        d.fic_ids = (list(before['ficIds']), list(after['ficIds']))
    bs, as_ = before['stories'], after['stories']
    for sid, a in as_.items():
        b = bs.get(sid)
        if b is None or any(b.get(k) != a.get(k) for k in SFIELDS):
            d.stories[sid] = (b, a)
    for sid, b in bs.items():
        if sid not in as_:
            d.stories[sid] = (b, None)
    return d


@dataclass
class Step:
    """One undo step: entries of the kinds 'field', 'story', 'sfield' and 'ficIds' (design 5.5)."""
    entries: list


def _sfield(diff: Diff, sid: str, k: str, b: dict, a: dict) -> dict:
    """The entry of one changed story field. An `al` entry keeps the original's analysis version (origFp) after the
    write; a `text` entry the story's analyzedAt after the write (at) and its textEdited before and after (edited),
    for _settle."""
    e = {'kind': 'sfield', 'sid': sid, 'key': k, 'before': b.get(k), 'after': a.get(k)}
    if k == 'al':
        e['origFp'] = diff.orig_fp
    elif k == 'text':
        e['at'] = a.get('analyzedAt')
        e['edited'] = [b.get('textEdited'), a.get('textEdited')]
    return e


def step_from_diff(diff: Diff) -> Step:
    """The undo step of one write."""
    entries: list[dict] = [{'kind': 'field', 'key': k, 'before': b, 'after': a} for k, (b, a) in diff.fields.items()]
    for sid, (b, a) in diff.stories.items():
        if b is None:
            entries.append({'kind': 'story', 'sid': sid, 'before': None, 'after': a})
        elif a is None:
            entries.append({'kind': 'story', 'sid': sid, 'before': b, 'after': None,
                            'index': diff.before_sids.index(sid), 'origFp': diff.orig_fp})
        else:
            keys = [k for k in SFIELDS if b.get(k) != a.get(k)]
            if 'text' in keys and 'textEdited' in keys:
                keys.remove('textEdited')           # it dates the text: the text's entry sets it (_settle)
            entries.extend(_sfield(diff, sid, k, b, a) for k in keys)
    if diff.fic_ids is not None:
        old, new = diff.fic_ids
        entries.append({'kind': 'ficIds',
                        'removed': [{'id': i, 'index': n} for n, i in enumerate(old) if i not in new],
                        'added': [i for i in new if i not in old]})
    return Step(entries)


def _insert(d: dict, index: int, key: str, value: dict) -> None:
    """Puts key back into d at its old position (or last, when d has fewer keys now), in place."""
    items = list(d.items())
    items.insert(min(index, len(items)), (key, value))
    d.clear()
    d.update(items)


def _content(key: str, v: object) -> str:
    """A fingerprint of an `an` or `al` value. For `al`, what other writes add to a comparison is left out: `stale`
    (set when the original is analysed again, or by undo) and `omitted` (kept in step with the matches by fix_omitted,
    also after an edit of the original's beats)."""
    if key == 'al' and isinstance(v, dict):
        v = {k: x for k, x in v.items() if k not in ('stale', 'omitted')}
    return hashlib.sha1(js_json(v).encode()).hexdigest()


def text_fp(text: object) -> str:
    """A fingerprint of a story text."""
    return hashlib.sha1(text.encode('utf-8', 'surrogatepass')).hexdigest() if isinstance(text, str) else ''


class JobWrites:
    """What jobs stored into stories in this run, for undo (design 5.5 steps 2 and 6): the `an` of each analysis with
    the text it was made from, and the `al` of each comparison. In memory and bounded, like the undo stacks; what it
    no longer knows counts as a hand edit (an, al) or is judged by time (the text of an analysis)."""

    LIMIT = 20000

    def __init__(self) -> None:
        self._seen: dict[tuple, str] = {}
        self._lock = threading.Lock()

    def _put(self, key: tuple, value: str = '') -> None:
        with self._lock:
            self._seen.pop(key, None)
            self._seen[key] = value
            while len(self._seen) > self.LIMIT:
                del self._seen[next(iter(self._seen))]

    def analysed(self, pid: str, s: dict, text: str) -> None:
        """Story s now holds the analysis a job made from `text` (its an, analyzedAt and engine). Called under the
        project lock as the analysis is stored."""
        self._put((pid, s['id'], 'an', _content('an', s.get('an'))))
        self._put((pid, s['id'], 'text', s.get('analyzedAt'), s.get('engine')), text_fp(text))

    def compared(self, pid: str, s: dict) -> None:
        """Story s now holds the comparison a job made. Called under the project lock as it is stored."""
        self._put((pid, s['id'], 'al', _content('al', s.get('al'))))

    def made(self, pid: str, s: dict, key: str) -> bool:
        """Whether s[key] ('an' or 'al') is what a job stored there, so no hand edit of it is present. None is: only
        jobs and new stories leave it so."""
        v = s.get(key)
        if v is None:
            return True
        k = (pid, s['id'], key, _content(key, v))
        with self._lock:
            return k in self._seen

    def text_of(self, pid: str, s: dict) -> str | None:
        """text_fp of the text s's analysis was made from, or None when unknown."""
        with self._lock:
            return self._seen.get((pid, s['id'], 'text', s.get('analyzedAt'), s.get('engine')))


def _only_jobs_changed(p: dict, cur: dict, added: dict, jobs: JobWrites) -> bool:
    """Whether story cur, added as `added`, was changed since only by jobs: every field equal but engine, model and
    analyzedAt (only jobs write them), textEdited (it dates the text, which is compared), and an and al where they are
    what a job stored (not a hand edit)."""
    for k in cur.keys() | added.keys():
        if k in JOB_ONLY or k == 'textEdited' or cur.get(k) == added.get(k):
            continue
        if k in ('an', 'al') and jobs.made(p['id'], cur, k):
            continue
        return False
    return True


def _settle(p: dict, s: dict, e: dict, jobs: JobWrites) -> None:
    """After entry e put data of story s back (design 5.5 step 6): a comparison made against an analysis of the
    original that was replaced since is marked stale (as jobrun marks it), and a text put back gets the textEdited it
    had before the edit, or one after the story's analysis when that analysis is of another text (one stored since
    the edit that was not made from the text put back)."""
    if 'origFp' in e and js_truthy(s.get('al')) and an_fp(orig(p)) != e['origFp']:
        s['al']['stale'] = True
    if 'at' in e:
        was, edit = e['edited']
        at = s.get('analyzedAt')
        if at != e['at']:
            made_from = jobs.text_of(p['id'], s)
            if made_from is not None:
                other = made_from != text_fp(e['before'])
            else:           # unknown: an analysis that read the text after the edit was not made from the text put back
                other = (at or '') >= (edit or '')
            if other:
                s['textEdited'] = edited_after(at)
                return
        s['textEdited'] = copy.deepcopy(was)


def apply_undo(p: dict, step: Step, jobs: JobWrites | None = None) -> str:
    """Takes a step back on p in place (design 5.5). Returns 'all', 'part' or 'none' over the field, story and
    story-field entries; with 'none' p is left unchanged. `jobs`: what jobs wrote (None: nothing known)."""
    jobs = jobs if jobs is not None else JobWrites()
    stories = p['stories']
    applied = total = 0
    for e in step.entries:
        kind = e['kind']
        if kind == 'ficIds':
            continue
        total += 1
        if kind == 'field':
            if p.get(e['key']) == e['after']:
                p[e['key']] = copy.deepcopy(e['before'])
                applied += 1
        elif kind == 'story':
            cur = stories.get(e['sid'])
            if e['before'] is None:
                if cur is not None and _only_jobs_changed(p, cur, e['after'], jobs):
                    del stories[e['sid']]
                    applied += 1
            elif cur is None:
                _insert(stories, e['index'], e['sid'], copy.deepcopy(e['before']))
                _settle(p, stories[e['sid']], e, jobs)
                applied += 1
        else:
            s = stories.get(e['sid'])
            if s is not None and s.get(e['key']) == e['after']:
                s[e['key']] = copy.deepcopy(e['before'])
                _settle(p, s, e, jobs)
                applied += 1
    if total and not applied:
        return 'none'
    for e in step.entries:
        if e['kind'] == 'ficIds':
            ids = [i for i in p['ficIds'] if i not in e['added'] or i in stories]
            for r in e['removed']:
                if r['id'] in stories and r['id'] not in ids:
                    ids.insert(min(r['index'], len(ids)), r['id'])
            p['ficIds'] = ids
    p['ficIds'] = [i for i in p['ficIds'] if i in stories]
    return 'all' if applied == total else 'part'


class UndoStore:
    """Undo stacks per (client, project), at most `depth` steps each (the oldest is dropped). In memory only."""

    def __init__(self, depth: int = 20) -> None:
        self.depth = depth
        self._stacks: dict[tuple[str, str], list[Step]] = {}
        self._lock = threading.Lock()

    def push(self, client: str, pid: str, diff: Diff | Step) -> None:
        """Pushes the step of a write (or a popped step whose undo could not be stored)."""
        step = diff if isinstance(diff, Step) else step_from_diff(diff)
        with self._lock:
            stack = self._stacks.setdefault((client, pid), [])
            stack.append(step)
            del stack[:-self.depth]

    def pop(self, client: str, pid: str) -> Step | None:
        """The newest step, removed from the stack; None when there is none."""
        with self._lock:
            stack = self._stacks.get((client, pid))
            if not stack:
                return None
            step = stack.pop()
            if not stack:
                del self._stacks[(client, pid)]
            return step

    def available(self, client: str, pid: str) -> bool:
        """Whether this client has a step to undo in this project."""
        with self._lock:
            return bool(self._stacks.get((client, pid)))

    def drop_client(self, client: str) -> None:
        """Forgets every stack of a client (it expired, or it opened, created or imported a project)."""
        with self._lock:
            for key in [k for k in self._stacks if k[0] == client]:
                del self._stacks[key]

    def drop_project(self, pid: str) -> None:
        """Forgets every stack of a deleted project."""
        with self._lock:
            for key in [k for k in self._stacks if k[1] == pid]:
                del self._stacks[key]
