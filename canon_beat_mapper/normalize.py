"""The canonical project form (storyBody, serialize, hydrate) and the checks and repairs of an imported project file.

`serialize` gives the form stored on disk and written by Save file; `hydrate` is what a project read from disk or a
file goes through first. `normalize_import` repairs an imported project so that every module after it (views, scoring,
exports, the page) sees the types it expects, and gives every story, beat and character an id that is safe in a path
and in the page's `data-k` values.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .errors import ApiError
from .jscompat import UNDEF, js_key_order, js_str, js_truthy, parse_json
from .model import CST, RELS, SAFE_ID, WEIGHTS, new_beat_id, new_id

STORY_KEYS = ('id', 'role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al', 'text')
PROJECT_KEYS = ('id', 'name', 'created', 'updated', 'originalId')

NOT_A_FILE = 'That file is not a project file.'
NOT_A_PROJECT = 'That file is not a Canon Beat Mapper project.'

# storyBody's `||` defaults (any falsy value gives the default); id, role and title are copied as they are
_DEFAULTS = {'author': '', 'engine': None, 'model': None, 'analyzedAt': None, 'textEdited': None, 'an': None,
             'al': None, 'text': ''}


def story_body(s: dict, with_text: bool = True) -> dict:
    """The page's storyBody: the story's keys in STORY_KEYS order with their defaults. A missing id, role or title
    stays missing (JSON.stringify drops an undefined value)."""
    out = {}
    for k in STORY_KEYS:
        if k in _DEFAULTS:
            if k == 'text' and not with_text:
                continue
            v = s.get(k)
            out[k] = v if js_truthy(v) else _DEFAULTS[k]
        elif k in s:
            out[k] = s[k]
    return out


def serialize(p: dict) -> dict:
    """The page's serialize: the stored project keys in order, stories keyed by their id in JS key order, each in
    storyBody form. Keys other than these (rev, sample) are left out. Values are shared with `p`, not copied."""
    out = {k: p[k] for k in PROJECT_KEYS if k in p}
    out['ficIds'] = list(p['ficIds'])
    out['hidden'] = list(p.get('hidden') or [])
    stories = {js_str(s.get('id', UNDEF)): story_body(s) for s in js_key_order(p['stories']).values()}
    out['stories'] = js_key_order(stories)
    return out


def _json_copy(v: Any) -> Any:
    """JSON.parse(JSON.stringify(v)): a deep copy where NaN and infinities become null and undefined is dropped."""
    if isinstance(v, dict):
        return {k: _json_copy(x) for k, x in v.items() if x is not UNDEF}
    if isinstance(v, (list, tuple)):
        return [None if x is UNDEF else _json_copy(x) for x in v]
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def hydrate(raw: dict) -> dict:
    """The page's hydrate: a deep copy with `hidden` defaulted to [], `ficIds` cut to ids that name a story, and every
    story's text and author defaulted to ''. Nothing else is checked."""
    p = _json_copy(raw)
    if not js_truthy(p.get('hidden')):
        p['hidden'] = []
    stories = p.get('stories')
    ids = p.get('ficIds') if isinstance(p.get('ficIds'), list) else []
    p['ficIds'] = [i for i in ids if isinstance(stories, dict) and isinstance(i, str) and js_truthy(stories.get(i))]
    if isinstance(stories, dict):
        for s in stories.values():
            if isinstance(s, dict):
                for k in ('text', 'author'):
                    if not js_truthy(s.get(k)):
                        s[k] = ''
    return p


def check_project_file(data: Any) -> dict:
    """The parsed file's `project`, or ApiError 400 with the page's two import messages."""
    if not isinstance(data, dict):
        raise ApiError(400, 'invalid', NOT_A_FILE)
    raw = data.get('project')
    if not (isinstance(raw, dict) and data.get('format') == 'canon-beat-mapper'
            and js_truthy(raw.get('stories')) and js_truthy(raw.get('originalId'))):
        raise ApiError(400, 'invalid', NOT_A_PROJECT)
    return raw


def read_project_file(text: str) -> dict:
    """Parses a project file's text (a leading byte-order mark is ignored, as the browser's file reader does) and
    returns its `project` after check_project_file."""
    try:
        data = parse_json(text[1:] if text.startswith('\ufeff') else text)
    except (ValueError, RecursionError):            # RecursionError: nested deeper than any project file
        raise ApiError(400, 'invalid', NOT_A_FILE) from None
    return check_project_file(data)


# ---------------------------------------------------------------- import repairs

Fix = Callable[[], None]


