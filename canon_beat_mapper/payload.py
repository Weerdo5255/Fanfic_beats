"""What the page receives: the project view (stored project without story texts, plus derived fields, scores and
verdicts), the answer shape of ops and project reads, and the fanfics of other projects for the copy picker."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import scoring
from .errors import ApiError
from .example import EXAMPLE_ID, EXAMPLE_PNAME, make_sample
from .jscompat import js_trim, js_truthy, u16len, word_count
from .model import al_fp, an_fp
from .normalize import serialize

if TYPE_CHECKING:
    from .store import ProjectStore
    from .undo import UndoStore


def project_view(p: dict, *, sample: bool = False) -> dict:
    """The ProjectView of design section 7: serialize order, each story without `text` but with words, chars,
    hasText and the fingerprints anFp and alFp; then rev (0 when p has none), sample, scores ({fid: score with
    the divergence beat as its id, or None}) and verdicts ({fid: text})."""
    v = serialize(p)
    for s in v['stories'].values():         # fresh dicts made by serialize: p is not changed
        text = s.pop('text')
        s['words'] = word_count(text)
        s['chars'] = u16len(text)
        s['hasText'] = js_trim(text) != ''
        s['anFp'] = an_fp(s)
        s['alFp'] = al_fp(s)
    v['rev'] = p.get('rev', 0)
    v['sample'] = sample
    sc = scoring.compute_all(p)
    v['scores'] = {fid: scoring.score_view(s) for fid, s in sc.items()}
    v['verdicts'] = scoring.verdicts(p, sc)
    return v


def answer(p: dict, client: str | None, undo: UndoStore, *, sample: bool = False, result: Any = None,
           project: bool = True) -> dict:
    """The op answer (design 5.3) for project p: {pid, rev, project?, result?, undo: {available}}. `project`
    False leaves the view out (the op changed nothing); `result` None leaves it out (project reads)."""
    out: dict[str, Any] = {'pid': p['id'], 'rev': p.get('rev', 0)}
    if project:
        out['project'] = project_view(p, sample=sample)
    if result is not None:
        out['result'] = result
    out['undo'] = {'available': bool(client) and undo.available(client, p['id'])}
    return out


def _entry(pid: str, pname: Any, s: dict, analysed: bool) -> dict:
    return {'pid': pid, 'pname': pname, 'sid': s.get('id'), 'title': s.get('title'), 'author': s.get('author'),
            'analysed': analysed}


def fanfics(store: ProjectStore, exclude: str | None) -> list[dict]:
    """The fanfics the copy picker offers: every fanfic of every stored project except `exclude`, in list order
    and story order, then the example's fanfics unless `exclude` is the example. Unreadable projects are left out."""
    out = []
    for item in store.list():
        if item['id'] == exclude:
            continue
        try:
            p = store.get(item['id'])
        except ApiError:
            continue
        out.extend(_entry(p['id'], p.get('name'), s, js_truthy(s.get('an')))
                   for s in p['stories'].values() if isinstance(s, dict) and s.get('role') == 'fanfic')
    if exclude != EXAMPLE_ID:
        ex = make_sample()
        out.extend(_entry(EXAMPLE_ID, EXAMPLE_PNAME, ex['stories'][fid], True) for fid in ex['ficIds'])
    return out
