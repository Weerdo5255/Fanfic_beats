"""Projects for the comparison report tests (REPORT.md 8.1 bigproject.py, and the edge projects of 8.1 and 8.4).

`make_big_project` is the deterministic 200 x 20 project of 8.1; the other builders make the edge projects that the
data, chart, render and render-check tests share. The tests in this file check the builders themselves.
"""
from __future__ import annotations

import copy
import random

from canon_beat_mapper.example import make_sample
from canon_beat_mapper.normalize import hydrate, normalize_import

FNS = ['setup', 'inciting incident', 'rising action', 'turning point', 'midpoint', 'crisis', 'climax',
       'falling action', 'resolution', 'subplot']
ROLES = ['protagonist', 'love interest', 'antagonist', 'mentor', 'ally', 'rival', 'supporting', 'minor']
THEMES = ['love', 'feud', 'fate', 'family', 'honour', 'haste', 'death', 'youth']
EXTRA_THEMES = ['mercy', 'chance', 'grief', 'business', 'Community', 'exile', 'friendship', 'revenge']
WORDS = ['brawl', 'feast', 'balcony', 'vow', 'duel', 'exile', 'potion', 'letter', 'tomb', 'dawn', 'masque', 'orchard',
         'Verona', 'Mantua', 'friar', 'nurse', 'poison', 'wedding', 'banishment', 'quarrel']
FIC_TITLES = ['Dawn', 'A Plague o’ Both Your Houses', 'Rosaline & Me', 'The <Other> Montague', 'Ничего не кончено',
              'Twelve Nights in Verona: an Account of Everything After the Masque, Told Twice!!',
              'Café Capulet', 'ロミオとジュリエット 第二幕', 'If the Letter Had Come', 'Mercutio Lives',
              'Ser ou não ser Capuleto', 'Tybalt’s Side of It', 'The Nurse Remembers Everything', 'Ψ Ω', 'Orchard Walls',
              'What the Friar Knew', 'Two Households, Both Alike in Dignity, In Fair Verona Where We Lay Our Scene',
              'Rival Roasters 2', 'Balcony', 'Sixteen Candles in Mantua']
ISO = '2026-12-01T10:00:00.000Z'


def _story(sid: str, role: str, title: str, author: str = '') -> dict:
    return {'id': sid, 'role': role, 'title': title, 'author': author, 'engine': 'quick', 'model': None,
            'analyzedAt': ISO, 'textEdited': None, 'an': None, 'al': None, 'text': ''}


def _title(rnd: random.Random, lo: int = 3, hi: int = 40) -> str:
    words = []
    while len(' '.join(words)) < lo:
        words.append(rnd.choice(WORDS))
    t = ' '.join(words).capitalize()
    return t[:hi]


def _canon(rnd: random.Random, n_beats: int, n_chars: int) -> dict:
    chars = [{'id': f'c{i + 1}', 'name': f'Character {i + 1}' if i > 3 else ['Romeo', 'Juliet', 'Tybalt', 'Friar'][i],
              'role': ROLES[i % len(ROLES)], 'traits': ['brave', 'rash', 'loyal'][: 1 + i % 3],
              'motives': ['to win', 'to be free'][: 1 + i % 2], 'arc': '', 'aliases': []} for i in range(n_chars)]
    events = []
    for i in range(n_beats):
        weight = 'major' if i % 4 == 0 else 'detail' if i % 7 == 0 else 'minor'
        events.append({'id': f'e{i + 1}', 'pos': round(100 * (i + 0.5) / max(1, n_beats), 1), 'weight': weight,
                       'fn': FNS[i % len(FNS)], 'title': _title(rnd, 8, 44), 'summary': 'Something happens.',
                       'chars': [f'c{1 + i % max(1, n_chars)}'] if n_chars else [], 'drivers': [], 'outcome': ''})
    return {'summary': 'A long story told in many beats.', 'logline': 'Two houses, one love.',
            'themes': list(THEMES), 'chars': chars, 'events': events}


