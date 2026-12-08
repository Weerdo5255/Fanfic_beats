// A stand-in for the Claude API (Messages + Models), for tests:
//
//   node test/mock-anthropic.mjs [--port 0] [--delay 0]
//
// Then point the server at it with ANTHROPIC_BASE_URL=<url> and
// ANTHROPIC_API_KEY=test-key.
//
// POST /v1/messages streams Messages SSE whose text is
// JSON.stringify(fakeReply(<last user message>)), preceded by an empty
// thinking block (as current models send with thinking display "omitted").
// The key may arrive as "x-api-key: test-key" or "Authorization: Bearer
// test-key" (SDK 1.x sends the latter); anything else is a 401.
// Special models: "missing-model" answers 404, "refuse-model" ends with
// stop_reason "refusal", "truncate-model" ends with "max_tokens".
// failNext(status) makes the next /v1/messages call fail once with that status.

import fs from 'node:fs';
import http from 'node:http';
import { fileURLToPath } from 'node:url';
import { fakeReply } from './fake-llm.mjs';

const KEY = 'test-key';
const ERROR_TYPES = { 400: 'invalid_request_error', 401: 'authentication_error', 403: 'permission_error', 404: 'not_found_error', 429: 'rate_limit_error', 500: 'api_error', 529: 'overloaded_error' };

