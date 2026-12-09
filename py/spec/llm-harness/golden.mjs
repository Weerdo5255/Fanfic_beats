// Golden outputs of the JS pipeline (index.html, read-only) for parity tests of the Python port.
// node golden.mjs > golden.json
// The default index.html is fix3 3e0c07b with P15 and P18 applied (load.mjs); fix3 itself has P17.
// Keys up to `calls` are the original run: every request answered by fakeReply(prompt). The keys after it hold the
// review-fix cases (P15 CJK sizes, P17 partial windows, P18 empty parts); their requests are answered by a script, and
// each of their call records also holds the reply text sent (`reply`), so a port can replay them in order.
import { loadLlm } from './load.mjs';
import { fakeReply } from '../freeze/src/test/fake-llm.mjs';     // fix3 3e0c07b

let calls = [];            // the request log the fake fetch writes to
let script = null;         // (prompt) => reply object for the review-fix cases; null: fakeReply
let keepReply = false;     // the review-fix cases record the reply text of each call
const fakeFetch = async (path, opt) => {
  const body = JSON.parse(opt.body);
  const rec = { path, len: body.prompt.length, schemaKeys: body.schema ? Object.keys(body.schema.properties) : null, deep: body.deep, model: body.model ?? null, provider: body.provider };
  calls.push(rec);
  const text = JSON.stringify(script ? script(body.prompt) : fakeReply(body.prompt));
  if (keepReply) rec.reply = text;
  const lines = [{ type: 'queued', ahead: 1 }, { type: 'start', provider: body.provider, model: 'mock' }, { type: 'progress', chars: text.length, phase: 'writing' }, { type: 'done', text, usage: { input: 10, output: 5 }, model: 'mock-used' }];
  const enc = new TextEncoder();
  const stream = new ReadableStream({ start(c) { for (const l of lines) c.enqueue(enc.encode(JSON.stringify(l) + '\n')); c.close(); } });
  return new Response(stream, { status: 200 });
};
const mkCtx = (eng, deep, log) => {
  const ctx = { eng, model: '', deep, signal: null, cp: null,
    step: t => log.push(['step', t]), sub: t => log.push(['sub', t]), prog: (i, n) => log.push(['prog', i, n]),
    chars: c => {}, started: m => log.push(['started', m]), usage: u => log.push(['usage', u]), save: async () => log.push(['save', ctx.cp && ctx.cp.kind, ctx.cp && (ctx.cp.parts ? ctx.cp.parts.length : ctx.cp.done.length)]) };
  return ctx;
};
const sent = (i, names) => `${names[i % names.length]} meets ${names[(i + 1) % names.length]} at the market and they argue about the feud number ${i}.`;
const story = (n, names) => Array.from({ length: n }, (_, i) => sent(i, names) + (i % 5 === 4 ? '\n' : ' ')).join('');
const out = {};
const L = loadLlm({ numCtx: 4096, fetch: fakeFetch });
out.engLimits = { ollama4096: L.engLimits('ollama'), api: L.engLimits('api') };
out.splitText = L.splitText(story(40, ['Romeo', 'Juliet', 'Tybalt']), 1000).map(p => p.length);
out.extractPromptSingle = L.extractPrompt('T', 'Some text.', null, false);
out.extractPromptDeep = L.extractPrompt('T', 'Some text.', null, true);
out.extractPromptPart = L.extractPrompt('T', 'Some text.', { i: 1, n: 3, a: 33.333, b: 66.5, per: 12 }, false);
out.parseLoose = ['<think>x</think> ```json\n{"a":1}\n``` trailing', 'noise {"b": [1,2]} noise'].map(L.parseLoose);
// single-request extraction (api limits)
{
  const log = []; const ctx = mkCtx('api', false, log);
  const an = await L.llmExtract({ title: 'Short', text: story(8, ['Romeo', 'Juliet', 'Tybalt']) }, ctx);
  out.extractSingle = { an, log };
}
// multi-part extraction (ollama 4096 -> part 4000 chars)
let O, F;
{
  const log = []; const ctx = mkCtx('ollama', false, log);
  const text = story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio']);
  const an = await L.llmExtract({ title: 'Long', text }, ctx);
  out.extractMulti = { textLen: text.length, an, log, cpKey: ctx.cp.key };
  O = { title: 'Long', an };
}
{
  const log = []; const ctx = mkCtx('ollama', false, log);
  const an = await L.llmExtract({ title: 'Fic', text: story(60, ['Romeo', 'Juliet', 'Rosie']) }, ctx);
  F = { title: 'Fic', an };
}
// alignment: single request with api limits, windowed with ollama 4096
{
  const log = []; const ctx = mkCtx('api', false, log);
  out.alignPromptFull = L.alignPrompt(O, F, null);
  out.alignSingle = { al: await L.llmAlign(O, F, ctx), log };
}
{
  const log = []; const ctx = mkCtx('ollama', false, log);
  out.alignPromptWin0 = L.alignPrompt(O, F, { compact: true, from: 0, to: 5 });
  out.alignPromptWin1 = L.alignPrompt(O, F, { compact: true, from: 5, to: 9, beatsOnly: true });
  out.alignWindowed = { al: await L.llmAlign(O, F, ctx), log, cpKey: ctx.cp && ctx.cp.key };
}
out.calls = calls;
out.cleanAnEdge = L.cleanAn({ characters: [{ id: 'x', name: ' Ann ', aliases: ['Annie', ''], motivations: 'str' }, 5, { name: '' }], events: [{ title: 'A', pos: null, chars: ['x', 'annie', 'nobody'], drivers: [{ c: 'Ann', why: 'w' }, { c: 'zz', why: 'w' }] }, { summary: 'only summary here that is long enough to be cut somewhere past forty chars', pos: '55.55' }, { title: 'B' }, { title: 'C', pos: 'x' }], themes: ['Love', ' ', 7] }, { a: 10, b: 20 });
out.cleanAlEdge = L.cleanAl({ beats: [{ fic: 'F1', canon: 'O2', rel: 'SAME', sim: '0.5' }, { fic: 'f1', canon: 'O1' }, { fic: 'F2', canon: 'O0', rel: 'same' }, { fic: 'F3', canon: 'O1', rel: 'weird', sim: 3 }], omitted: [{ canon: 'O2', note: 'used' }, { canon: 'O3', note: 'a' }, { canon: 'O3', note: 'b' }], characters: [{ canon: 'OC1', fic: 'FC1', status: 'x', traitSim: 2 }, { canon: 'OC1', fic: 'FC2' }, { canon: null, fic: 'FC1' }, { canon: 'OC2', fic: 'FC1', status: 'faithful' }], charMap: [{ canon: 'OC2', fic: 'FC2' }], themes: ['x'] }, O.an, F.an);