def _fic(rnd: random.Random, fid: str, title: str, author: str, canon: dict, new_share: float = .1) -> dict:
    """A compared fanfic: relations drawn same .4, altered .2, inverted .1, dropped .3; about `new_share` new beats;
    some repeats, some missing sims, some reordering."""
    s = _story(fid, 'fanfic', title, author)
    events, beats, omitted = [], {}, {}
    k = 0

    def new_id() -> str:
        nonlocal k
        k += 1
        return f'{fid}x{k}'

    for e in canon['events']:
        r = rnd.random()
        rel = 'same' if r < .4 else 'altered' if r < .6 else 'inverted' if r < .7 else None
        if rel is None:
            omitted[e['id']] = rnd.choice(['', 'Cut.', 'Left out & never mentioned.', 'Not in this one'])
            continue
        pos = min(100, max(0, e['pos'] + rnd.uniform(-12, 12)))
        if rnd.random() < .05:
            pos = rnd.uniform(0, 100)              # told somewhere else entirely
        bid = new_id()
        events.append({'id': bid, 'pos': round(pos, 1), 'weight': e['weight'], 'fn': e['fn'],
                       'title': e['title'] if rnd.random() < .6 else _title(rnd, 3, 30), 'summary': '',
                       'chars': [], 'drivers': [], 'outcome': ''})
        b = {'o': e['id'], 'rel': rel, 'note': rnd.choice(['', 'Much the same.', 'Told in a line'])}
        if rnd.random() > .1:
            b['sim'] = round(rnd.uniform(.2, 1), 2)
        beats[bid] = b
        if rnd.random() < .03:                     # a repeat of the same canon beat, weaker
            rid = new_id()
            events.append({'id': rid, 'pos': round(min(100, pos + rnd.uniform(5, 30)), 1), 'weight': 'minor',
                           'fn': e['fn'], 'title': 'Again: ' + e['title'], 'summary': '', 'chars': [], 'drivers': [],
                           'outcome': ''})
            beats[rid] = {'o': e['id'], 'rel': 'altered' if rel == 'same' else rel, 'sim': .4, 'note': ''}
    n_new = max(0, round(len(events) * new_share))
    for _ in range(n_new):
        bid = new_id()
        events.append({'id': bid, 'pos': round(rnd.uniform(0, 100), 1),
                       'weight': rnd.choice(['major', 'minor', 'minor', 'detail']), 'fn': 'subplot',
                       'title': _title(rnd, 5, 36), 'summary': '', 'chars': [], 'drivers': [], 'outcome': ''})
        beats[bid] = {'o': None, 'rel': 'new', 'sim': 0, 'note': ''}
    events.sort(key=lambda ev: ev['pos'])
    fchars, achars = [], []
    for c in canon['chars']:
        r = rnd.random()
        if r < .1:
            continue                               # not listed
        if r < .2:
            achars.append({'o': c['id'], 'f': None, 'status': 'absent', 'traitSim': 0, 'motiveSim': 0, 'kept': [],
                           'lost': list(c['traits']), 'added': [], 'note': 'Not in this one.'})
            continue
        name = c['name'] if rnd.random() < .8 else c['name'] + ' the Younger'
        fchars.append({'id': c['id'], 'name': name, 'role': c['role'], 'traits': [], 'motives': [], 'arc': '',
                       'aliases': []})
        achars.append({'o': c['id'], 'f': c['id'], 'status': rnd.choice(['faithful', 'changed']),
                       'traitSim': round(rnd.uniform(.2, 1), 2), 'motiveSim': round(rnd.uniform(.1, 1), 2),
                       'kept': c['traits'][:1], 'lost': c['traits'][1:2], 'added': ['wry'] if rnd.random() < .3 else [],
                       'note': ''})
    for j in range(rnd.randint(0, 3)):
        cid = f'n{j + 1}'
        if rnd.random() < .7:
            fchars.append({'id': cid, 'name': f'Newcomer {j + 1}', 'role': 'minor', 'traits': [], 'motives': [],
                           'arc': '', 'aliases': []})
        achars.append({'o': None, 'f': cid, 'status': 'new', 'traitSim': 0, 'motiveSim': 0, 'kept': [], 'lost': [],
                       'added': ['new'], 'note': ''})
    shared = [t for t in canon['themes'] if rnd.random() < .6]
    dropped = [t for t in canon['themes'] if t not in shared and rnd.random() < .8]
    added = rnd.sample(EXTRA_THEMES, rnd.randint(0, 3))
    s['an'] = {'summary': '', 'logline': '', 'themes': shared + added, 'chars': fchars, 'events': events}
    s['al'] = {'beats': beats, 'omitted': omitted, 'chars': achars, 'charMap': {}, 'themes': {
        'shared': shared, 'dropped': dropped, 'added': added}, 'divergence': 'It departs early.' if rnd.random() < .5
        else '', 'verdict': '', 'engine': 'quick'}
    return s


