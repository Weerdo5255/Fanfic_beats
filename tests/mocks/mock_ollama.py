"""A stand-in for the Ollama REST API, for tests and for trying the page without Ollama (port of the Node version's
test/mock-ollama.mjs):

    python -m tests.mocks.mock_ollama [--port 11434] [--delay 30]

Routes: GET /api/version, GET /api/tags, POST /api/chat (streamed NDJSON) whose reply is the JSON of
fake_reply(<last user message>). Special models: "missing-model" answers 404; "length-model" ends with done_reason
"length"; "error-model" sends an error chunk mid-stream; "full-ctx-model" reports a prompt that fills num_ctx;
"think-model" wraps some reasoning in <think>…</think> before the JSON.
"""
from __future__ import annotations

import argparse
import math

from canon_beat_mapper.jscompat import from_js, js_json, js_str, now_iso, to_js

from .base import Handler, Mock, serve_forever
from .fake_llm import fake_reply

MODELS = [
    {'name': 'mock-llm:1b', 'size': 1_300_000_000, 'family': 'llama', 'params': '1B'},
    {'name': 'mock-llm:8b', 'size': 4_900_000_000, 'family': 'llama', 'params': '8B'},
]


class OllamaHandler(Handler):
    STREAM_PATH = '/api/chat'

    def route(self, method: str) -> None:
        path = self.url_path
        fail = self.mock.take_failure(path)
        if fail:
            if path == self.STREAM_PATH:
                self.record(None)
            return self.send_json(fail[0], {'error': 'mock failure'}, fail[1])
        if method == 'GET' and path == '/api/version':
            return self.send_json(200, {'version': '0.5.7-mock'})
        if method == 'GET' and path == '/api/tags':
            return self.send_json(200, {'models': [{
                'name': m['name'], 'model': m['name'], 'modified_at': '2026-01-01T00:00:00Z', 'size': m['size'],
                'digest': 'sha256:mock',
                'details': {'format': 'gguf', 'family': m['family'], 'families': [m['family']],
                            'parameter_size': m['params'], 'quantization_level': 'Q4_0'},
            } for m in MODELS]})
        if method == 'POST' and path == '/api/chat':
            return self.chat()
        self.send_json(404, {'error': 'not found'})

    def chat(self) -> None:
        try:
            body = self.json_body()
        except ValueError:
            with self.mock.lock:
                self.mock.stream_requests += 1
            return self.send_json(400, {'error': 'invalid JSON'})
        rec = self.record(body)
        model = body.get('model')
        if not model:
            return self.send_json(400, {'error': 'model is required'})
        if model == 'missing-model':
            return self.send_json(404, {'error': f'model "{model}" not found, try pulling it first'})

        msgs = body.get('messages') if isinstance(body.get('messages'), list) else []
        user = next((m for m in reversed(msgs) if isinstance(m, dict) and m.get('role') == 'user'), None)
        prompt = js_str(user.get('content')) if user else ''
        text = to_js(('<think>Mock reasoning about the story.</think>\n' if model == 'think-model' else '')
                     + js_json(fake_reply(prompt)))
        options = body.get('options') if isinstance(body.get('options'), dict) else {}
        num_ctx = options.get('num_ctx') or 2048
        prompt_tokens = num_ctx if model == 'full-ctx-model' else math.ceil(len(to_js(prompt)) / 4) + 10

        def line(obj: dict) -> tuple[bytes, bool]:
            return (js_json({'model': model, 'created_at': now_iso(), **obj}) + '\n').encode('utf-8'), True

        pieces = []
        for i in range(0, len(text), 40):
            if model == 'error-model' and i >= 40:
                pieces.append(line({'error': 'mock failure in the middle of the reply'}))
                break
            pieces.append(line({'message': {'role': 'assistant', 'content': from_js(text[i:i + 40])}, 'done': False}))
        else:
            pieces.append(line({
                'message': {'role': 'assistant', 'content': ''}, 'done': True,
                'done_reason': 'length' if model == 'length-model' else 'stop',
                'total_duration': 1000, 'load_duration': 10, 'prompt_eval_count': prompt_tokens,
                'eval_count': math.ceil(len(text) / 4),
            }))
        self.start_chunked('application/x-ndjson')
        if self.stream(pieces, rec):
            self.end_chunked(rec)


def start_mock_ollama(port: int = 0, delay_ms: float = 0) -> Mock:
    """Starts the mock on 127.0.0.1 (port 0: any free port)."""
    return Mock(OllamaHandler, port, delay_ms)


def main() -> None:
    ap = argparse.ArgumentParser(description='Mock Ollama')
    ap.add_argument('--port', type=int, default=11434)
    ap.add_argument('--delay', type=float, default=30)
    args = ap.parse_args()
    mock = start_mock_ollama(args.port, args.delay)
    serve_forever(mock, f"Mock Ollama listening on {mock.url} (models: {', '.join(m['name'] for m in MODELS)})")


if __name__ == '__main__':
    main()
