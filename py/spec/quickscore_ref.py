"""Reference Python port of the quick offline engine and scoring (index.html lines 1605-1809).

Written while writing quickscore.md to check the spec; verified against the JavaScript running in Node 22
(see quickscore.md, "Verification"). Not the production module: the port may restructure it, but must keep
the behaviour. All text is handled as "JS strings" (UTF-16 code units, see to_js/from_js) so that lengths,
indices, slices and regexes behave exactly as in JavaScript.
"""
import math
import re
import struct

# ---------------------------------------------------------------- JS emulation helpers

# JavaScript's \s, String.prototype.trim and split(/\s+/) whitespace set (WhiteSpace + LineTerminator).
# Python's \s / str.isspace() differ: they add \x1c-\x1f and \x85 and lack \ufeff.
WS = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_WS_CHARS = '\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b)) + '\u2028\u2029\u202f\u205f\u3000\ufeff'
_WS_SPLIT = re.compile('[' + WS + ']+')


def to_js(s):
    """Python str -> str of UTF-16 code units (astral characters become two surrogate code points)."""
    if s is None:
        return ''
    out = []
    for ch in s:
        o = ord(ch)
        if o < 0x10000:
            out.append(ch)
        else:
            o -= 0x10000
            out.append(chr(0xD800 + (o >> 10)))
            out.append(chr(0xDC00 + (o & 0x3FF)))
    return ''.join(out)


def from_js(s):
    """Inverse of to_js: valid surrogate pairs are joined again; lone surrogates stay (as JS keeps them)."""
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')


def js_lower(s):
    """String.prototype.toLowerCase on a JS string: lower-cases astral letters too (Python's lower() cannot see them
    once they are split into surrogates). Only matters where the lowered text is compared, not just scanned for [a-z]."""
    return to_js(from_js(s).lower())


def js_trim(s):
    return s.strip(_WS_CHARS)


def js_trim_end(s):
    return s.rstrip(_WS_CHARS)


def js_split_ws(s):
    return _WS_SPLIT.split(s)


def js_round(x):
    """Math.round: halves go up (towards +Infinity); NaN/Infinity pass through."""
    if x != x or x in (math.inf, -math.inf):
        return x
    r = math.floor(x)
    if x - r >= 0.5:
        r += 1
    return r


def js_min(*xs):
    for x in xs:
        if x != x:
            return math.nan
    return min(xs)


def js_max(*xs):
    for x in xs:
        if x != x:
            return math.nan
    return max(xs)


def clamp(v, a, b):
    return js_max(a, js_min(b, v))


def trunc(s, n):
    """helpers line 470: s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s  (s is a JS string)."""
    s = '' if s is None else s
    return js_trim_end(s[:n - 1]) + '\u2026' if len(s) > n else s


# fdlibm __ieee754_log, which V8 (and SpiderMonkey) use for Math.log. Python's math.log (C libm) differs in the
# last bit for about 8% of the arguments this code produces, e.g. Math.log(3) = 1.0986122886681096 but
# math.log(3) = 1.0986122886681098.
_ln2_hi = 6.93147180369123816490e-01
_ln2_lo = 1.90821492927058770002e-10
_two54 = 1.80143985094819840000e+16
_Lg1 = 6.666666666666735130e-01
_Lg2 = 3.999999999940941908e-01
_Lg3 = 2.857142874366239149e-01
_Lg4 = 2.222219843214978396e-01
_Lg5 = 1.818357216161805012e-01
_Lg6 = 1.531383769920937332e-01
_Lg7 = 1.479819860511658591e-01


def _words(x):
    b = struct.unpack('<Q', struct.pack('<d', x))[0]
    hi = (b >> 32) & 0xffffffff
    if hi >= 0x80000000:
        hi -= 0x100000000
    return hi, b & 0xffffffff


def _set_hi(x, hi):
    b = struct.unpack('<Q', struct.pack('<d', x))[0]
    b = ((hi & 0xffffffff) << 32) | (b & 0xffffffff)
    return struct.unpack('<d', struct.pack('<Q', b))[0]