def make_project(n_beats: int, n_fics: int, seed: int = 1, titles: list[str] | None = None,
                 authors: list[str] | None = None, extra: bool = False, name: str = 'Big test project',
                 n_chars: int = 12) -> dict:
    """A normalized project with an analysed original and n_fics compared fanfics; `extra` adds one stale and one
    not compared fanfic."""
    rnd = random.Random(seed)
    o = _story('o1', 'original', 'The Long Original', 'A. Writer')
    o['an'] = _canon(rnd, n_beats, n_chars)
    stories = {'o1': o}
    ids = []
    for i in range(n_fics):
        fid = f'f{i + 1}'
        t = titles[i] if titles else FIC_TITLES[i % len(FIC_TITLES)]
        a = authors[i] if authors else (f'author{i + 1}' if i % 3 else '')
        stories[fid] = _fic(rnd, fid, t, a, o['an'])
        ids.append(fid)
    if extra:
        st = _fic(rnd, 'fs', 'An Old Comparison', 'someone', o['an'])
        st['al']['stale'] = True
        stories['fs'] = st
        nc = _fic(rnd, 'fn', 'Draft two', '', o['an'])
        nc['al'] = None
        stories['fn'] = nc
        ids += ['fs', 'fn']
    return {'id': 'pbig', 'name': name, 'created': ISO, 'updated': ISO, 'originalId': 'o1', 'ficIds': ids,
            'hidden': [], 'stories': stories}


def make_big_project(n_beats: int = 200, n_fics: int = 20, seed: int = 1) -> dict:
    """The big project of REPORT.md 8.1: 200 canon beats, 20 compared fanfics, one stale and one not compared."""
    return make_project(n_beats, n_fics, seed, extra=True)


# ---------------------------------------------------------------- edge projects

def example_project() -> dict:
    return hydrate(make_sample())


def project_no_fics() -> dict:
    p = example_project()
    p['ficIds'] = []
    for k in ('fa', 'fb', 'fc'):
        del p['stories'][k]
    return p


def project_none_compared() -> dict:
    """Fanfics, none compared: one not compared, one stale, one not analysed."""
    p = example_project()
    p['stories']['fa']['al'] = None
    p['stories']['fb']['al']['stale'] = True
    p['stories']['fc']['an'] = None
    p['stories']['fc']['al'] = None
    return p


def project_one_fic() -> dict:
    """The example with only its first fanfic."""
    p = example_project()
    p['ficIds'] = ['fa']
    del p['stories']['fb'], p['stories']['fc']
    return p


def project_one_compared() -> dict:
    """Three fanfics, one compared."""
    p = example_project()
    p['stories']['fb']['al'] = None
    p['stories']['fc']['al']['stale'] = True
    return p


