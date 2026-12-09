"""The quick offline engine: a story text to an analysis (quick_extract), two analyses to a comparison (quick_align).

A port of the page's quickExtract/quickAlign that gives the same output as the JavaScript for the same input. Both
work on "JS strings" (UTF-16 code units, jscompat.to_js) so that lengths, positions, slices and regexes count as in
JavaScript, and keep the JavaScript's sort orders, left-fold sums, operation order and Math.log (fdlibm). Regexes are
ASCII (JavaScript without the u flag) and use the JavaScript whitespace set.
"""
from __future__ import annotations

import math
import re
from typing import Any

from .jscompat import JS_WS, UNDEF, clamp, from_js, js_log, js_lower, js_min, js_round, js_split_ws, js_str, \
    js_trim, js_truthy, to_js, trunc

STOPW = frozenset(
    'a an the and or but if then so of to in on at by for from with without into onto over under about after before '
    'during while as is are was were be been being am do does did done have has had having not no nor this that these '
    'those there here it its he him his she her hers they them their theirs we us our you your i me my mine who whom '
    'whose which what when where why how all any both each few more most other some such only own same than too very '
    'can will just should would could may might must shall also up down out off again once one two three back away '
    'even still yet ever never always now later soon thus though although because until unless upon within across '
    'through toward towards against among between around himself herself themselves itself myself yourself something '
    'nothing anything everything someone anyone everyone else another enough much many get gets got make makes made '
    'take takes took come comes came go goes went going say says said tell tells told know knows knew see sees saw '
    'look looks looked seem seems seemed way time day night thing things man woman people first last next new old '
    'little big great good bad'.split(' '))

_POSS = re.compile("[\u2019']s\\Z")
_NON_AZ = re.compile('[^a-z]')
_SUF_LONG = re.compile('(ingly|edly|ing|ed|ly|ies|es|s)\\Z')
_SUF_S = re.compile('s\\Z')


def stem(w: str) -> str:
    """The page's crude suffix stripper: lower case, no possessive, letters a-z only, one suffix removed."""
    w = _NON_AZ.sub('', _POSS.sub('', w.lower(), count=1))
    if len(w) > 5:
        return _SUF_LONG.sub('', w, count=1)
    if len(w) > 3:
        return _SUF_S.sub('', w, count=1)
    return w


# Concept groups; later groups overwrite earlier ones in SYN ('war' ends up in 'feud').
SYNG = {
    'kill': 'kill kills killed killing murder murders murdered slay slays slew slain stab stabs stabbed assassinate execute executed',
    'die': 'die dies died dying dead death deaths perish perished suicide',
    'live': 'live lives survive survives survived alive wake wakes woke awake awakens spared',
    'love': 'love loves loved lover lovers romance romantic kiss kisses kissed beloved adore passion crush dating date',
    'marry': 'marry marries married marriage wed wedding weds engaged engagement betrothed propose proposal husband wife match',
    'fight': 'fight fights fought duel duels battle battles brawl brawls attack attacks clash war skirmish combat',
    'escape': 'escape escapes escaped flee flees fled run ran exile exiled banish banished banishment flight',
    'betray': 'betray betrays betrayed betrayal deceive deceived deceit trick tricked lie lied backstab',
    'discover': 'discover discovers discovered learn learns learned realise realises realize realizes find finds found reveal reveals revealed uncover',
    'meet': 'meet meets met encounter encounters introduced',
    'sleep': 'potion sleep sleeping drug drugged draught coma faked fake',
    'reconcile': 'reconcile reconciles reconciled peace truce forgive forgives forgave unite united merge merger together',
    'plan': 'plan plans planned scheme schemes plot plots strategy',
    'family': 'family families father mother parent parents dad mom mum daughter son cousin brother sister',
    'feud': 'feud feuding rival rivals rivalry enmity hatred hate hates grudge enemy enemies war',
    'news': 'letter letters message messages text note news word video',
    'party': 'feast party ball dance celebration gala opening festival',
    'grief': 'grief mourn mourned mourning grieve grieves funeral tomb vault buried bury grave',
    'rescue': 'rescue rescues rescued save saves saved',
    'power': 'power throne crown king queen rule ruler prince princess',
    'secret': 'secret secretly hidden hide hides conceal',
    'confess': 'confess confesses confession declare declares admit admits speech',
}
SYN = {stem(w): k for k, ws in SYNG.items() for w in ws.split(' ')}
CUEW = {'kill': 3, 'die': 3, 'marry': 2.5, 'betray': 3, 'discover': 2, 'fight': 2.5, 'escape': 2.5, 'meet': 1.6,
        'love': 2, 'sleep': 1.6, 'reconcile': 2.5, 'plan': 1.2, 'rescue': 2.5, 'secret': 1, 'grief': 1.6, 'power': .8,
        'party': 1, 'confess': 1.6, 'live': 1.6, 'news': 1}