def js_log(x):
    x = float(x)
    hx, lx = _words(x)
    k = 0
    if hx < 0x00100000:
        if ((hx & 0x7fffffff) | lx) == 0:
            return -math.inf
        if hx < 0:
            return math.nan
        k -= 54
        x *= _two54
        hx, _ = _words(x)
    if hx >= 0x7ff00000:
        return x + x
    k += (hx >> 20) - 1023
    hx &= 0x000fffff
    i = (hx + 0x95f64) & 0x100000
    x = _set_hi(x, hx | (i ^ 0x3ff00000))
    k += (i >> 20)
    f = x - 1.0
    if (0x000fffff & (2 + hx)) < 3:
        if f == 0.0:
            if k == 0:
                return 0.0
            dk = float(k)
            return dk * _ln2_hi + dk * _ln2_lo
        R = f * f * (0.5 - 0.33333333333333333 * f)
        if k == 0:
            return f - R
        dk = float(k)
        return dk * _ln2_hi - ((R - dk * _ln2_lo) - f)
    s = f / (2.0 + f)
    dk = float(k)
    z = s * s
    i = hx - 0x6147a
    w = z * z
    j = 0x6b851 - hx
    t1 = w * (_Lg2 + w * (_Lg4 + w * _Lg6))
    t2 = z * (_Lg1 + w * (_Lg3 + w * (_Lg5 + w * _Lg7)))
    i |= j
    R = t2 + t1
    if i > 0:
        hfsq = 0.5 * f * f
        if k == 0:
            return f - (hfsq - s * (hfsq + R))
        return dk * _ln2_hi - ((hfsq - (s * (hfsq + R) + dk * _ln2_lo)) - f)
    if k == 0:
        return f - s * (f - R)
    return dk * _ln2_hi - ((s * (f - R) - dk * _ln2_lo) - f)


# ---------------------------------------------------------------- constants (index.html 1606-1624)

STOPW = set('a an the and or but if then so of to in on at by for from with without into onto over under about after before during while as is are was were be been being am do does did done have has had having not no nor this that these those there here it its he him his she her hers they them their theirs we us our you your i me my mine who whom whose which what when where why how all any both each few more most other some such only own same than too very can will just should would could may might must shall also up down out off again once one two three back away even still yet ever never always now later soon thus though although because until unless upon within across through toward towards against among between around himself herself themselves itself myself yourself something nothing anything everything someone anyone everyone else another enough much many get gets got make makes made take takes took come comes came go goes went going say says said tell tells told know knows knew see sees saw look looks looked seem seems seemed way time day night thing things man woman people first last next new old little big great good bad'.split(' '))

_POSS = re.compile("[\u2019']s\\Z")
_NONAZ = re.compile('[^a-z]')
_SUF_LONG = re.compile('(ingly|edly|ing|ed|ly|ies|es|s)\\Z')
_SUF_S = re.compile('s\\Z')


def stem(w):
    w = _NONAZ.sub('', _POSS.sub('', w.lower(), count=1))
    if len(w) > 5:
        w = _SUF_LONG.sub('', w, count=1)
    elif len(w) > 3:
        w = _SUF_S.sub('', w, count=1)
    return w


SYNG = {  # insertion order matters: later groups overwrite earlier ones in SYN
    'kill': 'kill kills killed killing murder murders murdered slay slays slew slain stab stabs stabbed assassinate execute executed', 'die': 'die dies died dying dead death deaths perish perished suicide',
    'live': 'live lives survive survives survived alive wake wakes woke awake awakens spared', 'love': 'love loves loved lover lovers romance romantic kiss kisses kissed beloved adore passion crush dating date',
    'marry': 'marry marries married marriage wed wedding weds engaged engagement betrothed propose proposal husband wife match', 'fight': 'fight fights fought duel duels battle battles brawl brawls attack attacks clash war skirmish combat',
    'escape': 'escape escapes escaped flee flees fled run ran exile exiled banish banished banishment flight', 'betray': 'betray betrays betrayed betrayal deceive deceived deceit trick tricked lie lied backstab',
    'discover': 'discover discovers discovered learn learns learned realise realises realize realizes find finds found reveal reveals revealed uncover', 'meet': 'meet meets met encounter encounters introduced',
    'sleep': 'potion sleep sleeping drug drugged draught coma faked fake', 'reconcile': 'reconcile reconciles reconciled peace truce forgive forgives forgave unite united merge merger together',
    'plan': 'plan plans planned scheme schemes plot plots strategy', 'family': 'family families father mother parent parents dad mom mum daughter son cousin brother sister',
    'feud': 'feud feuding rival rivals rivalry enmity hatred hate hates grudge enemy enemies war', 'news': 'letter letters message messages text note news word video', 'party': 'feast party ball dance celebration gala opening festival',
    'grief': 'grief mourn mourned mourning grieve grieves funeral tomb vault buried bury grave', 'rescue': 'rescue rescues rescued save saves saved', 'power': 'power throne crown king queen rule ruler prince princess',
    'secret': 'secret secretly hidden hide hides conceal', 'confess': 'confess confesses confession declare declares admit admits speech'
}
SYN = {}
for _k, _ws in SYNG.items():
    for _w in _ws.split(' '):
        SYN[stem(_w)] = _k

