"""The report's sentences (REPORT.md 3): plain text built from build_report_data's dict; no model is called.

Every function returns plain text (no markup); the renderers escape it for HTML and Markdown.
"""
from __future__ import annotations

import unicodedata

from ..jscompat import js_num, js_round
from ..mapsvg import pct
from ..model import WLBL
from .data import KEEPS, WEIGHT_RANK, canon_by_id, compared_fics, fic_by_id

REL_PHRASE = {'same': 'keeps the same', 'altered': 'alters', 'inverted': 'turns around', 'omitted': 'drops'}
VERB = {'altered': 'alters', 'inverted': 'turns around', 'omitted': 'drops'}
NOT_COMPARED_LINE = {'not_analysed': 'Not analysed yet.', 'not_compared': 'Not compared with the original yet.',
                     'stale': 'Needs comparing again: the original or this fanfic changed since the last comparison.'}


# ---------------------------------------------------------------- helpers (3.1)

def plural(n: int, word: str) -> str:
    return f'{n} {word}' + ('' if n == 1 else 's')


def join(items: list[str], cap: int = 5) -> str:
    items = list(items)
    if not items:
        return ''
    if len(items) == 1:
        return items[0]
    if len(items) > cap:
        return ', '.join(items[:cap]) + f' and {len(items) - cap} more'
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def iso(s: str) -> str:
    """s bidi-isolated (between U+2068 and U+2069) when it holds right-to-left letters, so a right-to-left title does
    not pull the sentence's own words and numbers into its run; other text unchanged (3.1)."""
    if any(unicodedata.bidirectional(ch) in ('R', 'AL') for ch in s):
        return f'\u2068{s}\u2069'
    return s


def Q(s: str) -> str:
    return f'\u201c{iso(s)}\u201d'


def ref(e: dict) -> str:
    """R(e): the canon beat reference “{title}” (beat {num})."""
    return f'{Q(e["title"])} (beat {e["num"]})'


# the largest rounded number a sentence, tooltip or table cell writes; a bigger one (only from hand-edited
# positions, which may be any finite number) is written `over 999999` or `under -999999` (3.1)
CAP = 999999


def pts(x: float) -> str:
    r = js_round(x)
    if r > CAP:
        return f'over {CAP}'
    if r < -CAP:
        return f'under -{CAP}'
    return js_num(r)


def pos_text(x: float) -> str:
    return pts(x) + '%'


def points(x: float) -> str:
    """plural(js_round(x), 'point') for x >= 0 (`over 999999 points` past the cap)."""
    r = js_round(x)
    return plural(int(r), 'point') if r <= CAP else f'over {CAP} points'


def is_are(n: int) -> str:
    return 'is' if n == 1 else 'are'


def does_do(n: int) -> str:
    return 'does' if n == 1 else 'do'


def allfics(n: int) -> str:
    return 'Both fanfics' if n == 2 else f'All {n} fanfics'


def wlbl(weight: object) -> str:
    return WLBL.get(weight, WLBL['minor'])


def end_dot(s: str) -> str:
    """s plus a final '.', unless it already ends in '.', '!' or '?' (2.4)."""
    return s if s.endswith(('.', '!', '?')) else s + '.'


def best_pair(d: dict) -> dict:
    """The most alike pair: the smallest `an`, ties the first in pair order."""
    return min(d['pairs'], key=lambda pr: pr['an'])


def worst_pair(d: dict) -> dict:
    """The most different pair: the largest `an`, ties the first in pair order."""
    return max(d['pairs'], key=lambda pr: (pr['an'], -d['pairs'].index(pr)))


def pair_of(d: dict, a: str, b: str) -> dict:
    return next(pr for pr in d['pairs'] if {pr['a'], pr['b']} == {a, b})


# ---------------------------------------------------------------- overall summary (3.2)