TRAITW = frozenset(
    'brave bold cowardly cruel kind gentle loyal disloyal jealous proud humble ambitious impulsive reckless rash '
    'cautious careful clever cunning wise foolish naive innocent honest dishonest deceitful loving passionate romantic '
    'cold warm angry hot-headed calm stubborn determined desperate devoted selfish selfless generous greedy lonely shy '
    'confident arrogant vain witty funny sarcastic bitter vengeful forgiving hopeful fearful anxious ruthless charming '
    'manipulative mysterious secretive protective obedient rebellious defiant independent curious stoic patient '
    'restless grieving optimistic idealistic practical pragmatic violent peaceful noble corrupt wicked evil resourceful '
    'talented faithful hesitant decisive fierce timid lovesick polite petty earnest weary furious relieved '
    'desperate'.split(' '))
CAPSTOP = frozenset(
    'The A An And But Or If When Then He She They It His Her Their We You I In On At As Of For To From With By After '
    'Before While This That These Those There Here What Who Why How Yes No Oh Not So Now Later Meanwhile Still Even '
    'Once Each Every All Some Both Its Our My Your Despite Though Although Because Instead Finally Soon Back Only Just '
    'Also Chapter Part Book Act Scene Prologue Epilogue One Two Three First Second Third Next Last Monday Tuesday '
    'Wednesday Thursday Friday Saturday Sunday January February March April May June July August September October '
    'November December God Everything Nothing Afterwards Desperate Enraged Furious Believing Shamed Later Everyone '
    'Years'.split(' '))
TITLEW = frozenset('lord lady sir friar count countess prince princess king queen mr mrs ms miss dr doctor captain '
                   'father mother master mistress madam professor general saint st duke duchess'.split(' '))
THEME_KEYS = ('love', 'die', 'kill', 'feud', 'family', 'betray', 'escape', 'power', 'secret', 'grief', 'reconcile',
              'marry')
TNAME = {'die': 'death', 'kill': 'violence', 'marry': 'marriage', 'betray': 'betrayal', 'escape': 'escape',
         'reconcile': 'reconciliation'}
QUICK_ARC = 'Not assessed by quick analysis.'

# SYN is a plain JavaScript object, so SYN['constructor'] is the Object function: a word stemming to 'constructor'
# becomes a concept whose name is that function's text.
_OBJECT_FN = 'function Object() { [native code] }'
# Raw words that name Object.prototype members: in mot() their weight becomes NaN (see _motive_vec).
_PROTO = frozenset({'constructor', 'hasOwnProperty', 'isPrototypeOf', 'propertyIsEnumerable', 'toString',
                    'toLocaleString', 'valueOf'})


def _syn(st: str) -> str | None:
    if st in SYN:
        return SYN[st]
    return _OBJECT_FN if st == 'constructor' else None


