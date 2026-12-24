"""Every user-visible literal of the browser version is still produced by the port, or design section 10 says it
changed or was removed (design 10.3, D23).

`tests/golden/strings/fix3-literals.json` lists fix3's literals (page: index.html, server: server.mjs), with `<…>` where
the source had a template placeholder; `fates.json` is design 10.1/10.2 as data. A literal passes when it occurs in the
port's sources of its pool (placeholders match any short run of text, so `${x}`, `{x}` and `' + x + '` all fit), or
when a `changed` or `removed` row of the fates table names it.
"""
from __future__ import annotations

import ast
import hashlib
import html
import json
import re
from functools import cache
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'canon_beat_mapper'
GOLDEN = Path(__file__).parent / 'golden' / 'strings'
WEB_FILES = ['web/index.html', 'web/app/base.js', 'web/app/net.js', 'web/app/view.js', 'web/app/dialogs.js',
             'web/app/main.js']
# modules that write text the page shows: design 10.3's list, plus the modules the queue's and the ops' refusals,
# the import messages and the job notes moved to (they were page code in the browser version)
PAGE_MODULES = ['errors.py', 'jobrun.py', 'llm.py', 'providers/__init__.py', 'queue.py', 'ops.py', 'api.py',
                'normalize.py', 'store.py', 'engines.py']
# modules that write what server.mjs wrote: design 10.3's list, plus the model-call errors moved out of the providers
SERVER_MODULES = ['cli.py', 'server.py', 'api.py', 'app.py', 'settings.py', 'engines.py', 'events.py', 'errors.py',
                  'llm.py', 'providers/__init__.py', 'providers/anthropic.py', 'providers/ollama.py',
                  'providers/semaphore.py']
GAP = '.{0,300}?'      # what a placeholder may stand for in a source
# literals the matching cannot see, with the reason each is in order
EXCEPTIONS = {
    ('server', 'Canon Beat Mapper is running at http://<…>:<…>/<…>'):
        'app.py prints it from App.url(); tests/api checks the line',
}
# the glue of a text put together from pieces in a script: 'a ' + 'b', 'a ' + (x || `b`)
JS_GLUE = re.compile(r"""(['"`])\s*\+\s*(?:\(\s*[^'"`()]{0,80}?\|\|\s*)?(['"`])""")
MAX_ALTS = 64


def squash(s: str) -> str:
    return re.sub(r'\s+', ' ', s).strip()


