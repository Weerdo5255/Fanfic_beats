"""Ollama calls over its REST API with http.client (server.md 11, 12.1, 12.3).

http.client rather than urllib: a cancel must shut the socket down while the streamed reply is read, the idle timeout
must cover every read, and urllib would send the request through HTTP_PROXY, which Node's fetch never did.
"""
from __future__ import annotations

import http.client
import re
import socket
import threading
from typing import Any
from urllib.parse import urlsplit

from ..errors import LlmError
from ..jscompat import js_json, js_num, js_round, js_str, js_trim, js_truthy, parse_json, u16slice
from ..settings import normalize_ollama_host as normalize_host
from . import Output, retry_after_ms
from .semaphore import cancelled

__all__ = ['normalize_host', 'run', 'probe', 'list_models']

PROBE_TIMEOUT_S = 5
CONNECT_TIMEOUT_S = 10      # how long Node's fetch waits for a connection
_NOT_FOUND = re.compile('model [^\n\r  ]*not found', re.I)
_THINK = re.compile(r'<think>[\s\S]*?</think>')


def _unreachable(o: dict) -> str:
    return f"Can't reach Ollama at {o['host']}. Is it running? Start it with: ollama serve"


def _idle_timeout(o: dict) -> LlmError:
    return LlmError('timeout', f"Ollama sent nothing for {js_round(o['idleTimeoutMs'] / 1000)} seconds, so the request "
                               'was stopped. Try a smaller model, or raise OLLAMA_IDLE_TIMEOUT_SEC.')


def _timed_out(e: BaseException) -> bool:
    """Whether a socket's own timeout ran out (the kernel giving up on a connection also raises TimeoutError)."""
    return isinstance(e, TimeoutError) and e.errno is None


def _headers(o: dict, extra: dict | None = None) -> dict:
    h = dict(extra or {})
    if o['apiKey']:
        h['Authorization'] = f"Bearer {o['apiKey']}"
    return h


def _connection(o: dict, timeout: float | None) -> tuple[http.client.HTTPConnection, str]:
    """A connection (not yet open) to the configured host, and the host's base path."""
    u = urlsplit(o['host'])
    try:
        port = u.port
    except ValueError:
        port = None
        u = u._replace(scheme='')
    if u.scheme not in ('http', 'https') or not u.hostname:
        raise LlmError('unreachable', _unreachable(o))
    cls = http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection
    # the scheme's port when none is given: without one, http.client reads an IPv6 literal as host:port
    return cls(u.hostname, cls.default_port if port is None else port, timeout=timeout), u.path.rstrip('/')


def _read_text(res: http.client.HTTPResponse) -> str:
    try:
        return res.read().decode('utf-8', 'replace')
    except Exception:
        return ''


def _error_detail(res: http.client.HTTPResponse) -> str:
    """The error text of a failed answer: the JSON body's error, else the body, cut to 300 characters."""
    text = _read_text(res)
    try:
        j = parse_json(text)
    except ValueError:
        j = None
    if isinstance(j, dict) and js_truthy(j.get('error')):
        e = j['error']
        if isinstance(e, str):
            s = e
        elif isinstance(e, dict) and js_truthy(e.get('message')):
            s = js_str(e['message'])
        else:
            s = js_json(e)
        return u16slice(s, 0, 300)
    return u16slice(js_trim(text), 0, 300)


def _http_error(status: int, detail: str, o: dict, model: str | None) -> LlmError:
    if model and (status == 404 or _NOT_FOUND.search(detail)):
        return LlmError('model_not_found', f'Ollama has no model "{model}". Pull it with: ollama pull {model}')
    if status in (401, 403):
        return LlmError('auth', f"Ollama at {o['host']} refused the request (HTTP {status}). Check OLLAMA_API_KEY in "
                                'Engine settings.')
    if status == 400:
        return LlmError('bad_request', f"Ollama rejected the request: {detail or 'HTTP 400'}")
    if status == 429:
        return LlmError('rate_limited', 'Ollama is limiting requests. Wait a little and try again.')
    if status == 503:
        return LlmError('overloaded', 'Ollama is busy with other requests. Try again shortly, or lower '
                                      'OLLAMA_CONCURRENCY.')
    return LlmError('api_error', f"Ollama at {o['host']} answered HTTP {status}{f': {detail}' if detail else ''}.",
                    status)