def _finite(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _text(d: dict, k: str, fix: Fix, default: str = '') -> None:
    if not isinstance(d.get(k), str):
        d[k] = default
        fix()


def _str_list(d: dict, k: str, fix: Fix) -> None:
    """d[k] becomes a list of strings: a non-list gives [], items that are not strings are dropped."""
    v = d.get(k)
    if not isinstance(v, list):
        d[k] = []
        fix()
        return
    keep = [x for x in v if isinstance(x, str)]
    if len(keep) != len(v):
        d[k] = keep
        for _ in range(len(v) - len(keep)):
            fix()


def _an(an: dict, fix: Fix) -> None:
    _text(an, 'summary', fix)
    _text(an, 'logline', fix)
    _str_list(an, 'themes', fix)

    chars = an.get('chars')
    if not isinstance(chars, list):
        chars = []
        fix()
    kept, seen = [], set()
    for c in chars:
        if not (isinstance(c, dict) and isinstance(c.get('id'), str) and isinstance(c.get('name'), str)
                and c['name'] and c['id'] not in seen):
            fix()
            continue
        seen.add(c['id'])
        _text(c, 'role', fix, 'supporting')
        _text(c, 'arc', fix)
        for k in ('aliases', 'traits', 'motives'):
            _str_list(c, k, fix)
        kept.append(c)
    an['chars'] = kept

    events = an.get('events')
    if not isinstance(events, list):
        events = []
        fix()
    kept, seen = [], set()
    for e in events:
        if not (isinstance(e, dict) and isinstance(e.get('id'), str) and e['id'] and e['id'] not in seen
                and _finite(e.get('pos'))):
            fix()
            continue
        seen.add(e['id'])
        for k in ('title', 'summary', 'fn', 'outcome'):
            _text(e, k, fix)
        _str_list(e, 'chars', fix)
        drivers = e.get('drivers')
        if not isinstance(drivers, list):
            e['drivers'] = []
            fix()
        else:
            good = [d for d in drivers
                    if isinstance(d, dict) and isinstance(d.get('c'), str) and isinstance(d.get('why'), str)]
            if len(good) != len(drivers):
                e['drivers'] = good
                for _ in range(len(drivers) - len(good)):
                    fix()
        if e.get('weight') not in WEIGHTS:
            e['weight'] = 'minor'
            fix()
        kept.append(e)
    an['events'] = kept


def _al_char(c: dict, fix: Fix) -> bool:
    """Repairs one al.chars entry; False when it must be dropped (no canon and no fic character)."""
    for k in ('o', 'f'):
        if k not in c or not (c[k] is None or isinstance(c[k], str)):
            c[k] = None
            fix()
    if c['o'] is None and c['f'] is None:
        fix()
        return False
    if c.get('status') not in CST:
        c['status'] = 'new' if c['o'] is None else 'absent' if c['f'] is None else 'changed'
        fix()
    for k in ('kept', 'lost', 'added'):
        _str_list(c, k, fix)
    for k in ('traitSim', 'motiveSim'):
        v = c.get(k)
        if not _finite(v):
            c[k] = 0
            fix()
        elif not 0 <= v <= 1:
            c[k] = min(1, max(0, v))
            fix()
    _text(c, 'note', fix)
    return True


def _al(al: dict, fix: Fix) -> None:
    beats = al.get('beats')
    if not isinstance(beats, dict):
        al['beats'] = beats = {}
        fix()
    for k, b in list(beats.items()):
        if not (isinstance(b, dict) and (b.get('o') is None or isinstance(b['o'], str)) and b.get('rel') in RELS):
            del beats[k]
            fix()
            continue
        if 'o' not in b:
            b['o'] = None
            fix()
        if b['o'] is None and b['rel'] != 'new':
            b['rel'] = 'new'
            fix()
        if 'sim' in b and not _finite(b['sim']):
            b['sim'] = 0
            fix()
        _text(b, 'note', fix)

    omitted = al.get('omitted')
    if not isinstance(omitted, dict):
        al['omitted'] = omitted = {}
        fix()
    for k, v in omitted.items():
        if not isinstance(v, str):
            omitted[k] = ''
            fix()

    chars = al.get('chars')
    if not isinstance(chars, list):
        chars = []
        fix()
    kept = []
    for c in chars:
        if not isinstance(c, dict):
            fix()
        elif _al_char(c, fix):
            kept.append(c)
    al['chars'] = kept

    cmap = al.get('charMap')
    if not isinstance(cmap, dict):
        al['charMap'] = cmap = {}
        fix()
    for k, v in list(cmap.items()):
        if not isinstance(v, str):
            del cmap[k]
            fix()

    themes = al.get('themes')
    if not isinstance(themes, dict):
        al['themes'] = {'shared': [], 'dropped': [], 'added': []}
        fix()
    else:
        for k in ('shared', 'dropped', 'added'):
            _str_list(themes, k, fix)
    _text(al, 'divergence', fix)
    _text(al, 'verdict', fix)
    _text(al, 'engine', fix, 'claude')
    if 'stale' in al and al['stale'] is not True:
        del al['stale']
        fix()


def _story(s: dict, oid: Any, fix: Fix) -> None:
    if s.get('role') not in ('original', 'fanfic'):
        s['role'] = 'original' if s['id'] == oid else 'fanfic'
        fix()
    for k in ('title', 'author', 'text'):
        _text(s, k, fix)
    for k in ('engine', 'model', 'analyzedAt', 'textEdited'):
        if s.get(k) is not None and not isinstance(s[k], str):
            s[k] = None
            fix()
    if s.get('an') is not None and not isinstance(s['an'], dict):
        s['an'] = None
        fix()
    if s.get('an') is not None:
        _an(s['an'], fix)
    if s.get('al') is not None:
        if not isinstance(s['al'], dict) or s.get('an') is None:
            s['al'] = None
            fix()
        else:
            _al(s['al'], fix)


def _rename_keys(d: dict, mapping: dict) -> dict:
    """A copy of d with the keys in `mapping` renamed, in the same order."""
    return {mapping.get(k, k): v for k, v in d.items()}


def _comparisons(stories: dict) -> list[dict]:
    """The `al` of every fanfic: the comparisons that point at the original's beats and characters."""
    return [s['al'] for s in stories.values() if s['role'] == 'fanfic' and s.get('al')]


def _reid_events(s: dict, is_orig: bool, stories: dict, fix: Fix) -> None:
    events = s['an']['events']
    mapping = {}
    for e in events:
        if not SAFE_ID.match(e['id']):
            new = new_beat_id(events)
            mapping[e['id']] = new
            e['id'] = new
            fix()
    if not mapping:
        return
    if is_orig:
        for al in _comparisons(stories):
            for b in al['beats'].values():
                if b['o'] in mapping:
                    b['o'] = mapping[b['o']]
            al['omitted'] = _rename_keys(al['omitted'], mapping)
    elif s.get('al'):
        s['al']['beats'] = _rename_keys(s['al']['beats'], mapping)


def _reid_chars(s: dict, is_orig: bool, stories: dict, fix: Fix) -> None:
    chars = s['an']['chars']
    used = {c['id'] for c in chars}
    mapping = {}
    n = 1
    for c in chars:
        if SAFE_ID.match(c['id']):
            continue
        while f'c{n}' in used:
            n += 1
        used.add(f'c{n}')
        mapping[c['id']] = f'c{n}'
        c['id'] = f'c{n}'
        fix()
    if not mapping:
        return
    for e in s['an']['events']:
        e['chars'] = [mapping.get(x, x) for x in e['chars']]
        for d in e['drivers']:
            d['c'] = mapping.get(d['c'], d['c'])
    # the fanfic's own comparison names its characters as 'f'; every comparison names the original's as 'o'
    side, als = ('o', _comparisons(stories)) if is_orig else ('f', [s['al']] if s.get('al') else [])
    for al in als:
        for c in al['chars']:
            if c[side] in mapping:
                c[side] = mapping[c[side]]
        if is_orig:
            al['charMap'] = {k: mapping.get(v, v) for k, v in al['charMap'].items()}
        else:
            al['charMap'] = _rename_keys(al['charMap'], mapping)


def normalize_import(raw: dict) -> tuple[dict, int]:
    """Repairs an imported project (design 2.9): hydrate, then coerce every malformed value, drop what cannot be
    repaired and re-id unsafe story, beat and character ids with every reference. Returns (project, number of
    repairs). Raises ApiError 400 when there is no stories object or no original."""
    count = 0

    def fix() -> None:
        nonlocal count
        count += 1

    p = hydrate(raw)
    if not isinstance(p.get('stories'), dict):
        raise ApiError(400, 'invalid', NOT_A_PROJECT)
    oid = p.get('originalId')
    stories: dict[str, dict] = {}
    for key, s in p['stories'].items():
        if not isinstance(s, dict):
            fix()
            continue
        if not isinstance(s.get('id'), str):
            s['id'] = key
            fix()
        if s['id'] in stories:
            fix()
            continue
        _story(s, oid, fix)
        stories[s['id']] = s
    p['stories'] = stories
    if not (isinstance(oid, str) and oid in stories and stories[oid]['role'] == 'original'):
        raise ApiError(400, 'invalid', NOT_A_PROJECT)

    ids = raw.get('ficIds')
    if not isinstance(ids, list):
        if js_truthy(ids):
            fix()
        ids = []
    fic_ids: list[str] = []
    for i in ids:
        if isinstance(i, str) and i in stories and stories[i]['role'] == 'fanfic' and i not in fic_ids:
            fic_ids.append(i)
        else:
            fix()
    p['ficIds'] = fic_ids
    _str_list(p, 'hidden', fix)

    for s in stories.values():
        if s.get('an'):
            _reid_events(s, s['id'] == oid, stories, fix)
            _reid_chars(s, s['id'] == oid, stories, fix)

    sid_map = {}
    for sid in stories:
        if not SAFE_ID.match(sid):
            sid_map[sid] = new_id('s', set(stories) | set(sid_map.values()))
            fix()
    if sid_map:
        for old, new in sid_map.items():
            stories[old]['id'] = new
        p['stories'] = _rename_keys(stories, sid_map)
        p['originalId'] = sid_map.get(oid, oid)
        p['ficIds'] = [sid_map.get(i, i) for i in p['ficIds']]
        p['hidden'] = [sid_map.get(i, i) for i in p['hidden']]
    return p, count
