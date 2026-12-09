"""A stand-in for the Claude API (Messages and Models), for tests (port of the Node version's
test/mock-anthropic.mjs):

    python -m tests.mocks.mock_anthropic [--port 0] [--delay 0]

POST /v1/messages streams Messages SSE whose text is the JSON of fake_reply(<last user message>), after an empty
thinking block. The key may arrive as "x-api-key: test-key" or "Authorization: Bearer test-key"; anything else is a
401. Special models: "missing-model" answers 404, "refuse-model" ends with stop_reason "refusal", "truncate-model"
ends with "max_tokens". break_next() breaks streams after their first text delta.
"""
from __future__ import annotations

import argparse
import math
from collections import deque
from typing import Any
from urllib.parse import unquote

from canon_beat_mapper.jscompat import js_json, to_js, from_js

from .base import Handler, Mock, serve_forever
from .fake_llm import fake_reply

KEY = 'test-key'
ERROR_TYPES = {400: 'invalid_request_error', 401: 'authentication_error', 403: 'permission_error',
               404: 'not_found_error', 429: 'rate_limit_error', 500: 'api_error', 529: 'overloaded_error'}


def _levels(*on: str) -> dict:
    return {k: {'supported': True} if k in on else None if k == 'xhigh' else {'supported': False}
            for k in ('low', 'medium', 'high', 'xhigh', 'max')}


# a few models' effort capabilities, as the Models API reports them; others answer 404 like an unknown id
CAPS = {
    'claude-opus-5-5': {'supported': True, **_levels('low', 'medium', 'high', 'xhigh', 'max')},
    'claude-sonnet-4-6': {'supported': True, **_levels('low', 'medium', 'high', 'max')},
    'claude-haiku-4-5': {'supported': False, **_levels()},
}


class AnthropicMock(Mock):
    """The mock Claude API, with streams that break on demand."""

    def __init__(self, port: int, delay_ms: float) -> None:
        super().__init__(AnthropicHandler, port, delay_ms)
        self.breaks: deque[str] = deque()

    def break_next(self, how: str, times: int = 1) -> None:
        """Break the next `times` streams after their first text delta: 'cut' ends the body there (no message_delta
        or message_stop); any other value is the type of an SSE error event sent there."""
        with self.lock:
            self.breaks.extend([how] * times)

    def take_break(self) -> str | None:
        with self.lock:
            return self.breaks.popleft() if self.breaks else None