def project_mixed() -> dict:
    """Two compared fanfics (the stat block), one stale, one not compared and one not analysed."""
    p = example_project()
    p['stories']['fb']['al']['stale'] = True
    s = copy.deepcopy(p['stories']['fa'])
    s.update(id='fd', title='Draft two', author='', al=None)
    p['stories']['fd'] = s
    s = copy.deepcopy(p['stories']['fa'])
    s.update(id='fe', title='Notes only', author='', an=None, al=None)
    p['stories']['fe'] = s
    p['ficIds'] = ['fa', 'fb', 'fc', 'fd', 'fe']
    return p


def project_two_compared() -> dict:
    p = example_project()
    p['ficIds'] = ['fa', 'fc']
    del p['stories']['fb']
    return p


LONG_TITLES = [
    'Ромео и Джульетта: долгая ночь перед рассветом и всё, что было потом',
    'ロミオとジュリエット 〜もうひとつの結末〜 第二部：ヴェローナの朝',
    'Ρωμαίος και Ιουλιέτα — η άλλη εκδοχή',
    '로미오와 줄리엣: 베로나의 마지막 밤',
    'Two Households, Both Alike in Dignity, In Fair Verona Where We Lay Our Scene, Again',
    '罗密欧与朱丽叶之咖啡馆',
    'Roméo & Juliette <version française> « Le matin »',
    'Romeo und Julia: Die zweite Nacht',
    'روميو وجولييت',
    'Romeo i Julia — wersja polska, bardzo długa i rozbudowana opowieść o sporze',
    '🌹 Roses and Thorns 🌹',
    'Ψ',
]
LONG_AUTHORS = ['Аня', '花子', 'Ελένη', '지우', 'someone_with_a_very_long_pen_name_indeed', '李', 'Zoé', '', 'ليلى',
                'Kasia', 'rose🌹', 'psi']


def project_long_titles() -> dict:
    """12 compared fanfics with long and non-Latin titles (and canon beat titles)."""
    p = make_project(30, 12, seed=7, titles=LONG_TITLES, authors=LONG_AUTHORS, name='Long and non-Latin titles')
    for i, e in enumerate(p['stories']['o1']['an']['events']):
        if i % 5 == 1:
            e['title'] = 'Встреча на балу, где всё начинается и где никто ещё ничего не знает'
        elif i % 5 == 3:
            e['title'] = '舞踏会での出会いと、その夜のすべての出来事について'
    p['stories']['o1']['an']['chars'][5]['name'] = 'Кормилица Анжелика из дома Капулетти'
    return p


def project_zero_events() -> dict:
    """An original with no events and three compared fanfics (every fanfic beat is new)."""
    p = example_project()
    p['stories']['o1']['an']['events'] = []
    return p


def project_thirty() -> dict:
    return make_project(24, 30, seed=3, name='Thirty fanfics')


def project_special() -> dict:
    """User texts with markup, Markdown characters, a URL, a line break, a lone surrogate and U+0001."""
    p = example_project()
    nasty = '<b>&"\' |*_#~ https://example.com/x?a=1&b=2 line\nbreak \ud800 ctl\x01'
    p['name'] = 'Proj ' + nasty
    p['stories']['o1']['title'] = 'Orig ' + nasty
    p['stories']['o1']['an']['events'][0]['title'] = 'Beat ' + nasty
    p['stories']['o1']['an']['themes'][0] = 'Theme ' + nasty
    p['stories']['o1']['an']['chars'][0]['name'] = 'Char ' + nasty
    p['stories']['fa']['title'] = 'Fic ' + nasty
    p['stories']['fa']['author'] = 'Auth ' + nasty
    p['stories']['fa']['al']['verdict'] = 'Verdict ' + nasty
    p['stories']['fa']['al']['divergence'] = 'Div ' + nasty
    p['stories']['fa']['al']['omitted']['e2'] = 'Note ' + nasty
    return p


