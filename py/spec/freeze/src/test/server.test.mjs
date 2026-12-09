// End-to-end tests: start the mock Ollama and mock Claude API, spawn
// server.mjs against them with a temporary .env file, and drive its HTTP API.

import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { bumpEffort, fitEffort, formatEnvValue, normalizeOllamaHost, parseEnv, updateEnvText } from '../server.mjs';
import { fakeReply } from './fake-llm.mjs';
import { startMockAnthropic } from './mock-anthropic.mjs';
import { startMockOllama } from './mock-ollama.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const SERVER = path.join(ROOT, 'server.mjs');
const KEY = 'test-key';
const CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'";

const STORY = 'Romeo meets Juliet at a feast. Juliet falls for Romeo at once. Tybalt sees Romeo and swears revenge. ' +
  'Romeo and Juliet marry in secret. Tybalt kills Mercutio in a fight. Romeo kills Tybalt and is banished. ' +
  'Juliet takes a potion to fake her death. Romeo finds Juliet and drinks poison. Juliet wakes and stabs herself.';
const EXTRACT = `You are a story analyst. Reply with only JSON.\n\nTITLE: Romeo and Juliet\nSTORY TEXT:\n<<<\n${STORY}\n>>>`;
const SCHEMA = { type: 'object', properties: { summary: { type: 'string' }, events: { type: 'array' } }, required: ['summary', 'events'], additionalProperties: true };

const wait = ms => new Promise(r => setTimeout(r, ms));

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.on('error', reject);
    s.listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => resolve(port)); });
  });
}

/** One HTTP request; resolves with { status, headers, text, json }. */
function request(port, method, urlPath, { headers = {}, body, cbm = true } = {}) {
  return new Promise((resolve, reject) => {
    const h = { ...(cbm ? { 'X-CBM': '1' } : {}), ...headers };
    let payload;
    if (body !== undefined) {
      payload = typeof body === 'string' || Buffer.isBuffer(body) ? body : JSON.stringify(body);
      h['Content-Type'] = h['Content-Type'] || 'application/json';
      h['Content-Length'] = Buffer.byteLength(payload);
    }
    let answered = false;
    const req = http.request({ host: '127.0.0.1', port, method, path: urlPath, headers: h }, res => {
      answered = true;
      const chunks = [];
      res.on('data', c => chunks.push(c));
      res.on('end', () => {
        const text = Buffer.concat(chunks).toString('utf8');
        let json;
        try { json = JSON.parse(text); } catch { /* not JSON */ }
        resolve({ status: res.statusCode, headers: res.headers, text, json });
      });
    });
    req.on('error', e => { if (!answered) reject(e); }); // a server that hangs up after answering is fine
    req.end(payload);
  });
}

/** POST /api/llm and read the NDJSON lines. onLine(line, req) sees each line as it arrives. */
function llm(port, body, onLine = () => {}) {
  let req;
  const done = new Promise((resolve, reject) => {
    const payload = JSON.stringify(body);
    req = http.request({
      host: '127.0.0.1', port, method: 'POST', path: '/api/llm',
      headers: { 'X-CBM': '1', 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) },
    }, res => {
      const lines = [];
      let buf = '';
      res.setEncoding('utf8');
      res.on('data', d => {
        buf += d;
        let nl;
        while ((nl = buf.indexOf('\n')) >= 0) {
          const line = JSON.parse(buf.slice(0, nl));
          buf = buf.slice(nl + 1);
          lines.push(line);
          onLine(line, req);
        }
      });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, lines, last: lines[lines.length - 1] }));
      res.on('close', () => resolve({ status: res.statusCode, headers: res.headers, lines, last: lines[lines.length - 1], closed: true }));
    });
    req.on('error', e => (req.destroyed ? resolve({ lines: [], aborted: true }) : reject(e)));
    req.end(payload);
  });
  return { done, get req() { return req; } };
}

