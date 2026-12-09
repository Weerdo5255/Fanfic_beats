#!/usr/bin/env node
// Canon Beat Mapper: local server.
//
// Serves index.html and answers the page's /api/* calls. It talks to the
// Claude API (through the official SDK) and to Ollama (through its REST API),
// keeping keys in a .env file so they never reach the browser.
//
//   node server.mjs [--port 8787] [--host 127.0.0.1] [--env /path/to/.env]
//
// Settings come from, in order of precedence: variables already set in the
// process environment at startup, then the .env file (re-read whenever it
// changes), then the defaults below. --port and --host beat all three.

import crypto from 'node:crypto';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { AsyncLocalStorage } from 'node:async_hooks';
import { fileURLToPath } from 'node:url';
import Anthropic, {
  APIConnectionError, APIConnectionTimeoutError, APIError, APIUserAbortError, AuthenticationError,
  BadRequestError, ContentTooLargeError, CredentialsError, NotFoundError, OverloadedError,
  PaymentRequiredError, PermissionDeniedError, RateLimitError,
} from '@anthropic-ai/sdk';

const APP_DIR = path.dirname(fileURLToPath(import.meta.url)); // ESM has no __dirname
const INDEX_FILE = path.join(APP_DIR, 'index.html');
const BODY_LIMIT = 8 * 1024 * 1024;
const PROBE_MAX_AGE_MS = 60_000;
const ANTHROPIC_MAX_RETRIES = 4;
const ANTHROPIC_TIMEOUT_MS = 30 * 60 * 1000;
const PING_AFTER_MS = 10_000;
const PROGRESS_EVERY_MS = 500;
const PROVIDERS = ['anthropic', 'ollama'];
const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
// Models that accept the server-side refusal fallback.
const FALLBACK_MODELS = /^claude-(fable-5-[12]|mythos-5-[12]|opus-5(-5)?|sonnet-5-5)$/;
const FALLBACK_BETA = 'server-side-fallback-2026-07-01';
const MODEL_RE = /^[\w.:\/@+-]{0,120}$/;
const KEY_RE = /^[\x21-\x7e]{8,400}$/;
const CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; " +
  "font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'";

const DEFAULTS = {
  PORT: '8787',
  HOST: '127.0.0.1',
  ALLOWED_HOSTS: '',
  ANTHROPIC_API_KEY: '',
  ANTHROPIC_MODEL: 'claude-opus-5-5',
  ANTHROPIC_EFFORT: 'high',
  ANTHROPIC_MAX_TOKENS: '64000',
  ANTHROPIC_BASE_URL: '',
  ANTHROPIC_CONCURRENCY: '4',
  OLLAMA_HOST: 'http://127.0.0.1:11434',
  OLLAMA_MODEL: '',
  OLLAMA_API_KEY: '',
  OLLAMA_NUM_CTX: '16384',
  OLLAMA_CONCURRENCY: '1',
  OLLAMA_KEEP_ALIVE: '10m',
  OLLAMA_IDLE_TIMEOUT_SEC: '900',
};
const KNOWN_KEYS = Object.keys(DEFAULTS);

// Known keys set in the real shell environment at startup. They win over the
// .env file and are reported as "overridden". An empty value counts as unset.
// HOST and PORT are left out: shells and other tools often set them for something else (tcsh exports HOST as the
// machine's name), which would silently move the server onto the network or another port. Use .env or --host/--port.
const SHELL_ENV = Object.fromEntries(KNOWN_KEYS.filter(k => k !== 'HOST' && k !== 'PORT' && process.env[k]).map(k => [k, process.env[k]]));

/* ============================== .env files ============================== */

const ESCAPES = { n: '\n', r: '\r', t: '\t' };

