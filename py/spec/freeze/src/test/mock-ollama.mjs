// A stand-in for the Ollama REST API, for tests and for trying the page
// without Ollama installed:
//
//   node test/mock-ollama.mjs [--port 11434] [--delay 50]
//
// Routes: GET /api/version, GET /api/tags, POST /api/chat (streamed NDJSON).
// The reply is JSON.stringify(fakeReply(<last user message>)).
// Special models: "missing-model" answers 404; "length-model" ends with
// done_reason "length"; "error-model" sends an error chunk mid-stream;
// "full-ctx-model" reports a prompt that fills num_ctx; "think-model" wraps
// some reasoning in <think>…</think> before the JSON.

import fs from 'node:fs';
import http from 'node:http';
import { fileURLToPath } from 'node:url';
import { fakeReply } from './fake-llm.mjs';

const MODELS = [
  { name: 'mock-llm:1b', size: 1_300_000_000, family: 'llama', params: '1B' },
  { name: 'mock-llm:8b', size: 4_900_000_000, family: 'llama', params: '8B' },
];

export function startMockOllama({ port = 0, delayMs = 0, host = '127.0.0.1' } = {}) {
  let delay = delayMs;
  let last = null;
  let requests = 0;
  const sockets = new Set();

  const server = http.createServer((req, res) => {
    const url = new URL('http://x' + req.url);
    const send = (status, obj) => {
      res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify(obj));
    };
    if (req.method === 'GET' && url.pathname === '/api/version') return send(200, { version: '0.5.7-mock' });
    if (req.method === 'GET' && url.pathname === '/api/tags') {
      return send(200, {
        models: MODELS.map(m => ({
          name: m.name, model: m.name, modified_at: '2026-01-01T00:00:00Z', size: m.size, digest: 'sha256:mock',
          details: { format: 'gguf', family: m.family, families: [m.family], parameter_size: m.params, quantization_level: 'Q4_0' },
        })),
      });
    }
    if (req.method === 'POST' && url.pathname === '/api/chat') {
      let raw = '';
      req.setEncoding('utf8');
      req.on('data', d => { raw += d; });
      req.on('end', () => chat(raw, req, res, send));
      return;
    }
    send(404, { error: 'not found' });
  });

  async function chat(raw, req, res, send) {
    requests++;
    let body;
    try { body = JSON.parse(raw); } catch { return send(400, { error: 'invalid JSON' }); }
    const rec = { body, headers: req.headers, aborted: false, finished: false };
    last = rec;
    if (!body.model) return send(400, { error: 'model is required' });
    if (body.model === 'missing-model') return send(404, { error: `model "${body.model}" not found, try pulling it first` });

    const msgs = Array.isArray(body.messages) ? body.messages : [];
    const user = [...msgs].reverse().find(m => m && m.role === 'user');
    const prompt = user ? String(user.content) : '';
    const text = (body.model === 'think-model' ? '<think>Mock reasoning about the story.</think>\n' : '') + JSON.stringify(fakeReply(prompt));
    const numCtx = (body.options && body.options.num_ctx) || 2048;
    const promptTokens = body.model === 'full-ctx-model' ? numCtx : Math.ceil(prompt.length / 4) + 10;

    res.writeHead(200, { 'Content-Type': 'application/x-ndjson' });
    res.on('close', () => { if (!rec.finished) rec.aborted = true; });
    const line = obj => res.write(JSON.stringify({ model: body.model, created_at: new Date().toISOString(), ...obj }) + '\n');
    const wait = ms => new Promise(r => setTimeout(r, ms));

    for (let i = 0; i < text.length; i += 40) {
      if (res.destroyed) return;
      if (delay) await wait(delay);
      if (res.destroyed) return;
      if (body.model === 'error-model' && i >= 40) {
        line({ error: 'mock failure in the middle of the reply' });
        rec.finished = true;
        return res.end();
      }
      line({ message: { role: 'assistant', content: text.slice(i, i + 40) }, done: false });
    }
    if (delay) await wait(delay);
    if (res.destroyed) return;
    line({
      message: { role: 'assistant', content: '' }, done: true,
      done_reason: body.model === 'length-model' ? 'length' : 'stop',
      total_duration: 1000, load_duration: 10, prompt_eval_count: promptTokens, eval_count: Math.ceil(text.length / 4),
    });
    rec.finished = true;
    res.end();
  }

  server.on('connection', s => { sockets.add(s); s.on('close', () => sockets.delete(s)); });

  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, host, () => {
      const addr = server.address();
      resolve({
        url: `http://${host}:${addr.port}`,
        port: addr.port,
        last: () => last,
        requests: () => requests,
        setDelay: ms => { delay = ms; },
        close: () => new Promise(r => { for (const s of sockets) s.destroy(); server.close(() => r()); }),
      });
    });
  });
}

// Standalone use. NODE_TEST_CONTEXT is set when `node --test` runs this file
// as a test; it must not start a server then.
const isMain = () => { try { return fs.realpathSync(process.argv[1]) === fs.realpathSync(fileURLToPath(import.meta.url)); } catch { return false; } };
if (isMain() && !process.env.NODE_TEST_CONTEXT) {
  const arg = (name, dflt) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : dflt; };
  const mock = await startMockOllama({ port: Number(arg('--port', 11434)), delayMs: Number(arg('--delay', 30)) });
  console.log(`Mock Ollama listening on ${mock.url} (models: ${MODELS.map(m => m.name).join(', ')})`);
  const stop = () => mock.close().then(() => process.exit(0));
  process.on('SIGINT', stop);
  process.on('SIGTERM', stop);
}