_WS = '[' + JS_WS + ']'
_SENT = re.compile('[^.!?\\n]+(?:[.!?]+["\'\u201d\u2019)]*|\\n|\\Z)')
_NAME = re.compile(f"\\b([A-Z][a-zA-Z\u2019'\\-]+(?:{_WS}+(?:of{_WS}+|de{_WS}+|van{_WS}+|von{_WS}+)?"
                   f"[A-Z][a-zA-Z\u2019'\\-]+)*)", re.ASCII)
_AT_START = re.compile('[' + JS_WS + '"\u201c\u2018\'(\u2014-]*\\Z')
_PLACE = re.compile(f'\\b(in|into|from|to|at|across|toward|reach(?:es)?|leaves?){_WS}+(?:the{_WS}+)?\\Z',
                    re.IGNORECASE | re.ASCII)
_MOT = re.compile('\\b(wants?|wanted|wishes|wished|hopes?|hoped|hoping|seeks?|sought|desires?|desired|longs?|longed|'
                  'yearns?|yearned|plans?|planned|vows?|vowed|swears?|swore|tries|tried|trying|decides?|decided|'
                  'resolves?|resolved|intends?|intended|needs?|needed|determined|promises?|promised|refuses?|refused)'
                  f'{_WS}+((?:to|for|that){_WS}+[^.;:!?,]{{3,80}})', re.IGNORECASE | re.ASCII)
_LOW_WORD = re.compile("[a-z\u2019'-]+")
_CUE = re.compile('\\b(suddenly|finally|eventually|instead|but|however|at last|in the end)\\b', re.ASCII)
_TITLE_LEAD = re.compile('^[' + JS_WS + '"\u201c\u2018\'(]+')
_TITLE_CONN = re.compile('^(then|later|meanwhile|afterwards|finally|eventually|soon|however|but|and|so|that night|'
                         f'the next day|in the end|at last)[,{JS_WS}]+', re.IGNORECASE | re.ASCII)
_TITLE_TAIL = re.compile('[,;:.!?"\u201d\u2019]+\\Z')
_ANY_WORD = re.compile("[A-Za-z\u2019'-]+")
_NEG = re.compile('\\b(not|never|no longer|instead|avert\\w*|prevent\\w*|stops?|stopped|spares?|spared|survives?|'
                  'survived|alive|in time|rather than|refuses? to|lowers?)\\b', re.IGNORECASE | re.ASCII)
_LETTERS = re.compile('[a-z]+', re.IGNORECASE | re.ASCII)


def sentences_of(text: str) -> list[dict]:
    """Sentences of a JS string: [{t: trimmed text, i: midpoint of the match in code units}], texts of 3+ units."""
    out = []
    for m in _SENT.finditer(text):
        t = js_trim(m.group())
        if len(t) > 2:
            out.append({'t': t, 'i': m.start() + (m.end() - m.start()) / 2})
    return out


def find_names(sents: list[dict]) -> list[dict]:
    """Up to 10 named entities [{name, names, n, top}] from capitalised phrases, most mentioned first."""
    cnt: dict[str, int] = {}
    mid: dict[str, int] = {}
    place: dict[str, int] = {}
    for s in sents:
        st = s['t']
        for m in _NAME.finditer(st):
            toks = js_split_ws(_POSS.sub('', m.group(1), count=1))
            pre = st[:m.start()]
            at_start = _AT_START.match(pre) is not None
            while toks and toks[0] in CAPSTOP:
                toks.pop(0)
            if not toks:
                continue
            ph = ' '.join(toks)
            if len(ph) < 2 or ph.lower() in STOPW:
                continue
            cnt[ph] = cnt.get(ph, 0) + 1
            if not at_start or len(toks) > 1:
                mid[ph] = mid.get(ph, 0) + 1
            if _PLACE.search(pre):
                place[ph] = place.get(ph, 0) + 1
    cands = [p for p in cnt if cnt[p] >= 2 and mid.get(p, 0) >= 1 and place.get(p, 0) / cnt[p] < .6]
    # the JavaScript filter tests against the list before filtering, so 'Capulets' goes when 'Capulet' is a candidate
    cands = [p for p in cands if not (p.endswith('s') and p[:-1] in cands)]
    ents: list[dict] = []
    for p in sorted(cands, key=lambda p: (-len(p.split(' ')), -cnt[p])):
        core = [t for t in p.split(' ') if t.lower() not in TITLEW]
        host = next((e for e in ents if any(t in core for n in e['names'] for t in n.split(' '))), None)
        if host:
            host['names'].append(p)
            host['n'] += cnt[p]
            if cnt[p] > host['top']:
                host['top'] = cnt[p]
                host['name'] = p
        else:
            ents.append({'name': p, 'names': [p], 'n': cnt[p], 'top': cnt[p]})
    return sorted(ents, key=lambda e: -e['n'])[:10]


