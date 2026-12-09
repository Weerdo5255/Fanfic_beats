"""Undo: what one project write changed (Diff), undo steps made from it, and the per-(client, project) stacks.

A step records, for each field a write touched, its value before and after. Undo restores a field only while its
current value still equals the step's after-value, so changes made since by another tab or a job are kept.
"""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass, field

PFIELDS = ('name', 'created', 'originalId', 'hidden')       # project fields with plain before/after entries
SFIELDS = ('role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al', 'text')


@dataclass
class Diff:
    """What one write changed. Records are those of the canonical projects compared (not copies)."""
    fields: dict = field(default_factory=dict)       # key -> (before, after) for PFIELDS
    fic_ids: tuple | None = None                     # (before list, after list) when ficIds changed
    stories: dict = field(default_factory=dict)      # sid -> (before record | None, after record | None), in the
                                                     # project-after order, then removed stories
    before_sids: list = field(default_factory=list)  # the story ids of the project before, in order

    def empty(self) -> bool:
        """True when the write changed nothing."""
        return not self.fields and self.fic_ids is None and not self.stories

    def changed_sids(self) -> list[str]:
        """Sids added, removed or with any SFIELDS value changed: those of the project after, then removed ones."""
        return list(self.stories)


def diff_project(before: dict, after: dict) -> Diff:
    """Compares two projects field by field (PFIELDS, ficIds, and SFIELDS of every story)."""
    d = Diff(before_sids=list(before['stories']))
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


def step_from_diff(diff: Diff) -> Step:
    """The undo step of one write."""
    entries: list[dict] = [{'kind': 'field', 'key': k, 'before': b, 'after': a} for k, (b, a) in diff.fields.items()]
    for sid, (b, a) in diff.stories.items():
        if b is None:
            entries.append({'kind': 'story', 'sid': sid, 'before': None, 'after': a})
        elif a is None:
            entries.append({'kind': 'story', 'sid': sid, 'before': b, 'after': None,
                            'index': diff.before_sids.index(sid)})
        else:
            entries.extend({'kind': 'sfield', 'sid': sid, 'key': k, 'before': b.get(k), 'after': a.get(k)}
                           for k in SFIELDS if b.get(k) != a.get(k))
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


def apply_undo(p: dict, step: Step) -> str:
    """Takes a step back on p in place (design 5.5). Returns 'all', 'part' or 'none' over the field, story and
    story-field entries; with 'none' p is left unchanged."""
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
            if stories.get(e['sid']) == e['after']:
                if e['before'] is None:
                    del stories[e['sid']]
                else:
                    _insert(stories, e['index'], e['sid'], copy.deepcopy(e['before']))
                applied += 1
        else:
            s = stories.get(e['sid'])
            if s is not None and s.get(e['key']) == e['after']:
                s[e['key']] = copy.deepcopy(e['before'])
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
