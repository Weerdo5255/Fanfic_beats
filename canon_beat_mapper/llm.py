"""The LLM pipeline: prompts, reading the replies, and cleaning them into analyses and comparisons (llm.md 4-12, 14).

Ports index.html `AI_MAX` to `cleanAl`, with P15 (CJK-aware request sizes), P17 (re-ask a windowed comparison that
matched under half of its events) and P18 (an empty part of a long story is recorded, not a failure). Prompt texts
are fix3's, byte for byte. Lengths and positions count UTF-16 units, as the page did.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from .errors import TRANSIENT, LlmError
from .jscompat import (JS_WS, UNDEF, clamp, from_js, hash_str, js_key_order, js_lower, js_num, js_round, js_str, js_trim,
                       js_truthy, parse_json, to_js, trunc, u16len)
from .model import FNS
from .providers import call_model
from .settings import js_number

AI_MAX = 140000
AI_PART = 110000
CJK = re.compile('[　-ヿ㐀-鿿가-힯豈-﫿＀-￯]')


def chars_per_token(text: str) -> float:
    """About how many UTF-16 units make one token: 3.2 for other scripts, 1.1 for CJK (P15)."""
    n = len(CJK.findall(text)) if text else 0
    if not n:
        return 3.2
    size = u16len(text)
    return size / (n / 1.1 + (size - n) / 3.2)


def eng_limits(eng: str, text: str, num_ctx: int) -> dict:
    """The longest text one request may carry (max), the part size for long texts, and the room for a comparison."""
    if eng == 'ollama':
        n = num_ctx or 16384
        room = n - min(8192, math.floor(n * .4))        # tokens left after the reply
        cpt = chars_per_token(text)
        chars = math.floor((room - 1500) * cpt)          # minus the instructions
        return {'max': clamp(chars, 4000, AI_MAX), 'part': clamp(chars, 4000, AI_PART),
                'align': clamp(math.floor((room - 500) * cpt), 6000, 600000)}
    return {'max': AI_MAX, 'part': AI_PART, 'align': 600000}


def _schemas() -> dict:
    # JSON schemas: the Claude API and Ollama both constrain their replies to these.
    s, num = {'type': 'string'}, {'type': 'number'}
    strs, nstr = {'type': 'array', 'items': s}, {'anyOf': [s, {'type': 'null'}]}

    def obj(props: dict) -> dict:
        return {'type': 'object', 'properties': props, 'required': list(props), 'additionalProperties': False}

    def arr(items: dict) -> dict:
        return {'type': 'array', 'items': items}

    beat = obj({'fic': s, 'canon': nstr, 'rel': {'type': 'string', 'enum': ['same', 'altered', 'inverted', 'new']},
                'sim': num, 'note': s})
    sch = {
        'extract': obj({
            'summary': s, 'logline': s, 'themes': strs,
            'characters': arr(obj({'id': s, 'name': s, 'aliases': strs, 'role': s, 'traits': strs, 'motivations': strs,
                                   'arc': s})),
            'events': arr(obj({'id': s, 'pos': num, 'title': s, 'summary': s,
                               'weight': {'type': 'string', 'enum': ['major', 'minor', 'detail']},
                               'function': {'type': 'string', 'enum': FNS}, 'chars': strs,
                               'drivers': arr(obj({'c': s, 'why': s})), 'outcome': s})),
        }),
        'consolidate': obj({'summary': s, 'logline': s, 'themes': strs, 'major': strs,
                            'characters': arr(obj({'id': s, 'traits': strs, 'motivations': strs, 'arc': s}))}),
        'align': obj({
            'charMap': arr(obj({'canon': s, 'fic': s})), 'beats': arr(beat), 'omitted': arr(obj({'canon': s, 'note': s})),
            'characters': arr(obj({'canon': nstr, 'fic': nstr,
                                   'status': {'type': 'string', 'enum': ['faithful', 'changed', 'absent', 'new']},
                                   'traitSim': num, 'motiveSim': num, 'keptTraits': strs, 'lostTraits': strs,
                                   'newTraits': strs, 'note': s})),
            'themes': obj({'shared': strs, 'dropped': strs, 'added': strs}), 'divergence': s, 'verdict': s,
        }),
        'alignBeats': obj({'beats': arr(beat)}),
    }
    return json.loads(json.dumps(sch))   # no shared sub-objects


SCH: dict = _schemas()

_THINK = re.compile(r'<think>[\s\S]*?</think>', re.I | re.A)
_FENCE = re.compile(f'```(?:json)?[{JS_WS}]*([\\s\\S]*?)```', re.I | re.A)


def parse_loose(text: Any) -> Any:
    """The JSON object in a model's reply: <think> blocks and a ``` fence removed, then from the first '{' to the
    last '}'. Raises LlmError('invalid_json')."""
    s = js_trim(_THINK.sub('', '' if text is None or text is UNDEF else js_str(text)))
    fence = _FENCE.search(s)
    if fence:
        s = fence[1]
    a, b = s.find('{'), s.rfind('}')
    if a < 0 or b <= a:
        raise LlmError('invalid_json')
    try:
        return parse_json(s[a:b + 1])
    except ValueError:
        raise LlmError('invalid_json') from None


def llm_json(prompt: str, ctx: Any, schema: dict | None) -> Any:
    """One request whose reply is read as JSON; a reply that is not valid data is asked for once more."""
    for attempt in range(2):
        ctx.check_cancel()
        try:
            return parse_loose(call_model(prompt, ctx, schema))
        except LlmError as e:
            if e.code != 'invalid_json' or attempt:
                raise
            ctx.sub('The reply was not valid data; asking again…')
    raise AssertionError('unreachable')


# ---------------------------------------------------------------- small helpers of the page

def _get(o: Any, k: str) -> Any:
    """o.k in JavaScript: UNDEF for a missing key or a value that is not an object."""
    return o.get(k, UNDEF) if isinstance(o, dict) else UNDEF


def _or(a: Any, b: Any) -> Any:
    return a if js_truthy(a) else b


def _num0(v: Any) -> float:
    """Number(v) || 0."""
    n = js_number(v)
    return n if n == n and n != 0 else 0


def _is_obj(v: Any) -> bool:
    """v && typeof v === 'object' for JSON values."""
    return isinstance(v, (dict, list))


def _put(lst: list, i: int, v: Any) -> None:
    """lst[i] = v on a JavaScript array (grows it with holes, here None)."""
    lst.extend([None] * (i + 1 - len(lst)))
    lst[i] = v


def S(v: Any, n: int) -> str:
    """A model value as text: trimmed if a string, '' for null, cut to n characters."""
    return trunc(js_trim(v) if isinstance(v, str) else '' if v is None or v is UNDEF else js_str(v), n)


def A(v: Any) -> list:
    """The value if it is an array, else []."""
    return v if isinstance(v, list) else []


def weight_of(w: Any) -> str:
    """'major', 'detail' or 'minor' from whatever the model wrote."""
    t = js_str(w)
    return 'major' if re.search('major', t, re.I | re.A) else 'detail' if re.search('detail', t, re.I | re.A) else 'minor'


# ---------------------------------------------------------------- extraction

def extract_prompt(title: str, text: str, part: dict | None, deep: bool) -> str:
    """The extraction prompt for a whole text, or for part {i, n, a, b, per} of a long one."""
    cap = 60 if deep else 36
    if part:
        a, b = js_round(part['a']), js_round(part['b'])
        span = (f'This is PART {part["i"] + 1} of {part["n"]} of one long story. It covers roughly {a}% to {b}% of '
                f'the whole text. Give each event\'s "pos" as its position in the WHOLE story (a number between {a} '
                f'and {b}). List at most {part["per"]} events for this part, and only characters who appear in it.')
    elif deep:
        span = f'List between 12 and {cap} events: roughly one per 200 words of story text, and 12 to 24 for a short summary.'
    else:
        span = f'List between 8 and {cap} events: roughly one per 300 words of story text, and 8 to 16 for a short summary.'
    detail = 'Include them: a deep read should catch the small beats too.' if deep else 'Use it sparingly.'
    merge = 'Keep distinct actions as separate beats' if deep else 'Merge tiny actions into one beat'
    return f'''You are a story analyst. Map the plot of the story below as structured data. Work from story function and meaning, not from wording. The text may be a complete story, an excerpt, or a plot summary.
{span}

Reply with only JSON in exactly this shape:
{{"summary":"3-4 sentences","logline":"one sentence","themes":["up to 6 one- or two-word themes"],
"characters":[{{"id":"c1","name":"the name most used","aliases":["other names or titles used for them"],"role":"protagonist|antagonist|deuteragonist|love interest|mentor|ally|foil|supporting|minor","traits":["3-6 short personality traits"],"motivations":["1-3 short phrases: what they want, and why if stated"],"arc":"one short sentence on how they change, or 'static'"}}],
"events":[{{"id":"e1","pos":12,"title":"3-6 word label","summary":"what happens, one sentence under 30 words","weight":"major|minor|detail","function":"setup|backstory|inciting incident|rising action|turning point|midpoint|crisis|climax|falling action|resolution|subplot","chars":["c1"],"drivers":[{{"c":"c1","why":"the motivation behind their action here, under 12 words"}}],"outcome":"what changes as a result, under 15 words"}}]}}

Rules:
- Events in the order the reader meets them. "pos" is 0-100: how far through the text the event is narrated.
- "major" marks a beat the plot could not lose without becoming a different story (usually 5-12 of them).
- "detail" marks a small moment a close reader would notice but a plot summary would skip: an errand, a gesture, a brief exchange, a clue. {detail}
- Everything else is "minor".
- {merge} and skip pure description.
- Up to 12 characters: everyone who drives or is changed by a beat. Refer to them by id in "chars" and "drivers".
- Use only what the text states or clearly implies.

TITLE: {title}
STORY TEXT:
<<<
{text}
>>>'''


def clean_an(raw: Any, rng: dict | None = None) -> dict:
    """A model's extraction reply as an analysis: characters c1.., events e1.. sorted by position; positions of a
    part are kept within its range {a, b}."""
    r = raw if isinstance(raw, dict) else {}
    chars: list[dict] = []
    look: dict[str, str] = {}
    for c in A(_get(r, 'characters'))[:14]:
        if not _is_obj(c):
            continue
        name = S(_get(c, 'name'), 60)
        if not name:
            continue
        cid = f'c{len(chars) + 1}'
        aliases = [x for x in (S(a, 50) for a in A(_get(c, 'aliases'))) if x][:6]
        for k in (S(_get(c, 'id'), 30), name, *aliases):
            if k:
                look[k] = look.get(k) or cid
                look[js_lower(k)] = look.get(js_lower(k)) or cid
        chars.append({
            'id': cid, 'name': name, 'aliases': aliases, 'role': js_lower(S(_get(c, 'role'), 30)) or 'supporting',
            'traits': [x for x in (js_lower(S(a, 40)) for a in A(_get(c, 'traits'))) if x][:8],
            'motives': [x for x in (S(a, 140) for a in A(_or(_get(c, 'motivations'), _get(c, 'motives')))) if x][:4],
            'arc': S(_get(c, 'arc'), 220),
        })

    def fc(x: Any) -> str | None:
        k = S(x, 60)
        return look.get(k) or look.get(js_lower(k)) or None

    lo, hi = (rng['a'], rng['b']) if rng else (0, 100)
    events = A(_get(r, 'events'))
    evs = []
    for i, e in enumerate(events):
        if not _is_obj(e):
            continue
        title = S(_get(e, 'title'), 70) or S(_get(e, 'summary'), 40)
        if not title:
            continue
        pos = js_number(_get(e, 'pos'))
        if not math.isfinite(pos):
            pos = lo + (hi - lo) * (i + .5) / len(events)
        drivers = ({'c': fc(_get(d, 'c')), 'why': S(_get(d, 'why'), 140)} for d in A(_get(e, 'drivers')) if _is_obj(d))
        evs.append({
            'id': '', 'pos': js_round(clamp(pos, lo, hi) * 10) / 10, 'title': title, 'summary': S(_get(e, 'summary'), 280),
            'weight': weight_of(_get(e, 'weight')),
            'fn': js_lower(S(_or(_get(e, 'function'), _get(e, 'fn')), 30)) or 'rising action',
            'chars': list(dict.fromkeys(x for x in map(fc, A(_get(e, 'chars'))) if x)),
            'drivers': [d for d in drivers if d['c'] and d['why']],
            'outcome': S(_get(e, 'outcome'), 170),
        })
    evs.sort(key=lambda e: e['pos'])
    for i, e in enumerate(evs):
        e['id'] = f'e{i + 1}'
    return {'summary': S(_get(r, 'summary'), 1200), 'logline': S(_get(r, 'logline'), 280),
            'themes': [x for x in (js_lower(S(t, 30)) for t in A(_get(r, 'themes'))) if x][:8], 'chars': chars,
            'events': evs}


def split_text(t: str, size: int) -> list[str]:
    """Parts of about `size` UTF-16 units, cut at a line break, else after a sentence, in the last 40% of a part."""
    u = to_js(t)
    parts = []
    i = 0
    while i < len(u):
        end = min(len(u), i + size)
        if end < len(u):
            br = u.rfind('\n', 0, end + 1)
            if br > i + size * .6:
                end = br
            else:
                dot = u.rfind('. ', 0, end + 2)
                if dot > i + size * .6:
                    end = dot + 1
        parts.append(from_js(u[i:end]))
        i = end
    return parts


def llm_extract(story: dict, ctx: Any) -> dict:
    """Maps a story {title, text}. Long texts are read part by part; each finished part is kept in ctx.cp so a stopped
    job resumes where it was. A long part that twice brings no beats is kept empty and noted in cp['gaps'] (P18)."""
    lim = eng_limits(ctx.eng, story['text'], ctx.num_ctx())
    text = js_trim(story['text'])
    size = u16len(text)
    if size <= lim['max']:
        ctx.cp = None      # a checkpoint left by an earlier read in parts: its gaps are not this read's (P18)
        ctx.step('Reading the story and mapping beats, characters and motives…')
        ctx.prog(0, 1)
        an = clean_an(llm_json(extract_prompt(story['title'], text, None, ctx.deep), ctx, SCH['extract']))
        if not an['events']:
            raise LlmError('empty')
        return an
    parts = split_text(text, lim['part'])
    n = len(parts)
    per = max(6, math.ceil((60 if ctx.deep else 36) / n))
    key = f'{hash_str(text)}|{js_num(lim["part"])}|{"d" if ctx.deep else ""}'
    cp = ctx.cp
    if not cp or cp.get('kind') != 'extract' or cp.get('key') != key:
        cp = ctx.cp = {'kind': 'extract', 'key': key, 'parts': [], 'syn': None}
    off = 0
    for i, part in enumerate(parts):
        a, b = off / size * 100, (off + u16len(part)) / size * 100
        off += u16len(part)
        if i < len(cp['parts']) and js_truthy(cp['parts'][i]):
            continue
        ctx.step(f'Mapping part {i + 1} of {n}…')
        ctx.prog(i, n + 1)
        # a part with real text and no beats is a bad reply, not a quiet stretch: ask once more
        real = u16len(js_trim(part)) >= 1500
        for t in range(2):
            if t:
                ctx.sub('No beats came back for this part; asking again…')
            an = clean_an(llm_json(extract_prompt(story['title'], part, {'i': i, 'n': n, 'a': a, 'b': b, 'per': per},
                                                  ctx.deep), ctx, SCH['extract']), {'a': a, 'b': b})
            if an['events'] or not real:
                break
        if not an['events'] and real:
            cp['gaps'] = [*cp.get('gaps', []), i + 1]
        _put(cp['parts'], i, an)
        ctx.save()
    out = _merge_parts([p for p in cp['parts'] if p])
    if not out['events']:
        raise LlmError('empty')
    if not js_truthy(cp.get('syn')):
        ctx.step('Weighing major beats across the whole story…')
        ctx.prog(n, n + 1)
        pr = _consolidate_prompt(story['title'], out, True)
        if u16len(pr) > lim['align']:
            pr = _consolidate_prompt(story['title'], out, False)
        try:
            syn = llm_json(pr, ctx, SCH['consolidate'])
            cp['syn'] = syn if js_truthy(syn) else {}
        except LlmError as e:
            if e.code == 'cancelled' or e.code in TRANSIENT:
                raise
            cp['syn'] = {}
        ctx.save()
    _apply_consolidation(out, cp['syn'])
    return out


def _merge_parts(parts: list[dict]) -> dict:
    """The parts' analyses as one: characters joined by name or alias, events in order, the 14 characters the beats
    mention most."""
    chars: list[dict] = []
    by_name: dict[str, dict] = {}
    events: list[dict] = []
    sums: list[str] = []
    themes: dict[str, int] = {}
    for an in parts:
        remap: dict[str, str] = {}
        for c in an['chars']:
            keys = [js_lower(k) for k in (c['name'], *c['aliases'])]
            tgt = next((by_name[k] for k in keys if k in by_name), None)
            if tgt is None:
                tgt = {**c, 'id': f'c{len(chars) + 1}', 'traits': [*c['traits']], 'motives': [*c['motives']],
                       'aliases': [*c['aliases']]}
                chars.append(tgt)
            else:
                tgt['traits'] = list(dict.fromkeys([*tgt['traits'], *c['traits']]))[:8]
                tgt['motives'] = list(dict.fromkeys([*tgt['motives'], *c['motives']]))[:4]
                tgt['aliases'] = list(dict.fromkeys([*tgt['aliases'], *c['aliases']]))[:8]
                if c['arc']:
                    tgt['arc'] = c['arc']
            for k in keys:
                by_name[k] = tgt
            remap[c['id']] = tgt['id']
        for e in an['events']:
            drivers = ({**d, 'c': remap.get(d['c'])} for d in e['drivers'])
            events.append({**e, 'chars': [remap[c] for c in e['chars'] if remap.get(c)],
                           'drivers': [d for d in drivers if d['c']]})
        if an['summary']:
            sums.append(an['summary'])
        for t in an['themes']:
            themes[t] = themes.get(t, 0) + 1
    events.sort(key=lambda e: e['pos'])
    for i, e in enumerate(events):
        e['id'] = f'e{i + 1}'
    refs: dict[str, int] = {}
    for e in events:
        for c in e['chars']:
            refs[c] = refs.get(c, 0) + 1
        for d in e['drivers']:
            refs[d['c']] = refs.get(d['c'], 0) + 1
    top = sorted(chars, key=lambda c: -refs.get(c['id'], 0))[:14] if len(chars) > 14 else chars
    kept = {c['id'] for c in top}
    for e in events:
        e['chars'] = [c for c in e['chars'] if c in kept]
        e['drivers'] = [d for d in e['drivers'] if d['c'] in kept]
    ranked = sorted(js_key_order(themes).items(), key=lambda x: -x[1])
    return {'summary': ' '.join(sums), 'logline': '', 'themes': [t for t, _ in ranked][:6],
            'chars': [c for c in chars if c['id'] in kept], 'events': events}


def _consolidate_prompt(title: str, out: dict, full: bool) -> str:
    chars = '\n'.join(f"{c['id']} {c['name']} ({c['role']}); traits: {', '.join(c['traits'])}; wants: "
                      f"{'; '.join(c['motives'])}" for c in out['chars'])
    events = '\n'.join(f"{e['id']} | {js_round(e['pos'])}% | {e['weight']} | {e['title']}"
                       f"{': ' + e['summary'] if full else ''}" for e in out['events'])
    return f'''These beats and characters were extracted part by part from one long story titled "{title}". Consolidate them into one view of the whole story.
Reply with only JSON: {{"summary":"3-4 sentences","logline":"one sentence","themes":["up to 6"],"major":["ids of the 6-12 beats the plot could not lose"],"characters":[{{"id":"c1","traits":["3-6"],"motivations":["1-3"],"arc":"one sentence"}}]}}
CHARACTERS:
{chars}
EVENTS:
{events}'''


def _apply_consolidation(out: dict, syn: Any) -> None:
    if not isinstance(syn, dict):
        return
    if js_truthy(_get(syn, 'summary')):
        out['summary'] = S(syn['summary'], 1200)
    out['logline'] = S(_get(syn, 'logline'), 280)
    if A(_get(syn, 'themes')):
        out['themes'] = [js_lower(S(t, 30)) for t in syn['themes']][:8]
    # only ids that name a beat count ("E5" and "5" mean e5); if none does, the weights from the parts stay
    ids = {e['id'] for e in out['events']}
    major = set()
    for x in A(_get(syn, 'major')):
        m = re.fullmatch(r'e?([0-9]+)', S(x, 10), re.I | re.A)
        if m and f'e{int(m[1])}' in ids:
            major.add(f'e{int(m[1])}')
    if major:
        for e in out['events']:
            e['weight'] = 'major' if e['id'] in major else 'minor' if e['weight'] == 'major' else e['weight']
    for c in A(_get(syn, 'characters')):
        t = next((x for x in out['chars'] if x['id'] == S(_get(c, 'id'), 10)), None)
        if t is None:
            continue
        if A(_get(c, 'traits')):
            t['traits'] = [js_lower(S(x, 40)) for x in c['traits']][:8]
        if A(_get(c, 'motivations')):
            t['motives'] = [S(x, 140) for x in c['motivations']][:4]
        if js_truthy(_get(c, 'arc')):
            t['arc'] = S(c['arc'], 220)


# ---------------------------------------------------------------- comparison

def ev_list_line(an: dict, e: dict, i: int, ep: str, compact: bool) -> str:
    """One event in a comparison prompt's listing."""
    line = f"{ep}{i + 1} | {js_round(e['pos'])}% | {e['weight']} | {e['fn']} | {e['title']}: {e['summary']}"
    if compact:
        return line
    if e['outcome']:
        line += ' Outcome: ' + e['outcome']
    if e['drivers']:
        names = {c['id']: c['name'] for c in reversed(an['chars'])}
        line += ' Why: ' + '; '.join(f"{js_str(names.get(d['c'], UNDEF))} {d['why']}" for d in e['drivers'])
    return line


def listing(an: dict, ep: str, cp: str, compact: bool = False, frm: int = 0, to: int | None = None) -> str:
    """An analysis's characters and events (events frm..to) as listed in a comparison prompt."""
    to = len(an['events']) if to is None else to
    chars = '\n'.join(
        f"{cp}{i + 1} {c['name']}{' (also ' + ', '.join(c['aliases']) + ')' if c['aliases'] else ''}, {c['role']}; "
        f"traits: {', '.join(c['traits']) or 'n/a'}; wants: {'; '.join(c['motives']) or 'n/a'}"
        for i, c in enumerate(an['chars']))
    events = '\n'.join(ev_list_line(an, e, frm + i, ep, compact) for i, e in enumerate(an['events'][frm:to]))
    return f'''Characters:
{chars}
Events (id | position | weight | function | label: summary):
{events}'''


REL_RULES = '''  rel "same": same story function and essentially the same thing happens, even if setting or wording differ.
  rel "altered": same story function, but the cause, participants, stakes or details change meaningfully.
  rel "inverted": the beat is there but its outcome or meaning is reversed (a death averted, a betrayal turned into loyalty).
  rel "new": no canon counterpart, and canon is null.
  sim is 0-1, how close the two beats are in meaning. note: under 18 words naming what is kept and what changed.
  Map two fic events to one canon event only when the fic splits that beat.'''


def align_prompt(o: dict, f: dict, w: dict | None) -> str:
    """The comparison prompt for a fic {title, an} against the original; w = None for one request covering
    everything, else {compact, from, to, beatsOnly} for a window of the fic's events."""
    oa, fa = o['an'], f['an']
    nf = len(fa['events'])
    frm, to = (w['from'], w['to']) if w else (0, nf)
    win = frm > 0 or to < nf
    rng = f'F{frm + 1}..F{to}'
    compact = bool(w and w.get('compact'))
    brief = f"\nWhole fic in brief: {fa['summary']}" if fa['summary'] else ''
    only = f'\nOnly events {rng} of its {nf} events are listed here; the rest are compared separately.' if win else ''
    head = f'''You compare a fan work with its source ("canon") by story beats, character motivation and ideas, not by wording. A fic may change setting (an AU), point of view or tone and still keep a beat.

CANON: "{o['title']}"
{listing(oa, 'O', 'OC', compact)}

FANFIC: "{f['title']}"{brief}{only}
{listing(fa, 'F', 'FC', compact, frm, to)}
'''
    if w and w.get('beatsOnly'):
        return f'''{head}
Reply with ONLY the beats array, as JSON: {{"beats":[{{"fic":"F{frm + 1}","canon":"O3","rel":"same","sim":0.8,"note":"..."}}]}}
- beats: exactly one entry per fic event {rng}, in order. "canon" is the corresponding canon event id, or null.
{REL_RULES}'''
    judge = ' Judge from the brief of the whole fic as well as the events listed.' if win else ''
    return f'''{head}
Reply with only JSON:
{{"charMap":[{{"canon":"OC1","fic":"FC2"}}],
"beats":[{{"fic":"F{frm + 1}","canon":"O3","rel":"same","sim":0.8,"note":"..."}}],
"omitted":[{{"canon":"O7","note":"..."}}],
"characters":[{{"canon":"OC1","fic":"FC1","status":"faithful","traitSim":0.8,"motiveSim":0.7,"keptTraits":["..."],"lostTraits":["..."],"newTraits":["..."],"note":"..."}}],
"themes":{{"shared":["..."],"dropped":["..."],"added":["..."]}},
"divergence":"...","verdict":"..."}}

How to fill it:
- charMap: pair each fic character with the canon character they are, or whose role they take over (an AU barista can be canon's prince). Leave out characters with no counterpart.
- beats: exactly one entry per fic event {rng}, in order. "canon" is the corresponding canon event id, or null.
{REL_RULES}
- omitted: every canon event no fic event corresponds to, with a note under 15 words on what its absence changes.{judge}
- characters: one entry per canon character (fic null and status "absent" if missing), plus fic-only characters with canon null and status "new". status "faithful" when traits and motivations match, else "changed". traitSim and motiveSim 0-1. note: under 22 words comparing what they want and why.
- divergence: one sentence on where (which beat, roughly how far through) and how the fic first departs from canon.
- verdict: 2-3 sentences on how similar the two stories are in beats and ideas.'''


def llm_align(o: dict, f: dict, ctx: Any) -> dict:
    """Compares a fic {title, an} with the original. When the listings do not fit the engine's context, the fic's
    events are sent in windows: the first request returns everything for its window, the rest only beats. Finished
    windows are kept in ctx.cp."""
    oa, fa = o['an'], f['an']
    nf = len(fa['events'])
    full = align_prompt(o, f, None)
    lim = eng_limits(ctx.eng, full, ctx.num_ctx())

    def ask(prompt: str, schema: dict, s0: int, e0: int, what: str) -> dict:
        # a reply that matches under half of the fic events it was asked about is asked once more (the better reply
        # is kept); one that matches none of them twice stops the comparison (P17)
        def number(b: Any) -> int | None:
            fic = _get(b, 'fic')
            m = re.fullmatch('F([0-9]+)', js_trim(js_str(fic) if js_truthy(fic) else ''), re.I | re.A)
            return int(m[1]) if m and s0 < int(m[1]) <= e0 else None

        best: dict | None = None
        for t in range(2):
            if t:
                ctx.sub('Beat matches came back for only some events; asking again…' if best['got']
                        else 'No usable beat matches came back; asking again…')
            r = llm_json(prompt, ctx, schema)
            obj = r if isinstance(r, dict) else {}
            beats = [b for b in A(obj.get('beats')) if number(b) is not None]   # ids outside the window are dropped
            got = len({number(b) for b in beats})
            if best is None or got > best['got']:
                best = {'got': got, 'r': {**obj, 'beats': beats}}
            if not nf or got * 2 >= e0 - s0:
                return best['r']
        if best['got']:
            return best['r']
        raise LlmError('empty_completion', f'No beat matches came back{what}.')

    title = trunc(o['title'], 30)
    if u16len(full) <= lim['align'] or nf < 2:
        ctx.step(f'Comparing with “{title}”…')
        ctx.prog(0, 1)
        raw = ask(full, SCH['align'], 0, nf, '')
    else:
        base = u16len(align_prompt(o, f, {'compact': True, 'from': 0, 'to': 0})) + 400
        lines = [u16len(ev_list_line(fa, e, i, 'F', True)) + 1 for i, e in enumerate(fa['events'])]
        avail = max(1500, lim['align'] - base)
        wins: list[tuple[int, int]] = []
        start = acc = 0
        for i in range(nf + 1):
            if i == nf or (acc + lines[i] > avail and i > start):
                wins.append((start, i))
                start, acc = i, 0
                if i == nf:
                    break
            acc += lines[i]
        # the windows' bounds are in the key: finished windows are reused only if they match
        key = hash_str(full) + '|' + ','.join(str(w[1]) for w in wins)
        cp = ctx.cp
        if not cp or cp.get('kind') != 'align' or cp.get('key') != key:
            cp = ctx.cp = {'kind': 'align', 'key': key, 'done': []}
        for k, (s0, e0) in enumerate(wins):
            if k < len(cp['done']) and js_truthy(cp['done'][k]):
                continue
            ctx.step(f'Comparing with “{title}”, part {k + 1} of {len(wins)}…')
            ctx.prog(k, len(wins))
            prompt = align_prompt(o, f, {'compact': True, 'from': s0, 'to': e0, 'beatsOnly': k > 0})
            _put(cp['done'], k, ask(prompt, SCH['alignBeats'] if k else SCH['align'], s0, e0,
                                    f' for part {k + 1} of {len(wins)}'))
            ctx.save()
        first = cp['done'][0] if isinstance(cp['done'][0], dict) else {}
        raw = {**first, 'beats': [b for r in cp['done'] for b in A(_get(r, 'beats'))]}
    al = clean_al(raw, oa, fa)
    al['engine'] = ctx.eng
    return al


def clean_al(raw: Any, oa: dict, fa: dict) -> dict:
    """A model's comparison reply as a comparison: one beat per fic event, every unmatched canon event omitted, one
    entry per character on either side."""
    r = raw if isinstance(raw, dict) else {}

    def idx(pfx: str, items: list) -> Any:
        rx = re.compile(pfx + '([0-9]+)', re.I | re.A)

        def find(x: Any) -> str | None:
            m = rx.fullmatch(js_trim('' if x is None or x is UNDEF else js_str(x)))
            if not m:
                return None
            n = int(m[1]) - 1
            return (items[n].get('id') or None) if 0 <= n < len(items) else None
        return find

    o_ev, f_ev, o_ch, f_ch = idx('O', oa['events']), idx('F', fa['events']), idx('OC', oa['chars']), idx('FC', fa['chars'])
    beats: dict[str, dict] = {}
    for b in A(r.get('beats')):
        if not _is_obj(b):
            continue
        fid = f_ev(_get(b, 'fic'))
        if not fid or fid in beats:
            continue
        oid = o_ev(_get(b, 'canon'))
        rel = js_lower(js_str(_or(_get(b, 'rel'), '')))
        if not oid or rel == 'new':
            beats[fid] = {'o': None, 'rel': 'new', 'sim': 0, 'note': S(_get(b, 'note'), 170)}
            continue
        if rel not in ('same', 'altered', 'inverted'):
            rel = 'altered'
        beats[fid] = {'o': oid, 'rel': rel, 'sim': clamp(_num0(_get(b, 'sim')), 0, 1), 'note': S(_get(b, 'note'), 170)}
    for e in fa['events']:
        beats.setdefault(e['id'], {'o': None, 'rel': 'new', 'sim': 0, 'note': ''})
    used = {b['o'] for b in beats.values() if b['o']}
    omitted: dict[str, str] = {}
    for m in A(r.get('omitted')):
        oid = o_ev(_get(m, 'canon')) if js_truthy(m) else None
        if oid and oid not in used:
            omitted[oid] = S(_get(m, 'note'), 170)
    for e in oa['events']:
        if e['id'] not in used and e['id'] not in omitted:
            omitted[e['id']] = ''

    def strs(v: Any) -> list[str]:
        return [x for x in (js_lower(S(x, 40)) for x in A(v)) if x][:8]

    chars: list[dict] = []
    seen_o: set[str] = set()
    seen_f: set[str] = set()
    for c in A(r.get('characters')):
        if not _is_obj(c):
            continue
        oid, fid = o_ch(_get(c, 'canon')), f_ch(_get(c, 'fic'))
        if (not oid and not fid) or (oid and oid in seen_o) or (not oid and fid in seen_f):
            continue
        status = js_lower(js_str(_or(_get(c, 'status'), '')))
        if not oid:
            status = 'new'
        elif not fid:
            status = 'absent'
        elif status not in ('faithful', 'changed'):
            status = 'changed'
        both = oid and fid
        chars.append({'o': oid, 'f': fid, 'status': status,
                      'traitSim': clamp(_num0(_get(c, 'traitSim')), 0, 1) if both else 0,
                      'motiveSim': clamp(_num0(_get(c, 'motiveSim')), 0, 1) if both else 0,
                      'kept': strs(_get(c, 'keptTraits')), 'lost': strs(_get(c, 'lostTraits')),
                      'added': strs(_get(c, 'newTraits')), 'note': S(_get(c, 'note'), 200)})
        if oid:
            seen_o.add(oid)
        if fid:
            seen_f.add(fid)
    for c in oa['chars']:
        if c['id'] not in seen_o:
            chars.append({'o': c['id'], 'f': None, 'status': 'absent', 'traitSim': 0, 'motiveSim': 0, 'kept': [],
                          'lost': list(c['traits']), 'added': [], 'note': ''})
    for c in fa['chars']:
        if c['id'] not in seen_f:
            chars.append({'o': None, 'f': c['id'], 'status': 'new', 'traitSim': 0, 'motiveSim': 0, 'kept': [],
                          'lost': [], 'added': list(c['traits']), 'note': ''})
    char_map: dict[str, str] = {}
    for m in A(r.get('charMap')):
        oid = o_ch(_get(m, 'canon')) if js_truthy(m) else None
        fid = f_ch(_get(m, 'fic')) if js_truthy(m) else None
        if oid and fid:
            char_map[fid] = oid
    for c in chars:
        if c['o'] and c['f']:
            char_map[c['f']] = c['o']
    th = r.get('themes') if _is_obj(r.get('themes')) else {}

    def tl(v: Any) -> list[str]:
        return [x for x in (js_lower(S(x, 30)) for x in A(v)) if x][:8]

    return {'beats': js_key_order(beats), 'omitted': js_key_order(omitted), 'chars': chars,
            'charMap': js_key_order(char_map),
            'themes': {'shared': tl(_get(th, 'shared')), 'dropped': tl(_get(th, 'dropped')), 'added': tl(_get(th, 'added'))},
            'divergence': S(r.get('divergence'), 320), 'verdict': S(r.get('verdict'), 700), 'engine': 'claude'}