class AnthropicHandler(Handler):
    STREAM_PATH = '/v1/messages'

    def send_error_json(self, status: int, message: str, headers: dict | None = None) -> None:
        self.send_json(status, {'type': 'error', 'error': {'type': ERROR_TYPES.get(status, 'api_error'),
                                                           'message': message}, 'request_id': 'req_mock'},
                       {'request-id': 'req_mock', **(headers or {})})

    def authed(self) -> bool:
        return self.headers.get('x-api-key') == KEY or self.headers.get('authorization') == f'Bearer {KEY}'

    def route(self, method: str) -> None:
        path = self.url_path
        if method == 'GET' and path.startswith('/v1/models'):
            if not self.authed():
                return self.send_error_json(401, 'invalid x-api-key')
            fail = self.mock.take_failure(path)
            if fail:
                return self.send_error_json(fail[0], 'Mock failure', fail[1])
            if path == '/v1/models':
                return self.send_json(200, {
                    'data': [{'type': 'model', 'id': 'claude-opus-5-5', 'display_name': 'Claude Opus 5.5',
                              'created_at': '2026-01-01T00:00:00Z'}],
                    'has_more': False, 'first_id': 'claude-opus-5-5', 'last_id': 'claude-opus-5-5'})
            model = path[len('/v1/models/'):]
            if '/' not in model and model:
                caps = CAPS.get(unquote(model))
                if not caps:
                    return self.send_error_json(404, f'model: {model}')
                return self.send_json(200, {'type': 'model', 'id': model, 'display_name': model,
                                            'created_at': '2026-01-01T00:00:00Z', 'capabilities': {'effort': caps}})
        if method == 'POST' and path == '/v1/messages':
            return self.messages()
        self.send_error_json(404, f'Not found: {method} {path}')

    def messages(self) -> None:
        try:
            body = self.json_body()
        except ValueError:
            with self.mock.lock:
                self.mock.stream_requests += 1
            return self.send_error_json(400, 'invalid JSON')
        rec = self.record(body)
        if not self.authed():
            return self.send_error_json(401, 'invalid x-api-key')
        fail = self.mock.take_failure(self.url_path)
        if fail:
            return self.send_error_json(fail[0], 'Mock failure', fail[1])
        if body.get('model') == 'missing-model':
            return self.send_error_json(404, f"model: {body['model']}")
        if not body.get('stream'):
            return self.send_error_json(400, 'mock only supports stream: true')

        msgs = body.get('messages') if isinstance(body.get('messages'), list) else []
        user = next((m for m in reversed(msgs) if isinstance(m, dict) and m.get('role') == 'user'), None)
        content: Any = user.get('content') if user else None
        prompt = '' if not user else content if isinstance(content, str) else '\n'.join(
            b.get('text', '') for b in (content or []) if isinstance(b, dict) and b.get('type') == 'text')
        text = to_js(js_json(fake_reply(prompt)))
        model = body.get('model')
        stop = 'refusal' if model == 'refuse-model' else 'max_tokens' if model == 'truncate-model' else 'end_turn'
        out = text[:40] if stop == 'refusal' else text

        def ev(kind: str, data: dict, delta: bool = False) -> tuple[bytes, bool]:
            return f'event: {kind}\ndata: {js_json({"type": kind, **data})}\n\n'.encode('utf-8'), delta

        pieces = [
            ev('message_start', {'message': {'id': 'msg_mock', 'type': 'message', 'role': 'assistant', 'model': model,
                                             'content': [], 'stop_reason': None, 'stop_sequence': None,
                                             'usage': {'input_tokens': math.ceil(len(to_js(prompt)) / 4) + 10,
                                                       'output_tokens': 1}}}),
            ev('content_block_start', {'index': 0, 'content_block': {'type': 'thinking', 'thinking': '', 'signature': ''}}),
            ev('content_block_delta', {'index': 0, 'delta': {'type': 'signature_delta', 'signature': 'mock-signature'}}),
            ev('content_block_stop', {'index': 0}),
            ev('content_block_start', {'index': 1, 'content_block': {'type': 'text', 'text': ''}}),
            *(ev('content_block_delta', {'index': 1, 'delta': {'type': 'text_delta', 'text': from_js(out[i:i + 40])}},
                 True) for i in range(0, len(out), 40)),
            ev('content_block_stop', {'index': 1}),
            ev('message_delta', {'delta': {'stop_reason': stop, 'stop_sequence': None,
                                           'stop_details': {'type': 'refusal', 'category': 'cyber',
                                                            'explanation': 'mock refusal'} if stop == 'refusal' else None},
                                 'usage': {'output_tokens': math.ceil(len(out) / 4)}}),
            ev('message_stop', {}),
        ]
        how = self.mock.take_break()   # type: ignore[attr-defined]
        if how:
            first = next(i for i, p in enumerate(pieces) if p[1])
            pieces = pieces[:first + 1] + ([] if how == 'cut' else [ev('error', {'error': {
                'type': how, 'message': 'Overloaded' if how == 'overloaded_error' else 'Mock failure'}})])
            self.close_connection = True     # the client stops reading at the break
        self.start_chunked('text/event-stream', {'Cache-Control': 'no-cache', 'request-id': 'req_mock'})
        if self.stream(pieces, rec):
            self.end_chunked(rec)


def start_mock_anthropic(port: int = 0, delay_ms: float = 0) -> AnthropicMock:
    """Starts the mock on 127.0.0.1 (port 0: any free port)."""
    return AnthropicMock(port, delay_ms)


def main() -> None:
    ap = argparse.ArgumentParser(description='Mock Claude API')
    ap.add_argument('--port', type=int, default=0)
    ap.add_argument('--delay', type=float, default=0)
    args = ap.parse_args()
    mock = start_mock_anthropic(args.port, args.delay)
    serve_forever(mock, f'Mock Claude API listening on {mock.url}. Use ANTHROPIC_BASE_URL={mock.url} and '
                        f'ANTHROPIC_API_KEY={KEY}')


if __name__ == '__main__':
    main()