def _fn_at(p: float) -> str:
    if p < 10:
        return 'setup'
    if p < 22:
        return 'inciting incident'
    if p < 48:
        return 'rising action'
    if p < 58:
        return 'midpoint'
    if p < 78:
        return 'crisis'
    return 'climax' if p < 92 else 'resolution'


def _mk_title(t: str) -> str:
    s = _TITLE_CONN.sub('', _TITLE_LEAD.sub('', t, count=1), count=1)
    w = js_split_ws(s)
    out = _TITLE_TAIL.sub('', ' '.join(w[:6]), count=1)
    return out[:1].upper() + out[1:] + ('\u2026' if len(w) > 6 else '')


def _trunc(s: str, n: int) -> str:
    # jscompat.trunc returns a normal string; inside the engine every string stays a JS string
    return to_js(trunc(s, n))


def _tpl(e: dict, k: str) -> str:
    """`${e[k]}` in a template literal (a missing key prints 'undefined')."""
    return js_str(e.get(k, UNDEF))


def _from_js_deep(v: Any) -> Any:
    if isinstance(v, str):
        return from_js(v)
    if isinstance(v, list):
        return [_from_js_deep(x) for x in v]
    if isinstance(v, dict):
        return {from_js(k): _from_js_deep(x) for k, x in v.items()}
    return v


def _to_js_deep(v: Any) -> Any:
    if isinstance(v, str):
        return to_js(v)
    if isinstance(v, list):
        return [_to_js_deep(x) for x in v]
    if isinstance(v, dict):
        return {to_js(k): _to_js_deep(x) for k, x in v.items()}
    return v


def quick_extract(text: str) -> dict:
    """A story text to an analysis {summary, logline, themes, chars, events}, as the page's quickExtract."""
    return _from_js_deep(_extract(to_js(js_str(text) if js_truthy(text) else '')))