def _state_lists(d: dict) -> str:
    groups = []
    for st, tail in (('not_compared', lambda k: f'{is_are(k)} not compared yet'),
                     ('stale', lambda k: ('needs' if k == 1 else 'need') + ' comparing again'),
                     ('not_analysed', lambda k: f'{is_are(k)} not analysed yet')):
        g = [F for F in d['fics'] if F['state'] == st]
        if g:
            groups.append(f'{join([Q(F["label"]) for F in g])} {tail(len(g))}')
    return '; '.join(groups)


def overall_summary(d: dict) -> list[str]:
    N, M = d['N'], d['M']
    t, comp = len(d['fics']), compared_fics(d)
    n = len(comp)
    canon = canon_by_id(d)
    out = []
    head = f'The original, {Q(d["otitle"])}, has '
    if N == 0:
        head += 'no beats.'
    elif N == 1:
        head += '1 beat, a major one.' if M == 1 else '1 beat, not a major one.'
    else:
        tail = 'none of them major' if M == 0 else 'all of them major' if M == N else f'{M} of them major'
        head += f'{N} beats, {tail}.'
    if t == 0:
        head += ' The project has no fanfics yet.'
    elif n == t:
        head += (' Its one fanfic is compared with it.' if t == 1 else ' Both fanfics are compared with it.' if t == 2
                 else f' All {t} fanfics are compared with it.')
    elif n == 0:
        head += (f' Its one fanfic is not compared with it yet: {_state_lists(d)}.' if t == 1
                 else f' None of its {t} fanfics are compared with it yet: {_state_lists(d)}.')
    else:
        head += f' {n} of {t} fanfics {is_are(n)} compared with it; {_state_lists(d)}.'
    out.append(head)

    if n >= 2:
        top = pct(comp[0]['score']['overall'])
        bot = pct(comp[-1]['score']['overall'])
        T = [F for F in comp if pct(F['score']['overall']) == top]
        B = [F for F in comp if pct(F['score']['overall']) == bot]
        s = (f'{Q(T[0]["label"])} is the closest retelling ({top} similar)' if len(T) == 1
             else f'{join([Q(F["label"]) for F in T])} are the closest retellings ({top} similar)')
        if comp[-1] not in T:
            s += (f' and {Q(B[0]["label"])} the loosest ({bot}).' if len(B) == 1
                  else f' and {join([Q(F["label"]) for F in B])} the loosest ({bot}).')
        else:
            s += '.'
        out.append(s)
    elif n == 1:
        out.append(f'{Q(comp[0]["label"])} is {pct(comp[0]["score"]["overall"])} similar to the original.')

    cons = d['consensus']
    if n >= 2 and N > 0:
        k = len(cons['all_keep'])
        if k:
            out.append(f'{allfics(n)} keep {plural(k, "canon beat")}, the same or altered: '
                       f'{join([ref(canon[c]) for c in cons["all_keep"]])}.')
        else:
            out.append('No canon beat is kept by both fanfics.' if n == 2 else 'No canon beat is kept by every fanfic.')
        k = len(cons['all_drop'])
        if k:
            out.append(f'{allfics(n)} drop {plural(k, "canon beat")}: {join([ref(canon[c]) for c in cons["all_drop"]])}.')
        k = len(cons['only_one'])
        if k:
            items = [f'{Q(canon[c]["title"])} (beat {canon[c]["num"]}, in {Q(fic_by_id(d, fid)["label"])})'
                     for c, fid in cons['only_one']]
            out.append(f'{plural(k, "canon beat")} {is_are(k)} kept, the same or altered, by only one fanfic: '
                       f'{join(items)}.')

    if n >= 2:
        adds = d['additions']
        T_ = len(adds)

        def beat(fid: str, bid: str) -> dict:
            return next(b for b in fic_by_id(d, fid)['beats'] if b['id'] == bid)

        if T_ == 0:
            out.append('Neither fanfic adds beats of its own.' if n == 2 else 'None of the fanfics adds beats of its own.')
        elif T_ == 1:
            fid, bid = adds[0]
            b = beat(fid, bid)
            out.append(f'Only {Q(fic_by_id(d, fid)["label"])} adds a beat of its own: {Q(b["title"])} '
                       f'({wlbl(b["weight"])}).')
        else:
            items = []
            for fid, bid in adds[:3]:
                b = beat(fid, bid)
                items.append(f'{Q(b["title"])} in {Q(fic_by_id(d, fid)["label"])} ({wlbl(b["weight"])})')
            if T_ <= 3:
                out.append(f'Together the fanfics add {T_} beats of their own: {join(items)}.')
            else:
                out.append(f'Together the fanfics add {T_} beats of their own; the biggest are {join(items)}.')

    if n >= 3 and N > 0:
        ps = d['pairs']
        if len({pct(pr['agree']) for pr in ps}) == 1:
            out.append(f'Every pair of fanfics agrees on about {pct(ps[0]["agree"])} of the canon.')
        else:
            bp, wp = best_pair(d), worst_pair(d)
            pb, pw = pct(bp['agree']), pct(wp['agree'])
            kb = sum(1 for pr in ps if pr is not bp and pct(pr['agree']) == pb)
            kw = sum(1 for pr in ps if pr is not wp and pct(pr['agree']) == pw)
            tb = f' (as {does_do(kb)} {plural(kb, "other pair")})' if kb else ''
            tw = f', the same as {plural(kw, "other pair")}' if kw else ''
            lab = lambda fid: Q(fic_by_id(d, fid)['label'])  # noqa: E731
            out.append(f'The two most alike are {lab(bp["a"])} and {lab(bp["b"])}, which agree on {pb} of the '
                       f'canon{tb}; the most different are {lab(wp["a"])} and {lab(wp["b"])} ({pw}{tw}).')

    if t > 0 and n == 0:
        out.append('Compare a fanfic in Sources, then export again to see the differences.')
    return out