export function startMockAnthropic({ port = 0, delayMs = 0, host = '127.0.0.1' } = {}) {
  let delay = delayMs;
  let last = null;
  let requests = 0;
  const failQueue = [];
  const sockets = new Set();

  const sendError = (res, status, message) => {
    res.writeHead(status, { 'Content-Type': 'application/json', 'request-id': 'req_mock' });
    res.end(JSON.stringify({ type: 'error', error: { type: ERROR_TYPES[status] || 'api_error', message }, request_id: 'req_mock' }));
  };
  const authed = req => req.headers['x-api-key'] === KEY || req.headers.authorization === `Bearer ${KEY}`;

  const server = http.createServer((req, res) => {
    const url = new URL('http://x' + req.url);
    if (req.method === 'GET' && url.pathname === '/v1/models') {
      if (!authed(req)) return sendError(res, 401, 'invalid x-api-key');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({
        data: [{ type: 'model', id: 'claude-opus-5-5', display_name: 'Claude Opus 5.5', created_at: '2026-01-01T00:00:00Z' }],
        has_more: false, first_id: 'claude-opus-5-5', last_id: 'claude-opus-5-5',
      }));
    }
    // a few models' effort capabilities, as the Models API reports them; others answer 404 like an unknown id
    const one = /^\/v1\/models\/([^/]+)$/.exec(url.pathname);
    if (req.method === 'GET' && one) {
      if (!authed(req)) return sendError(res, 401, 'invalid x-api-key');
      const lvl = (...on) => Object.fromEntries(['low', 'medium', 'high', 'xhigh', 'max'].map(k => [k, on.includes(k) ? { supported: true } : (k === 'xhigh' ? null : { supported: false })]));
      const caps = {
        'claude-opus-5-5': { supported: true, ...lvl('low', 'medium', 'high', 'xhigh', 'max') },
        'claude-sonnet-4-6': { supported: true, ...lvl('low', 'medium', 'high', 'max') },
        'claude-haiku-4-5': { supported: false, ...lvl() },
      }[decodeURIComponent(one[1])];
      if (!caps) return sendError(res, 404, `model: ${one[1]}`);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ type: 'model', id: one[1], display_name: one[1], created_at: '2026-01-01T00:00:00Z', capabilities: { effort: caps } }));
    }
    if (req.method === 'POST' && url.pathname === '/v1/messages') {
      let raw = '';
      req.setEncoding('utf8');
      req.on('data', d => { raw += d; });
      req.on('end', () => messages(raw, req, res, url));
      return;
    }
    sendError(res, 404, `Not found: ${req.method} ${url.pathname}`);
  });

  async function messages(raw, req, res, url) {
    requests++;
    let body;
    try { body = JSON.parse(raw); } catch { return sendError(res, 400, 'invalid JSON'); }
    const rec = { body, headers: req.headers, query: Object.fromEntries(url.searchParams), aborted: false, finished: false };
    last = rec;
    if (!authed(req)) return sendError(res, 401, 'invalid x-api-key');
    if (failQueue.length) return sendError(res, failQueue.shift(), 'Mock failure');
    if (body.model === 'missing-model') return sendError(res, 404, `model: ${body.model}`);
    if (!body.stream) return sendError(res, 400, 'mock only supports stream: true');

    const msgs = Array.isArray(body.messages) ? body.messages : [];
    const user = [...msgs].reverse().find(m => m && m.role === 'user');
    const prompt = !user ? '' : typeof user.content === 'string' ? user.content
      : (user.content || []).filter(b => b.type === 'text').map(b => b.text).join('\n');
    const text = JSON.stringify(fakeReply(prompt));
    const stop = body.model === 'refuse-model' ? 'refusal' : body.model === 'truncate-model' ? 'max_tokens' : 'end_turn';

    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', 'request-id': 'req_mock' });
    res.on('close', () => { if (!rec.finished) rec.aborted = true; });
    const ev = (type, data) => res.write(`event: ${type}\ndata: ${JSON.stringify({ type, ...data })}\n\n`);
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const inputTokens = Math.ceil(prompt.length / 4) + 10;

    ev('message_start', { message: { id: 'msg_mock', type: 'message', role: 'assistant', model: body.model, content: [], stop_reason: null, stop_sequence: null, usage: { input_tokens: inputTokens, output_tokens: 1 } } });
    ev('content_block_start', { index: 0, content_block: { type: 'thinking', thinking: '', signature: '' } });
    ev('content_block_delta', { index: 0, delta: { type: 'signature_delta', signature: 'mock-signature' } });
    ev('content_block_stop', { index: 0 });
    ev('content_block_start', { index: 1, content_block: { type: 'text', text: '' } });
    const out = stop === 'refusal' ? text.slice(0, 40) : text;
    for (let i = 0; i < out.length; i += 40) {
      if (res.destroyed) return;
      if (delay) await wait(delay);
      if (res.destroyed) return;
      ev('content_block_delta', { index: 1, delta: { type: 'text_delta', text: out.slice(i, i + 40) } });
    }
    ev('content_block_stop', { index: 1 });
    const stopDetails = stop === 'refusal' ? { type: 'refusal', category: 'cyber', explanation: 'mock refusal' } : null;
    ev('message_delta', { delta: { stop_reason: stop, stop_sequence: null, stop_details: stopDetails }, usage: { output_tokens: Math.ceil(out.length / 4) } });
    ev('message_stop', {});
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
        failNext: (status, times = 1) => { for (let i = 0; i < times; i++) failQueue.push(status); },
        close: () => new Promise(r => { for (const s of sockets) s.destroy(); server.close(() => r()); }),
      });
    });
  });
}

// Standalone use (not when `node --test` loads this file as a test).
const isMain = () => { try { return fs.realpathSync(process.argv[1]) === fs.realpathSync(fileURLToPath(import.meta.url)); } catch { return false; } };
if (isMain() && !process.env.NODE_TEST_CONTEXT) {
  const arg = (name, dflt) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : dflt; };
  const mock = await startMockAnthropic({ port: Number(arg('--port', 0)), delayMs: Number(arg('--delay', 0)) });
  console.log(`Mock Claude API listening on ${mock.url}. Use ANTHROPIC_BASE_URL=${mock.url} and ANTHROPIC_API_KEY=${KEY}`);
  const stop = () => mock.close().then(() => process.exit(0));
  process.on('SIGINT', stop);
  process.on('SIGTERM', stop);
}