// ---------------------------------------------------------------- review-fix cases (each with its own call log)
const setNumCtx = n => { L.SRV.cfg.ollama.numCtx = n; };
keepReply = true;
const run = async (eng, numCtx, fn) => {   // runs fn(ctx) and returns { result | error, log, cpKey, calls }
  calls = []; setNumCtx(numCtx);
  const log = []; const ctx = mkCtx(eng, false, log); const r = { eng, numCtx };
  try { r.result = await fn(ctx); } catch (e) { r.error = { code: e.code, message: e.message ?? null }; }
  Object.assign(r, { log, cpKey: ctx.cp ? ctx.cp.key : null, calls });
  return { r, ctx };
};
out.alignInputs = { o: O, f: F };

// P15: characters per token from the text (CJK counts about 1.1), for engLimits and the part and window sizes
const jsent = (i, names) => `${names[i % names.length]}は市場で${names[(i + 1) % names.length]}と出会い、古い争い${i}について語り合った.`;
const cjkStory = (n, names) => Array.from({ length: n }, (_, i) => jsent(i, names) + (i % 5 === 4 ? '\n' : ' ')).join('');
const texts = { empty: '', latin: 'plain text', cjk: '字'.repeat(100), mixed: 'ab'.repeat(10) + '字'.repeat(10), kana: 'ひらがなとカタカナ', hangul: '한국어 문장입니다', fullwidth: '，。！？ＡＢＣ and more', story: cjkStory(240, ['Romeo', 'Juliet', 'Tybalt']), fic: cjkStory(90, ['Romeo', 'Juliet', 'Rosie']) };
out.cjk = { texts, charsPerToken: Object.fromEntries(Object.entries(texts).map(([k, t]) => [k, L.charsPerToken(t)])), engLimits: [] };
for (const numCtx of [0, 2048, 4096, 8192, 16384, 32768, 65536]) {
  setNumCtx(numCtx);
  for (const k of Object.keys(texts)) out.cjk.engLimits.push({ eng: 'ollama', numCtx, text: k, lim: L.engLimits('ollama', texts[k]) });
}
out.cjk.engLimits.push({ eng: 'api', numCtx: 8192, text: 'cjk', lim: L.engLimits('api', texts.cjk) });
setNumCtx(8192);
out.cjk.splitText = { numCtx: 8192, text: 'story', part: L.engLimits('ollama', texts.story).part };
out.cjk.splitText.lens = L.splitText(texts.story.trim(), out.cjk.splitText.part).map(p => p.length);
let OJ, FJ;
{
  const { r } = await run('ollama', 8192, ctx => L.llmExtract({ title: '物語', text: texts.story }, ctx));
  out.cjk.extract = { title: '物語', text: 'story', ...r }; OJ = { title: '物語', an: r.result };
}
{
  const { r } = await run('ollama', 8192, ctx => L.llmExtract({ title: '二次創作', text: texts.fic }, ctx));
  FJ = { title: '二次創作', an: r.result };
}
{
  const full = L.alignPrompt(OJ, FJ, null);
  setNumCtx(8192);
  const { r } = await run('ollama', 8192, ctx => L.llmAlign(OJ, FJ, ctx));
  out.cjk.align = { fullLen: full.length, fullCharsPerToken: L.charsPerToken(full), lim: L.engLimits('ollama', full), fic: FJ, ...r };
}