def rel_project(weights: list[str], rels: list[list], new: dict | None = None, titles: list[str] | None = None) -> dict:
    """An original with one event per weight (at 10, 30, 50, …%) and one compared fanfic per row of `rels`: per
    canon beat a relation, a (relation, fanfic position) pair, or None (dropped). `new` maps a row index to the
    fanfic's new beats as (title, weight, position). Fanfic events are ordered by position."""
    o = _story('o1', 'original', 'Orig')
    o['an'] = {'summary': '', 'logline': '', 'themes': [], 'chars': [],
               'events': [{'id': f'e{i + 1}', 'pos': 10 + 20 * i, 'weight': w, 'fn': 'setup', 'title': f'Beat {i + 1}',
                           'summary': '', 'chars': [], 'drivers': [], 'outcome': ''} for i, w in enumerate(weights)]}
    stories, ids = {'o1': o}, []
    for k, row in enumerate(rels):
        fid = f'f{k + 1}'
        f = _story(fid, 'fanfic', titles[k] if titles else f'Fic {k + 1}')
        evs, beats, om = [], {}, {}
        for i, r in enumerate(row):
            if r is None:
                om[f'e{i + 1}'] = ''
                continue
            rel, pos = r if isinstance(r, tuple) else (r, 10 + 20 * i)
            evs.append({'id': f'x{i + 1}', 'pos': pos, 'weight': 'minor', 'fn': 'setup', 'title': f'X {i + 1}',
                        'summary': '', 'chars': [], 'drivers': [], 'outcome': ''})
            beats[f'x{i + 1}'] = {'o': f'e{i + 1}', 'rel': rel, 'sim': .5, 'note': ''}
        for j, (title, weight, pos) in enumerate((new or {}).get(k, [])):
            evs.append({'id': f'n{j + 1}', 'pos': pos, 'weight': weight, 'fn': 'subplot', 'title': title,
                        'summary': '', 'chars': [], 'drivers': [], 'outcome': ''})
            beats[f'n{j + 1}'] = {'o': None, 'rel': 'new', 'sim': 0, 'note': ''}
        evs.sort(key=lambda e: e['pos'])
        f['an'] = {'summary': '', 'logline': '', 'themes': [], 'chars': [], 'events': evs}
        f['al'] = {'beats': beats, 'omitted': om, 'chars': [], 'charMap': {},
                   'themes': {'shared': [], 'dropped': [], 'added': []}, 'divergence': '', 'verdict': '',
                   'engine': 'quick'}
        stories[fid] = f
        ids.append(fid)
    return {'id': 'p', 'name': 'P', 'created': ISO, 'updated': ISO, 'originalId': 'o1', 'ficIds': ids, 'hidden': [],
            'stories': stories}


def _retitle(p: dict, rows: list[tuple[str, str]]) -> dict:
    """Gives the fanfics of p (in ficIds order) the (title, author) pairs of rows, copying the first fanfic's analysis
    and comparison for any extra row."""
    ids = list(p['ficIds'])
    for k, (title, author) in enumerate(rows):
        if k < len(ids):
            fid = ids[k]
        else:
            fid = f'fx{k}'
            s = copy.deepcopy(p['stories'][ids[k % len(ids)]])
            s['id'] = fid
            p['stories'][fid] = s
            p['ficIds'].append(fid)
        p['stories'][fid]['title'], p['stories'][fid]['author'] = title, author
    return p


SAME_TITLE_A = 'Romeo and Juliet: The Untold Story of Verona'
SAME_TITLE_B = 'Verona After Dark, a Very Long Title'


def project_same_titles() -> dict:
    """Five compared fanfics: three with one long title by different authors, two with another and no author, so the
    labels differ only in their ' (by …)' / ' (2)' ends."""
    return _retitle(example_project(), [(SAME_TITLE_A, 'alice'), (SAME_TITLE_A, 'bob'), (SAME_TITLE_B, ''),
                                        (SAME_TITLE_A, 'carol'), (SAME_TITLE_B, '')])