# ---------------------------------------------------------------- per fanfic (3.3)

def fic_summary(d: dict, fid: str) -> dict:
    F = fic_by_id(d, fid)
    if F['state'] != 'compared':
        return {'headline': '', 'verdict': '', 'lines': [NOT_COMPARED_LINE[F['state']]]}
    s = F['score']
    N = d['N']
    canon = canon_by_id(d)
    comp = compared_fics(d)
    n = len(comp)
    lines = []

    if N > 0:
        div = s.get('div')
        if div is None:
            lines.append('It keeps every canon beat the same.')
        else:
            e = canon[div['id']]
            verb = VERB.get(s['divRel'], 'drops')
            if e['major']:
                lines.append(f'Its first change to a major beat comes at {ref(e)}, which it {verb}.')
            elif s['majT'] == 0:
                lines.append(f'Its first change comes at {ref(e)}, which it {verb}.')
            else:
                lines.append(f'It keeps every major beat the same; its first change comes at {ref(e)}, which it {verb}.')

    if F['divergence'].strip():
        lines.append(f'The comparison notes: {iso(F["divergence"])}')

    majT = s['majT']
    if majT > 0:
        k = sum(1 for e in d['canon'] if e['major'] and F['rel'][e['id']] in KEEPS)
        if k == majT:
            lines.append('It keeps the one major beat, the same or altered.' if majT == 1
                         else f'It keeps all {majT} major beats, the same or altered.')
        elif k == 0:
            lines.append('It does not keep the one major beat.' if majT == 1
                         else f'It keeps none of the {majT} major beats.')
        else:
            lines.append(f'It keeps {k} of the {majT} major beats, the same or altered.')

    inv = [ref(e) for e in d['canon'] if e['major'] and F['rel'][e['id']] == 'inverted']
    drop = [ref(e) for e in d['canon'] if e['major'] and F['rel'][e['id']] == 'omitted']
    parts = ([f'turns around {join(inv)}'] if inv else []) + ([f'drops {join(drop)}'] if drop else [])
    if parts:
        lines.append('It ' + ' and '.join(parts) + '.')

    new = [(WEIGHT_RANK.get(b['weight'], 1), i, b) for i, b in enumerate(F['beats']) if b['kind'] == 'new']
    new.sort(key=lambda x: x[:2])
    if not new:
        lines.append('It adds no beats of its own.')
    else:
        items = [f'{Q(b["title"])} ({wlbl(b["weight"])}, at {pos_text(b["pos"])})' for _, _, b in new]
        lines.append(f'It adds {plural(len(new), "beat")} of its own: {join(items)}.')

    M = [b for b in F['beats'] if b['kind'] == 'matched']
    beats = {b['id']: b for b in F['beats']}
    if len(M) >= 2:
        mv = F['moved']
        if not mv:
            lines.append("It keeps the canon's order for every beat it retells.")
        else:
            items = []
            for m in mv[:3]:
                c = ref(canon[m['o']])
                if m['ref'] is None:
                    items.append(f'{c} is out of canon order')
                elif m['again']:
                    side = 'after' if m['phrase'] == 'now comes after' else 'before'
                    items.append(f'{c} comes up again {side} {ref(canon[m["ref"]])}')
                else:
                    items.append(f'{c} {m["phrase"]} {ref(canon[m["ref"]])}')
            more = f'; and {len(mv) - 3} more' if len(mv) > 3 else ''
            lines.append(f'It tells {plural(len(mv), "beat")} out of canon order: {"; ".join(items)}{more}.')

    if len(M) >= 1:
        tm = F['timing']
        drift = tm['drift']
        b = beats[tm['biggest']]
        c = canon[b['o']]
        if len(M) == 1:
            if js_round(drift) < 5:
                lines.append(f'The one canon beat it retells, {ref(c)}, falls at about the same point of the story as '
                             f'in the original ({points(drift)} away).')
            else:
                side = 'earlier' if b['shift'] < 0 else 'later'
                lines.append(f'The one canon beat it retells, {ref(c)}, comes at {pos_text(b["pos"])} against '
                             f'{pos_text(c["pos"])} in the original ({points(drift)} {side}).')
        elif js_round(drift) < 5 and abs(b['shift']) < 10:
            lines.append('The canon beats it retells fall at about the same points of the story as in the original '
                         f'(on average {points(drift)} away).')
        else:
            ms = tm['mean_shift']
            dir_ = ''
            if ms <= -5 and tm['earlier'] > len(M) / 2:
                dir_ = ', mostly earlier'
            elif ms >= 5 and tm['later'] > len(M) / 2:
                dir_ = ', mostly later'
            lines.append(f'The canon beats it retells sit on average {pts(drift)} points away from their place in '
                         f'the original{dir_}; the biggest shift is {Q(b["title"])} at {pos_text(b["pos"])} against '
                         f'{pos_text(c["pos"])} for {ref(c)}.')

    rows = F['charrows']
    present = [r for r in rows if r['state'] == 'present']
    if present:
        r = min(present, key=lambda r: r['match'])
        name = iso(r['name']) + (f' (as {iso(r["fname"])})' if r['renamed'] else '')
        figs = f'traits {pct(r["traitSim"])} alike, motives {pct(r["motiveSim"])}'
        missing = len(present) < len(rows)          # some canon character is absent or not listed
        close = r['match'] >= 0.8
        if len(present) == 1:
            who = f'{name}, the only canon character who appears,' if missing else name
            lines.append(f'{who} {"stays close to" if close else "moves away from"} the original: {figs}.')
        elif close:
            lines.append(f'The characters {"who appear " if missing else ""}stay close to the original; the least '
                         f'close is {name}: {figs}.')
        else:
            lines.append(f'The character who moves furthest from the original is {name}: {figs}.')
    absent = [iso(r['name']) for r in rows if r['state'] == 'absent']
    if absent:
        lines.append(f'{join(absent)} {does_do(len(absent))} not appear.')
    unlisted = [iso(r['name']) for r in rows if r['state'] == 'unlisted']
    if unlisted:
        lines.append(f'The comparison does not mention {join(unlisted)}.')
    nc = F['newchars']
    if nc:
        k = len(nc)
        named = [iso(c['fname']) for c in nc if c['fname'] is not None]
        u = k - len(named)
        if not named:
            lines.append('It adds an unnamed character.' if u == 1 else f'It adds {u} unnamed characters.')
        else:
            items = named + (['an unnamed character' if u == 1 else f'{u} unnamed characters'] if u else [])
            lst = join(items) if len(items) <= 5 else ', '.join(items[:5]) + f' and {k - 5} more'
            lines.append(f'It adds {plural(k, "character")}: {lst}.')
    ren = [f'{iso(r["name"])} is now {iso(r["fname"])}' for r in present if r['renamed']]
    if ren:
        lines.append(f'Renamed: {join(ren)}.')
    th = F['themes']
    lines.append(f'Themes kept: {join([iso(x) for x in th["shared"]], 100) or "none"}. '
                 f'Dropped: {join([iso(x) for x in th["dropped"]], 100) or "none"}. '
                 f'Added: {join([iso(x) for x in th["added"]], 100) or "none"}.')

    if N > 0 and n == 2:
        other = next(G for G in comp if G is not F)
        lines.append(f'It agrees with {Q(other["label"])} on {pct(pair_of(d, F["id"], other["id"])["agree"])} '
                     'of the canon.')
    elif N > 0 and n >= 3:
        others = [(G, pair_of(d, F['id'], G['id'])) for G in comp if G is not F]
        # compared by the integer `an` (3.1): the smallest is the highest agreement
        phi = pct(min((pr for _, pr in others), key=lambda pr: pr['an'])['agree'])
        plo = pct(max((pr for _, pr in others), key=lambda pr: pr['an'])['agree'])
        if phi == plo:
            lines.append(f'It agrees with each of the other fanfics on about {phi} of the canon.')
        else:
            Bs = [Q(G['label']) for G, pr in others if pct(pr['agree']) == phi]
            Ws = [Q(G['label']) for G, pr in others if pct(pr['agree']) == plo]
            lines.append(f'Of the other fanfics it is most like {join(Bs)} ({phi} agreement) and least like '
                         f'{join(Ws)} ({plo}).')
    return {'headline': f'{pct(s["overall"])} similar.', 'verdict': F['verdict'], 'lines': lines}


