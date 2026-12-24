"""The /api routes (design 5.2, 6): the route table, request checks and one handler per route. The handlers call
the store, ops, queue and engines; server.py does the guards, bodies and answers."""
from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, NamedTuple

from . import __version__, server
from .errors import ApiError, LlmError
from .example import EXAMPLE_ID, make_sample
from .exports import MIME, build_export, file_name, local_date_text
from .jscompat import js_num, js_truthy, now_iso, now_ms, parse_json, u16slice
from .mapsvg import export_svg
from .model import CLIENT_ID, ENGINES, SAFE_ID, SERVER_ENGINES, orig
from .normalize import NOT_A_FILE, hydrate
from .payload import answer, fanfics
from .providers import CancelToken, run_provider, validate_job
from .queue import BAD_ENGINE, BULK, COMMANDS, KINDS
from .settings import PROVIDERS, js_number, validate_settings

if TYPE_CHECKING:
    from .app import App
    from .server import Handler, NdjsonStream

MIB = 1 << 20
LIMIT = 8 * MIB
BIG_LIMIT = 64 * MIB           # new project, import and the ops that carry a story text (D22)
BIG_OPS = ('add_fanfic', 'edit_story')
EVENTS_PING_S = 15.0
EVENTS_WAIT_S = 1.0            # how long a stream waits for a line before it checks the socket and its Conn

PROJECT_GONE = 'That project was deleted.'
STORY_GONE = 'That text is no longer in this project.'
NOT_ANALYSED = 'Analyse the original first.'
ENGINE_FORM = '"engine" must be "api" or "ollama".'
PROVIDER_FORM = '"provider" must be "anthropic" or "ollama".'


class Route(NamedTuple):
    """One API route: its methods, path pattern, handler and body limit (bytes, or a function of the match)."""
    methods: tuple[str, ...]
    pattern: re.Pattern
    handler: Callable[..., Any]
    limit: int | Callable[[re.Match], int]


class _Empty(Exception):
    """A bulk request on the example that would queue nothing: answered without storing the example."""


# ---------------------------------------------------------------- request values

def _invalid(message: str) -> ApiError:
    return ApiError(400, 'invalid', message)


def _client(app: App, value: Any, required: bool = True) -> str | None:
    """A client id from the body or the query; it counts as that client's activity."""
    if isinstance(value, str) and CLIENT_ID.match(value):
        app.hub.touch(value)
        return value
    if required:
        raise _invalid('Missing client id.')
    return None


def _pid(pid: str) -> str:
    if pid != EXAMPLE_ID and not SAFE_ID.match(pid):
        raise ApiError(410, 'gone', PROJECT_GONE)
    return pid


def _sid(sid: str) -> str:
    if not SAFE_ID.match(sid):
        raise ApiError(410, 'gone', STORY_GONE)
    return sid


def _json_body(h: Handler) -> dict:
    """The request body as a JSON object (400 invalid otherwise), within the route's size limit."""
    data = server.read_body(h, h.body_limit)
    try:
        body = parse_json(data.decode('utf-8'))
    except (ValueError, RecursionError):        # UnicodeDecodeError is a ValueError
        raise _invalid('The request body is not valid JSON.') from None
    if not isinstance(body, dict):
        raise _invalid('The request body must be a JSON object.')
    return body


def _opt(body: dict, name: str, kind: type, what: str) -> Any:
    v = body.get(name)
    if v is not None and (not isinstance(v, kind) or (kind is not bool and isinstance(v, bool))):
        raise _invalid(f'"{name}" must be {what}.')
    return v


def _engine_of(query_or_body: dict) -> str:
    """The engine of /api/models and /api/test: `engine` (api, ollama) or the older `provider` form."""
    if 'engine' not in query_or_body and 'provider' in query_or_body:
        provider = query_or_body['provider']
        if provider not in PROVIDERS:
            raise _invalid(PROVIDER_FORM)
        return 'api' if provider == 'anthropic' else 'ollama'
    eng = query_or_body.get('engine')
    if eng not in SERVER_ENGINES:
        raise _invalid(ENGINE_FORM)
    return eng


