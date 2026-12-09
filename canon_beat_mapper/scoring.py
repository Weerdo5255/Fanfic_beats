"""Comparison scores: how much of the canon a fanfic keeps, in which order, and with which characters.

A port of the page's scoreFic/computeAll/canonNum/verdictFor. Scores are computed from the stored analyses on every
view and export, never stored. Internally a score's 'div' is the canon event dict (the exports read its title);
score_view gives the form the page receives, with 'div' as the event id.
"""
from __future__ import annotations

import re

from .model import RELW, WEIGHTW, fics, orig

_IMPORTANT_ROLE = re.compile('protag|antag|deuter|love', re.IGNORECASE | re.ASCII)


def _gt(a: float | None, b: float | None) -> bool:
    # JavaScript a > b: false when either side is undefined (an unknown relation)
    return a is not None and b is not None and a > b


def _sim(v: object) -> float:
    # null (a NaN stored as JSON) and NaN count as 0 (D24)
    return v if isinstance(v, (int, float)) and v == v else 0


def score_fic(o: dict | None, f: dict) -> dict | None:
    """The score of fanfic story f against original story o; None when either is not analysed, f is not compared,
    or its comparison is stale."""
    oa = o.get('an') if o else None
    fa = f.get('an') if f else None
    al = f.get('al') if f else None
    if not oa or not fa or not al or al.get('stale'):
        return None
    canon, fev = oa['events'], fa['events']
    beats = al['beats']
    status: dict[str, str] = {}
    best: dict[str, str] = {}
    for e in fev:
        b = beats.get(e['id'])
        if not b or not b.get('o') or b.get('rel') == 'new':
            continue
        # the strongest relation wins; on a tie the earliest fanfic beat
        if not status.get(b['o']) or _gt(RELW.get(b.get('rel')), RELW.get(status[b['o']])):
            status[b['o']] = b.get('rel')
            best[b['o']] = e['id']
    wsum = got = 0
    maj_t = maj_k = 0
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
            maj_t += 1
            if r in ('same', 'altered'):
                maj_k += 1
    canon_ids = {e['id'] for e in canon}

    def is_new(e: dict) -> bool:
        b = beats.get(e['id'])
        return not b or not b.get('o') or b.get('rel') == 'new' or b['o'] not in canon_ids

    matched = [e for e in fev if not is_new(e)]
    counts['new'] = len(fev) - len(matched)
    idx = {e['id']: i for i, e in enumerate(canon)}
    seq = [idx[beats[e['id']]['o']] for e in matched]
    conc = disc = 0
    for i in range(len(seq)):
        for j in range(i + 1, len(seq)):
            if seq[i] < seq[j]:
                conc += 1
            elif seq[i] > seq[j]:
                disc += 1
    if len(seq) < 2:
        order = 1 if seq else 0
    else:
        order = conc / (conc + disc) if conc + disc else 1
    opos = {e['id']: e['pos'] for e in canon}
    drift = 0
    if matched:
        a = 0
        for e in matched:
            a = a + abs(e['pos'] - opos[beats[e['id']]['o']])
        drift = a / len(matched)
    cw = cs = ms = 0
    for c in oa['chars']:
        a = next((x for x in al['chars'] if x.get('o') == c['id']), None)
        w = 2 if _IMPORTANT_ROLE.search(c.get('role') or '') else 1
        cw += w
        if a and a.get('f') and a.get('status') != 'absent':
            cs += w * (_sim(a.get('traitSim')) + _sim(a.get('motiveSim'))) / 2
            ms += w * _sim(a.get('motiveSim'))
    chars = cs / cw if cw else 0
    motives = ms / cw if cw else 0
    invention = counts['new'] / len(fev) if fev else 0
    retention = got / wsum if wsum else 0
    overall = .4 * retention + .1 * order + .2 * motives + .15 * chars + .15 * (1 - invention)
    by_pos = sorted(canon, key=lambda e: e['pos'])
    div = (next((e for e in by_pos if e.get('weight') == 'major' and status.get(e['id']) != 'same'), None)
           or next((e for e in by_pos if status.get(e['id']) != 'same'), None))
    return {'retention': retention, 'order': order, 'drift': drift, 'chars': chars, 'motives': motives,
            'invention': invention, 'overall': overall, 'counts': counts, 'majT': maj_t, 'majK': maj_k,
            'kept': counts['same'] + counts['altered'] + counts['inverted'], 'total': len(canon), 'status': status,
            'best': best, 'div': div, 'divRel': (status.get(div['id']) or 'omitted') if div else None,
            'nf': len(fev)}


def compute_all(p: dict) -> dict:
    """{fanfic id: score or None} for the project's fanfics, in ficIds order."""
    o = orig(p)
    return {f['id']: score_fic(o, f) for f in fics(p)}


def canon_num(p: dict, eid: str) -> int:
    """The canon beat number of event eid (its index in the original's events + 1), 0 when it is not there."""
    o = orig(p)
    if not o or not o.get('an'):
        return 0
    return next((i + 1 for i, e in enumerate(o['an']['events']) if e['id'] == eid), 0)


def verdict_for(f: dict, s: dict | None) -> str:
    """The verdict sentence: the comparison's own verdict when it has one (even a stale one), else one built from
    the score, else ''."""
    al = f.get('al')
    if al and al.get('verdict'):
        return al['verdict']
    if not s:
        return ''
    ov = s['overall']
    lvl = ('a close retelling' if ov >= .75 else 'a recognisable variation' if ov >= .5
           else 'a loose adaptation' if ov >= .3 else 'a largely new story')
    od = s['order']
    order = 'in canon order' if od >= .85 else 'mostly in canon order' if od >= .6 else 'heavily reordered'
    c = s['counts']
    return (f"Reads as {lvl}: it keeps {c['same']} canon beats intact, alters {c['altered']}, inverts "
            f"{c['inverted']}, drops {c['omitted']} and adds {c['new']}. Beats that survive stay {order}.")


def score_view(s: dict | None) -> dict | None:
    """The score as the page receives it: a copy with 'div' replaced by the canon event id."""
    if s is None:
        return None
    return {**s, 'div': s['div']['id'] if s['div'] else None}


def verdicts(p: dict, scores: dict) -> dict:
    """{fanfic id: verdict_for(story, score)} for the scores of compute_all(p)."""
    return {fid: verdict_for(p['stories'][fid], s) for fid, s in scores.items()}