# JS quirk: SYN is a plain object, so SYN['constructor'] is Object.prototype.constructor (truthy; String() of it is this).
_OBJECT_FN = 'function Object() { [native code] }'


def syn_get(st):
    if st in SYN:
        return SYN[st]
    if st == 'constructor':
        return _OBJECT_FN
    return None


CUEW = {'kill': 3, 'die': 3, 'marry': 2.5, 'betray': 3, 'discover': 2, 'fight': 2.5, 'escape': 2.5, 'meet': 1.6, 'love': 2, 'sleep': 1.6, 'reconcile': 2.5, 'plan': 1.2, 'rescue': 2.5, 'secret': 1, 'grief': 1.6, 'power': .8, 'party': 1, 'confess': 1.6, 'live': 1.6, 'news': 1}
TRAITW = set('brave bold cowardly cruel kind gentle loyal disloyal jealous proud humble ambitious impulsive reckless rash cautious careful clever cunning wise foolish naive innocent honest dishonest deceitful loving passionate romantic cold warm angry hot-headed calm stubborn determined desperate devoted selfish selfless generous greedy lonely shy confident arrogant vain witty funny sarcastic bitter vengeful forgiving hopeful fearful anxious ruthless charming manipulative mysterious secretive protective obedient rebellious defiant independent curious stoic patient restless grieving optimistic idealistic practical pragmatic violent peaceful noble corrupt wicked evil resourceful talented faithful hesitant decisive fierce timid lovesick polite petty earnest weary furious relieved desperate'.split(' '))
CAPSTOP = set('The A An And But Or If When Then He She They It His Her Their We You I In On At As Of For To From With By After Before While This That These Those There Here What Who Why How Yes No Oh Not So Now Later Meanwhile Still Even Once Each Every All Some Both Its Our My Your Despite Though Although Because Instead Finally Soon Back Only Just Also Chapter Part Book Act Scene Prologue Epilogue One Two Three First Second Third Next Last Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July August September October November December God Everything Nothing Afterwards Desperate Enraged Furious Believing Shamed Later Everyone Years'.split(' '))
TITLEW = set('lord lady sir friar count countess prince princess king queen mr mrs ms miss dr doctor captain father mother master mistress madam professor general saint st duke duchess'.split(' '))

# ---------------------------------------------------------------- regexes (re.A: \b and \w are ASCII, as in JS without the u flag)

_SENT = re.compile('[^.!?\\n]+(?:[.!?]+["\'\u201d\u2019)]*|\\n|\\Z)')
_NAME = re.compile('\\b([A-Z][a-zA-Z\u2019\'\\-]+(?:[' + WS + ']+(?:of[' + WS + ']+|de[' + WS + ']+|van[' + WS + ']+|von[' + WS + ']+)?[A-Z][a-zA-Z\u2019\'\\-]+)*)', re.A)
_ATSTART = re.compile('[' + WS + '"\u201c\u2018\'(\u2014-]*\\Z')
_PLACE = re.compile('\\b(in|into|from|to|at|across|toward|reach(?:es)?|leaves?)[' + WS + ']+(?:the[' + WS + ']+)?\\Z', re.I | re.A)
_MOT = re.compile('\\b(wants?|wanted|wishes|wished|hopes?|hoped|hoping|seeks?|sought|desires?|desired|longs?|longed|yearns?|yearned|plans?|planned|vows?|vowed|swears?|swore|tries|tried|trying|decides?|decided|resolves?|resolved|intends?|intended|needs?|needed|determined|promises?|promised|refuses?|refused)[' + WS + ']+((?:to|for|that)[' + WS + ']+[^.;:!?,]{3,80})', re.I | re.A)
_LOWWORD = re.compile("[a-z\u2019'-]+")
_CUE = re.compile('\\b(suddenly|finally|eventually|instead|but|however|at last|in the end)\\b', re.A)
_T_LEAD = re.compile('^[' + WS + '"\u201c\u2018\'(]+')
_T_CONN = re.compile('^(then|later|meanwhile|afterwards|finally|eventually|soon|however|but|and|so|that night|the next day|in the end|at last)[,' + WS + ']+', re.I | re.A)
_T_TAIL = re.compile('[,;:.!?"\u201d\u2019]+\\Z')
_ANYWORD = re.compile("[A-Za-z\u2019'-]+")
_NEG = re.compile('\\b(not|never|no longer|instead|avert\\w*|prevent\\w*|stops?|stopped|spares?|spared|survives?|survived|alive|in time|rather than|refuses? to|lowers?)\\b', re.I | re.A)
_LETTERS = re.compile('[a-z]+', re.I | re.A)
_IMP = re.compile('protag|antag|deuter|love', re.I | re.A)