def project_three_juliets() -> dict:
    """Three compared fanfics titled `Romeo and Juliet` by different authors."""
    return _retitle(example_project(), [('Romeo and Juliet', 'ann'), ('Romeo and Juliet', 'bea'),
                                        ('Romeo and Juliet', 'cy')])


EMOJI_TITLES = ['Verona ' + '\U0001F1EE\U0001F1F9' * 7, 'Roses ' + '\U0001F339' * 10,
                'Star-crossed lovers ' + '\U0001F4AB' * 6]


def project_emoji_titles() -> dict:
    """Fanfic titles that end in flags and emoji, so fitting has to cut among them."""
    return _retitle(example_project(), [(t, '') for t in EMOJI_TITLES])


LONG_TOKEN = 'romeo_and_juliet_alternate_universe_collection'
LONG_URL = 'https://archiveofourown.org/works/12345678/chapters/98765432'


def project_long_tokens() -> dict:
    """Unbroken long words: an underscored project name, a one-word fanfic title and author, and a URL in a verdict
    and a divergence note."""
    p = example_project()
    p['name'] = LONG_TOKEN
    fa = p['stories']['fa']
    fa['title'] = 'Wakebeforedawnandneverletthemgoagainnotevenonceinthetomb'
    fa['author'] = 'x' * 120
    fa['al']['verdict'] = f'Close retelling; see {LONG_URL}'
    fa['al']['divergence'] = f'It departs at the vault ({LONG_URL}).'
    return p


def project_big_positions() -> dict:
    """Two matched fanfic beats at position 1e308 (finite, so import keeps it): their shifts add up past the float
    range, so the fanfic's drift is infinite."""
    p = example_project()
    f = p['stories']['fa']
    m = [e for e in f['an']['events'] if (f['al']['beats'].get(e['id']) or {}).get('o')]
    m[0]['pos'] = m[1]['pos'] = 1e308
    return p


# the first characters that make a CSV text cell get the formula guard (REPORT.md 4.4)
FORMULA_SIGNS = ['=', '+', '-', '@', '\t', '\r', '\uff1d', '\uff0b', '\uff0d', '\uff20']


def project_formula_signs(sign: str) -> dict:
    """The example with user texts that start with `sign`: every fanfic title (so every fanfic label, which also heads
    columns), an author, a canon beat title, a fanfic beat title, a character name, role, kept trait and note, the
    original's first theme (where the comparisons list it too) and an added theme."""
    p = example_project()
    st = p['stories']
    o = st['o1']['an']
    fa = st['fa']
    for fid in p['ficIds']:
        st[fid]['title'] = sign + st[fid]['title']
    fa['author'] = sign + fa['author']
    o['events'][0]['title'] = sign + o['events'][0]['title']
    fa['an']['events'][0]['title'] = sign + fa['an']['events'][0]['title']
    o['chars'][0]['name'] = sign + o['chars'][0]['name']
    o['chars'][0]['role'] = sign + o['chars'][0]['role']
    ac = fa['al']['chars'][0]
    ac['kept'][0] = sign + ac['kept'][0]
    ac['note'] = sign + ac['note']
    theme = o['themes'][0]
    o['themes'][0] = sign + theme
    for fid in p['ficIds']:
        th = st[fid]['al']['themes']
        for part in ('shared', 'dropped'):
            th[part] = [sign + t if t == theme else t for t in th[part]]
    fa['al']['themes']['added'][0] = sign + fa['al']['themes']['added'][0]
    return p