def _get(o: dict, path: str, timeout_s: float) -> Any:
    """GET a JSON endpoint of Ollama with a timeout."""
    conn, base = _connection(o, timeout_s)
    try:
        conn.request('GET', base + path, headers=_headers(o))
        res = conn.getresponse()
        if not 200 <= res.status < 300:
            raise _http_error(res.status, _error_detail(res), o, None)
        text = _read_text(res)
    except LlmError:
        raise
    except TimeoutError as e:
        raise LlmError('timeout', f"Ollama at {o['host']} did not answer within {js_num(timeout_s)} seconds.") from e
    except Exception as e:
        raise LlmError('unreachable', _unreachable(o)) from e
    finally:
        conn.close()
    try:
        return parse_json(text)
    except ValueError:
        raise LlmError('api_error', f"{o['host']} answered, but not like Ollama does. Check OLLAMA_HOST.") from None


def _model_list(tags: Any) -> list:
    models = tags.get('models') if isinstance(tags, dict) else None
    return [m for m in models if isinstance(m, dict)] if isinstance(models, list) else []


def probe(cfg: dict) -> dict:
    """{ready, error, version, models} from /api/version and /api/tags, asked at the same time (server.md 12.1)."""
    o = cfg['ollama']
    ver: dict = {}

    def version() -> None:
        try:
            ver['v'] = _get(o, '/api/version', PROBE_TIMEOUT_S)
        except LlmError:
            pass

    t = threading.Thread(target=version, name='ollama-version', daemon=True)
    t.start()
    try:
        tags = _get(o, '/api/tags', PROBE_TIMEOUT_S)
    except LlmError as e:
        return {'ready': False, 'error': e.message, 'version': '', 'models': []}
    t.join()
    v = ver.get('v')
    return {
        'ready': True, 'error': '',
        'version': js_str(v.get('version') or '') if isinstance(v, dict) else '',
        'models': [n for n in (m.get('name') or m.get('model') for m in _model_list(tags)) if js_truthy(n)],
    }


def list_models(cfg: dict) -> list[dict]:
    """The installed models as [{id, name, size, family, params}] (server.md 12.3). Raises LlmError."""
    out = []
    for m in _model_list(_get(cfg['ollama'], '/api/tags', PROBE_TIMEOUT_S)):
        name = m.get('name') or m.get('model')
        details = m.get('details') if isinstance(m.get('details'), dict) else {}
        out.append({'id': name, 'name': name, 'size': 0 if m.get('size') is None else m['size'],
                    'family': details.get('family') or '', 'params': details.get('parameter_size') or ''})
    return out


def _abort(conn: http.client.HTTPConnection) -> None:
    """Closes the connection from another thread; Ollama stops generating when the socket closes."""
    sock = conn.sock
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)   # wakes the reader blocked in recv
        except OSError:
            pass
    conn.close()


class _Reply:
    """Reads the NDJSON reply: one chunk per line, the last one with done: true."""

    def __init__(self, out: Output) -> None:
        self.out = out
        self.content = ''
        self.got_output = False
        self.final: dict | None = None

    def line(self, raw: bytes) -> None:
        text = js_trim(raw.decode('utf-8', 'replace'))
        if not text:
            return
        try:
            obj = parse_json(text)
        except ValueError:
            return
        if not isinstance(obj, dict):
            return
        if js_truthy(obj.get('error')):
            raise LlmError('api_error', f"Ollama reported an error: {u16slice(js_str(obj['error']), 0, 300)}")
        m = obj.get('message')
        m = m if isinstance(m, dict) else {}
        if js_truthy(m.get('thinking')):
            self.out.progress('thinking')
        if js_truthy(m.get('content')):
            piece = js_str(m['content'])
            self.content += piece
            self.got_output = True
            # Some models write their reasoning inside <think>…</think> in the content.
            in_think = self.content.rfind('<think>') > self.content.rfind('</think>')
            self.out.add_chars(piece, 'thinking' if in_think else 'writing')
        if js_truthy(obj.get('done')):
            self.final = obj