def sentences_of(text):
    out = []
    for m in _SENT.finditer(text):
        t = js_trim(m.group(0))
        if len(t) > 2:
            out.append({'t': t, 'i': m.start() + (m.end() - m.start()) / 2})
    return out


def find_names(sents):
    cnt, mid, place = {}, {}, {}
    for s in sents:
        st = s['t']
        for m in _NAME.finditer(st):
            toks = js_split_ws(_POSS.sub('', m.group(1), count=1))
            pre = st[:m.start()]
            at_start = _ATSTART.match(pre) is not None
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
    cands = [p for p in cands if not (p.endswith('s') and p[:-1] in cands)]
    ents = []
    for p in sorted(cands, key=lambda p: (-len(p.split(' ')), -cnt[p])):
        core = [t for t in p.split(' ') if t.lower() not in TITLEW]
        host = next((e for e in ents if any(any(t in core for t in n.split(' ')) for n in e['names'])), None)
        if host:
            host['names'].append(p)
            host['n'] += cnt[p]
            if cnt[p] > host['top']:
                host['top'] = cnt[p]
                host['name'] = p
        else:
            ents.append({'name': p, 'names': [p], 'n': cnt[p], 'top': cnt[p]})
    return sorted(ents, key=lambda e: -e['n'])[:10]


def _fn_at(p):
    return 'setup' if p < 10 else 'inciting incident' if p < 22 else 'rising action' if p < 48 else 'midpoint' if p < 58 else 'crisis' if p < 78 else 'climax' if p < 92 else 'resolution'


def _mk_title(t):
    s = _T_CONN.sub('', _T_LEAD.sub('', t, count=1), count=1)
    w = js_split_ws(s)
    out = _T_TAIL.sub('', ' '.join(w[:6]), count=1)
    return out[:1].upper() + out[1:] + ('\u2026' if len(w) > 6 else '')


THEME_KEYS = ['love', 'die', 'kill', 'feud', 'family', 'betray', 'escape', 'power', 'secret', 'grief', 'reconcile', 'marry']
TNAME = {'die': 'death', 'kill': 'violence', 'marry': 'marriage', 'betray': 'betrayal', 'escape': 'escape', 'reconcile': 'reconciliation'}


