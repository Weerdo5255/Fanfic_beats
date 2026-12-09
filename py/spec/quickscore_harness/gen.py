import json, random, sys
sys.path.insert(0, '/tmp/claude-0/s/774633803909/scratchpad/py/spec')
import quickscore_ref as q
R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
names = ['Romeo', 'Juliet', 'Lord Capulet', 'Capulet', 'Friar Laurence', 'Mercutio', 'Tybalt', 'Paris', 'Count Paris', 'the Nurse', 'Nurse', 'Verona', 'Mantua', 'Mr. Smith', 'Anna-Marie', "O'Brien", 'Jean de Valois', 'Romeo’s', "Juliet's", 'Capulets', 'Montagues', 'Mia', 'Mias', 'Zoë', 'Ångström', '𐐀lpha', 'Bob', 'Bobs', 'Lady Montague', 'Montague', 'Prince Escalus', 'Escalus']
syn_words = [w for ws in q.SYNG.values() for w in ws.split(' ')]
traits = sorted(q.TRAITW)
fillers = 'and then went to the market with a lot of things over the hill in the morning because it was raining softly but nobody cared about the old house near the river constructor toString valueOf --- ’’’ café naïve 12 42nd'.split(' ')
mot_verbs = ['wants', 'wanted', 'hopes', 'vowed', 'swore', 'decides', 'refuses', 'needs', 'Plans', 'TRIES', 'determined', 'promised']
mot_obj = ['to', 'for', 'that', 'To', 'FOR']
cues = ['suddenly', 'Finally', 'however', 'at last', 'in the end', 'But', 'instead']
starts = ['', '', '', 'Then ', 'Later, ', 'Meanwhile ', 'So ', 'The next day, ', '"', '“', '‘', '(', '— ', 'In ', 'At last ']
ends = ['.', '.', '.', '!', '?', '...', '?!', '."', '.”', '!’', '.)', '', '\n', '…']
ws_seps = [' '] * 30 + ['  ', ' ', ' ', '﻿', '\x85', '\x1c', '\t', '　']
places = ['in', 'into', 'from', 'to', 'at', 'across', 'toward', 'reaches', 'leaves', 'leave']
def word():
    r = R.random()
    if r < .18: return R.choice(names)
    if r < .45: return R.choice(syn_words)
    if r < .55: return R.choice(traits)
    if r < .6: return R.choice(places) + ' ' + R.choice(['the ', '']) + R.choice(names)
    if r < .64: return R.choice(cues)
    if r < .68: return R.choice(mot_verbs) + ' ' + R.choice(mot_obj) + ' ' + ' '.join(R.choice(fillers + syn_words) for _ in range(R.randint(1, 25)))
    if r < .70: return R.choice(['😀', '🌹', '𝔄', 'İstanbul', 'K'])
    return R.choice(fillers)
def sentence():
    n = R.randint(1, 30)
    out = R.choice(starts)
    for i in range(n):
        out += word() + (R.choice(ws_seps) if i < n - 1 else '')
        if R.random() < .05: out += ','
    return out + R.choice(ends)
def text():
    k = R.choice([0, 1, 2, 3, 5, 8, 12, 20, 35, 39, 40, 41, 60, 90, 130])
    parts = []
    for i in range(k):
        parts.append(sentence())
        parts.append(R.choice([' ', ' ', ' ', '\n', '\n\n', '\r\n', '  ', '']))
    return ''.join(parts)
texts = [text() for _ in range(int(sys.argv[2]) if len(sys.argv) > 2 else 60)]
texts += ['', '   ', 'Hi.', 'A.', '...', '\n\n\n', 'Romeo. Romeo. Romeo met Juliet.', 'x' * 5000, 'Ann met Bob. Bob met Ann. Then Ann killed Bob.']
json.dump({'texts': texts}, open(sys.argv[3] if len(sys.argv) > 3 else 'cases.json', 'w'))