# a formula after a separator in the middle of a text (REPORT.md 4.4): a spreadsheet that splits on that separator
# starts a new cell with it unless the text cell is quoted, and one that does not split on commas (';' or tab only)
# starts one after any ';' or tab and a new row after any line break, quoted or not; '";' and ';"' try to end or skip
# the quotes
SEPARATOR_FORMULAS = {'beat1': "Brawl;=cmd|' /C calc'!A0", 'beat2': 'Rosaline\t=1+1', 'beat3': 'Paris\r\n@13;x',
                      'role': 'protagonist;=2+3', 'role2': 'x;"=11+11;', 'fa': 'Juliet Lives;=4+4',
                      'fb': 'Nurse =5+5', 'fc': 'Roasters|=6+6', 'fbeat': 'Lark:@SUM(1)', 'fbbeat': '";=10+10;',
                      'note': 'calm,=7+7\n=12+12;\n- bullet', 'theme': 'mercy;-8+8', 'author': 'ann\t+9+9'}


def project_separator_formulas() -> dict:
    """The example with the SEPARATOR_FORMULAS texts as canon beat 1-3's titles, character 1's and 2's roles, the
    fanfic titles, fa's and fb's first beat titles, fa's first character note, its first added theme and its author."""
    p = example_project()
    st = p['stories']
    o = st['o1']['an']
    fa = st['fa']
    t = SEPARATOR_FORMULAS
    for i in range(3):
        o['events'][i]['title'] = t[f'beat{i + 1}']
    o['chars'][0]['role'], o['chars'][1]['role'] = t['role'], t['role2']
    for fid in p['ficIds']:
        st[fid]['title'] = t[fid]
    fa['an']['events'][0]['title'] = t['fbeat']
    st['fb']['an']['events'][0]['title'] = t['fbbeat']
    fa['al']['chars'][0]['note'] = t['note']
    fa['al']['themes']['added'][0] = t['theme']
    fa['author'] = t['author']
    return p


RENDER_CASES = {
    'example': example_project, 'big': make_big_project, 'none-compared': project_none_compared,
    'one-fic': project_one_fic, 'mixed': project_mixed, 'two-compared': project_two_compared,
    'long-titles': project_long_titles, 'zero-events': project_zero_events, 'no-fics': project_no_fics,
    'same-titles': project_same_titles, 'emoji-titles': project_emoji_titles, 'long-tokens': project_long_tokens,
}


# ---------------------------------------------------------------- tests of the builders

def test_big_project_is_normalized_and_deterministic():
    p = make_big_project()
    assert hydrate(p) == p
    q, fixes = normalize_import(copy.deepcopy(p))
    assert fixes == 0 and q == p
    assert make_big_project() == p
    o = p['stories']['o1']['an']
    assert len(o['events']) == 200 and len(o['chars']) == 12 and len(o['themes']) == 8
    assert sum(e['weight'] == 'major' for e in o['events']) == 50
    assert len(p['ficIds']) == 22 and p['stories']['fs']['al']['stale'] is True and p['stories']['fn']['al'] is None
    titles = [p['stories'][f]['title'] for f in p['ficIds'][:20]]
    assert min(map(len, titles)) <= 3 and max(map(len, titles)) >= 80
    assert any(not t.isascii() for t in titles) and any('&' in t or '<' in t for t in titles)


def test_edge_projects_are_normalized():
    for make in (project_no_fics, project_none_compared, project_one_fic, project_one_compared, project_mixed,
                 project_two_compared, project_long_titles, project_zero_events, project_thirty, project_same_titles,
                 project_three_juliets, project_emoji_titles, project_long_tokens, project_big_positions):
        p = make()
        q, fixes = normalize_import(copy.deepcopy(p))
        assert fixes == 0, make.__name__
    for sign in FORMULA_SIGNS:
        p = project_formula_signs(sign)
        q, fixes = normalize_import(copy.deepcopy(p))
        assert fixes == 0 and q == p, repr(sign)
    p = project_separator_formulas()
    q, fixes = normalize_import(copy.deepcopy(p))
    assert fixes == 0 and q == p