def quick_extract_js(text):
    """quickExtract on a JS string; returns the analysis with JS strings."""
    clean = js_trim((text or '').replace('\r', ''))
    L = max(1, len(clean))
    sents = sentences_of(clean)
    ents = find_names(sents)
    chars = [{'id': 'c' + str(i + 1), 'name': e['name'], 'aliases': [n for n in e['names'] if n != e['name']],
              'role': 'protagonist' if i == 0 else 'deuteragonist' if i == 1 else 'supporting',
              'traits': [], 'motives': [], 'arc': ''} for i, e in enumerate(ents)]
    name_re = [(ci, c, re.compile('\\b(' + '|'.join(re.escape(n) for n in [c['name']] + c['aliases']) + ')\\b', re.A)) for ci, c in enumerate(chars)]
    trait_count = [{} for _ in chars]
    last_char = None
    scored = []
    for si, s in enumerate(sents):
        st = s['t']
        low = st.lower()
        mentions = []
        for ci, c, rx in name_re:
            for m in rx.finditer(st):
                mentions.append((c, m.start(), ci))
        mentions.sort(key=lambda x: x[1])
        ws = _LOWWORD.findall(low)
        score = 0
        seen = set()
        for w in ws:
            k = syn_get(stem(w))
            if k and k not in seen:
                seen.add(k)
                score += CUEW.get(k, 0)
            if w in TRAITW and mentions:
                tc = trait_count[mentions[0][2]]
                tc[w] = tc.get(w, 0) + 1
        if _CUE.search(low):
            score += .6
        cs = []
        for c, _, _ci in mentions:
            if c['id'] not in cs:
                cs.append(c['id'])
        score += js_min(3, len(cs) * .8)
        for m in _MOT.finditer(st):
            who = None
            for x in mentions:
                if x[1] < m.start():
                    who = x
            c = who[0] if who else last_char
            if c:
                phr = trunc(js_trim(m.group(2)), 80)
                if len(c['motives']) < 3 and phr not in c['motives']:
                    c['motives'].append(phr)
        if mentions:
            last_char = mentions[-1][0]
        scored.append({'s': s, 'si': si, 'score': score, 'cs': cs})
    for i, c in enumerate(chars):
        c['traits'] = [x[0] for x in sorted(trait_count[i].items(), key=lambda kv: -kv[1])][:5]
        c['arc'] = 'Not assessed by quick analysis.'
    ns = len(sents)
    n = clamp(js_round(ns * (.55 if ns < 40 else .2)), min(5, ns), 24)
    picks = []
    for b in range(n):
        lo = b / n * L
        hi = (b + 1) / n * L
        bin_ = [x for x in scored if x['s']['i'] >= lo and x['s']['i'] < hi and x['score'] > .4]
        if bin_:
            picks.append(sorted(bin_, key=lambda x: -x['score'])[0])
    uniq = list({p['si']: p for p in picks}.values())
    sorted_scores = sorted((p['score'] for p in uniq), reverse=True)
    ci = max(0, math.ceil(len(uniq) * .4) - 1)
    cut = (sorted_scores[ci] if ci < len(sorted_scores) else None) or 0
    low_cut = sorted_scores[len(sorted_scores) - len(uniq) // 3] if len(uniq) >= 9 else -math.inf
    events = []
    for i, p in enumerate(sorted(uniq, key=lambda p: p['s']['i'])):
        pos = js_round(p['s']['i'] / L * 1000) / 10
        events.append({'id': 'e' + str(i + 1), 'pos': pos, 'title': _mk_title(p['s']['t']), 'summary': trunc(p['s']['t'], 240),
                       'weight': 'major' if p['score'] >= cut and p['score'] >= 2 else 'detail' if p['score'] <= low_cut else 'minor',
                       'fn': _fn_at(pos), 'chars': p['cs'], 'drivers': [], 'outcome': ''})
    thc = {}
    for w in _LOWWORD.findall(clean.lower()):
        k = syn_get(stem(w))
        if k and k in THEME_KEYS:
            thc[k] = thc.get(k, 0) + 1
    themes = [TNAME.get(x[0], x[0]) for x in sorted(thc.items(), key=lambda kv: -kv[1])[:5]]
    top = sorted(sorted(scored, key=lambda x: -x['score'])[:3], key=lambda x: x['si'])
    return {'summary': trunc(' '.join(x['s']['t'] for x in top), 500), 'logline': trunc(sents[0]['t'] if sents else '', 200),
            'themes': themes, 'chars': chars, 'events': events}


def _deep_from_js(v):
    if isinstance(v, str):
        return from_js(v)
    if isinstance(v, list):
        return [_deep_from_js(x) for x in v]
    if isinstance(v, dict):
        return {k: _deep_from_js(x) for k, x in v.items()}
    return v


def _deep_to_js(v):
    if isinstance(v, str):
        return to_js(v)
    if isinstance(v, list):
        return [_deep_to_js(x) for x in v]
    if isinstance(v, dict):
        return {to_js(k): _deep_to_js(x) for k, x in v.items()}
    return v


def quick_extract(text):
    return _deep_from_js(quick_extract_js(to_js(text)))


# ---------------------------------------------------------------- quickAlign

_PROTO = {'constructor', 'hasOwnProperty', 'isPrototypeOf', 'propertyIsEnumerable', 'toString', 'toLocaleString', 'valueOf'}


def quick_align_js(oa, fa):
    def norm(n):
        return [t for t in js_split_ws(js_lower(n)) if t not in TITLEW and t != 'the']

    char_map = {}
    for fc in fa['chars']:
        ft = set(t for n in [fc['name']] + fc['aliases'] for t in norm(n))
        hit = next((oc for oc in oa['chars'] if any(t in ft for n in [oc['name']] + oc['aliases'] for t in norm(n))), None)
        if hit and hit['id'] not in char_map.values():
            char_map[fc['id']] = hit['id']
    surf = {}

    def toks(e, side):
        out = []
        for w in _ANYWORD.findall(e['title'] + ' ' + e['summary'] + ' ' + (e.get('outcome') or '')):
            lw = w.lower()
            if lw in STOPW or len(lw) < 3:
                continue
            st = stem(lw)
            sy = syn_get(st)
            k = '#' + sy if sy else st
            surf[k] = surf.get(k) or (sy or lw)
            out.append(k)
        for c in e.get('chars') or []:
            k = '@' + (c if side == 'o' else (char_map.get(c) or 'f' + c))
            out.append(k)
            ch = next((x for x in (oa if side == 'o' else fa)['chars'] if x['id'] == c), None)
            surf[k] = surf.get(k) or (ch['name'] if ch else c)
        return out

    oT = [toks(e, 'o') for e in oa['events']]
    fT = [toks(e, 'f') for e in fa['events']]
    df = {}
    for t in oT + fT:
        for k in dict.fromkeys(t):
            df[k] = df.get(k, 0) + 1
    N = len(oT) + len(fT)
    POISON = object()

    def vec(t, raw=False):
        v = {}
        for k in t:
            if raw and k in _PROTO:   # JS: df[k] and v[k] hit Object.prototype -> the entry becomes NaN-like
                v[k] = POISON
                continue
            w = (1.6 if k[:1] == '#' else 1.3 if k[:1] == '@' else 1) * js_log(1 + N / (df.get(k) or 1))
            v[k] = (v.get(k) or 0) + w
        return v

    def norm2(v):
        if any(x is POISON for x in v.values()):
            return 1          # sqrt(NaN) || 1
        a = 0
        for x in v.values():  # sequential left fold, NOT sum() (Python 3.12+ sum() is compensated)
            a = a + x * x
        return math.sqrt(a) or 1

    def cos(a, b):
        s = 0
        for k in a:
            if a[k] is POISON:
                return math.nan   # b[k] is truthy (own string or inherited function) -> NaN
            if b.get(k):
                s += a[k] * b[k]
        return s / norm2(a) / norm2(b)

    oV = [vec(t) for t in oT]
    fV = [vec(t) for t in fT]
    pairs = []
    for i, fe in enumerate(fa['events']):
        for j, oe in enumerate(oa['events']):
            sim = cos(fV[i], oV[j])
            comb = .82 * sim + .18 * (1 - abs(fe['pos'] - oe['pos']) / 100)
            if sim >= .12 and comb >= .22:
                pairs.append({'i': i, 'j': j, 'sim': sim, 'comb': comb})
    pairs.sort(key=lambda p: -p['comb'])
    f_used, o_used, beats = set(), set(), {}
    for p in pairs:
        if p['i'] in f_used or p['j'] in o_used:
            continue
        f_used.add(p['i'])
        o_used.add(p['j'])
        fe, oe = fa['events'][p['i']], oa['events'][p['j']]
        fti, otj = fT[p['i']], oT[p['j']]
        shared = [surf[k] for k in sorted(dict.fromkeys(k for k in fti if k in otj), key=lambda k: df.get(k) or 0)[:3]]
        only_o = [surf[k] for k in list(dict.fromkeys(k for k in otj if k not in fti))[:2]]
        only_f = [surf[k] for k in list(dict.fromkeys(k for k in fti if k not in otj))[:2]]
        fx = fe['title'] + ' ' + fe['summary']
        ox = oe['title'] + ' ' + oe['summary']
        lethal = any(k == '#die' or k == '#kill' for k in otj)
        rel = 'same' if p['sim'] >= .4 else 'altered'
        if lethal and ((_NEG.search(fx) and not _NEG.search(ox)) or '#live' in fti):
            rel = 'inverted'
        note = 'Shares ' + (', '.join(x or '' for x in shared) or 'little wording') + \
            ('; canon has ' + ', '.join(x or '' for x in only_o) if only_o else '') + \
            ('; fic has ' + ', '.join(x or '' for x in only_f) if only_f else '') + '.'
        beats[fe['id']] = {'o': oe['id'], 'rel': rel, 'sim': js_round(p['sim'] * 100) / 100, 'note': trunc(note, 160)}
    for e in fa['events']:
        if e['id'] not in beats:
            beats[e['id']] = {'o': None, 'rel': 'new', 'sim': 0, 'note': ''}
    omitted = {}
    for e in oa['events']:
        if not any(b['o'] == e['id'] for b in beats.values()):
            omitted[e['id']] = ''

    def set_of(a):
        return set(stem(x) for x in a)

    def jac(a, b):
        A1, B1 = set_of(a), set_of(b)
        if not A1 and not B1:
            return .5
        i = len([x for x in A1 if x in B1])
        return i / ((len(A1) + len(B1) - i) or 1)

    def mot(a, b):
        if not a and not b:
            return .5
        va = vec(_LETTERS.findall(' '.join(a)), raw=True)
        vb = vec(_LETTERS.findall(' '.join(b)), raw=True)
        return js_min(1, cos(va, vb) * 1.4)

    chars = []
    for oc in oa['chars']:
        fid = next((k for k in char_map if char_map[k] == oc['id']), None)
        fc = next((c for c in fa['chars'] if c['id'] == fid), None)
        if not fc:
            chars.append({'o': oc['id'], 'f': None, 'status': 'absent', 'traitSim': 0, 'motiveSim': 0, 'kept': [], 'lost': list(oc['traits']), 'added': [], 'note': ''})
            continue
        ts, ms = jac(oc['traits'], fc['traits']), mot(oc['motives'], fc['motives'])
        ft, ot = set_of(fc['traits']), set_of(oc['traits'])
        chars.append({'o': oc['id'], 'f': fc['id'], 'status': 'faithful' if (ts + ms) / 2 >= .55 else 'changed',
                      'traitSim': js_round(ts * 100) / 100, 'motiveSim': js_round(ms * 100) / 100,
                      'kept': [t for t in oc['traits'] if stem(t) in ft], 'lost': [t for t in oc['traits'] if stem(t) not in ft],
                      'added': [t for t in fc['traits'] if stem(t) not in ot], 'note': ''})
    for fc in fa['chars']:
        if not char_map.get(fc['id']):
            chars.append({'o': None, 'f': fc['id'], 'status': 'new', 'traitSim': 0, 'motiveSim': 0, 'kept': [], 'lost': [], 'added': list(fc['traits']), 'note': ''})
    ot, ft = set(oa['themes']), set(fa['themes'])
    return {'beats': beats, 'omitted': omitted, 'chars': chars, 'charMap': char_map,
            'themes': {'shared': [t for t in oa['themes'] if t in ft], 'dropped': [t for t in oa['themes'] if t not in ft], 'added': [t for t in fa['themes'] if t not in ot]},
            'divergence': '', 'verdict': '', 'engine': 'quick'}


def quick_align(oa, fa):
    return _deep_from_js(quick_align_js(_deep_to_js(oa), _deep_to_js(fa)))


# ---------------------------------------------------------------- scoring (index.html 1763-1809)

RELW = {'same': 1, 'altered': .6, 'inverted': .3}
WEIGHTW = {'major': 2, 'minor': 1, 'detail': .5}
WLBL = {'major': 'major beat', 'minor': 'minor beat', 'detail': 'small detail'}


def _gt(a, b):   # JS a > b where undefined operands compare false
    return a is not None and b is not None and a > b


def score_fic(o, f):
    oa = o and o.get('an')
    fa = f and f.get('an')
    al = f and f.get('al')
    if not oa or not fa or not al or al.get('stale'):
        return None
    canon, fev = oa['events'], fa['events']
    status, best = {}, {}
    for e in fev:
        b = al['beats'].get(e['id'])
        if not b or not b.get('o') or b.get('rel') == 'new':
            continue
        if not status.get(b['o']) or _gt(RELW.get(b.get('rel')), RELW.get(status[b['o']])):
            status[b['o']] = b.get('rel')
            best[b['o']] = e['id']
    wsum = got = majT = majK = 0
    counts = {'same': 0, 'altered': 0, 'inverted': 0, 'omitted': 0, 'new': 0}
    for e in canon:
        w = WEIGHTW.get(e.get('weight')) or 1
        wsum += w
        r = status.get(e['id'])
        if r:
            got += w * RELW[r]
            counts[r] += 1
        else:
            counts['omitted'] += 1
        if e.get('weight') == 'major':
            majT += 1
            if r == 'same' or r == 'altered':
                majK += 1
    canon_ids = set(c['id'] for c in canon)

    def is_new(e):
        b = al['beats'].get(e['id'])
        return not b or not b.get('o') or b.get('rel') == 'new' or b['o'] not in canon_ids
    counts['new'] = len([e for e in fev if is_new(e)])
    idx = {}
    for i, e in enumerate(canon):
        idx[e['id']] = i
    seq = [idx[al['beats'][e['id']]['o']] for e in fev if not is_new(e)]
    conc = disc = 0
    for i in range(len(seq)):
        for j in range(i + 1, len(seq)):
            if seq[i] < seq[j]:
                conc += 1
            elif seq[i] > seq[j]:
                disc += 1
    order = (1 if seq else 0) if len(seq) < 2 else (conc / (conc + disc) if conc + disc else 1)
    opos = {}
    for e in canon:
        opos[e['id']] = e['pos']
    matched = [e for e in fev if not is_new(e)]
    drift = 0
    if matched:
        a = 0
        for e in matched:
            a = a + abs(e['pos'] - opos[al['beats'][e['id']]['o']])
        drift = a / len(matched)
    cw = cs = ms = 0
    for c in oa['chars']:
        a = next((x for x in al['chars'] if x.get('o') == c['id']), None)
        w = 2 if _IMP.search(c.get('role') or '') else 1
        cw += w
        if a and a.get('f') and a.get('status') != 'absent':
            ts = a.get('traitSim') or 0   # JSON null behaves as 0 in JS arithmetic
            mv = a.get('motiveSim') or 0
            cs += w * (ts + mv) / 2
            ms += w * mv
    chars = cs / cw if cw else 0
    motives = ms / cw if cw else 0
    invention = counts['new'] / len(fev) if fev else 0
    retention = got / wsum if wsum else 0
    overall = .4 * retention + .1 * order + .2 * motives + .15 * chars + .15 * (1 - invention)
    srt = sorted(canon, key=lambda e: e['pos'])
    div = next((e for e in srt if e.get('weight') == 'major' and status.get(e['id']) != 'same'), None) or \
        next((e for e in srt if status.get(e['id']) != 'same'), None)
    return {'retention': retention, 'order': order, 'drift': drift, 'chars': chars, 'motives': motives, 'invention': invention,
            'overall': overall, 'counts': counts, 'majT': majT, 'majK': majK,
            'kept': counts['same'] + counts['altered'] + counts['inverted'], 'total': len(canon), 'status': status, 'best': best,
            'div': div, 'divRel': (status.get(div['id']) or 'omitted') if div else None, 'nf': len(fev)}


def compute_all(project):
    o = project['stories'].get(project['originalId'])
    out = {}
    for fid in project['ficIds']:
        f = project['stories'].get(fid)
        if f:
            out[f['id']] = score_fic(o, f)
    return out


def canon_num(project, eid):
    o = project['stories'].get(project['originalId'])
    if not o or not o.get('an'):
        return 0
    for i, e in enumerate(o['an']['events']):
        if e['id'] == eid:
            return i + 1
    return 0


def verdict_for(f, s):
    if f.get('al') and f['al'].get('verdict'):
        return f['al']['verdict']
    if not s:
        return ''
    ov = s['overall']
    lvl = 'a close retelling' if ov >= .75 else 'a recognisable variation' if ov >= .5 else 'a loose adaptation' if ov >= .3 else 'a largely new story'
    c = s['counts']
    od = 'in canon order' if s['order'] >= .85 else 'mostly in canon order' if s['order'] >= .6 else 'heavily reordered'
    return f"Reads as {lvl}: it keeps {c['same']} canon beats intact, alters {c['altered']}, inverts {c['inverted']}, drops {c['omitted']} and adds {c['new']}. Beats that survive stay {od}."