def run(job: dict, cfg: dict, out: Output) -> dict:
    """One streamed /api/chat request: {text, usage, stopReason, model, warning?}. Raises LlmError."""
    o = cfg['ollama']
    model = job['model'] or o['model']
    messages = ([{'role': 'system', 'content': job['system']}] if job['system'] else []) + \
        [{'role': 'user', 'content': job['prompt']}]
    body = js_json({
        'model': model, 'messages': messages, 'stream': True,
        'format': job['schema'] if job['schema'] is not None else 'json',
        'options': {'num_ctx': o['numCtx'], 'temperature': 0.2},
        'keep_alive': o['keepAlive'],
    }).encode('utf-8')
    out.start('ollama', model)
    idle_s = o['idleTimeoutMs'] / 1000 if o['idleTimeoutMs'] > 0 else None
    # connecting stops after CONNECT_TIMEOUT_S (then Ollama is unreachable), or at the idle timeout if that is sooner
    connect_s = min(idle_s, CONNECT_TIMEOUT_S) if idle_s else CONNECT_TIMEOUT_S
    reply = _Reply(out)
    conn: http.client.HTTPConnection | None = None
    unregister = None
    try:
        for attempt in range(3):
            conn, base = _connection(o, connect_s)
            try:
                conn.connect()
            except OSError as e:
                raise (_idle_timeout(o) if _timed_out(e) and connect_s == idle_s
                       else LlmError('unreachable', _unreachable(o))) from e
            conn.sock.settimeout(idle_s)
            unregister = out.cancel.on_cancel(lambda c=conn: _abort(c))   # runs at once if already cancelled
            if out.cancel.is_set():
                raise cancelled()
            conn.request('POST', base + '/api/chat', body, _headers(o, {'Content-Type': 'application/json'}))
            res = conn.getresponse()
            if 200 <= res.status < 300:
                break
            detail = _error_detail(res)
            ra = retry_after_ms(res.headers)
            unregister()
            conn.close()
            # wait here only briefly: a longer wait would hold the slot, so leave it to the job's backoff
            if res.status in (429, 503) and attempt < 2 and not (ra is not None and ra > 60_000):
                wait_ms = ra if ra is not None else (2000, 5000)[attempt]
                out.retry(attempt + 1, wait_ms,
                          'Ollama is limiting requests. Retrying.' if res.status == 429 else 'Ollama is busy. Retrying.')
                if out.cancel.wait(wait_ms / 1000):
                    raise cancelled()
                continue
            raise _http_error(res.status, detail, o, model)

        buf = b''
        while chunk := res.read1(65536):
            buf += chunk
            *lines, buf = buf.split(b'\n')
            for line in lines:
                reply.line(line)
        reply.line(buf)
        if reply.final is None:
            raise LlmError('api_error', 'Ollama closed the connection before the reply was complete. Try again.')
    except LlmError:
        if out.cancel.is_set():
            raise cancelled() from None
        raise
    except Exception as e:
        if out.cancel.is_set():
            raise cancelled() from e
        if _timed_out(e):
            raise _idle_timeout(o) from e
        if reply.got_output:
            raise LlmError('unreachable', f"The connection to Ollama at {o['host']} dropped in the middle of the "
                                          'reply. Try again.') from e
        raise LlmError('unreachable', _unreachable(o)) from e
    finally:
        if unregister is not None:
            unregister()
        if conn is not None:
            conn.close()   # stops Ollama generating if we bailed out early

    final = reply.final
    inp = 0 if final.get('prompt_eval_count') is None else final['prompt_eval_count']
    outp = 0 if final.get('eval_count') is None else final['eval_count']
    full = inp >= 0.98 * o['numCtx']
    if final.get('done_reason') == 'length':
        raise LlmError('truncated', (
            f"The text filled the model's context window (num_ctx {o['numCtx']} tokens), so the reply was cut off. "
            if full else f"The reply was cut off before it finished (num_ctx {o['numCtx']} tokens). ")
            + 'Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.')
    result = {'text': js_trim(_THINK.sub('', reply.content)), 'usage': {'input': inp, 'output': outp},
              'stopReason': final.get('done_reason') or 'stop', 'model': final.get('model') or model}
    if full:
        result['warning'] = (f"The prompt used {js_str(inp)} of {o['numCtx']} context tokens, so Ollama may have cut the start "
                             'of the text to fit. Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.')
    return result
