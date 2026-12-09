"""Checks that stringify.mjs evaluates the same cases as tests/test_jscompat.py (names, expressions, log inputs).
Usage: python check_cases.py <repository>     (run with the repository's Python)"""
import json
import subprocess
import sys

sys.path.insert(0, sys.argv[1])
from tests.test_jscompat import LOG_CASES, NUMBER_CASES, STRINGIFY_CASES  # noqa: E402

script = ("import('./stringify.mjs').then(m => console.log(JSON.stringify("
          "{s: m.STRINGIFY, n: m.NUMBERS, l: m.LOGS})))")
here = __file__.rsplit('/', 1)[0] or '.'
js = json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, cwd=here).stdout)
assert js['s'] == {k: v[0] for k, v in STRINGIFY_CASES.items()}, 'STRINGIFY_CASES differ'
assert js['n'] == [v[0] for v in NUMBER_CASES.values()] and list(NUMBER_CASES) == js['n'], 'NUMBER_CASES differ'
assert js['l'] == [x for x, _ in LOG_CASES], 'LOG_CASES differ'
print('cases agree:', len(js['s']), 'stringify,', len(js['n']), 'numbers,', len(js['l']), 'logs')