// P18: a long part that twice brings no beats is kept empty and listed in cp.gaps; the analysis goes on
{
  const text = story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio']);
  script = p => /PART 2 of 3/.test(p) ? { summary: '', logline: '', themes: [], characters: [], events: [] } : fakeReply(p);
  const { r, ctx } = await run('ollama', 4096, ctx => L.llmExtract({ title: 'Long', text }, ctx));
  const cp = ctx.cp;
  out.gap = { title: 'Long', ...r, gaps: cp.gaps, partEvents: cp.parts.map(a => a.events.length) };
  const n = calls.length; const again = await L.llmExtract({ title: 'Long', text }, ctx);    // resume: nothing is asked again
  out.gap.resume = { calls: calls.length - n, gaps: cp.gaps, same: JSON.stringify(again) === JSON.stringify(r.result) };
  script = () => ({ summary: '', events: [] });
  const all = await run('ollama', 4096, ctx => L.llmExtract({ title: 'Long', text }, ctx));
  out.gapAll = { title: 'Long', ...all.r, gaps: all.ctx.cp.gaps };
}

// P17: a comparison reply that covers under half of the events asked about is asked once more; the better reply is kept
{
  const seen = new Map();
  const nth = p => { const k = (seen.get(p) || 0) + 1; seen.set(p, k); return k; };
  const cut = (p, n) => { const r = fakeReply(p); return { ...r, beats: r.beats.slice(0, n) }; };
  script = p => nth(p) === 1 ? cut(p, 1) : fakeReply(p);           // one beat, then a full reply
  out.alignPartialThenFull = (await run('ollama', 4096, ctx => L.llmAlign(O, F, ctx))).r;
  seen.clear();
  script = p => cut(p, nth(p) === 1 ? 1 : 2);                       // one beat, then two: the second reply is kept
  out.alignPartialKept = (await run('ollama', 4096, ctx => L.llmAlign(O, F, ctx))).r;
  seen.clear();
  script = p => nth(p) === 1 ? { ...fakeReply(p), beats: [{ fic: 'F999', canon: 'O1', rel: 'same', sim: 1 }] } : cut(p, 1);
  out.alignSingleNoneThenOne = (await run('api', 4096, ctx => L.llmAlign(O, F, ctx))).r;   // nothing in the window, then one beat
  script = p => ({ ...fakeReply(p), beats: [] });
  out.alignSingleEmpty = (await run('api', 4096, ctx => L.llmAlign(O, F, ctx))).r;
  out.alignWindowEmpty = (await run('ollama', 4096, ctx => L.llmAlign(O, F, ctx))).r;
}
script = null;
console.log(JSON.stringify(out, null, 1));