# ---------------------------------------------------------------- per pair (3.4)

def selected_pairs(d: dict) -> list[dict]:
    comp = compared_fics(d)
    n = len(comp)
    if d['N'] == 0 or n < 2:
        return []
    if n <= 6:
        return list(d['pairs'])
    out = [best_pair(d)]
    w = worst_pair(d)
    if w not in out:
        out.append(w)
    for F in comp:
        mine = [pr for pr in d['pairs'] if F['id'] in (pr['a'], pr['b'])]
        close = min(mine, key=lambda pr: pr['an'])
        if close not in out:
            out.append(close)
    return out


def pair_summary(d: dict) -> list[str]:
    canon = canon_by_id(d)
    out = []
    for pr in selected_pairs(d):
        A, B = fic_by_id(d, pr['a']), fic_by_id(d, pr['b'])
        s = (f'{Q(A["label"])} and {Q(B["label"])} agree on {pct(pr["agree"])} of the canon and treat {pr["same"]} '
             f'of its {plural(d["N"], "beat")} the same way.')
        if not pr['diffs']:
            s += ' They treat every canon beat the same way.'
        else:
            items = [f'{ref(canon[c])}, which {Q(A["label"])} {REL_PHRASE[A["rel"][c]]} and {Q(B["label"])} '
                     f'{REL_PHRASE[B["rel"][c]]}' for c in pr['diffs'][:3]]
            body = items[0] if len(items) == 1 else '; '.join(items[:-1]) + '; and ' + items[-1]
            s += f' They differ most on {body}.'
        out.append(s)
    return out