def _job_engine(app: App, eng: Any, model: Any) -> tuple[str, str]:
    """Step 3 of design 4.6 (the queue does the same): the engine and model a job gets, with the defaults."""
    if eng is None:
        eng = app.engines.default_engine()
    if not (isinstance(eng, str) and eng in ENGINES):
        raise ApiError(400, 'bad_engine', BAD_ENGINE)
    if eng not in SERVER_ENGINES:
        return eng, ''
    if model is None:
        model = app.engines.default_model(eng)
    if not isinstance(model, str):
        raise _invalid('"model" must be a string.')
    return eng, model


# ---------------------------------------------------------------- engines and settings

def get_config(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    if q.get('probe') == '1':
        since = now_ms()
        for fut in [app.engines.probe(p, since) for p in PROVIDERS]:
            fut.result()
    else:
        app.engines.refresh_stale()     # answer now; old results are refreshed in the background
    return app.engines.config_payload()


def get_models(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    return app.engines.models(_engine_of(q))


def post_test(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    return app.engines.test(_engine_of(_json_body(h)))


def post_settings(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    updates = validate_settings(_json_body(h))
    since = now_ms()
    if updates:
        app.settings.write(updates)
    else:
        app.settings.config(force=True)
    for fut in [app.engines.probe(p, since) for p in PROVIDERS]:
        fut.result()
    return app.engines.config_payload()


def post_prefs(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    body = _json_body(h)
    _client(app, body.get('client'))
    eng = body.get('engine')
    if eng is not None and eng not in ENGINES:
        raise ApiError(400, 'bad_engine', BAD_ENGINE)
    model = _opt(body, 'model', str, 'a string')
    models = _opt(body, 'models', dict, 'an object')

    def fn(d: dict) -> None:
        if eng is not None:
            d['engine'] = eng
            if model is not None and eng in SERVER_ENGINES:
                d['models'][eng] = model
        for e in SERVER_ENGINES:
            if isinstance((models or {}).get(e), str):
                d['models'][e] = models[e]
    if app.prefs.update(fn):
        app.engines.publish()
    payload = app.engines.config_payload()
    return {'defaults': payload['defaults'], 'prefs': payload['prefs']}


class _LlmSink:
    """Writes a model request's progress as the NDJSON lines of server.md 7.3."""

    def __init__(self, out: NdjsonStream, cancel: CancelToken) -> None:
        self.out = out
        self.cancel = cancel

    def queued(self, ahead: int) -> None:
        self.out.send({'type': 'queued', 'ahead': ahead})

    def start(self, provider: str, model: str) -> None:
        self.out.send({'type': 'start', 'provider': provider, 'model': model})

    def progress(self, chars: int, phase: str) -> None:
        self.out.send({'type': 'progress', 'chars': chars, 'phase': phase})

    def retry(self, attempt: int, wait_ms: int, message: str) -> None:
        self.out.send({'type': 'retry', 'attempt': attempt, 'waitMs': wait_ms, 'message': message})


def post_llm(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    """The diagnostic model call of server.md 7: one request streamed as NDJSON; closing it cancels the call."""
    job = validate_job(_json_body(h))
    token = CancelToken()
    out = server.NdjsonStream(h, token.cancel)
    app.llm_calls.add(token)
    try:
        result = run_provider(job['provider'], job, app.settings, _LlmSink(out, token))
        out.send({'type': 'done', **result})
    except LlmError as e:
        out.send({'type': 'error', 'code': e.code, 'message': e.message, **({'status': e.status} if e.status else {})})
    finally:
        app.llm_calls.discard(token)
        out.end()
    return None


# ---------------------------------------------------------------- the event stream

def get_events(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    """GET /api/events (design 6.1): hello and the snapshots, then every published event, a ping after 15 s of
    silence; it ends when the client goes away, another stream of the same client opens, or the program stops."""
    client = _client(app, q.get('client'))
    ping_s = app.events_ping_s
    conn = app.hub.connect(client)
    out = None
    try:
        out = server.NdjsonStream(h, None)
        app.hub.begin(conn, [
            ('hello', {'now': now_ms(), 'clientId': client, 'serverVersion': __version__, 'started': app.started}),
            ('config', app.engines.config_payload()),
            ('projects', {'list': app.store.list()}),
            ('jobs', app.queue.snapshot())])
        checked = time.monotonic()
        while True:
            line = conn.next_line(EVENTS_WAIT_S)
            if conn.dead:
                break
            if line is not None and not out.write_line(line):
                break
            now = time.monotonic()
            if line is None or now - checked >= EVENTS_WAIT_S:
                if out.peer_closed():
                    break
                checked = now
            if now - out.last_write >= ping_s and not out.send({'type': 'ping', 'now': now_ms()}):
                break
    finally:
        app.hub.disconnect(conn)
        if out is not None:
            out.end()
    return None


# ---------------------------------------------------------------- projects

def _example() -> dict:
    return hydrate(make_sample())


def _project(app: App, pid: str) -> dict:
    """The example or the stored project (410 gone, 500 read_failed)."""
    return _example() if pid == EXAMPLE_ID else app.store.get(pid)


def list_projects(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    _client(app, q.get('client'), required=False)
    return {'projects': app.store.list()}


def create_project(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    body = _json_body(h)
    return app.ops.create_project(_client(app, body.get('client')), body)


def get_project(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    pid = _pid(m['pid'])
    client = _client(app, q.get('client'))
    if q.get('open') == '1':
        # opening or switching projects clears this client's undo history, as the browser version did; opening
        # the example also forgets the project its edits made, so the next edit starts from a fresh copy
        app.undo.drop_client(client)
        if pid == EXAMPLE_ID:
            app.ops.forget_client(client)
    if pid == EXAMPLE_ID:
        return answer(_example(), client, app.undo, sample=True)
    return answer(app.store.get(pid), client, app.undo)


def delete_project(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    pid = _pid(m['pid'])
    return app.ops.delete_project(pid, _client(app, q.get('client')))


def get_story_text(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    pid, sid = _pid(m['pid']), _sid(m['sid'])
    _client(app, q.get('client'), required=False)
    p = _project(app, pid)
    s = p['stories'].get(sid)
    if not isinstance(s, dict):
        raise ApiError(410, 'gone', STORY_GONE)
    return {'pid': pid, 'sid': sid, 'rev': p.get('rev', 0), 'text': s.get('text') or ''}


def _op_limit(m: re.Match) -> int:
    return BIG_LIMIT if m['name'] in BIG_OPS else LIMIT


def post_op(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    pid = _pid(m['pid'])
    body = _json_body(h)
    return app.ops.run(pid, m['name'], _client(app, body.get('client')), body)


def export_file(p: dict, kind: str, *, zoom: Any = 1, fic: str | None = None,
                date_text: str | None = None) -> tuple[bytes, str, str, tuple[str, str] | None]:
    """One export of a project (design 9.1): (bytes, Content-Type, file name, (width, height) of the map for svg).
    Kinds: svg, html, md, csv, json, and the comparison report: report (HTML) and reportzip (the ZIP bundle,
    REPORT.md). Shared by route 14 and the command line, so both write the same bytes."""
    if kind not in MIME:
        raise _invalid('Unknown export kind.')
    if fic not in p['ficIds'] or not isinstance(p['stories'].get(fic), dict):
        fic = None
    date_text = u16slice(date_text, 0, 100) if date_text else local_date_text()
    if kind != 'svg':
        data, ctype, name = build_export(p, kind, zoom=zoom, fic=fic, date_text=date_text, now_iso=now_iso())
        return data, ctype, name, None
    o = orig(p)
    if not (o and js_truthy(o.get('an'))):
        raise ApiError(409, 'not_analysed', NOT_ANALYSED)
    svg = export_svg(p, None, zoom, fic)
    return svg['svg'].encode('utf-8'), MIME[kind] + '; charset=utf-8', file_name(p, kind), \
        (js_num(svg['W']), js_num(svg['H']))


def zoom_arg(v: str | None) -> float:
    """The zoom query value as a number (1 when it is missing or not a number; export_zoom clamps it)."""
    if v is None or not v.strip():
        return 1
    z = js_number(v)
    return 1 if math.isnan(z) else z


def get_export(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    pid, kind = _pid(m['pid']), m['kind']
    _client(app, q.get('client'), required=False)
    p = _project(app, pid)
    data, ctype, name, size = export_file(p, kind, zoom=zoom_arg(q.get('zoom')), fic=q.get('fic'),
                                          date_text=q.get('date'))
    headers = {'Content-Type': ctype, 'Content-Disposition': f'attachment; filename="{name}"',
               'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
    if size:
        headers['X-CBM-Width'], headers['X-CBM-Height'] = size
    server.send_bytes(h, 200, data, headers)
    return None


def post_import(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    client = _client(app, q.get('client'))
    data = server.read_body(h, h.body_limit)
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise _invalid(NOT_A_FILE) from None
    return app.ops.import_file(client, text)


def get_fanfics(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    _client(app, q.get('client'), required=False)
    return {'fanfics': fanfics(app.store, q.get('exclude'))}


# ---------------------------------------------------------------- jobs

def get_jobs(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    _client(app, q.get('client'), required=False)
    return app.queue.snapshot()


def _job_args(body: dict) -> dict:
    """eng, model, deep and remember of an enqueue body (the queue checks the engine and model)."""
    return {'eng': body.get('eng'), 'model': body.get('model'),
            'deep': bool(_opt(body, 'deep', bool, 'true or false')),
            'remember': bool(_opt(body, 'remember', bool, 'true or false'))}


def _job_pid(body: dict) -> str:
    pid = body.get('pid')
    if not isinstance(pid, str):
        raise ApiError(410, 'gone', PROJECT_GONE)
    return _pid(pid)


def post_job(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    """POST /api/jobs (design 4.6). On the example, the checks run against the example in memory first, so a refusal
    stores nothing; then the example becomes this client's project and the job is queued there."""
    body = _json_body(h)
    client = _client(app, body.get('client'))
    kind = body.get('kind')
    if kind not in KINDS:
        raise _invalid('Unknown job kind.')
    pid = _job_pid(body)
    sid = body.get('sid')
    if not isinstance(sid, str):
        raise ApiError(410, 'gone', STORY_GONE)
    args = _job_args(body)
    if pid != EXAMPLE_ID:
        return app.queue.enqueue(client, pid, kind, sid, **args)

    def check(p: dict) -> None:
        _job_engine(app, args['eng'], args['model'])
        app.queue.check(p, kind, sid)

    with app.ops.client_lock(client):
        real, view = app.ops.resolve_or_materialize(pid, client, check)
        out = app.queue.enqueue(client, real, kind, sid, **args)
    if view is not None:
        out['project'] = view
    return out


def post_bulk(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    """POST /api/jobs/bulk (design 4.7). On the example, a selection that is empty answers n 0 and stores nothing."""
    body = _json_body(h)
    client = _client(app, body.get('client'))
    pid = _job_pid(body)
    which = body.get('which')
    if which not in BULK:
        raise _invalid('"which" must be "unanalysed" or "compare-all".')
    eng, model = body.get('eng'), body.get('model')
    if pid != EXAMPLE_ID:
        return app.queue.bulk(client, pid, which, eng=eng, model=model)

    def check(p: dict) -> None:
        _job_engine(app, eng, model)
        if not app.queue.bulk_items(p, which):
            raise _Empty()

    with app.ops.client_lock(client):
        try:
            real, view = app.ops.resolve_or_materialize(pid, client, check)
        except _Empty:
            e, mo = _job_engine(app, eng, model)
            return {'pid': EXAMPLE_ID, 'n': 0, 'eng': e, 'model': mo, 'ids': []}
        out = app.queue.bulk(client, real, which, eng=eng, model=model)
    if view is not None:
        out['project'] = view
    return out


def clear_jobs(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    _client(app, _json_body(h).get('client'))
    return app.queue.clear()


def job_command(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    jid, cmd = m['id'], m['cmd']
    if cmd not in COMMANDS:
        raise _invalid('Unknown job command.')
    if not SAFE_ID.match(jid):
        raise ApiError(404, 'not_found', 'No such job.')
    _client(app, _json_body(h).get('client'))
    return app.queue.command(jid, cmd)


def post_queue(app: App, h: Handler, m: re.Match, q: dict) -> dict | None:
    body = _json_body(h)
    _client(app, body.get('client'))
    paused = _opt(body, 'paused', bool, 'true or false')
    conc = body.get('conc')
    if conc is not None and (isinstance(conc, bool) or not isinstance(conc, (int, float))):
        raise _invalid('"conc" must be a number.')
    return app.queue.set_queue(paused, conc)


# ---------------------------------------------------------------- the table

_SEG = '[^/]+'


def _route(methods: str, path: str, handler: Callable[..., Any], limit: int | Callable[[re.Match], int] = LIMIT
           ) -> Route:
    pattern = re.sub(r'\{(\w+)\}', lambda g: f'(?P<{g[1]}>{_SEG})', path)
    return Route(tuple(methods.split()), re.compile(pattern + r'\Z'), handler, limit)


ROUTES: list[Route] = [
    _route('GET', '/api/events', get_events),
    _route('GET', '/api/config', get_config),
    _route('GET', '/api/models', get_models),
    _route('POST', '/api/test', post_test),
    _route('POST', '/api/settings', post_settings),
    _route('POST', '/api/prefs', post_prefs),
    _route('POST', '/api/llm', post_llm),
    _route('GET', '/api/projects', list_projects),
    _route('POST', '/api/projects', create_project, BIG_LIMIT),
    _route('GET', '/api/projects/{pid}', get_project),
    _route('DELETE', '/api/projects/{pid}', delete_project),
    _route('GET', '/api/projects/{pid}/stories/{sid}/text', get_story_text),
    _route('POST', '/api/projects/{pid}/ops/{name}', post_op, _op_limit),
    _route('GET', '/api/projects/{pid}/export/{kind}', get_export),
    _route('POST', '/api/import', post_import, BIG_LIMIT),
    _route('GET', '/api/fanfics', get_fanfics),
    _route('GET', '/api/jobs', get_jobs),
    _route('POST', '/api/jobs', post_job),
    _route('POST', '/api/jobs/bulk', post_bulk),
    _route('POST', '/api/jobs/clear', clear_jobs),
    _route('POST', '/api/jobs/{id}/{cmd}', job_command),
    _route('POST', '/api/queue', post_queue),
]


def dispatch(app: App, handler: Handler, method: str, path: str, query: dict) -> None:
    """Finds the route of an /api path and runs it (404 unknown route, 405 method not allowed)."""
    found = [(r, mt) for r in ROUTES if (mt := r.pattern.match(path))]
    if not found:
        raise ApiError(404, 'not_found', f'No such API route: {path}')
    for r, mt in found:
        if method in r.methods:
            handler.body_limit = r.limit(mt) if callable(r.limit) else r.limit
            out = r.handler(app, handler, mt, query)
            if out is not None:
                server.send_json(handler, 200, out)
            return
    methods = [x for r, _ in found for x in r.methods]
    raise ApiError(405, 'method_not_allowed', f'Use {" or ".join(methods)} for {path}.', {'Allow': ', '.join(methods)})