/** Spawn server.mjs on a free port with a clean environment, and wait until it answers. */
async function startServer(envFile, extraEnv = {}) {
  const port = await freePort();
  const env = {};
  for (const [k, v] of Object.entries(process.env)) {
    if (!/^(ANTHROPIC_|OLLAMA_)/.test(k) && !['PORT', 'HOST', 'ALLOWED_HOSTS', 'NODE_TEST_CONTEXT'].includes(k)) env[k] = v;
  }
  env.XDG_CONFIG_HOME = path.join(path.dirname(envFile), 'xdg'); // no `ant auth login` profile
  Object.assign(env, extraEnv);
  const child = spawn(process.execPath, [SERVER, '--port', String(port), '--env', envFile], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let output = '';
  child.stdout.on('data', d => { output += d; });
  child.stderr.on('data', d => { output += d; });
  const deadline = Date.now() + 15_000;
  for (;;) {
    if (child.exitCode !== null) throw new Error(`server exited early:\n${output}`);
    try { if ((await request(port, 'GET', '/api/config')).status === 200) break; } catch { /* not up yet */ }
    if (Date.now() > deadline) { child.kill(); throw new Error(`server did not start:\n${output}`); }
    await wait(100);
  }
  return {
    port, child, output: () => output,
    stop: () => new Promise(resolve => { if (child.exitCode !== null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM'); }),
  };
}

let ollama, claude, tmp, envFile, srv;

before(async () => {
  ollama = await startMockOllama();
  claude = await startMockAnthropic();
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cbm-test-'));
  envFile = path.join(tmp, '.env');
  fs.writeFileSync(envFile, [
    '# Canon Beat Mapper test settings',
    '# a comment that must survive',
    'FOO=bar # an unknown key with a comment',
    '',
    `ANTHROPIC_BASE_URL=${claude.url}`,
    `ANTHROPIC_API_KEY=${KEY}`,
    `export OLLAMA_HOST=${ollama.url}`,
    'OLLAMA_MODEL=mock-llm:1b',
    'UNRELATED="keep me"',
    '',
  ].join('\n'), { mode: 0o644 });
  srv = await startServer(envFile);
});

after(async () => {
  if (srv) await srv.stop();
  if (ollama) await ollama.close();
  if (claude) await claude.close();
  if (tmp) fs.rmSync(tmp, { recursive: true, force: true });
});

const post = (urlPath, body, opts = {}) => request(srv.port, 'POST', urlPath, { ...opts, body });
const get = (urlPath, opts) => request(srv.port, 'GET', urlPath, opts);
const settings = body => post('/api/settings', body);

/* ----------------------------- unit checks ----------------------------- */

test('.env parser reads back what the writer writes', () => {
  const values = ['plain', 'with space', 'hash#inside', 'say "hi"', "it's", 'back\\slash', 'mix "a" #b \\c \'d\'', '', 'a=b', '!#$%&()*+,-./:;<=>?@[]^_`{|}~'];
  const updates = Object.fromEntries(values.map((v, i) => [`K${i}`, v]));
  const text = updateEnvText('# header\nexport K0=old # note\nOTHER=1\n', updates);
  assert.deepEqual({ ...parseEnv(text) }, { ...updates, OTHER: '1' });
  assert.match(text, /^# header\nexport K0=plain # note\nOTHER=1\n/);
  assert.deepEqual({ ...parseEnv("A='single # quoted'\nB=x # comment\n  export C = \"q\\\"\" # c\nD=\nE= # only a comment\n") },
    { A: 'single # quoted', B: 'x', C: 'q"', D: '', E: '' });
  assert.equal(formatEnvValue('simple-value'), 'simple-value');
});

test('helpers: Ollama host normalisation and effort bump', () => {
  assert.equal(normalizeOllamaHost('0.0.0.0'), 'http://127.0.0.1:11434');
  assert.equal(normalizeOllamaHost('0.0.0.0:11500'), 'http://127.0.0.1:11500');
  assert.equal(normalizeOllamaHost('myhost:8080'), 'http://myhost:8080');
  assert.equal(normalizeOllamaHost('https://ollama.com/'), 'https://ollama.com');
  assert.deepEqual(['low', 'medium', 'high', 'xhigh', 'max'].map(bumpEffort), ['medium', 'high', 'xhigh', 'max', 'max']);
  const noX = { supported: true, low: { supported: true }, medium: { supported: true }, high: { supported: true }, xhigh: null, max: { supported: true } };
  assert.equal(fitEffort('xhigh', noX), 'high');        // steps down to a level the model accepts
  assert.equal(fitEffort('max', noX), 'max');
  assert.equal(fitEffort('high', { supported: false }), '');   // the model takes no effort
  assert.equal(fitEffort('xhigh', null), 'xhigh');      // unknown: sent as asked
  assert.equal(fitEffort('', noX), '');
});

test('fake LLM: parts, consolidation, alignment and windowed beats', () => {
  const part = fakeReply(`This is PART 2 of 3 of one long story. It covers roughly 33% to 66% of the whole text.\nSTORY TEXT:\n<<<\n${STORY}\n>>>`);
  assert.equal(part.events.length, 9);
  assert.ok(part.events.every(e => e.pos >= 33 && e.pos <= 66));
  assert.deepEqual(part.events.slice(0, 4).map(e => e.weight), ['minor', 'minor', 'detail', 'major']);
  assert.ok(part.characters.some(c => c.name === 'Romeo') && part.characters.some(c => c.name === 'Juliet'));

  const cons = fakeReply('Consolidate them into one view of the whole story.\nEVENTS:\ne1 | 5% | a\ne2 | 9% | b\ne3 | 20% | c\ne4 | 30% | d');
  assert.deepEqual(cons.major, ['e3']);

  const listing = 'CANON: "x"\nOC1 Romeo, protagonist\nOC2 Juliet, love interest\nO1 | 5% | major | setup | a\nO2 | 50% | minor | climax | b\n\n' +
    'FANFIC: "y"\nFC1 Rome, protagonist\nF1 | 5% | major | setup | a\nF2 | 40% | minor | climax | b\nF3 | 90% | minor | resolution | c\n';
  const al = fakeReply(listing);
  assert.deepEqual(al.charMap, [{ canon: 'OC1', fic: 'FC1' }]);
  assert.deepEqual(al.beats.map(b => [b.fic, b.canon, b.rel]), [['F1', 'O1', 'same'], ['F2', 'O2', 'altered'], ['F3', null, 'new']]);
  assert.deepEqual(al.omitted, []);
  assert.deepEqual(Object.keys(fakeReply(listing + 'Reply with ONLY the beats array.')), ['beats']);
  assert.deepEqual(fakeReply('hello'), { ok: true });
});

/* ----------------------------- config and guards ----------------------------- */

test('GET /api/config reports settings and probes, and never the key', async () => {
  const res = await get('/api/config?probe=1');
  assert.equal(res.status, 200);
  assert.equal(res.headers['cache-control'], 'no-store');
  const c = res.json;
  assert.equal(c.app, 'canon-beat-mapper');
  assert.equal(c.version, 1);
  assert.deepEqual(c.envFile, { path: envFile, exists: true, writable: true });
  assert.ok(c.anthropic.keyHint.endsWith('-key'), c.anthropic.keyHint);
  assert.equal(c.anthropic.keySet, true);
  assert.equal(c.anthropic.model, 'claude-opus-5-5');
  assert.equal(c.anthropic.effort, 'high');
  assert.equal(c.anthropic.baseUrlCustom, true);
  assert.equal(c.anthropic.ready, true, c.anthropic.error);
  assert.equal(c.ollama.ready, true, c.ollama.error);
  assert.equal(c.ollama.host, ollama.url);
  assert.equal(c.ollama.model, 'mock-llm:1b');
  assert.equal(c.ollama.numCtx, 16384);
  assert.equal(c.ollama.version, '0.5.7-mock');
  assert.deepEqual(c.ollama.models, ['mock-llm:1b', 'mock-llm:8b']);
  assert.ok(c.anthropic.checkedAt && c.ollama.checkedAt);
  assert.deepEqual(c.overridden, []);
  assert.ok(!res.text.includes(KEY), 'the key must not appear in the response');
});

test('guards: Host, X-CBM, Origin, Sec-Fetch-Site, OPTIONS, unknown paths', async () => {
  const p = srv.port;
  assert.equal((await get('/api/config', { headers: { Host: `evil.example:${p}` } })).status, 403);
  assert.equal((await get('/', { headers: { Host: 'evil.example' } })).status, 403);
  assert.equal((await get('/api/config', { headers: { Host: `localhost:${p}` } })).status, 200);
  assert.equal((await get('/api/config', { cbm: false })).status, 403);
  const foreign = await get('/api/config', { headers: { Origin: 'http://evil.example' } });
  assert.equal(foreign.status, 403);
  assert.equal(foreign.json.error.code, 'forbidden');
  assert.equal((await get('/api/config', { headers: { Origin: `http://127.0.0.1:${p}` } })).status, 200);
  assert.equal((await get('/api/config', { headers: { 'Sec-Fetch-Site': 'cross-site' } })).status, 403);
  assert.equal((await get('/api/config', { headers: { 'Sec-Fetch-Site': 'same-origin' } })).status, 200);
  assert.equal((await request(p, 'OPTIONS', '/api/llm')).status, 403);
  const dotenv = await get('/.env');
  assert.equal(dotenv.status, 404);
  assert.ok(!dotenv.text.includes(KEY));
  assert.equal((await get('/server.mjs')).status, 404);
  assert.equal((await get('/api/nope')).status, 404);
  assert.equal((await get('/api/llm')).status, 405);
});

test('GET / serves index.html with the security headers', async () => {
  for (const p of ['/', '/index.html']) {
    const res = await get(p, { cbm: false });
    assert.equal(res.status, 200);
    assert.equal(res.headers['content-type'], 'text/html; charset=utf-8');
    assert.equal(res.headers['content-security-policy'], CSP);
    assert.equal(res.headers['x-frame-options'], 'DENY');
    assert.equal(res.headers['x-content-type-options'], 'nosniff');
    assert.equal(res.headers['referrer-policy'], 'no-referrer');
    assert.equal(res.headers['cache-control'], 'no-cache');
    assert.match(res.text, /<html/i);
  }
});

test('bodies over 8 MB get 413; invalid /api/llm bodies get 400', async () => {
  const big = await post('/api/llm', JSON.stringify({ provider: 'ollama', prompt: 'x'.repeat(9 * 1024 * 1024) }));
  assert.equal(big.status, 413);
  assert.equal(big.json.error.code, 'too_large');
  for (const body of [{ provider: 'nope', prompt: 'x' }, { provider: 'ollama' }, { provider: 'ollama', prompt: 'x', schema: [1] }, { provider: 'anthropic', prompt: 'x', model: 'bad model!' }]) {
    const res = await post('/api/llm', body);
    assert.equal(res.status, 400, JSON.stringify(body));
    assert.equal(res.json.error.code, 'bad_request');
  }
  assert.equal((await post('/api/llm', '{not json')).status, 400);
});

/* ----------------------------- models and test ----------------------------- */

test('GET /api/models and POST /api/test', async () => {
  const om = await get('/api/models?provider=ollama');
  assert.equal(om.status, 200);
  assert.deepEqual(om.json.models.map(m => [m.id, m.name, m.family, m.params]), [['mock-llm:1b', 'mock-llm:1b', 'llama', '1B'], ['mock-llm:8b', 'mock-llm:8b', 'llama', '8B']]);
  assert.equal(typeof om.json.models[0].size, 'number');
  const am = await get('/api/models?provider=anthropic');
  assert.deepEqual(am.json.models, [{ id: 'claude-opus-5-5', name: 'Claude Opus 5.5' }]);
  assert.equal((await get('/api/models?provider=x')).status, 400);

  const ot = await post('/api/test', { provider: 'ollama' });
  assert.equal(ot.json.ok, true);
  assert.match(ot.json.message, /Connected to Ollama/);
  assert.deepEqual(ot.json.models, ['mock-llm:1b', 'mock-llm:8b']);
  const at = await post('/api/test', { provider: 'anthropic' });
  assert.equal(at.json.ok, true, at.json.message);
  assert.deepEqual(at.json.models, []);   // the probe reads one model only; the page keeps the full list from /api/models
  assert.ok(!at.text.includes(KEY));
});

/* ----------------------------- /api/llm: Ollama ----------------------------- */

test('/api/llm with Ollama streams to a done line with the extracted events', async () => {
  const r = await llm(srv.port, { provider: 'ollama', prompt: EXTRACT, system: 'Be terse.' }).done;
  assert.equal(r.status, 200);
  assert.equal(r.headers['content-type'], 'application/x-ndjson; charset=utf-8');
  assert.equal(r.headers['cache-control'], 'no-store');
  assert.deepEqual(r.lines[0], { type: 'start', provider: 'ollama', model: 'mock-llm:1b' });
  assert.ok(r.lines.some(l => l.type === 'progress' && l.phase === 'writing' && l.chars > 0));
  assert.equal(r.last.type, 'done', JSON.stringify(r.last));
  const out = JSON.parse(r.last.text);
  assert.equal(out.events.length, 9);
  assert.equal(r.last.model, 'mock-llm:1b');
  assert.equal(r.last.stopReason, 'stop');
  assert.ok(r.last.usage.input > 0 && r.last.usage.output > 0);
  assert.equal(r.last.warning, undefined);

  const sent = ollama.last().body;
  assert.equal(sent.format, 'json');
  assert.equal(sent.options.num_ctx, 16384);
  assert.equal(sent.options.temperature, 0.2);
  assert.equal(sent.stream, true);
  assert.equal(sent.keep_alive, '10m');
  assert.deepEqual(sent.messages.map(m => m.role), ['system', 'user']);
  assert.equal(ollama.last().headers.authorization, undefined);

  const withSchema = await llm(srv.port, { provider: 'ollama', prompt: EXTRACT, schema: SCHEMA, model: 'mock-llm:8b' }).done;
  assert.equal(withSchema.last.type, 'done');
  assert.deepEqual(ollama.last().body.format, SCHEMA);
  assert.equal(ollama.last().body.model, 'mock-llm:8b');
});

test('/api/llm with Ollama: missing model, truncation, full context, <think>, mid-stream error', async () => {
  const missing = await llm(srv.port, { provider: 'ollama', prompt: 'hi', model: 'missing-model' }).done;
  assert.equal(missing.last.type, 'error');
  assert.equal(missing.last.code, 'model_not_found');
  assert.equal(missing.last.message, 'Ollama has no model "missing-model". Pull it with: ollama pull missing-model');

  const length = await llm(srv.port, { provider: 'ollama', prompt: 'hi', model: 'length-model' }).done;
  assert.equal(length.last.code, 'truncated');
  assert.match(length.last.message, /OLLAMA_NUM_CTX/);

  const full = await llm(srv.port, { provider: 'ollama', prompt: 'hi', model: 'full-ctx-model' }).done;
  assert.equal(full.last.type, 'done');
  assert.match(full.last.warning, /context/);

  const think = await llm(srv.port, { provider: 'ollama', prompt: EXTRACT, model: 'think-model' }).done;
  assert.equal(think.last.type, 'done');
  assert.equal(JSON.parse(think.last.text).events.length, 9);
  assert.ok(think.lines.some(l => l.type === 'progress' && l.phase === 'thinking'));

  const broken = await llm(srv.port, { provider: 'ollama', prompt: EXTRACT, model: 'error-model' }).done;
  assert.equal(broken.last.code, 'api_error');
});

/* ----------------------------- /api/llm: Claude API ----------------------------- */

test('/api/llm with Anthropic: schema, effort, server-side fallback; deep bumps effort', async () => {
  const r = await llm(srv.port, { provider: 'anthropic', prompt: EXTRACT, system: 'Be terse.', schema: SCHEMA }).done;
  assert.equal(r.last.type, 'done', JSON.stringify(r.last));
  assert.deepEqual(r.lines[0], { type: 'start', provider: 'anthropic', model: 'claude-opus-5-5' });
  assert.ok(r.lines.some(l => l.type === 'progress' && l.phase === 'thinking'));
  assert.ok(r.lines.some(l => l.type === 'progress' && l.phase === 'writing'));
  assert.equal(JSON.parse(r.last.text).events.length, 9);
  assert.equal(r.last.stopReason, 'end_turn');
  assert.equal(r.last.model, 'claude-opus-5-5');
  assert.ok(r.last.usage.input > 0 && r.last.usage.output > 0);

  const { body, headers } = claude.last();
  assert.equal(body.output_config.format.type, 'json_schema');
  assert.deepEqual(body.output_config.format.schema, SCHEMA);
  assert.equal(body.output_config.effort, 'high');
  assert.equal(body.fallbacks, 'default');
  assert.match(headers['anthropic-beta'], /server-side-fallback-2026-07-01/);
  assert.equal(body.model, 'claude-opus-5-5');
  assert.equal(body.max_tokens, 64000);
  assert.equal(body.system, 'Be terse.');
  assert.equal(body.stream, true);
  for (const k of ['temperature', 'top_p', 'top_k', 'thinking', 'betas']) assert.equal(body[k], undefined, k);

  const deep = await llm(srv.port, { provider: 'anthropic', prompt: 'hello', deep: true }).done;
  assert.equal(deep.last.type, 'done');
  assert.deepEqual(JSON.parse(deep.last.text), { ok: true });
  assert.equal(claude.last().body.output_config.effort, 'xhigh');
  assert.equal(claude.last().body.output_config.format, undefined);

  // Effort is fitted to what the model accepts: no xhigh on this one, and none at all on the next.
  assert.equal((await llm(srv.port, { provider: 'anthropic', prompt: 'hello', deep: true, model: 'claude-sonnet-4-6' }).done).last.type, 'done');
  assert.equal(claude.last().body.output_config.effort, 'high');
  assert.equal((await llm(srv.port, { provider: 'anthropic', prompt: 'hello', model: 'claude-haiku-4-5' }).done).last.type, 'done');
  assert.equal((claude.last().body.output_config || {}).effort, undefined);

  // A model outside the fallback list goes through the regular endpoint.
  const plain = await llm(srv.port, { provider: 'anthropic', prompt: 'hello', model: 'claude-haiku-5-5' }).done;
  assert.equal(plain.last.type, 'done');
  assert.equal(claude.last().body.fallbacks, undefined);
  assert.equal(claude.last().headers['anthropic-beta'], undefined);
});

test('/api/llm with Anthropic: missing model, refusal, truncation, retry', async () => {
  const missing = await llm(srv.port, { provider: 'anthropic', prompt: 'hi', model: 'missing-model' }).done;
  assert.equal(missing.last.code, 'model_not_found');

  const refused = await llm(srv.port, { provider: 'anthropic', prompt: 'hi', model: 'refuse-model' }).done;
  assert.equal(refused.last.code, 'refused');
  assert.match(refused.last.message, /cyber/);

  const cut = await llm(srv.port, { provider: 'anthropic', prompt: 'hi', model: 'truncate-model' }).done;
  assert.equal(cut.last.code, 'truncated');

  claude.failNext(529);
  const retried = await llm(srv.port, { provider: 'anthropic', prompt: 'hi' }).done;
  const retry = retried.lines.find(l => l.type === 'retry');
  assert.ok(retry, JSON.stringify(retried.lines));
  assert.equal(retry.attempt, 1);
  assert.ok(retry.waitMs > 0);
  assert.equal(retried.last.type, 'done');
});

test('a wrong Claude API key gives an auth error line', async () => {
  const s = await settings({ anthropic: { apiKey: 'wrong-key-123' } });
  assert.equal(s.status, 200);
  assert.equal(s.json.anthropic.keyHint, '…-123');
  assert.equal(s.json.anthropic.ready, false);
  assert.ok(!s.text.includes('wrong-key-123'));
  const r = await llm(srv.port, { provider: 'anthropic', prompt: 'hi' }).done;
  assert.equal(r.last.type, 'error');
  assert.equal(r.last.code, 'auth');
  assert.ok(!JSON.stringify(r.lines).includes('wrong-key-123'));
  const back = await settings({ anthropic: { apiKey: KEY } });
  assert.equal(back.json.anthropic.ready, true, back.json.anthropic.error);
});

test('pointing OLLAMA_HOST at a closed port gives unreachable', async () => {
  const closed = await freePort();
  const s = await settings({ ollama: { host: `http://127.0.0.1:${closed}` } });
  assert.equal(s.json.ollama.host, `http://127.0.0.1:${closed}`);
  assert.equal(s.json.ollama.ready, false);
  assert.match(s.json.ollama.error, /ollama serve/);
  const r = await llm(srv.port, { provider: 'ollama', prompt: 'hi' }).done;
  assert.equal(r.last.type, 'error');
  assert.equal(r.last.code, 'unreachable');
  assert.equal(r.last.message, `Can't reach Ollama at http://127.0.0.1:${closed}. Is it running? Start it with: ollama serve`);
  const back = await settings({ ollama: { host: ollama.url } });
  assert.equal(back.json.ollama.ready, true);
});

/* ----------------------------- /api/settings ----------------------------- */

test('/api/settings keeps other lines, writes 0600, validates, never echoes the key', async () => {
  const s = await settings({
    anthropic: { model: 'claude-sonnet-5-5', effort: 'medium', apiKey: 'sk-secret_"#key"' },
    ollama: { model: 'mock-llm:8b', numCtx: 8192, concurrency: 2 },
  });
  assert.equal(s.status, 200, s.text);
  assert.equal(s.headers['cache-control'], 'no-store');
  assert.equal(s.json.anthropic.model, 'claude-sonnet-5-5');
  assert.equal(s.json.anthropic.effort, 'medium');
  assert.equal(s.json.ollama.model, 'mock-llm:8b');
  assert.equal(s.json.ollama.numCtx, 8192);
  assert.equal(s.json.ollama.concurrency, 2);
  assert.ok(!s.text.includes('sk-secret_"#key"') && !s.text.includes('sk-secret'));

  const text = fs.readFileSync(envFile, 'utf8');
  assert.match(text, /^# Canon Beat Mapper test settings\n# a comment that must survive\nFOO=bar # an unknown key with a comment\n\n/);
  assert.match(text, /\nUNRELATED="keep me"\n/);
  assert.match(text, /\nexport OLLAMA_HOST=/); // replaced in place, export kept
  assert.match(text, /\nOLLAMA_MODEL=mock-llm:8b\n/);
  assert.equal(parseEnv(text).ANTHROPIC_API_KEY, 'sk-secret_"#key"');
  assert.equal(fs.statSync(envFile).mode & 0o777, 0o600);
  assert.deepEqual(fs.readdirSync(tmp).filter(f => f.endsWith('.tmp')), []);

  for (const bad of [
    { anthropic: { model: 'a\nb' } }, { ollama: { model: 'x\r' } }, { anthropic: { apiKey: 'abc\u0000defghij' } },
    { anthropic: { apiKey: 'short' } }, { anthropic: { apiKey: 'has a space' } }, { anthropic: { effort: 'extreme' } },
    { anthropic: { baseUrl: 'ftp://x' } }, { ollama: { host: 'not a url' } }, { ollama: { numCtx: 10 } },
    { ollama: { numCtx: 2048.5 } }, { ollama: { concurrency: 9 } }, { anthropic: { model: 'bad model' } }, { ollama: 'x' },
  ]) {
    const res = await settings(bad);
    assert.equal(res.status, 400, JSON.stringify(bad));
    assert.equal(res.json.error.code, 'bad_request');
  }
  assert.equal(fs.readFileSync(envFile, 'utf8'), text, 'rejected settings must not touch the file');

  const cleared = await settings({ anthropic: { clearKey: true } });
  assert.equal(cleared.json.anthropic.keySet, false);
  assert.match(fs.readFileSync(envFile, 'utf8'), /\nANTHROPIC_API_KEY=\n/);

  // Restore for the remaining tests.
  const back = await settings({ anthropic: { apiKey: KEY, model: 'claude-opus-5-5', effort: 'high' }, ollama: { model: 'mock-llm:1b', numCtx: 16384, concurrency: 1 } });
  assert.equal(back.json.anthropic.ready, true);
  assert.equal(back.json.ollama.concurrency, 1);
});

test('editing .env by hand is picked up on the next request', async () => {
  const before = fs.readFileSync(envFile, 'utf8');
  fs.writeFileSync(envFile, before.replace('OLLAMA_MODEL=mock-llm:1b', 'OLLAMA_MODEL=mock-llm:8b'));
  try {
    assert.equal((await get('/api/config')).json.ollama.model, 'mock-llm:8b');
  } finally {
    fs.writeFileSync(envFile, before);
  }
  assert.equal((await get('/api/config')).json.ollama.model, 'mock-llm:1b');
});

/* ----------------------------- cancellation and queueing ----------------------------- */

test('closing the client request aborts the upstream Ollama call', async () => {
  ollama.setDelay(200);
  try {
    let killed = false;
    const call = llm(srv.port, { provider: 'ollama', prompt: EXTRACT }, (line, req) => {
      if (line.type === 'progress' && !killed) { killed = true; req.destroy(); }
    });
    await call.done;
    assert.ok(killed, 'saw progress before aborting');
    const deadline = Date.now() + 5000;
    while (!ollama.last().aborted && Date.now() < deadline) await wait(50);
    assert.equal(ollama.last().aborted, true);
    assert.equal(ollama.last().finished, false);
  } finally {
    ollama.setDelay(0);
  }
});

test('with OLLAMA_CONCURRENCY=1 a second call is queued', async () => {
  ollama.setDelay(300);
  try {
    let started;
    const startedA = new Promise(r => { started = r; });
    const a = llm(srv.port, { provider: 'ollama', prompt: 'hello' }, line => { if (line.type === 'start') started(); });
    await startedA;
    const b = llm(srv.port, { provider: 'ollama', prompt: 'hello' });
    const [ra, rb] = await Promise.all([a.done, b.done]);
    assert.equal(ra.last.type, 'done');
    assert.deepEqual(rb.lines[0], { type: 'queued', ahead: 1 });
    assert.equal(rb.lines[1].type, 'start');
    assert.equal(rb.last.type, 'done');
    assert.ok(!ra.lines.some(l => l.type === 'queued'));
  } finally {
    ollama.setDelay(0);
  }
});

/* ----------------------------- a second server: no .env, shell overrides ----------------------------- */

test('without a .env file: shell variables override, no key, and settings start from .env.example', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cbm-test2-'));
  const file = path.join(dir, '.env');
  const other = await startServer(file, { OLLAMA_HOST: ollama.url, OLLAMA_NUM_CTX: '4096', OLLAMA_IDLE_TIMEOUT_SEC: '1' });
  try {
    const c = (await request(other.port, 'GET', '/api/config?probe=1')).json;
    assert.deepEqual(c.overridden, ['OLLAMA_HOST', 'OLLAMA_NUM_CTX', 'OLLAMA_IDLE_TIMEOUT_SEC']);
    assert.equal(c.envFile.exists, false);
    assert.equal(c.ollama.numCtx, 4096);
    assert.equal(c.ollama.model, '');
    assert.equal(c.anthropic.keySet, false);
    assert.equal(c.anthropic.keyHint, '');
    assert.equal(c.anthropic.ready, false);
    assert.match(c.anthropic.error, /No ANTHROPIC_API_KEY in \.env/);

    const noModel = await llm(other.port, { provider: 'ollama', prompt: 'hi' }).done;
    assert.equal(noModel.last.code, 'model_not_found');
    assert.match(noModel.last.message, /Choose an Ollama model in Engine settings/);
    const noKey = await llm(other.port, { provider: 'anthropic', prompt: 'hi' }).done;
    assert.equal(noKey.last.code, 'no_key');

    const s = await request(other.port, 'POST', '/api/settings', { body: { ollama: { model: 'mock-llm:1b', numCtx: 8192 } } });
    assert.equal(s.status, 200, s.text);
    assert.equal(s.json.envFile.exists, true);
    assert.equal(s.json.ollama.numCtx, 4096, 'the shell value still wins');
    assert.equal(s.json.ollama.model, 'mock-llm:1b');
    const text = fs.readFileSync(file, 'utf8');
    assert.match(text, /# Claude model ID\.\nANTHROPIC_MODEL=claude-opus-5-5\n/, 'started from .env.example');
    assert.match(text, /\nOLLAMA_NUM_CTX=8192\n/);
    assert.equal(fs.statSync(file).mode & 0o777, 0o600);
    const ok = await llm(other.port, { provider: 'ollama', prompt: 'hi' }).done;
    assert.equal(ok.last.type, 'done');

    // OLLAMA_IDLE_TIMEOUT_SEC=1: a model that goes quiet for longer is stopped.
    ollama.setDelay(1500);
    try {
      const slow = await llm(other.port, { provider: 'ollama', prompt: 'hi' }).done;
      assert.equal(slow.last.code, 'timeout');
      assert.match(slow.last.message, /OLLAMA_IDLE_TIMEOUT_SEC/);
    } finally {
      ollama.setDelay(0);
    }
  } finally {
    await other.stop();
    fs.rmSync(dir, { recursive: true, force: true });
  }
  assert.match(other.output(), /Canon Beat Mapper is running at http:\/\/127\.0\.0\.1:\d+\//);
  assert.match(other.output(), /Claude API: not ready/);
  assert.match(other.output(), /Ollama: ready/);
});
