"""The numbers of the comparison report (REPORT.md 2.1, 2.2, 2.16 and 5.2).

`build_report_data(p)` reads a stored project and returns one dict of JSON types that the summaries, tables, charts
and renderers all read. Nothing here changes `p`. Every comparison and sort that could hang on float rounding uses the
integer forms of the relation values and weights (`V10`, `w2`), so ties are exact.
"""
from __future__ import annotations

import math
import re
from typing import Any

from ..jscompat import js_str, js_truthy
from ..model import CST, RELW, WEIGHTW, orig
from ..scoring import score_fic, verdict_for

STATE_LABEL = {'not_analysed': 'Not analysed yet', 'not_compared': 'Not compared yet',
               'stale': 'Needs comparing again', 'compared': 'Compared'}
# relation values times 10, for exact sums (2.1)
V10 = {'same': 10, 'altered': 6, 'inverted': 3, 'omitted': 0}
KEEPS = ('same', 'altered')
MATCHED = ('same', 'altered', 'inverted')
WEIGHT_RANK = {'major': 0, 'minor': 1, 'detail': 2}


# the explicit bidi embedding, override and isolate controls (U+202A-U+202E, U+2066-U+2069): one stray control in a
# title would reorder the rest of every sentence that quotes it, so user texts lose them (2.1)
_BIDI_CONTROLS = re.compile('[\u202a-\u202e\u2066-\u2069]')


def bidi_clean(s: str) -> str:
    """s without explicit bidi embedding, override and isolate controls."""
    return _BIDI_CONTROLS.sub('', s)


def _txt(v: Any, default: str = '') -> str:
    """A stored text: the string itself, any other truthy value as JavaScript writes it, else `default`; without
    bidi controls (a text that held only controls counts as empty)."""
    s = v if isinstance(v, str) else js_str(v) if js_truthy(v) else ''
    s = bidi_clean(s)
    return s if s else default


def _clamp(x: float) -> float:
    return min(100, max(0, x))