def _alts(node: ast.AST) -> list[str] | None:
    """The texts a string expression can give (f-string fields and other values as `{}`), None if it is none."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return [''.join(v.value if isinstance(v, ast.Constant) else '{}' for v in node.values)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _alts(node.left), _alts(node.right)
        if left is None and right is None:
            return None
        return [x + y for x in left or ['{}'] for y in right or ['{}']][:MAX_ALTS]
    if isinstance(node, ast.IfExp):
        body, orelse = _alts(node.body), _alts(node.orelse)
        return None if body is None and orelse is None else ((body or ['{}']) + (orelse or ['{}']))[:MAX_ALTS]
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        parts = [_alts(v) for v in node.values]
        return None if all(p is None for p in parts) else [t for p in parts for t in p or ['{}']][:MAX_ALTS]
    return None


def python_texts(src: str) -> str:
    """Every text a string expression of a Python module can give, one per line."""
    return '\n'.join(t for node in ast.walk(ast.parse(src)) for t in _alts(node) or [])


@cache
def haystacks(rel: str) -> tuple[str, ...]:
    """The forms of one source file a literal is looked for in, whitespace squashed: the source as it is, and the
    texts it puts together from pieces (Python: every text a string expression can give; scripts: the source with
    the glue between pieces removed)."""
    path = PKG / rel
    if not path.is_file():
        return ()
    src = path.read_text('utf-8')
    if rel.endswith('.py'):
        return tuple(squash(f) for f in [src]) + tuple(squash(t) for t in python_texts(src).split('\n'))
    unescaped = src.replace("\\'", "'").replace('\\"', '"')
    return tuple(squash(f) for f in [unescaped, html.unescape(unescaped), JS_GLUE.sub('', unescaped)])


@cache
def pattern(text: str) -> tuple[str, re.Pattern]:
    """The longest fixed piece of a literal (a quick test before the regex) and the literal as a regex."""
    parts = squash(text).split('<…>')
    return max(parts, key=len), re.compile(GAP.join(re.escape(p) for p in parts), re.S)


def found(entry: dict, files: list[str]) -> bool:
    needles = [n for n in (entry['text'], entry.get('raw')) if n and squash(n).replace('<…>', '')]
    if not needles:
        return True       # nothing but placeholders: nothing to look for
    for n in needles:
        piece, rx = pattern(n)
        if any(piece in h and rx.search(h) for f in files for h in haystacks(f)):
            return True
    return False


def load(name: str) -> dict:
    return json.loads((GOLDEN / name).read_text('utf-8'))


@cache
def gone_literals() -> frozenset[tuple[str, str]]:
    """(pool, text) of every literal a `changed` or `removed` row names."""
    return frozenset((lit['pool'], lit['text']) for row in load('fates.json')['rows']
                     if row['fate'] in ('changed', 'removed') for lit in row['literals'])


def missing(pool: str, files: list[str]) -> list[str]:
    gone = gone_literals() | EXCEPTIONS.keys()
    return [e['text'] for e in load('fix3-literals.json')[pool]
            if (pool, e['text']) not in gone and not found(e, files)]


def test_fates_match_the_design() -> None:
    """fates.json was made from the current DESIGN.md 10.1-10.2 (rerun fates.py as tests/golden/SOURCE.md says when
    those tables change)."""
    design = (PKG.parent / 'docs' / 'port' / 'DESIGN.md').read_text('utf-8')
    section = design[design.index('### 10.1'):design.index('### 10.3')]
    assert load('fates.json')['sectionSha256'] == hashlib.sha256(section.encode('utf-8')).hexdigest()


def test_goldens_have_their_shape() -> None:
    lits, fates = load('fix3-literals.json'), load('fates.json')
    assert lits['placeholder'] == fates['placeholder'] == '<…>'
    assert lits['page'] and lits['server'] and fates['rows']
    known = {(pool, e['text']) for pool in ('page', 'server') for e in lits[pool]}
    unknown = [lit for row in fates['rows'] for lit in row['literals'] if (lit['pool'], lit['text']) not in known]
    assert not unknown, unknown


@pytest.mark.parametrize('rel', WEB_FILES)
def test_page_file_exists(rel: str) -> None:
    assert (PKG / rel).is_file(), f'{rel} is missing'


def test_page_literals_kept_or_listed() -> None:
    absent = missing('page', WEB_FILES + PAGE_MODULES)
    assert not absent, 'fix3 page texts that are neither in the port nor in design 10.1:\n' + '\n'.join(absent)


def test_server_literals_kept_or_listed() -> None:
    absent = missing('server', SERVER_MODULES)
    assert not absent, 'server.mjs texts that are neither in the port nor in design 10.2:\n' + '\n'.join(absent)


def test_new_page_texts_present() -> None:
    """The new page texts of design 10.1 that WP7's files show."""
    page = ' '.join(h for f in WEB_FILES[:3] + WEB_FILES[5:] for h in haystacks(f))
    for text in ['Connecting…', 'Saved on this computer', 'Not connected', 'Loading project…',
                 'Example project. Your edits become a new project saved on this computer.',
                 'Canon Beat Mapper is not answering, so that change was not saved.', 'Undone.',
                 'Undone in part: some of it was changed since, in another tab or by an analysis or comparison.',
                 'Nothing was undone: it was all changed since, in another tab or by an analysis or comparison.',
                 '“<…>” and every text in it will be removed from this computer. Save a project file first if you may '
                 'want it back.',
                 'projects from the browser version are stored in this browser.',
                 '1 project from the browser version is stored in this browser.', 'Import them', 'Dismiss',
                 'Imported <…> projects.', 'Imported <…> of <…> projects. The others could not be read.',
                 'Canon Beat Mapper runs as a small program on your computer, and this page needs it. To start it, '
                 'open a terminal in the Canon Beat Mapper folder, activate its environment if you made one '
                 '(<…>. .venv/bin/activate<…>, Windows <…>.venv\\Scripts\\activate<…>), and run: '
                 '<…>python -m canon_beat_mapper<…> — then open the address it prints (normally '
                 '<…>http://127.0.0.1:8787/<…>).', 'Try again',
                 'Comparison report', 'HTML with graphs and summaries of every difference; prints to PDF',
                 'Report bundle', 'ZIP with the comparison report, each graph as SVG and the numbers as CSV']:
        assert pattern(text)[1].search(page), text
    dialog = ' '.join(haystacks('web/app/dialogs.js'))
    assert pattern("Downloads aren't available in this view. Export the comparison report instead.")[1].search(dialog)
