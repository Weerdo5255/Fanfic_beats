import json, sys, math
sys.path.insert(0, '/tmp/claude-0/s/774633803909/scratchpad/py/spec')
import quickscore_ref as q
G = json.load(open(sys.argv[1]))

def norm(v):
    # JSON round trip as JS would see it: NaN -> None
    if isinstance(v, float) and v != v: return None
    if isinstance(v, list): return [norm(x) for x in v]
    if isinstance(v, dict): return {k: norm(x) for k, x in v.items()}
    return v

def diff(a, b, path=''):
    if isinstance(a, dict) and isinstance(b, dict):
        if list(a.keys()) != list(b.keys()): return f'{path}: keys {list(a.keys())[:8]} != {list(b.keys())[:8]}'
        for k in a:
            d = diff(a[k], b[k], path + '.' + k)
            if d: return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b): return f'{path}: len {len(a)} != {len(b)}: {a!r:.300} vs {b!r:.300}'
        for i, (x, y) in enumerate(zip(a, b)):
            d = diff(x, y, f'{path}[{i}]')
            if d: return d
        return None
    if isinstance(a, bool) or isinstance(b, bool):
        return None if a is b else f'{path}: {a!r} != {b!r}'
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return None if a == b else f'{path}: {a!r} != {b!r}'
    return None if a == b else f'{path}: {a!r:.200} != {b!r:.200}'

bad = 0
for i, t in enumerate(G['texts']):
    d = diff(norm(q.quick_extract(t)), G['extracts'][i], f'extract[{i}]')
    if d: bad += 1; print(d)
for i, c in enumerate(G['alignCases']):
    d = diff(norm(q.quick_align(c['oa'], c['fa'])), G['aligns'][i], f'align[{i}]')
    if d: bad += 1; print(d)
for i, c in enumerate(G['scoreCases']):
    s = q.score_fic(c['o'], c['f'])
    exp = G['scores'][i]
    if s is None:
        got = {'none': True, 'verdict': q.verdict_for(c['f'], s)}
    else:
        proj = {'originalId': 'o', 'ficIds': ['f'], 'stories': {'o': dict(c['o'] or {}, id='o'), 'f': dict(c['f'], id='f')}}
        got = dict(s, div=s['div']['id'] if s['div'] else None, divNum=q.canon_num(proj, s['div']['id']) if s['div'] else None, verdict=q.verdict_for(c['f'], s))
    d = diff(norm(got), exp, f'score[{i}]')
    if d: bad += 1; print(d)
print('mismatches', bad, 'of', len(G['texts']) + len(G['alignCases']) + len(G['scoreCases']))
