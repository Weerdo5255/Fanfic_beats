"""Shared constants and small helpers of the data model: labels, ids, story lookups and fingerprints.

Several constants also exist in the page (web/app/*.js); both copies keep the browser version's values, and
tests/test_shared_constants.py checks that they agree.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Container

from .jscompat import base36, iso_from_ms, js_json, js_truthy, ms_from_iso, now_ms

# Story functions, in the order of the extraction schema's enum and the beat dialog's options.
FNS: list[str] = ['setup', 'backstory', 'inciting incident', 'rising action', 'turning point', 'midpoint', 'crisis',
                  'climax', 'falling action', 'resolution', 'subplot']
# Relation of a fanfic beat to the canon; 'c' is the page's CSS colour variable.
REL: dict[str, dict[str, str]] = {
    'same': {'label': 'Same beat', 'verb': 'Keeps', 'c': 'same'},
    'altered': {'label': 'Altered', 'verb': 'Alters', 'c': 'alt'},
    'inverted': {'label': 'Inverted', 'verb': 'Inverts', 'c': 'inv'},
    'new': {'label': 'New in fic', 'verb': 'Adds', 'c': 'ink'},
    'omitted': {'label': 'Dropped', 'verb': 'Drops', 'c': 'om'},
}
RELW = {'same': 1, 'altered': .6, 'inverted': .3}
WEIGHTW = {'major': 2, 'minor': 1, 'detail': .5}
WLBL = {'major': 'major beat', 'minor': 'minor beat', 'detail': 'small detail'}
# Character status in a comparison: (css class, label).
CST = {'faithful': ('same', 'Faithful'), 'changed': ('alt', 'Changed'), 'absent': ('om', 'Absent'),
       'new': ('ink', 'New')}
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
# Engine labels: (name, short). 'claude' (claude.ai) only labels stories it analysed; it cannot run jobs.
ENG = {'claude': ('Claude on claude.ai', 'Claude'), 'api': ('Claude API', 'Claude API'),
       'ollama': ('Ollama (local model)', 'Ollama'), 'quick': ('Quick offline (approximate)', 'Quick')}
ENGINES = ('api', 'ollama', 'quick')
SERVER_ENGINES = ('api', 'ollama')
WEIGHTS = ('major', 'minor', 'detail')
RELS = ('same', 'altered', 'inverted', 'new')

SAFE_ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')
CLIENT_ID = re.compile(r'[A-Za-z0-9_-]{8,64}\Z')
NAME_MAX = 90


def rid() -> str:
    """The page's rid(): 7 random base-36 characters and the last 4 base-36 digits of the millisecond clock."""
    return ''.join(secrets.choice('0123456789abcdefghijklmnopqrstuvwxyz') for _ in range(7)) + base36(now_ms())[-4:]


def new_id(prefix: str, taken: Container[str] = ()) -> str:
    """prefix + rid(), drawn again while it is in `taken`."""
    while True:
        i = prefix + rid()
        if i not in taken:
            return i


def new_beat_id(events: list) -> str:
    """'e' + 6 characters of rid(), drawn again while an event in `events` has that id."""
    used = {e.get('id') for e in events if isinstance(e, dict)}
    while True:
        i = 'e' + rid()[:6]
        if i not in used:
            return i


def orig(p: dict) -> dict | None:
    """The project's original story, or None."""
    return p['stories'].get(p.get('originalId'))


def fics(p: dict) -> list[dict]:
    """The fanfic stories in ficIds order; ids without a story are skipped."""
    stories = p['stories']
    return [s for s in map(stories.get, p['ficIds']) if isinstance(s, dict)]


def vis_fics(p: dict) -> list[dict]:
    """fics(p) without the hidden lanes."""
    hidden = p.get('hidden') or []
    return [f for f in fics(p) if f.get('id') not in hidden]


def eng_desc(eng: str, model: str, server_default: str) -> str:
    """The page's engDesc: 'Claude API · <model>', 'Quick'. A server engine without a model names the server's
    default model."""
    short = (ENG.get(eng) or ENG['quick'])[1]
    if eng in SERVER_ENGINES:
        return short + ' · ' + (model or server_default or 'default model')
    return short


def an_fp(s: dict | None) -> str:
    """Fingerprint of the analysis version: changes when a new analysis is stored (analyzedAt, engine), not when a
    beat is edited. '' when the story has no analysis."""
    if not s or not js_truthy(s.get('an')):
        return ''
    return 'a' + hashlib.sha1(js_json([s.get('analyzedAt'), s.get('engine')]).encode()).hexdigest()[:12]


def al_fp(s: dict | None) -> str:
    """Fingerprint of the comparison's content: changes on any change to it. '' when the story has no comparison."""
    if not s or not js_truthy(s.get('al')):
        return ''
    # js_json escapes lone surrogates (\udXXX), so its text always encodes as UTF-8.
    return 'c' + hashlib.sha1(js_json(s['al']).encode()).hexdigest()[:12]


def edited_after(analyzed_at: str | None) -> str:
    """A `textEdited` value for a text that changed after the analysis of analyzed_at: now, but at least 1 ms later
    than analyzed_at, so that the page's `textEdited > analyzedAt` test ('edited after the last analysis') holds."""
    ms, at = now_ms(), ms_from_iso(analyzed_at)
    return iso_from_ms(ms if at is None else max(ms, at + 1))