def _num(v: Any) -> float | None:
    """A finite number (not a bool), else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return v


def _sim(v: Any) -> float | None:
    """A beat similarity: a finite number clamped to [0, 1], anything else None ("no score")."""
    x = _num(v)
    return None if x is None else min(1, max(0, x))


def _char_sim(v: Any) -> float:
    """traitSim / motiveSim: null and NaN count as 0 (D24)."""
    x = _num(v)
    return 0 if x is None else x


def weight_w(weight: Any) -> float:
    return WEIGHTW.get(weight) or 1


def w2_of(weight: Any) -> int:
    """Twice the weight as an int: major 4, minor 2, detail 1, anything else 2."""
    return int(round(2 * weight_w(weight)))


def theme_key(t: str) -> str:
    return ' '.join(t.split()).casefold()


def lnds(s: list[int]) -> set[int]:
    """The kept indexes of 2.16: a longest non-decreasing subsequence of s, chosen by the stated tie rules."""
    n = len(s)
    if not n:
        return set()
    L = [1] * n
    pred: list[int | None] = [None] * n
    for i in range(n):
        best: int | None = None
        for j in range(i):
            if s[j] <= s[i]:
                if best is None or L[j] > L[best] or (L[j] == L[best] and (s[j], j) > (s[best], best)):
                    best = j
        if best is not None:
            L[i] = L[best] + 1
            pred[i] = best
    end = 0
    for i in range(1, n):
        if (L[i], s[i]) > (L[end], s[end]):
            end = i
    kept = set()
    k: int | None = end
    while k is not None:
        kept.add(k)
        k = pred[k]
    return kept


def out_of_order(s: list[int]) -> list[dict]:
    """The out-of-order entries of 2.16 for canon indexes s: [{'i', 'ref' (index or None), 'phrase', 'dist'}],
    listed by (-dist, i)."""
    kept = sorted(lnds(s))
    out = []
    for i in range(len(s)):
        if i in kept:
            continue
        ref, phrase = None, None
        before = [k for k in kept if k < i]
        if before and s[before[-1]] > s[i]:
            ref, phrase = before[-1], 'now comes after'
        else:
            ref = next((k for k in kept if k > i and s[k] < s[i]), None)
            if ref is not None:
                phrase = 'now comes before'
        out.append({'i': i, 'ref': ref, 'phrase': phrase, 'dist': abs(s[i] - s[ref]) if ref is not None else 0})
    out.sort(key=lambda m: (-m['dist'], m['i']))
    return out


def _state(o: dict | None, f: dict) -> str:
    if not js_truthy(f.get('an')):
        return 'not_analysed'
    al = f.get('al')
    if not js_truthy(al):
        return 'not_compared'
    if isinstance(al, dict) and al.get('stale'):
        return 'stale'
    return 'compared' if score_fic(o, f) is not None else 'not_compared'


def _labels(fl: list[dict]) -> None:
    """Sets each fanfic's 'label' (2.1): its title, made unique across all fanfics. Every title is taken by its own
    group of equal titles; a group of two or more uses `{title} (by {author})` when its authors are set and differ and
    none of those names is taken, else its first fanfic keeps the title and the others get the first free
    `{title} ({k})`, k from 2."""
    groups: dict[str, list[dict]] = {}
    for F in fl:                                  # fl is in ficIds order here
        groups.setdefault(F['title'], []).append(F)
    taken = set(groups)
    for title, g in groups.items():
        if len(g) == 1:
            g[0]['label'] = title
            continue
        authors = [F['author'] for F in g]
        by = [f'{title} (by {a})' for a in authors]
        if all(authors) and len(set(authors)) == len(authors) and not taken & set(by):
            for F, label in zip(g, by):
                F['label'] = label
            taken |= set(by)
            continue
        g[0]['label'] = title
        k = 2
        for F in g[1:]:
            while f'{title} ({k})' in taken:
                k += 1
            F['label'] = f'{title} ({k})'
            taken.add(F['label'])


def _compared_fic(F: dict, o: dict, f: dict, canon: list[dict], cidx: dict[str, int]) -> None:
    """Adds the compared-only keys of 5.2 to fanfic entry F."""
    s = score_fic(o, f)
    al = f['al']
    beats_al = al.get('beats') if isinstance(al.get('beats'), dict) else {}
    F['score'] = s
    F['verdict'] = bidi_clean(verdict_for(f, s))
    F['divergence'] = _txt(al.get('divergence'))
    rel = {e['id']: (s['status'].get(e['id']) or 'omitted') for e in canon}
    F['rel'] = rel
    F['v'] = {k: float(RELW.get(r, 0)) for k, r in rel.items()}
    best = {k: s['best'][k] for k in rel if rel[k] != 'omitted' and k in s['best']}
    F['best'] = best
    F['sim'] = {k: _sim((beats_al.get(fid) or {}).get('sim')) for k, fid in best.items()}
    om = al.get('omitted') if isinstance(al.get('omitted'), dict) else {}
    F['omit_note'] = {k: bidi_clean(v) for k, v in om.items() if k in cidx and isinstance(v, str)}

    fev = f['an'].get('events') or []
    rows, matched = [], []
    for e in fev:
        b = beats_al.get(e['id'])
        b = b if isinstance(b, dict) else None
        is_m = bool(b and js_truthy(b.get('o')) and b.get('rel') != 'new' and b.get('o') in cidx)
        pos = e.get('pos')
        o_id = b['o'] if is_m else None
        r = {'id': e['id'], 'title': _txt(e.get('title'), 'Untitled beat'), 'summary': _txt(e.get('summary')),
             'pos': pos, 'x': _clamp(pos), 'weight': e.get('weight'), 'major': e.get('weight') == 'major',
             'kind': 'matched' if is_m else 'new', 'o': o_id, 'num': cidx[o_id] + 1 if is_m else None,
             'rel': b.get('rel') if is_m else 'new', 'sim': _sim(b.get('sim')) if is_m else None,
             'note': _txt(b.get('note')) if b else '', 'is_best': is_m and best.get(o_id) == e['id'],
             'shift': pos - canon[cidx[o_id]]['pos'] if is_m else None, 'moved': False}
        rows.append(r)
        if is_m:
            matched.append(r)
    seq = [cidx[r['o']] for r in matched]
    # `again` (2.16): the fanfic also tells this canon beat in its place (a kept index with the same canon beat), so
    # this telling is a repeat, whichever of the two is the stronger match
    told_in_place = {matched[i]['o'] for i in lnds(seq)}
    moved = []
    for m in out_of_order(seq):
        r = matched[m['i']]
        r['moved'] = True
        moved.append({'beat': r['id'], 'o': r['o'], 'ref': matched[m['ref']]['o'] if m['ref'] is not None else None,
                      'phrase': m['phrase'], 'dist': m['dist'], 'again': r['o'] in told_in_place})
    F['beats'] = rows
    F['moved'] = moved
    shifts = [r['shift'] for r in matched]
    big = None
    if matched:
        big = matched[0]
        for r in matched[1:]:
            if abs(r['shift']) > abs(big['shift']):
                big = r
    F['timing'] = {'drift': s['drift'], 'mean_shift': sum(shifts) / len(shifts) if shifts else None,
                   'earlier': sum(1 for x in shifts if x < 0), 'later': sum(1 for x in shifts if x > 0),
                   'biggest': big['id'] if big else None}

    fnames = {c.get('id'): c.get('name') for c in (f['an'].get('chars') or []) if isinstance(c, dict)}
    al_chars = [a for a in (al.get('chars') or []) if isinstance(a, dict)]
    canon_chars = [c for c in (o['an'].get('chars') or []) if isinstance(c, dict)]
    ccids = {c.get('id') for c in canon_chars}

    def fname_of(fid: Any) -> str | None:
        n = fnames.get(fid) if js_truthy(fid) else None
        return bidi_clean(n) if isinstance(n, str) else None

    crows = []
    for c in canon_chars:
        a = next((x for x in al_chars if x.get('o') == c.get('id')), None)
        name = _txt(c.get('name'), 'Unnamed character')
        r = {'o': c.get('id'), 'name': name, 'role': _txt(c.get('role')), 'state': 'unlisted',
             'status_label': 'Not listed', 'f': None, 'fname': None, 'renamed': False, 'traitSim': None,
             'motiveSim': None, 'match': None, 'kept': [], 'lost': [], 'added': [], 'note': ''}
        if a is not None:
            fid = a.get('f') if isinstance(a.get('f'), str) else None
            fn = fname_of(fid)
            r.update(f=fid, fname=fn, kept=_strs(a.get('kept')), lost=_strs(a.get('lost')),
                     added=_strs(a.get('added')), note=_txt(a.get('note')))
            if not js_truthy(fid) or a.get('status') == 'absent':
                r.update(state='absent', status_label='Absent')
            else:
                ts, ms = _char_sim(a.get('traitSim')), _char_sim(a.get('motiveSim'))
                r.update(state='present', status_label=CST.get(a.get('status'), ('', 'Changed'))[1],
                         renamed=fn is not None and fn != c.get('name'), traitSim=ts, motiveSim=ms,
                         match=(ts + ms) / 2)
        crows.append(r)
    F['charrows'] = crows
    # a new character names a fanfic character and is not absent; an entry with neither a canon character nor a
    # fanfic character (an absent leftover of an old analysis) is left out (2.1)
    F['newchars'] = [{'f': a.get('f') if isinstance(a.get('f'), str) else None, 'fname': fname_of(a.get('f')),
                      'added': _strs(a.get('added')), 'note': _txt(a.get('note'))}
                     for a in al_chars if (a.get('o') is None or a.get('o') not in ccids) and js_truthy(a.get('f'))
                     and a.get('status') != 'absent']
    th = al.get('themes') if isinstance(al.get('themes'), dict) else {}
    F['themes'] = {k: _strs(th.get(k)) for k in ('shared', 'dropped', 'added')}


def _strs(v: Any) -> list[str]:
    return [bidi_clean(x) for x in v if isinstance(x, str)] if isinstance(v, list) else []


def build_report_data(p: dict) -> dict:
    """The report's numbers for stored project p (5.2). The original should be analysed (the export refuses
    otherwise); without an analysis the canon is empty and no fanfic counts as compared."""
    o = orig(p)
    oa = o.get('an') if isinstance(o, dict) and isinstance(o.get('an'), dict) else {}
    events = [e for e in (oa.get('events') or []) if isinstance(e, dict)]
    canon = []
    for i, e in enumerate(events):
        w = weight_w(e.get('weight'))
        canon.append({'id': e['id'], 'num': i + 1, 'title': _txt(e.get('title'), 'Untitled beat'),
                      'summary': _txt(e.get('summary')), 'pos': e.get('pos'), 'x': _clamp(e.get('pos')),
                      'weight': e.get('weight'), 'w': w, 'major': e.get('weight') == 'major',
                      'fn': _txt(e.get('fn'))})
    cidx = {e['id']: i for i, e in enumerate(canon)}
    w2 = {e['id']: w2_of(e['weight']) for e in canon}

    stories = p.get('stories') or {}
    fl: list[dict] = []
    for lane, fid in enumerate(p.get('ficIds') or []):
        f = stories.get(fid)
        if not isinstance(f, dict):
            continue
        st = _state(o if oa else None, f)
        F = {'id': fid, 'title': _txt(f.get('title'), 'Untitled fanfic'), 'label': '',
             'author': _txt(f.get('author')), 'lane': lane, 'state': st, 'state_label': STATE_LABEL[st]}
        if st == 'compared':
            _compared_fic(F, o, f, canon, cidx)
        fl.append(F)
    _labels(fl)
    comp = sorted((F for F in fl if F['state'] == 'compared'), key=lambda F: (-F['score']['overall'], F['lane']))
    fl = comp + [F for F in fl if F['state'] != 'compared']

    wsum2 = sum(w2.values())
    pairs = []
    for i in range(len(comp)):
        for j in range(i + 1, len(comp)):
            A, B = comp[i], comp[j]
            gaps = {e['id']: abs(V10[A['rel'][e['id']]] - V10[B['rel'][e['id']]]) for e in canon}
            an = sum(w2[k] * g for k, g in gaps.items()) if wsum2 else None
            diffs = [e['id'] for e in canon if A['rel'][e['id']] != B['rel'][e['id']]]
            diffs.sort(key=lambda k: (-gaps[k], -w2[k], cidx[k]))
            pairs.append({'a': A['id'], 'b': B['id'], 'agree': 1 - an / (10 * wsum2) if an is not None else None,
                          'an': an, 'same': sum(1 for e in canon if A['rel'][e['id']] == B['rel'][e['id']]),
                          'diffs': diffs})

    disagree: list[dict] = []
    cons: dict[str, list] = {'all_keep': [], 'all_drop': [], 'only_one': []}
    n = len(comp)
    if n >= 2:
        npairs = n * (n - 1) // 2
        for e in canon:
            k = e['id']
            vals = [V10[F['rel'][k]] for F in comp]
            dn = sum(abs(vals[a] - vals[b]) for a in range(n) for b in range(a + 1, n))
            if dn > 0:
                disagree.append({'id': k, 'd': dn / (10 * npairs), 'dn': dn})
            keep = [F for F in comp if F['rel'][k] in KEEPS]
            if len(keep) == n:
                cons['all_keep'].append(k)
            if all(F['rel'][k] == 'omitted' for F in comp):
                cons['all_drop'].append(k)
            if len(keep) == 1:
                cons['only_one'].append([k, keep[0]['id']])
        disagree.sort(key=lambda x: (-x['dn'], -w2[x['id']], cidx[x['id']]))
    shown = min(10, len(disagree))
    if len(disagree) > 10:
        tenth = disagree[9]['dn']
        while shown < min(20, len(disagree)) and disagree[shown]['dn'] == tenth:
            shown += 1

    # themes (2.1, 2.11)
    labels: dict[str, str] = {}

    def meet(t: Any) -> str:
        if not isinstance(t, str):
            return ''
        key = theme_key(t)
        if key and key not in labels:
            labels[key] = t
        return key

    # 'From the original': the original's themes, then every key a compared fanfic lists as shared or dropped (the
    # comparison says the original has it); 'Added by fanfics': keys that only `added` lists name (2.11)
    canon_keys: list[str] = []
    for t in oa.get('themes') or []:
        key = meet(bidi_clean(t) if isinstance(t, str) else t)
        if key and key not in canon_keys:
            canon_keys.append(key)
    added_keys: list[str] = []
    fic_keys = {}
    for F in comp:
        sets = {}
        for part in ('shared', 'dropped', 'added'):
            ks = set()
            for t in F['themes'][part]:
                key = meet(t)
                if key:
                    ks.add(key)
                    if part != 'added':
                        if key not in canon_keys:
                            canon_keys.append(key)
                    elif key not in added_keys:
                        added_keys.append(key)
            sets[part] = ks
        fic_keys[F['id']] = sets
    themes = []
    for key in canon_keys + [k for k in added_keys if k not in canon_keys]:
        cells = {}
        for F in comp:
            s = fic_keys[F['id']]
            cells[F['id']] = ('kept' if key in s['shared'] else 'dropped' if key in s['dropped']
                              else 'added' if key in s['added'] else 'unlisted')
        themes.append({'key': key, 'label': labels[key], 'canon': key in canon_keys, 'cells': cells})

    adds = []
    for ri, F in enumerate(comp):
        for bi, b in enumerate(F['beats']):
            if b['kind'] == 'new':
                adds.append((WEIGHT_RANK.get(b['weight'], 1), ri, bi, F['id'], b['id']))
    adds.sort(key=lambda a: a[:3])

    return {
        'name': _txt(p.get('name'), 'Untitled project'),
        'otitle': _txt(o.get('title') if isinstance(o, dict) else None, 'Untitled original'),
        'oauthor': _txt(o.get('author') if isinstance(o, dict) else None),
        'logline': _txt(oa.get('logline')), 'osummary': _txt(oa.get('summary')),
        'othemes': _strs(oa.get('themes')),
        'canon': canon, 'N': len(canon), 'M': sum(1 for e in canon if e['major']),
        'chars': [{'id': c.get('id'), 'name': _txt(c.get('name'), 'Unnamed character'), 'role': _txt(c.get('role'))}
                  for c in (oa.get('chars') or []) if isinstance(c, dict)],
        'fics': fl,
        'compared': [F['id'] for F in comp],
        'pairs': pairs,
        'disagree': disagree,
        'shown_disagree': shown,
        'consensus': cons,
        'themes': themes,
        'additions': [[a[3], a[4]] for a in adds],
    }


# ---------------------------------------------------------------- lookups used by the other modules

def fic_by_id(d: dict, fid: str) -> dict:
    return next(F for F in d['fics'] if F['id'] == fid)


def canon_by_id(d: dict) -> dict[str, dict]:
    return {e['id']: e for e in d['canon']}


def compared_fics(d: dict) -> list[dict]:
    ids = set(d['compared'])
    return [F for F in d['fics'] if F['id'] in ids]


def closeness_mean(F: dict) -> float | None:
    """Graph 5's Mean: the mean of the non-None sims of the fanfic's matched canon beats."""
    vals = [v for v in F['sim'].values() if v is not None]
    return sum(vals) / len(vals) if vals else None