// Split the text after "KEY=" into its value and any trailing " # comment".
function splitValue(rest) {
  const lead = rest.length - rest.trimStart().length;
  const v = rest.slice(lead);
  const tail = s => (/^\s+#/.test(s) ? s : '');
  if (v.startsWith('"')) {
    let out = '';
    for (let i = 1; i < v.length; i++) {
      const c = v[i];
      if (c === '\\' && i + 1 < v.length) { const n = v[++i]; out += ESCAPES[n] ?? n; continue; }
      if (c === '"') return { value: out, comment: tail(v.slice(i + 1)) };
      out += c;
    }
    // No closing quote: read it as an unquoted value below.
  } else if (v.startsWith("'")) {
    const end = v.indexOf("'", 1);
    if (end > 0) return { value: v.slice(1, end), comment: tail(v.slice(end + 1)) };
  }
  if (lead > 0 && v.startsWith('#')) return { value: '', comment: rest }; // KEY= # note
  const m = /\s+#.*$/.exec(v);
  return m ? { value: v.slice(0, m.index).trim(), comment: m[0] } : { value: v.trim(), comment: '' };
}

const LINE_RE = /^(\s*)(export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$/;

/** Parse .env text: KEY=value, export KEY=value, quotes, inline comments. Later lines win. */
export function parseEnv(text) {
  const vars = Object.create(null);
  for (const line of String(text).split(/\r?\n/)) {
    const m = LINE_RE.exec(line);
    if (m) vars[m[3]] = splitValue(m[4]).value;
  }
  return vars;
}

/** Format a value so parseEnv reads it back unchanged. */
export function formatEnvValue(value) {
  const v = String(value);
  if (!/[\s#"'\\]/.test(v)) return v;
  return '"' + v.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n').replace(/\r/g, '\\r').replace(/\t/g, '\\t') + '"';
}

/** Set keys in .env text: replace KEY= / export KEY= lines in place, append missing keys, keep everything else. */
export function updateEnvText(text, updates) {
  const eol = /\r\n/.test(text) ? '\r\n' : '\n';
  const lines = text ? text.split(/\r?\n/) : [];
  if (lines.length && lines[lines.length - 1] === '') lines.pop();
  const done = new Set();
  const out = lines.map(line => {
    const m = LINE_RE.exec(line);
    if (!m || !Object.hasOwn(updates, m[3])) return line;
    done.add(m[3]);
    return `${m[1]}${m[2] || ''}${m[3]}=${formatEnvValue(updates[m[3]])}${splitValue(m[4]).comment}`;
  });
  for (const [k, v] of Object.entries(updates)) if (!done.has(k)) out.push(`${k}=${formatEnvValue(v)}`);
  return out.join(eol) + eol;
}

/** "host:port", "0.0.0.0" or a URL → a base URL with a scheme and no trailing slash. */
export function normalizeOllamaHost(raw) {
  const s = String(raw || '').trim() || DEFAULTS.OLLAMA_HOST;
  const hasScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(s);
  let u;
  try { u = new URL(hasScheme ? s : 'http://' + s); } catch { return s.replace(/\/+$/, ''); }
  if (!hasScheme && !u.port) u.port = '11434'; // Ollama's own default for a bare host
  if (u.hostname === '0.0.0.0') u.hostname = '127.0.0.1';
  if (u.hostname === '[::]') u.hostname = '[::1]';
  return (u.origin + u.pathname).replace(/\/+$/, '');
}

/** One effort level up, for "deep" requests. With no effort set, ask for high. */
export function bumpEffort(effort) {
  if (!effort) return 'high';
  const i = EFFORTS.indexOf(effort);
  return i < 0 ? effort : EFFORTS[Math.min(i + 1, EFFORTS.length - 1)];
}

/* ============================== configuration ============================== */

const state = {
  envPath: '',
  cli: {},
  file: { sig: null, exists: false, vars: {} },
  cfg: null,
  fingerprints: { anthropic: null, ollama: null },
  started: false,
};

// an empty value means the default, not 0
const intIn = (v, lo, hi, dflt) => { const t = String(v).trim(); const n = t === '' ? NaN : Number(t); return Number.isInteger(n) && n >= lo && n <= hi ? n : dflt; };
const stripBrackets = h => h.replace(/^\[(.*)\]$/, '$1');

function buildConfig(vars) {
  const get = k => String(SHELL_ENV[k] ?? vars[k] ?? DEFAULTS[k]).trim();
  const effort = get('ANTHROPIC_EFFORT').toLowerCase();
  const keepAlive = get('OLLAMA_KEEP_ALIVE') || DEFAULTS.OLLAMA_KEEP_ALIVE;
  const idleRaw = get('OLLAMA_IDLE_TIMEOUT_SEC'), idle = idleRaw === '' ? NaN : Number(idleRaw);   // empty: the default
  return {
    port: state.cli.port ?? intIn(get('PORT'), 0, 65535, 8787),
    host: stripBrackets(state.cli.host ?? (get('HOST') || DEFAULTS.HOST)),
    allowedHosts: get('ALLOWED_HOSTS').split(',').map(h => h.trim().toLowerCase()).filter(Boolean)
      .map(h => (h.startsWith('[') ? stripBrackets(h.replace(/:\d+$/, '')) : h.split(':').length === 2 ? h.split(':')[0] : h)),
    anthropic: {
      apiKey: get('ANTHROPIC_API_KEY'),
      model: get('ANTHROPIC_MODEL') || DEFAULTS.ANTHROPIC_MODEL,
      effort: effort === '' || EFFORTS.includes(effort) ? effort : DEFAULTS.ANTHROPIC_EFFORT,
      maxTokens: intIn(get('ANTHROPIC_MAX_TOKENS'), 1, 10_000_000, 64000),
      baseUrl: get('ANTHROPIC_BASE_URL'),
      concurrency: intIn(get('ANTHROPIC_CONCURRENCY'), 1, 64, 4),
    },
    ollama: {
      host: normalizeOllamaHost(get('OLLAMA_HOST')),
      model: get('OLLAMA_MODEL'),
      apiKey: get('OLLAMA_API_KEY'),
      numCtx: intIn(get('OLLAMA_NUM_CTX'), 256, 10_000_000, 16384),
      concurrency: intIn(get('OLLAMA_CONCURRENCY'), 1, 64, 1),
      // Ollama reads a bare number as seconds, and a string as a Go duration.
      keepAlive: /^-?\d+$/.test(keepAlive) ? Number(keepAlive) : keepAlive,
      idleTimeoutMs: Number.isFinite(idle) && idle >= 0 ? idle * 1000 : 900_000,
    },
  };
}

/** Current settings. Stats the .env file and re-reads it when it changed. */
function refreshConfig(force = false) {
  let st = null;
  try { st = fs.statSync(state.envPath); } catch { /* missing */ }
  const sig = st ? `${st.mtimeMs}:${st.size}:${st.ino}` : 'missing';
  if (!force && sig === state.file.sig && state.cfg) return state.cfg;
  let vars = {};
  if (st) {
    try { vars = parseEnv(fs.readFileSync(state.envPath, 'utf8')); }
    catch (e) { console.error(`Could not read ${state.envPath}: ${e.message}`); }
  }
  state.file = { sig, exists: !!st, vars };
  state.cfg = buildConfig(vars);
  const fp = {
    anthropic: `${state.cfg.anthropic.apiKey}\0${state.cfg.anthropic.baseUrl}`,
    ollama: `${state.cfg.ollama.host}\0${state.cfg.ollama.apiKey}`,
  };
  for (const p of PROVIDERS) {
    if (fp[p] === state.fingerprints[p]) continue;
    state.fingerprints[p] = fp[p];
    if (p === 'anthropic') anthropicClients.clear();
    if (state.started) reprobe(p); // connection settings changed: probe again
  }
  for (const s of Object.values(semaphores)) s.pump(); // a concurrency change applies now
  return state.cfg;
}

function envWritable() {
  try {
    fs.accessSync(path.dirname(state.envPath), fs.constants.W_OK);
    if (state.file.exists) fs.accessSync(state.envPath, fs.constants.W_OK);
    return true;
  } catch { return false; }
}

let writeChain = Promise.resolve();
/** Apply updates to the env file atomically (temp file + rename, mode 0600). Writes are serialised. */
function writeEnvFile(updates) {
  const run = writeChain.then(async () => {
    const file = state.envPath, dir = path.dirname(file);
    let text = '';
    try { text = await fsp.readFile(file, 'utf8'); }
    catch (e) {
      if (e.code !== 'ENOENT') throw e;
      // No env file yet: start from the example so the comments come along.
      for (const ex of [path.join(dir, '.env.example'), path.join(APP_DIR, '.env.example')]) {
        try { text = await fsp.readFile(ex, 'utf8'); break; } catch { /* try the next */ }
      }
    }
    const tmp = path.join(dir, `.${path.basename(file)}.${process.pid}.${crypto.randomBytes(6).toString('hex')}.tmp`);
    const fh = await fsp.open(tmp, 'wx', 0o600);
    try {
      await fh.writeFile(updateEnvText(text, updates), 'utf8');
      await fh.sync();
    } finally { await fh.close(); }
    try {
      await fsp.chmod(tmp, 0o600);
      await fsp.rename(tmp, file);
    } catch (e) {
      await fsp.rm(tmp, { force: true });
      throw e;
    }
  });
  writeChain = run.catch(() => {});
  return run;
}

/* ============================== helpers ============================== */

class HttpError extends Error {
  constructor(status, code, message) { super(message); this.status = status; this.code = code; }
}
/** An error reported to the page as an NDJSON {type:"error"} line. */
class LlmError extends Error {
  // status: the provider's HTTP status, if any; the page does not retry 4xx errors (other than 408/409)
  constructor(code, message, status) { super(message); this.code = code; if (status) this.status = status; }
}
const bad = msg => { throw new HttpError(400, 'bad_request', msg); };
const isObj = v => v !== null && typeof v === 'object' && !Array.isArray(v);

/** Remove the configured keys from outgoing text, in case an upstream error echoes one. */
function redact(text) {
  const cfg = state.cfg;
  if (!cfg) return text;
  for (const k of [cfg.anthropic.apiKey, cfg.ollama.apiKey]) if (k && k.length >= 8 && text.includes(k)) text = text.split(k).join('…');
  return text;
}

function sendJson(res, status, obj, headers = {}) {
  const body = redact(JSON.stringify(obj));
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
    'Content-Length': Buffer.byteLength(body),
    ...headers,
  });
  res.end(body);
}
const sendError = (res, status, code, message, headers) => sendJson(res, status, { error: { code, message } }, headers);

function readBody(req) {
  return new Promise((resolve, reject) => {
    const tooLarge = () => new HttpError(413, 'too_large', 'The request body is larger than 8 MB.');
    if (Number(req.headers['content-length']) > BODY_LIMIT) { req.resume(); return reject(tooLarge()); }
    const chunks = [];
    let size = 0, failed = false;
    req.on('data', c => {
      if (failed) return;
      size += c.length;
      if (size > BODY_LIMIT) { failed = true; chunks.length = 0; reject(tooLarge()); return; }
      chunks.push(c);
    });
    req.on('end', () => { if (!failed) resolve(Buffer.concat(chunks).toString('utf8')); });
    req.on('error', reject);
  });
}

async function readJson(req) {
  const text = await readBody(req);
  let body;
  try { body = JSON.parse(text); } catch { bad('The request body is not valid JSON.'); }
  if (!isObj(body)) bad('The request body must be a JSON object.');
  return body;
}

const sleep = (ms, signal) => new Promise((resolve, reject) => {
  if (signal?.aborted) return reject(new LlmError('cancelled', 'The request was cancelled.'));
  const t = setTimeout(() => { signal?.removeEventListener('abort', onAbort); resolve(); }, ms);
  const onAbort = () => { clearTimeout(t); reject(new LlmError('cancelled', 'The request was cancelled.')); };
  signal?.addEventListener('abort', onAbort, { once: true });
});

function retryAfterMs(headers) {
  const ms = parseFloat(headers.get('retry-after-ms') || '');
  if (ms > 0) return ms;
  const ra = headers.get('retry-after');
  if (!ra) return null;
  const s = parseFloat(ra);
  if (!Number.isNaN(s)) return s * 1000;
  const at = Date.parse(ra) - Date.now();
  return at > 0 ? at : null;
}

/* ============================== concurrency ============================== */

/** A FIFO semaphore whose size is read from the current settings each time it is checked. */
class Semaphore {
  constructor(limit) { this.limit = limit; this.active = 0; this.queue = []; }

  /** Resolves with a release function. onQueued(ahead) is called while waiting, whenever "ahead" changes. */
  acquire(signal, onQueued) {
    return new Promise((resolve, reject) => {
      if (signal.aborted) return reject(new LlmError('cancelled', 'The request was cancelled.'));
      const w = { resolve, signal, onQueued, ahead: -1 };
      w.onAbort = () => {
        const i = this.queue.indexOf(w);
        if (i >= 0) { this.queue.splice(i, 1); this.notify(); }
        reject(new LlmError('cancelled', 'The request was cancelled.'));
      };
      signal.addEventListener('abort', w.onAbort, { once: true });
      this.queue.push(w);
      this.pump();
    });
  }

  pump() {
    while (this.queue.length && this.active < this.limit()) {
      const w = this.queue.shift();
      w.signal.removeEventListener('abort', w.onAbort);
      this.active++;
      let released = false;
      w.resolve(() => { if (!released) { released = true; this.active--; this.pump(); } });
    }
    this.notify();
  }

  // "ahead" = how many running requests must finish before this one starts.
  notify() {
    const over = Math.max(0, this.active - this.limit());
    this.queue.forEach((w, i) => {
      const ahead = over + i + 1;
      if (ahead !== w.ahead) { w.ahead = ahead; w.onQueued(ahead); }
    });
  }
}

const semaphores = {
  anthropic: new Semaphore(() => state.cfg.anthropic.concurrency),
  ollama: new Semaphore(() => state.cfg.ollama.concurrency),
};
const activeJobs = new Set();

/* ============================== NDJSON stream ============================== */

const socketStreams = new WeakMap(); // socket -> abort callbacks of the streams still open on it
/** Start a 200 NDJSON response and return the helpers that write to it. */
function openStream(req, res) {
  res.writeHead(200, {
    'Content-Type': 'application/x-ndjson; charset=utf-8',
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
    'X-Accel-Buffering': 'no',
  });
  res.flushHeaders();
  req.socket.setNoDelay(true);

  const ac = new AbortController();
  activeJobs.add(ac);
  let finished = false, lastWrite = Date.now(), lastProgress = 0, phase = null, chars = 0;
  // The page went away (tab closed, fetch aborted): stop the upstream call.
  const gone = () => { if (!finished) ac.abort(); };
  res.on('close', gone);
  // A pipelined request's response is not attached to the socket yet, and on Node 20/22 it gets no 'close' of its own.
  // One socket listener serves all its streams: one each would pass the listener limit with 9 or more pipelined requests.
  let open = socketStreams.get(req.socket);
  if (!open) { const set = open = new Set(); socketStreams.set(req.socket, set); req.socket.once('close', () => set.forEach(f => f())); }
  open.add(gone);
  if (req.socket.destroyed || res.destroyed) ac.abort(); // it went away before these listeners were attached

  const send = obj => {
    if (finished || res.destroyed || res.writableEnded) return;
    res.write(redact(JSON.stringify(obj)) + '\n');
    lastWrite = Date.now();
  };
  const ping = setInterval(() => { if (Date.now() - lastWrite >= PING_AFTER_MS) send({ type: 'ping' }); }, 1000);

  const progress = ph => {
    const now = Date.now();
    if (ph === phase && now - lastProgress < PROGRESS_EVERY_MS) return;
    phase = ph;
    lastProgress = now;
    send({ type: 'progress', chars, phase });
  };

  return {
    signal: ac.signal,
    send,
    start: (provider, model) => send({ type: 'start', provider, model }),
    progress,
    addChars: (n, ph = 'writing') => { chars += n; progress(ph); },
    // Retries are only announced before any output has been streamed.
    retry: (attempt, waitMs, message) => { if (chars === 0) send({ type: 'retry', attempt, waitMs: Math.round(waitMs), message }); },
    end: () => {
      finished = true;
      open.delete(gone);   // keep-alive sockets serve many requests
      clearInterval(ping);
      activeJobs.delete(ac);
      if (!res.writableEnded) res.end();
    },
  };
}

/* ============================== Claude API ============================== */

// Carries the per-request retry callback into the SDK middleware below.
const llmContext = new AsyncLocalStorage();

/**
 * SDK middleware: runs once per HTTP attempt. When an attempt fails in a way
 * the SDK will retry, tell the page through the current request's onRetry.
 */
async function retryNotice(request, next) {
  const ctx = llmContext.getStore();
  if (!ctx) return next(request);
  const attempt = Number(request.headers.get('x-stainless-retry-count') || 0);
  const more = attempt < ANTHROPIC_MAX_RETRIES;
  const backoff = Math.min(500 * 2 ** attempt, 8000); // the SDK's default backoff, upper bound
  let res;
  try {
    res = await next(request);
  } catch (e) {
    if (more && !ctx.signal.aborted) ctx.onRetry(attempt + 1, backoff, 'Could not reach the Claude API. Retrying.');
    throw e;
  }
  if (more && !res.ok) {
    const hint = res.headers.get('x-should-retry');
    const retryable = hint === 'true' || (hint !== 'false' && (res.status === 408 || res.status === 409 || res.status === 429 || res.status >= 500));
    if (retryable) {
      const why = res.status === 429 ? 'The Claude API rate limit was reached.'
        : res.status === 529 ? 'Claude is overloaded.'
          : `The Claude API answered HTTP ${res.status}.`;
      ctx.onRetry(attempt + 1, retryAfterMs(res.headers) ?? backoff, `${why} Retrying.`);
    }
  }
  return res;
}

// One client per (key, base URL).
const anthropicClients = new Map();
function anthropicClient(a) {
  const id = `${a.apiKey}\0${a.baseUrl}`;
  let client = anthropicClients.get(id);
  if (!client) {
    const opts = { maxRetries: ANTHROPIC_MAX_RETRIES, timeout: ANTHROPIC_TIMEOUT_MS, middleware: [retryNotice] };
    if (a.apiKey) opts.apiKey = a.apiKey; // otherwise the SDK looks for an `ant auth login` profile
    if (a.baseUrl) opts.baseURL = a.baseUrl;
    client = new Anthropic(opts);
    anthropicClients.set(id, client);
  }
  return client;
}

const NO_KEY = 'No ANTHROPIC_API_KEY in .env, and no `ant auth login` sign-in was found. Add an API key in Engine settings.';

/** Map an SDK error to an error code and a sentence the user can act on. Most specific first. */
function anthropicError(e, a, model) {
  if (e instanceof LlmError) return e;
  const status = e && e.status;
  const detail = String((e && (e.apiMessage || e.message)) || e).slice(0, 400);
  if (e instanceof CredentialsError) { anthropicClients.clear(); return new LlmError('no_key', NO_KEY); }
  if (e instanceof AuthenticationError) {
    if (!a.apiKey) anthropicClients.clear(); // let a fresh `ant auth login` be picked up next time
    return new LlmError('auth', a.apiKey
      ? 'The Claude API rejected the API key (HTTP 401). Check ANTHROPIC_API_KEY in Engine settings.'
      : 'The Claude API rejected the saved sign-in (HTTP 401). Run `ant auth login` again, or add an API key in Engine settings.');
  }
  if (e instanceof PermissionDeniedError) return new LlmError('auth', `This API key is not allowed to do that (HTTP 403): ${detail}`);
  if (e instanceof NotFoundError) {
    return new LlmError('model_not_found', model
      ? `The Claude API has no model "${model}" for this key. Choose another model in Engine settings.`
      : `The Claude API answered "not found" (HTTP 404). Check ANTHROPIC_BASE_URL.`);
  }
  if (e instanceof RateLimitError) return new LlmError('rate_limited', 'The Claude API rate limit was reached and retries ran out. Wait a minute and try again, or lower ANTHROPIC_CONCURRENCY.');
  if (e instanceof OverloadedError || (e instanceof APIError && status === 529)) return new LlmError('overloaded', 'Claude is overloaded right now and retries ran out. Try again in a few minutes.');
  if (e instanceof BadRequestError) return new LlmError('bad_request', `The Claude API rejected the request: ${detail}`);
  if (e instanceof ContentTooLargeError) return new LlmError('bad_request', 'The text is too large for the Claude API (HTTP 413). Shorten it and try again.');
  if (e instanceof APIConnectionTimeoutError) return new LlmError('timeout', 'The Claude API did not answer in time. Try again.');
  if (e instanceof APIUserAbortError) return new LlmError('cancelled', 'The request was cancelled.');
  if (e instanceof APIConnectionError) {
    return new LlmError('unreachable', a.baseUrl
      ? `Can't reach the Claude API at ${a.baseUrl}. Check ANTHROPIC_BASE_URL and your connection.`
      : "Can't reach the Claude API. Check your internet connection.");
  }
  if (e instanceof PaymentRequiredError) return new LlmError('api_error', `The Claude API reports a billing problem (HTTP 402): ${detail}`, 402);
  if (e instanceof APIError) return new LlmError('api_error', `The Claude API returned an error${status ? ` (HTTP ${status})` : ''}: ${detail}`, status);
  return new LlmError('api_error', `The Claude API call failed: ${detail}`);
}

// Which effort levels each model accepts, from the Models API (model id -> capabilities.effort, or null if unknown).
const effortCaps = new Map();
async function effortCapsFor(client, model, signal) {
  if (effortCaps.has(model)) return effortCaps.get(model);
  let caps = null;
  try {
    const m = await client.models.retrieve(model, undefined, { timeout: 10_000, maxRetries: 1, signal });
    caps = (m && m.capabilities && m.capabilities.effort) || null;
    effortCaps.set(model, caps);
  } catch (e) {
    if (e && e.status === 404) effortCaps.set(model, null);   // e.g. a proxy without this endpoint: ask once
  }
  return caps;
}
/** The highest effort at or below the one asked for that the model accepts; '' if it takes none; as asked if unknown. */
export function fitEffort(effort, caps) {
  if (!effort || !caps) return effort;
  if (!caps.supported) return '';
  for (let i = EFFORTS.indexOf(effort); i >= 0; i--) if (caps[EFFORTS[i]] && caps[EFFORTS[i]].supported) return EFFORTS[i];
  return '';
}

async function runAnthropic(job, cfg, out) {
  const a = cfg.anthropic;
  const model = job.model || a.model;

  let client;
  try { client = anthropicClient(a); }
  catch (e) { throw new LlmError(a.apiKey ? 'api_error' : 'no_key', a.apiKey ? `Could not set up the Claude API client: ${e.message}` : NO_KEY); }

  // A deep read asks for one level more; either way, send only a level this model accepts (older models take fewer, some none)
  const want = job.deep ? bumpEffort(a.effort) : a.effort;
  const effort = want ? fitEffort(want, await effortCapsFor(client, model, out.signal)) : want;
  // No temperature/top_p/top_k (current models reject them) and no thinking
  // parameter (thinking is adaptive by default).
  const params = { model, max_tokens: a.maxTokens, messages: [{ role: 'user', content: job.prompt }] };
  if (job.system) params.system = job.system;
  const oc = {};
  if (effort) oc.effort = effort;
  if (job.schema) oc.format = { type: 'json_schema', schema: job.schema };
  if (Object.keys(oc).length) params.output_config = oc;

  out.start('anthropic', model);
  const ctx = { signal: out.signal, onRetry: out.retry };
  const stream = llmContext.run(ctx, () => (FALLBACK_MODELS.test(model)
    // If the model declines for policy reasons, the API re-runs the request on its default fallback model.
    ? client.beta.messages.stream({ ...params, betas: [FALLBACK_BETA], fallbacks: 'default' }, { signal: out.signal })
    : client.messages.stream(params, { signal: out.signal })));
  stream.on('streamEvent', ev => {
    if (ev.type !== 'content_block_start') return;
    const t = ev.content_block && ev.content_block.type;
    if (t === 'thinking' || t === 'redacted_thinking') out.progress('thinking');
    else if (t === 'text') out.progress('writing');
  });
  stream.on('text', delta => out.addChars(delta.length, 'writing'));

  let msg;
  try { msg = await stream.finalMessage(); }
  catch (e) { throw anthropicError(e, a, model); }

  // Check stop_reason before reading content.
  if (msg.stop_reason === 'refusal') {
    const cat = msg.stop_details && msg.stop_details.category;
    throw new LlmError('refused', `Claude declined this request${cat ? ` (category: ${cat})` : ''}. Try rephrasing the text, or use another engine.`);
  }
  if (msg.stop_reason === 'max_tokens') {
    throw new LlmError('truncated', `Claude's reply hit the ${a.maxTokens}-token output limit before it finished. Raise ANTHROPIC_MAX_TOKENS in .env, or analyse a shorter text.`);
  }
  if (msg.stop_reason === 'model_context_window_exceeded') {
    throw new LlmError('truncated', `The text and the reply together filled ${model}'s context window, so the reply was cut off. Choose a model with a larger context window, or analyse a shorter text.`);
  }
  const text = msg.content.filter(b => b.type === 'text').map(b => b.text).join('');
  return {
    text,
    usage: { input: msg.usage?.input_tokens ?? 0, output: msg.usage?.output_tokens ?? 0 },
    stopReason: msg.stop_reason,
    model: msg.model || model,
  };
}

async function probeAnthropic(cfg) {
  try {
    const page = await anthropicClient(cfg.anthropic).models.list({ limit: 1 }, { timeout: 10_000, maxRetries: 0 });
    return { ready: true, error: '', models: page.data.map(m => m.id) };
  } catch (e) {
    return { ready: false, error: anthropicError(e, cfg.anthropic).message, models: [] };
  }
}

async function listAnthropicModels(cfg) {
  const page = await anthropicClient(cfg.anthropic).models.list({ limit: 100 }, { timeout: 15_000, maxRetries: 1 });
  return page.data.map(m => ({ id: m.id, name: m.display_name || m.id }));
}

/* ============================== Ollama ============================== */

const ollamaHeaders = (o, extra = {}) => (o.apiKey ? { ...extra, Authorization: `Bearer ${o.apiKey}` } : extra);
const unreachable = o => `Can't reach Ollama at ${o.host}. Is it running? Start it with: ollama serve`;

async function errorDetail(res) {
  const text = await res.text().catch(() => '');
  try { const j = JSON.parse(text); if (j && j.error) return String(typeof j.error === 'string' ? j.error : j.error.message || JSON.stringify(j.error)).slice(0, 300); } catch { /* not JSON */ }
  return text.trim().slice(0, 300);
}

function ollamaHttpError(status, detail, o, model) {
  if (model && (status === 404 || /model .*not found/i.test(detail))) {
    return new LlmError('model_not_found', `Ollama has no model "${model}". Pull it with: ollama pull ${model}`);
  }
  if (status === 401 || status === 403) return new LlmError('auth', `Ollama at ${o.host} refused the request (HTTP ${status}). Check OLLAMA_API_KEY in Engine settings.`);
  if (status === 400) return new LlmError('bad_request', `Ollama rejected the request: ${detail || 'HTTP 400'}`);
  if (status === 429) return new LlmError('rate_limited', 'Ollama is limiting requests. Wait a little and try again.');
  if (status === 503) return new LlmError('overloaded', 'Ollama is busy with other requests. Try again shortly, or lower OLLAMA_CONCURRENCY.');
  return new LlmError('api_error', `Ollama at ${o.host} answered HTTP ${status}${detail ? `: ${detail}` : ''}.`, status);
}

/** GET a JSON endpoint of Ollama with a timeout. */
async function ollamaGet(o, p, timeoutMs) {
  let res;
  try {
    res = await fetch(o.host + p, { headers: ollamaHeaders(o), signal: AbortSignal.timeout(timeoutMs) });
  } catch (e) {
    if (e && e.name === 'TimeoutError') throw new LlmError('timeout', `Ollama at ${o.host} did not answer within ${timeoutMs / 1000} seconds.`);
    throw new LlmError('unreachable', unreachable(o));
  }
  if (!res.ok) throw ollamaHttpError(res.status, await errorDetail(res), o, null);
  try { return await res.json(); } catch { throw new LlmError('api_error', `${o.host} answered, but not like Ollama does. Check OLLAMA_HOST.`); }
}

async function probeOllama(cfg) {
  const o = cfg.ollama;
  try {
    const [ver, tags] = await Promise.all([ollamaGet(o, '/api/version', 5000).catch(e => ({ error: e })), ollamaGet(o, '/api/tags', 5000)]);
    return {
      ready: true, error: '',
      version: ver && !ver.error ? String(ver.version || '') : '',
      models: (Array.isArray(tags.models) ? tags.models : []).map(m => m.name || m.model).filter(Boolean),
    };
  } catch (e) {
    return { ready: false, error: e.message, version: '', models: [] };
  }
}

async function listOllamaModels(cfg) {
  const tags = await ollamaGet(cfg.ollama, '/api/tags', 5000);
  return (Array.isArray(tags.models) ? tags.models : []).map(m => ({
    id: m.name || m.model, name: m.name || m.model, size: m.size ?? 0,
    family: (m.details && m.details.family) || '', params: (m.details && m.details.parameter_size) || '',
  }));
}

const stripThink = s => s.replace(/<think>[\s\S]*?<\/think>/g, '');

async function runOllama(job, cfg, out) {
  const o = cfg.ollama;
  const model = job.model || o.model;
  const messages = [];
  if (job.system) messages.push({ role: 'system', content: job.system });
  messages.push({ role: 'user', content: job.prompt });
  const body = JSON.stringify({
    model, messages, stream: true,
    format: job.schema || 'json',
    options: { num_ctx: o.numCtx, temperature: 0.2 },
    keep_alive: o.keepAlive,
  });
  out.start('ollama', model);

  // Our own controller: aborted when the page goes away, or when Ollama goes quiet for too long.
  const ctrl = new AbortController();
  const onAbort = () => ctrl.abort();
  out.signal.addEventListener('abort', onAbort, { once: true });
  let idleTimer = null, idled = false, complete = false, gotOutput = false;
  const kick = () => {
    clearTimeout(idleTimer);
    if (o.idleTimeoutMs > 0) idleTimer = setTimeout(() => { idled = true; ctrl.abort(); }, o.idleTimeoutMs);
  };

  try {
    let res;
    for (let attempt = 0; ; attempt++) {
      kick();
      res = await fetch(o.host + '/api/chat', {
        method: 'POST', body, signal: ctrl.signal,
        headers: ollamaHeaders(o, { 'Content-Type': 'application/json' }),
      });
      if (res.ok) break;
      const detail = await errorDetail(res);
      const ra = retryAfterMs(res.headers);
      // wait here only briefly: a longer wait would hold the slot, so leave it to the page's backoff (429 and 503 are transient there)
      if ((res.status === 429 || res.status === 503) && attempt < 2 && !(ra > 60_000)) {
        const waitMs = ra ?? [2000, 5000][attempt];
        out.retry(attempt + 1, waitMs, res.status === 429 ? 'Ollama is limiting requests. Retrying.' : 'Ollama is busy. Retrying.');
        clearTimeout(idleTimer);   // a wait chosen here is not Ollama going quiet; kick() re-arms it before the next request
        await sleep(waitMs, ctrl.signal);
        continue;
      }
      throw ollamaHttpError(res.status, detail, o, model);
    }

    // The reply is NDJSON: one chunk per line, the last one with done: true.
    const decoder = new TextDecoder();
    let buf = '', content = '', final = null;
    const handle = line => {
      let obj;
      try { obj = JSON.parse(line); } catch { return; }
      if (obj.error) throw new LlmError('api_error', `Ollama reported an error: ${String(obj.error).slice(0, 300)}`);
      const m = obj.message || {};
      if (m.thinking) out.progress('thinking');
      if (m.content) {
        content += m.content;
        gotOutput = true;
        // Some models write their reasoning inside <think>…</think> in the content.
        const inThink = content.lastIndexOf('<think>') > content.lastIndexOf('</think>');
        out.addChars(m.content.length, inThink ? 'thinking' : 'writing');
      }
      if (obj.done) final = obj;
    };
    for await (const chunk of res.body) {
      kick();
      buf += decoder.decode(chunk, { stream: true });
      let nl;
      while ((nl = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (line) handle(line);
      }
    }
    buf += decoder.decode();
    if (buf.trim()) handle(buf.trim());
    if (!final) throw new LlmError('api_error', 'Ollama closed the connection before the reply was complete. Try again.');
    complete = true;

    const input = final.prompt_eval_count ?? 0, output = final.eval_count ?? 0;
    const full = input >= 0.98 * o.numCtx;
    if (final.done_reason === 'length') {
      throw new LlmError('truncated', full
        ? `The text filled the model's context window (num_ctx ${o.numCtx} tokens), so the reply was cut off. Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.`
        : `The reply was cut off before it finished (num_ctx ${o.numCtx} tokens). Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.`);
    }
    const result = { text: stripThink(content).trim(), usage: { input, output }, stopReason: final.done_reason || 'stop', model: final.model || model };
    if (full) result.warning = `The prompt used ${input} of ${o.numCtx} context tokens, so Ollama may have cut the start of the text to fit. Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.`;
    return result;
  } catch (e) {
    if (e instanceof LlmError) {
      if (e.code !== 'cancelled' || !idled) throw e;
    }
    if (idled) throw new LlmError('timeout', `Ollama sent nothing for ${Math.round(o.idleTimeoutMs / 1000)} seconds, so the request was stopped. Try a smaller model, or raise OLLAMA_IDLE_TIMEOUT_SEC.`);
    if (out.signal.aborted) throw new LlmError('cancelled', 'The request was cancelled.');
    if (gotOutput) throw new LlmError('unreachable', `The connection to Ollama at ${o.host} dropped in the middle of the reply. Try again.`);
    throw new LlmError('unreachable', unreachable(o));
  } finally {
    clearTimeout(idleTimer);
    out.signal.removeEventListener('abort', onAbort);
    if (!complete) ctrl.abort(); // stop Ollama generating if we bailed out early
  }
}

/* ============================== probes ============================== */

const probes = {
  anthropic: { ready: null, error: '', checkedAt: null, checkedMs: 0, models: [], inflight: null, gen: 0 },
  ollama: { ready: null, error: '', checkedAt: null, checkedMs: 0, models: [], version: '', inflight: null, gen: 0 },
};

/**
 * Probe a provider and store the result in probes[provider]. A probe already
 * in flight is reused if it started at or after `since` (ms); pass
 * since: Date.now() for a fresh one.
 */
function probe(provider, { since = 0 } = {}) {
  const cfg = refreshConfig(); // first: a settings change starts its own fresh probe
  const p = probes[provider];
  if (p.inflight && p.inflightSince >= since) return p.inflight;
  const gen = ++p.gen; // a newer probe makes older results stale
  const run = (provider === 'anthropic' ? probeAnthropic(cfg) : probeOllama(cfg)).then(r => {
    if (p.gen !== gen) return;
    const now = new Date();
    Object.assign(p, r, { checkedAt: now.toISOString(), checkedMs: now.getTime() });
  }).finally(() => { if (p.inflight === run) p.inflight = null; });
  p.inflight = run;
  p.inflightSince = Date.now();
  return run;
}

/** Forget a provider's probe result (its connection settings changed) and probe again. */
function reprobe(provider) {
  Object.assign(probes[provider], { ready: null, error: '', checkedAt: null, checkedMs: 0, models: [], inflight: null }, provider === 'ollama' ? { version: '' } : {});
  probes[provider].gen++;
  return probe(provider).catch(() => {});
}

function refreshStaleProbes() {
  for (const name of PROVIDERS) {
    const p = probes[name];
    if (!p.inflight && (!p.checkedMs || Date.now() - p.checkedMs > PROBE_MAX_AGE_MS)) probe(name).catch(() => {});
  }
}

function configPayload() {
  const { anthropic: a, ollama: o } = state.cfg;
  const pa = probes.anthropic, po = probes.ollama;
  return {
    app: 'canon-beat-mapper',
    version: 1,
    envFile: { path: state.envPath, exists: state.file.exists, writable: envWritable() },
    anthropic: {
      keySet: !!a.apiKey,
      keyHint: a.apiKey ? '…' + a.apiKey.slice(-4) : '', // never the key itself
      model: a.model,
      effort: a.effort,
      baseUrlCustom: !!a.baseUrl,
      ready: pa.ready, error: pa.error, checkedAt: pa.checkedAt,
    },
    ollama: {
      host: o.host, model: o.model, numCtx: o.numCtx, keySet: !!o.apiKey, concurrency: o.concurrency,
      ready: po.ready, error: po.error, models: po.models, version: po.version, checkedAt: po.checkedAt,
    },
    overridden: KNOWN_KEYS.filter(k => Object.hasOwn(SHELL_ENV, k)),
  };
}

/* ============================== API routes ============================== */

function validateJob(body) {
  const { provider, model, prompt, system, schema, deep } = body;
  if (!PROVIDERS.includes(provider)) bad('"provider" must be "anthropic" or "ollama".');
  if (model !== undefined && model !== null && (typeof model !== 'string' || !MODEL_RE.test(model))) bad('"model" must be a model name of up to 120 characters.');
  if (typeof prompt !== 'string' || !prompt.trim()) bad('"prompt" must be a non-empty string.');
  if (system !== undefined && system !== null && typeof system !== 'string') bad('"system" must be a string.');
  if (schema !== undefined && schema !== null && !isObj(schema)) bad('"schema" must be a JSON Schema object.');
  if (deep !== undefined && deep !== null && typeof deep !== 'boolean') bad('"deep" must be true or false.');
  return { provider, model: model || '', prompt, system: system || '', schema: schema || null, deep: !!deep };
}

async function handleLlm(req, res) {
  const job = validateJob(await readJson(req));
  const cfg = refreshConfig();
  const out = openStream(req, res);
  try {
    if (job.provider === 'ollama' && !(job.model || cfg.ollama.model)) {
      throw new LlmError('model_not_found', 'Choose an Ollama model in Engine settings.');
    }
    const release = await semaphores[job.provider].acquire(out.signal, ahead => out.send({ type: 'queued', ahead }));
    try {
      const now = refreshConfig(); // settings may have changed while queued
      const result = job.provider === 'anthropic' ? await runAnthropic(job, now, out) : await runOllama(job, now, out);
      out.send({ type: 'done', ...result });
    } finally {
      release();
    }
  } catch (e) {
    const err = e instanceof LlmError ? e : new LlmError('api_error', `Unexpected error: ${e && e.message ? e.message : e}`);
    if (!(e instanceof LlmError)) console.error(e);
    out.send({ type: 'error', code: err.code, message: err.message, ...(err.status ? { status: err.status } : {}) });
  } finally {
    out.end();
  }
}

function validateSettings(body) {
  // No value may break out of its .env line.
  (function scan(v) {
    if (typeof v === 'string' && /[\r\n\0]/.test(v)) bad('Values may not contain line breaks or NUL characters.');
    if (v && typeof v === 'object') Object.values(v).forEach(scan);
  })(body);

  const u = {};
  const str = (v, name) => { if (typeof v !== 'string') bad(`"${name}" must be a string.`); return v.trim(); };
  const modelName = (v, name) => { const s = str(v, name); if (!MODEL_RE.test(s)) bad(`"${name}" is not a valid model name.`); return s; };
  const httpUrl = (v, name, allowEmpty) => {
    const s = str(v, name);
    if (!s && allowEmpty) return '';
    let url;
    try { url = new URL(s); } catch { bad(`"${name}" must be an http:// or https:// URL.`); }
    if (!/^https?:$/.test(url.protocol) || !url.hostname) bad(`"${name}" must be an http:// or https:// URL.`);
    if (url.username || url.password) bad(`"${name}" may not contain a user name or password.`);
    return s.replace(/\/+$/, '');
  };
  const int = (v, lo, hi, name) => {
    const n = typeof v === 'string' && /^\d+$/.test(v.trim()) ? Number(v) : v;
    if (!Number.isInteger(n) || n < lo || n > hi) bad(`"${name}" must be a whole number from ${lo} to ${hi}.`);
    return String(n);
  };
  // apiKey sets the key, clearKey: true empties it; an empty or missing apiKey leaves it alone.
  const key = (section, envKey, name) => {
    if (section.clearKey !== undefined && typeof section.clearKey !== 'boolean') bad(`"${name}.clearKey" must be true or false.`);
    const k = section.apiKey;
    if (section.clearKey) {
      if (k) bad(`Send either "${name}.apiKey" or "${name}.clearKey", not both.`);
      u[envKey] = '';
      return;
    }
    if (k === undefined || k === null || k === '') return;
    if (typeof k !== 'string' || !KEY_RE.test(k)) bad(`"${name}.apiKey" must be 8 to 400 printable characters with no spaces.`);
    u[envKey] = k;
  };

  const { anthropic: a, ollama: o } = body;
  if (a !== undefined && !isObj(a)) bad('"anthropic" must be an object.');
  if (o !== undefined && !isObj(o)) bad('"ollama" must be an object.');
  if (a) {
    key(a, 'ANTHROPIC_API_KEY', 'anthropic');
    if (a.model !== undefined) u.ANTHROPIC_MODEL = modelName(a.model, 'anthropic.model');
    if (a.effort !== undefined) {
      if (!['', ...EFFORTS].includes(a.effort)) bad('"anthropic.effort" must be one of: low, medium, high, xhigh, max, or empty.');
      u.ANTHROPIC_EFFORT = a.effort;
    }
    if (a.baseUrl !== undefined) u.ANTHROPIC_BASE_URL = httpUrl(a.baseUrl, 'anthropic.baseUrl', true);
  }
  if (o) {
    if (o.host !== undefined) u.OLLAMA_HOST = httpUrl(o.host, 'ollama.host', false);
    if (o.model !== undefined) u.OLLAMA_MODEL = modelName(o.model, 'ollama.model');
    key(o, 'OLLAMA_API_KEY', 'ollama');
    if (o.numCtx !== undefined) u.OLLAMA_NUM_CTX = int(o.numCtx, 1024, 1048576, 'ollama.numCtx');
    if (o.concurrency !== undefined) u.OLLAMA_CONCURRENCY = int(o.concurrency, 1, 8, 'ollama.concurrency');
  }
  return u;
}

async function handleSettings(req, res) {
  const updates = validateSettings(await readJson(req));
  const since = Date.now();
  if (Object.keys(updates).length) {
    try { await writeEnvFile(updates); }
    catch (e) { throw new HttpError(500, 'write_failed', `Could not write ${state.envPath}: ${e.message}`); }
  }
  refreshConfig(true); // starts fresh probes for providers whose connection settings changed
  await Promise.all(PROVIDERS.map(p => probe(p, { since })));
  sendJson(res, 200, configPayload());
}

async function handleTest(req, res) {
  const { provider } = await readJson(req);
  if (!PROVIDERS.includes(provider)) bad('"provider" must be "anthropic" or "ollama".');
  await probe(provider, { since: Date.now() });
  const p = probes[provider], cfg = state.cfg;
  let message = p.error;
  if (p.ready && provider === 'ollama') {
    const o = cfg.ollama;
    const has = o.model && p.models.some(m => m === o.model || m === `${o.model}:latest`);
    message = `Connected to Ollama${p.version ? ' ' + p.version : ''} at ${o.host}, with ${p.models.length} model${p.models.length === 1 ? '' : 's'} installed.` +
      (!o.model ? ' Choose a model in Engine settings.' : has ? ` "${o.model}" is ready.` : ` "${o.model}" is not installed. Pull it with: ollama pull ${o.model}`);
  } else if (p.ready) {
    const a = cfg.anthropic;
    message = `Connected to the Claude API${a.baseUrl ? ` at ${a.baseUrl}` : ''}, using ${a.apiKey ? `the API key ending ${a.apiKey.slice(-4)}` : 'credentials from your environment or `ant auth login`'}.`;
  }
  // the Claude API probe reads only the first model, so its list would replace the full one on the page
  sendJson(res, 200, { ok: !!p.ready, message, models: provider === 'ollama' ? p.models : [] });
}

async function handleModels(res, url) {
  const provider = url.searchParams.get('provider');
  if (!PROVIDERS.includes(provider)) bad('"provider" must be "anthropic" or "ollama".');
  const cfg = refreshConfig();
  try {
    const models = provider === 'ollama' ? await listOllamaModels(cfg) : await listAnthropicModels(cfg);
    sendJson(res, 200, { models });
  } catch (e) {
    const err = provider === 'anthropic' ? anthropicError(e, cfg.anthropic) : e;
    sendJson(res, 200, { models: [], error: err.message });
  }
}

async function handleConfig(res, url) {
  if (url.searchParams.get('probe') === '1') {
    const since = Date.now();
    await Promise.all(PROVIDERS.map(p => probe(p, { since })));
  }
  else refreshStaleProbes(); // answer now; stale results refresh in the background
  sendJson(res, 200, configPayload());
}

const API_ROUTES = {
  '/api/config': { GET: (req, res, url) => handleConfig(res, url) },
  '/api/models': { GET: (req, res, url) => handleModels(res, url) },
  '/api/test': { POST: (req, res) => handleTest(req, res) },
  '/api/llm': { POST: (req, res) => handleLlm(req, res) },
  '/api/settings': { POST: (req, res) => handleSettings(req, res) },
};

/* ============================== HTTP ============================== */

/** The hostname in a Host header, lower-cased, without port or IPv6 brackets; null if malformed. */
function hostnameOf(host) {
  if (!host || /[\s@\/\\?#]/.test(host)) return null;
  try { return stripBrackets(new URL('http://' + host).hostname).toLowerCase(); } catch { return null; }
}

function hostAllowed(host, cfg) {
  const name = hostnameOf(host);
  if (!name) return false;
  if (name === 'localhost' || name === '127.0.0.1' || name === '::1') return true;
  if (cfg.allowedHosts.includes(name)) return true;
  const own = cfg.host.toLowerCase();
  return own !== '0.0.0.0' && own !== '::' && name === own;
}

async function serveIndex(req, res) {
  let html;
  try { html = await fsp.readFile(INDEX_FILE); } // read on each request: edits show up on reload
  catch { return sendError(res, 404, 'not_found', `index.html was not found next to server.mjs (${INDEX_FILE}).`); }
  res.writeHead(200, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Length': html.length,
    'Cache-Control': 'no-cache',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'X-Frame-Options': 'DENY',
    'Content-Security-Policy': CSP,
  });
  res.end(req.method === 'HEAD' ? undefined : html);
}

async function handle(req, res) {
  const cfg = refreshConfig();
  const host = req.headers.host || '';
  // DNS-rebinding guard: only answer requests addressed to this machine by a known name.
  if (!hostAllowed(host, cfg)) return sendError(res, 403, 'forbidden', 'This server only answers requests addressed to localhost. To use another hostname, add it to ALLOWED_HOSTS in .env.');
  if (req.method === 'OPTIONS') return sendError(res, 403, 'forbidden', 'Cross-origin requests are not allowed.'); // no CORS at all

  const url = new URL('http://localhost' + (req.url.startsWith('/') ? req.url : '/' + req.url));
  const p = url.pathname;

  if (p.startsWith('/api/')) {
    // Same-origin page code only: a custom header forces a CORS preflight, which we refuse.
    if (req.headers['x-cbm'] !== '1') return sendError(res, 403, 'forbidden', 'Missing X-CBM header.');
    const origin = req.headers.origin;
    if (origin !== undefined) {
      const o = origin.toLowerCase(), h = host.toLowerCase();
      if (o !== `http://${h}` && o !== `https://${h}`) return sendError(res, 403, 'forbidden', 'Cross-origin requests are not allowed.');
    }
    const site = req.headers['sec-fetch-site'];
    if (site !== undefined && site !== 'same-origin' && site !== 'none') return sendError(res, 403, 'forbidden', 'Cross-site requests are not allowed.');

    const route = API_ROUTES[p];
    if (!route) return sendError(res, 404, 'not_found', `No such API route: ${p}`);
    const fn = route[req.method];
    if (!fn) return sendError(res, 405, 'method_not_allowed', `Use ${Object.keys(route).join(' or ')} for ${p}.`, { Allow: Object.keys(route).join(', ') });
    return fn(req, res, url);
  }

  if (p === '/' || p === '/index.html') {
    if (req.method !== 'GET' && req.method !== 'HEAD') return sendError(res, 405, 'method_not_allowed', 'Use GET.', { Allow: 'GET, HEAD' });
    return serveIndex(req, res);
  }
  return sendError(res, 404, 'not_found', 'Not found.'); // never any other file, .env included
}

function onRequest(req, res) {
  handle(req, res).catch(e => {
    if (res.headersSent) { res.destroy(); return; }
    if (e instanceof HttpError) {
      return sendError(res, e.status, e.code, e.message, e.status === 413 ? { Connection: 'close' } : undefined);
    }
    console.error(e);
    sendError(res, 500, 'internal', `Internal error: ${e && e.message ? e.message : e}`);
  });
}

/* ============================== startup ============================== */

const HELP = `Canon Beat Mapper local server

Usage: node server.mjs [--port <n>] [--host <addr>] [--env <path>]

  --port <n>     Port to listen on (default: PORT in .env, else 8787)
  --host <addr>  Address to listen on (default: HOST in .env, else 127.0.0.1)
  --env <path>   Settings file (default: .env next to server.mjs)
  -h, --help     Show this help

Settings (shell environment > .env > defaults): see .env.example.
`;

function parseArgs(argv) {
  const out = {};
  const die = msg => { console.error(`${msg}\nRun: node server.mjs --help`); process.exit(2); };
  for (let i = 0; i < argv.length; i++) {
    let arg = argv[i], val;
    if (arg === '-h' || arg === '--help') { process.stdout.write(HELP); process.exit(0); }
    const eq = arg.indexOf('=');
    if (arg.startsWith('--') && eq > 0) { val = arg.slice(eq + 1); arg = arg.slice(0, eq); }
    if (!['--port', '--host', '--env'].includes(arg)) die(`Unknown option: ${arg}`);
    if (val === undefined) { val = argv[++i]; if (val === undefined) die(`${arg} needs a value.`); }
    if (arg === '--port') {
      if (!/^\d+$/.test(val) || Number(val) > 65535) die(`--port must be a number from 0 to 65535, not "${val}".`);
      out.port = Number(val);
    } else if (arg === '--host') out.host = val;
    else out.env = val;
  }
  return out;
}

const isLoopback = h => h === 'localhost' || h === '::1' || /^127\./.test(h);
const urlHost = h => (h.includes(':') ? `[${h}]` : h);

function statusLine(name) {
  const cfg = state.cfg, p = probes[name];
  if (name === 'anthropic') {
    const a = cfg.anthropic;
    return p.ready
      ? `Claude API: ready (model ${a.model}${a.effort ? `, effort ${a.effort}` : ''}${a.apiKey ? `, key …${a.apiKey.slice(-4)}` : ', signed in without a key'})`
      : `Claude API: not ready. ${p.error}`;
  }
  const o = cfg.ollama;
  return p.ready
    ? `Ollama: ready at ${o.host}${p.version ? ` (version ${p.version})` : ''}, ${p.models.length} model${p.models.length === 1 ? '' : 's'}; ${o.model ? `using ${o.model}` : 'no model chosen yet'}`
    : `Ollama: not available. ${p.error}`;
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  state.envPath = path.resolve(args.env || path.join(APP_DIR, '.env'));
  state.cli = { port: args.port, host: args.host };
  const cfg = refreshConfig(true);

  const server = http.createServer(onRequest);
  server.on('error', e => {
    if (e.code === 'EADDRINUSE') {
      console.error(`Port ${cfg.port} is already in use on ${cfg.host}. Stop the other program, or pick another port, e.g.: npm start -- --port ${cfg.port + 1} (or set PORT in .env)`);
    } else if (e.code === 'EACCES') {
      console.error(`Not allowed to listen on port ${cfg.port}. Pick a port above 1024, e.g.: npm start -- --port 8787`);
    } else if (e.code === 'EADDRNOTAVAIL' || e.code === 'ENOTFOUND') {
      console.error(`Can't listen on HOST=${cfg.host}: this machine has no such address. Use 127.0.0.1.`);
    } else {
      console.error(`Server error: ${e.message}`);
    }
    process.exit(1);
  });

  server.listen(cfg.port, cfg.host, async () => {
    const port = server.address().port;
    const all = cfg.host === '0.0.0.0' || cfg.host === '::';
    console.log(`Canon Beat Mapper is running at http://${all ? '127.0.0.1' : urlHost(cfg.host)}:${port}/${all ? ` (listening on all interfaces)` : ''}`);
    if (!isLoopback(cfg.host)) {
      console.warn(`Warning: HOST=${cfg.host} is not a loopback address. Anyone who can reach this machine on port ${port} can use the page and spend your API key.` +
        (all ? ' Other devices also need this machine\'s name or address in ALLOWED_HOSTS.' : ''));
    }
    state.started = true;
    await Promise.all(PROVIDERS.map(p => probe(p)));
    console.log(statusLine('anthropic'));
    console.log(statusLine('ollama'));
  });

  let stopping = false;
  const shutdown = sig => {
    if (stopping) process.exit(1); // second Ctrl+C: leave now
    stopping = true;
    console.log(`\n${sig}: shutting down.`);
    for (const ac of activeJobs) ac.abort(); // stops upstream generation too
    server.close(() => process.exit(0));
    server.closeAllConnections();
    setTimeout(() => process.exit(0), 2000).unref();
  };
  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));
}

const isMain = (() => {
  try { return fs.realpathSync(process.argv[1]) === fs.realpathSync(fileURLToPath(import.meta.url)); } catch { return false; }
})();
if (isMain) main();