def _extract(text: str) -> dict:
    clean = js_trim(text.replace('\r', ''))
    size = max(1, len(clean))
    sents = sentences_of(clean)
    ents = find_names(sents)
    chars = [{'id': 'c' + str(i + 1), 'name': e['name'], 'aliases': [n for n in e['names'] if n != e['name']],
              'role': 'protagonist' if i == 0 else 'deuteragonist' if i == 1 else 'supporting',
              'traits': [], 'motives': [], 'arc': ''} for i, e in enumerate(ents)]
    name_res = [re.compile('\\b(' + '|'.join(re.escape(n) for n in [c['name'], *c['aliases']]) + ')\\b', re.ASCII)
                for c in chars]
    trait_count: list[dict[str, int]] = [{} for _ in chars]
    last_char = None
    scored = []
    for si, s in enumerate(sents):
        st = s['t']
        mentions = [(ci, m.start()) for ci, rx in enumerate(name_res) for m in rx.finditer(st)]
        mentions.sort(key=lambda x: x[1])
        score = 0
        seen = set()
        for w in _LOW_WORD.findall(st.lower()):
            k = _syn(stem(w))
            if k and k not in seen:
                seen.add(k)
                score += CUEW.get(k, 0)
            if w in TRAITW and mentions:
                tc = trait_count[mentions[0][0]]
                tc[w] = tc.get(w, 0) + 1
        if _CUE.search(st.lower()):
            score += .6
        cs = list(dict.fromkeys(chars[ci]['id'] for ci, _ in mentions))
        score += js_min(3, len(cs) * .8)
        for m in _MOT.finditer(st):
            who = None
            for x in mentions:
                if x[1] < m.start():
                    who = x
            c = chars[who[0]] if who else last_char
            if c:
                phr = _trunc(js_trim(m.group(2)), 80)
                if len(c['motives']) < 3 and phr not in c['motives']:
                    c['motives'].append(phr)
        if mentions:
            last_char = chars[mentions[-1][0]]
        scored.append({'s': s, 'si': si, 'score': score, 'cs': cs})
    for c, tc in zip(chars, trait_count, strict=True):
        c['traits'] = [w for w, _ in sorted(tc.items(), key=lambda kv: -kv[1])][:5]
        c['arc'] = QUICK_ARC
    ns = len(sents)
    n = clamp(js_round(ns * (.55 if ns < 40 else .2)), min(5, ns), 24)
    picks = []
    for b in range(n):
        lo = b / n * size
        hi = (b + 1) / n * size
        in_bin = [x for x in scored if lo <= x['s']['i'] < hi and x['score'] > .4]
        if in_bin:
            picks.append(sorted(in_bin, key=lambda x: -x['score'])[0])
    uniq = list({p['si']: p for p in picks}.values())
    top_scores = sorted((p['score'] for p in uniq), reverse=True)
    ci = max(0, math.ceil(len(uniq) * .4) - 1)
    cut = (top_scores[ci] if ci < len(top_scores) else 0) or 0
    low_cut = top_scores[len(top_scores) - len(uniq) // 3] if len(uniq) >= 9 else -math.inf
    events = []
    for i, p in enumerate(sorted(uniq, key=lambda p: p['s']['i'])):
        pos = js_round(p['s']['i'] / size * 1000) / 10
        weight = 'major' if p['score'] >= cut and p['score'] >= 2 else 'detail' if p['score'] <= low_cut else 'minor'
        events.append({'id': 'e' + str(i + 1), 'pos': pos, 'title': _mk_title(p['s']['t']),
                       'summary': _trunc(p['s']['t'], 240), 'weight': weight, 'fn': _fn_at(pos), 'chars': p['cs'],
                       'drivers': [], 'outcome': ''})
    theme_count: dict[str, int] = {}
    for w in _LOW_WORD.findall(clean.lower()):
        k = _syn(stem(w))
        if k in THEME_KEYS:
            theme_count[k] = theme_count.get(k, 0) + 1
    themes = [TNAME.get(k, k) for k, _ in sorted(theme_count.items(), key=lambda kv: -kv[1])[:5]]
    top = sorted(sorted(scored, key=lambda x: -x['score'])[:3], key=lambda x: x['si'])
    return {'summary': _trunc(' '.join(x['s']['t'] for x in top), 500),
            'logline': _trunc(sents[0]['t'] if sents else '', 200), 'themes': themes, 'chars': chars, 'events': events}


def quick_align(oa: dict, fa: dict) -> dict:
    """Two analyses (canon, fanfic) to a comparison {beats, omitted, chars, charMap, themes, divergence, verdict,
    engine}, as the page's quickAlign. A motive similarity that JavaScript computes as NaN is None (JSON null)."""
    return _from_js_deep(_align(_to_js_deep(oa), _to_js_deep(fa)))


def _join(xs: list) -> str:
    # Array.join: a missing character name prints as ''
    return ', '.join(x or '' for x in xs)


_POISON = object()   # a vector entry JavaScript turns into a string (a member of Object.prototype plus NaN)


def _align(oa: dict, fa: dict) -> dict:
    def norm(n: str) -> list[str]:
        return [t for t in js_split_ws(js_lower(n)) if t not in TITLEW and t != 'the']

    char_map: dict[str, str] = {}
    for fc in fa['chars']:
        ft = {t for n in [fc['name'], *fc['aliases']] for t in norm(n)}
        hit = next((oc for oc in oa['chars'] if any(t in ft for n in [oc['name'], *oc['aliases']] for t in norm(n))),
                   None)
        if hit and hit['id'] not in char_map.values():
            char_map[fc['id']] = hit['id']
    surf: dict[str, str] = {}

    def toks(e: dict, side: str) -> list[str]:
        out = []
        outcome = js_str(e.get('outcome')) if js_truthy(e.get('outcome')) else ''
        for w in _ANY_WORD.findall(f"{_tpl(e, 'title')} {_tpl(e, 'summary')} {outcome}"):
            lw = w.lower()
            if lw in STOPW or len(lw) < 3:
                continue
            st = stem(lw)
            sy = _syn(st)
            k = '#' + sy if sy else st
            surf[k] = surf.get(k) or sy or lw
            out.append(k)
        for c in e.get('chars') or []:
            k = '@' + (c if side == 'o' else (char_map.get(c) or 'f' + c))
            out.append(k)
            ch = next((x for x in (oa if side == 'o' else fa)['chars'] if x['id'] == c), None)
            surf[k] = surf.get(k) or (ch['name'] if ch else c)
        return out

    o_toks = [toks(e, 'o') for e in oa['events']]
    f_toks = [toks(e, 'f') for e in fa['events']]
    df: dict[str, int] = {}
    for t in o_toks + f_toks:
        for k in dict.fromkeys(t):
            df[k] = df.get(k, 0) + 1
    n_docs = len(o_toks) + len(f_toks)

    def weight(k: str) -> float:
        return (1.6 if k[:1] == '#' else 1.3 if k[:1] == '@' else 1) * js_log(1 + n_docs / (df.get(k) or 1))

    def vec(t: list[str]) -> dict:
        v: dict = {}
        for k in t:
            v[k] = (v.get(k) or 0) + weight(k)
        return v

    def norm2(v: dict) -> float:
        if any(x is _POISON for x in v.values()):
            return 1                       # Math.sqrt(NaN) || 1
        a = 0
        for x in v.values():
            a = a + x * x
        return math.sqrt(a) or 1

    def cos(a: dict, b: dict) -> float:
        s = 0
        for k in a:
            if a[k] is _POISON:
                return math.nan            # b[k] is truthy (its own entry or an inherited member): the product is NaN
            if b.get(k):
                s += a[k] * b[k]
        return s / norm2(a) / norm2(b)

    o_vecs = [vec(t) for t in o_toks]
    f_vecs = [vec(t) for t in f_toks]
    pairs = []
    for i, fe in enumerate(fa['events']):
        for j, oe in enumerate(oa['events']):
            sim = cos(f_vecs[i], o_vecs[j])
            comb = .82 * sim + .18 * (1 - abs(fe['pos'] - oe['pos']) / 100)
            if sim >= .12 and comb >= .22:
                pairs.append((i, j, sim, comb))
    pairs.sort(key=lambda p: -p[3])
    f_used: set[int] = set()
    o_used: set[int] = set()
    beats: dict[str, dict] = {}
    for i, j, sim, _ in pairs:
        if i in f_used or j in o_used:
            continue
        f_used.add(i)
        o_used.add(j)
        fe, oe = fa['events'][i], oa['events'][j]
        fti, otj = f_toks[i], o_toks[j]
        shared = [surf[k] for k in sorted(dict.fromkeys(k for k in fti if k in otj), key=lambda k: df.get(k) or 0)[:3]]
        only_o = [surf[k] for k in list(dict.fromkeys(k for k in otj if k not in fti))[:2]]
        only_f = [surf[k] for k in list(dict.fromkeys(k for k in fti if k not in otj))[:2]]
        fx = f"{_tpl(fe, 'title')} {_tpl(fe, 'summary')}"
        ox = f"{_tpl(oe, 'title')} {_tpl(oe, 'summary')}"
        lethal = '#die' in otj or '#kill' in otj
        rel = 'same' if sim >= .4 else 'altered'
        if lethal and ((_NEG.search(fx) and not _NEG.search(ox)) or '#live' in fti):
            rel = 'inverted'
        note = ('Shares ' + (_join(shared) or 'little wording') + ('; canon has ' + _join(only_o) if only_o else '')
                + ('; fic has ' + _join(only_f) if only_f else '') + '.')
        beats[fe['id']] = {'o': oe['id'], 'rel': rel, 'sim': js_round(sim * 100) / 100, 'note': _trunc(note, 160)}
    for e in fa['events']:
        if e['id'] not in beats:
            beats[e['id']] = {'o': None, 'rel': 'new', 'sim': 0, 'note': ''}
    matched = {b['o'] for b in beats.values()}
    omitted = {e['id']: '' for e in oa['events'] if e['id'] not in matched}

    def stems(a: list[str]) -> set[str]:
        return {stem(x) for x in a}

    def jac(a: list[str], b: list[str]) -> float:
        sa, sb = stems(a), stems(b)
        if not sa and not sb:
            return .5
        i = len(sa & sb)
        return i / ((len(sa) + len(sb) - i) or 1)

    def motive_vec(a: list[str]) -> dict:
        # Raw words that name an Object.prototype member make the JavaScript weight NaN and the entry a string.
        v: dict = {}
        for k in _LETTERS.findall(' '.join(a)):
            v[k] = _POISON if k in _PROTO else (v.get(k) or 0) + weight(k)
        return v

    def mot(a: list[str], b: list[str]) -> float:
        if not a and not b:
            return .5
        return js_min(1, cos(motive_vec(a), motive_vec(b)) * 1.4)

    def round2(x: float) -> float | None:
        return None if x != x else js_round(x * 100) / 100

    chars = []
    for oc in oa['chars']:
        fid = next((k for k, v in char_map.items() if v == oc['id']), None)
        fc = next((c for c in fa['chars'] if c['id'] == fid), None)
        if not fc:
            chars.append({'o': oc['id'], 'f': None, 'status': 'absent', 'traitSim': 0, 'motiveSim': 0, 'kept': [],
                          'lost': list(oc['traits']), 'added': [], 'note': ''})
            continue
        ts, ms = jac(oc['traits'], fc['traits']), mot(oc['motives'], fc['motives'])
        f_stems, o_stems = stems(fc['traits']), stems(oc['traits'])
        chars.append({'o': oc['id'], 'f': fc['id'], 'status': 'faithful' if (ts + ms) / 2 >= .55 else 'changed',
                      'traitSim': round2(ts), 'motiveSim': round2(ms),
                      'kept': [t for t in oc['traits'] if stem(t) in f_stems],
                      'lost': [t for t in oc['traits'] if stem(t) not in f_stems],
                      'added': [t for t in fc['traits'] if stem(t) not in o_stems], 'note': ''})
    for fc in fa['chars']:
        if not char_map.get(fc['id']):
            chars.append({'o': None, 'f': fc['id'], 'status': 'new', 'traitSim': 0, 'motiveSim': 0, 'kept': [],
                          'lost': [], 'added': list(fc['traits']), 'note': ''})
    o_themes, f_themes = set(oa['themes']), set(fa['themes'])
    return {'beats': beats, 'omitted': omitted, 'chars': chars, 'charMap': char_map,
            'themes': {'shared': [t for t in oa['themes'] if t in f_themes],
                       'dropped': [t for t in oa['themes'] if t not in f_themes],
                       'added': [t for t in fa['themes'] if t not in o_themes]},
            'divergence': '', 'verdict': '', 'engine': 'quick'}
