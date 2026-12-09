// Scenarios for golden-tabs.json. `mutate` is the body of a function (p, Q) run on a fresh makeSample() project and the
// queue state before rendering. `opts` sets page state that the Python version replaces: localStorage keys (default
// engine/model), SRV (local server /api/config result) and aiState (claude.ai engine).
export const TAB_SCENARIOS = [
  { name: 'example', opts: {} },
  { name: 'example-api-ready', opts: { ls: { 'cbm:engine': 'api', 'cbm:model:api': 'claude-sonnet-4-5' }, srv: { on: true, cfg: { app: 'canon-beat-mapper', anthropic: { keySet: true, ready: true, model: 'claude-opus-4-1' }, ollama: { ready: false } } } } },
  { name: 'example-ollama-default-model', opts: { ls: { 'cbm:engine': 'ollama' }, srv: { on: true, cfg: { app: 'canon-beat-mapper', anthropic: { keySet: false }, ollama: { ready: true, model: 'llama3.1:8b' } } } } },
  { name: 'example-checking', opts: { aiState: 'checking' } },
  { name: 'example-claude-ready-legacy', opts: { aiState: 'ready' } },
  { name: 'jobs', opts: { ls: { 'cbm:engine': 'api' }, srv: { on: true, cfg: { app: 'canon-beat-mapper', anthropic: { keySet: true, ready: true, model: 'claude-opus-4-1' }, ollama: { ready: false } } } },
    mutate: `p.sample = false; p.id = 'p1';
      Q.jobs.push({ id: 'j1', pid: 'p1', sid: 'fc', kind: 'analyse', status: 'running', eng: 'api', model: '', step: 'Reading part 1 of 2…', stitle: p.stories.fc.title, ord: 1 });
      Q.jobs.push({ id: 'j2', pid: 'p1', sid: 'fb', kind: 'compare', status: 'failed', eng: 'api', model: '', error: 'The Claude API is overloaded right now.', finished: '2026-12-03T10:00:00.000Z', stitle: p.stories.fb.title, ord: 2 });
      Q.jobs.push({ id: 'j3', pid: 'p1', sid: 'o1', kind: 'analyse', status: 'queued', eng: 'ollama', model: 'llama3.1:8b', stitle: p.stories.o1.title, ord: 3 });
      Q.jobs.push({ id: 'j4', pid: 'p1', sid: 'fa', kind: 'compare', status: 'waiting', eng: 'api', model: '', error: 'Busy.', stitle: p.stories.fa.title, ord: 4 });` },
  { name: 'failed-then-done', mutate: `p.sample = false; p.id = 'p1';
      Q.jobs.push({ id: 'j2', pid: 'p1', sid: 'fb', kind: 'compare', status: 'failed', eng: 'quick', error: 'x', finished: '2026-12-03T10:00:00.000Z', ord: 2 });
      Q.jobs.push({ id: 'j5', pid: 'p1', sid: 'fb', kind: 'compare', status: 'done', eng: 'quick', finished: '2026-12-03T11:00:00.000Z', ord: 5 });
      Q.jobs.push({ id: 'j6', pid: 'p1', sid: 'fc', kind: 'analyse', status: 'failed', phase: 'align', eng: 'quick', error: 'Could not compare.', finished: '2026-12-03T10:00:00.000Z', ord: 6 });
      Q.jobs.push({ id: 'j7', pid: 'p1', sid: 'fc', kind: 'compare', status: 'done', eng: 'quick', finished: '2026-12-03T12:00:00.000Z', ord: 7 });
      Q.jobs.push({ id: 'j8', pid: 'p1', sid: 'fa', kind: 'analyse', status: 'failed', eng: 'quick', error: 'Old failure.', finished: '2026-11-30T12:00:00.000Z', ord: 8 });` },
  { name: 'stale-fb', mutate: `p.stories.fb.al.stale = true;` },
  { name: 'fc-unanalysed', mutate: `Object.assign(p.stories.fc, { an: null, al: null, engine: null, analyzedAt: null });` },
  { name: 'fc-unanalysed-no-text', mutate: `Object.assign(p.stories.fc, { an: null, al: null, engine: null, analyzedAt: null, text: '  \\n ' });` },
  { name: 'fc-unanalysed-pending', mutate: `p.sample = false; p.id = 'p1'; Object.assign(p.stories.fc, { an: null, al: null, engine: null, analyzedAt: null });
      Q.jobs.push({ id: 'j1', pid: 'p1', sid: 'fc', kind: 'analyse', status: 'queued', eng: 'quick', model: '', stitle: p.stories.fc.title, ord: 1 });` },
  { name: 'fc-analysed-not-compared', mutate: `p.stories.fc.al = null;` },
  { name: 'orig-unanalysed', mutate: `Object.assign(p.stories.o1, { an: null, engine: null, analyzedAt: null }); for (const id of p.ficIds) p.stories[id].al.stale = true;` },
  { name: 'no-original', mutate: `delete p.stories.o1; p.originalId = 'o1';` },
  { name: 'no-fics', mutate: `for (const id of p.ficIds) delete p.stories[id]; p.ficIds = [];` },
  { name: 'hidden-fa-fb', mutate: `p.hidden = ['fa', 'fb'];` },
  { name: 'hidden-all', mutate: `p.hidden = ['fa', 'fb', 'fc'];` },
  { name: 'split-beat', mutate: `p.stories.fa.al.beats.e14 = { o: 'e1', rel: 'altered', sim: .6, note: 'An echo of the opening brawl.' };` },
  { name: 'dangling-canon-ref', mutate: `p.stories.fa.al.beats.e14 = { o: 'zz9', rel: 'altered', sim: .5, note: 'Points at a canon beat that no longer exists.' };` },
  { name: 'engines-and-edits', mutate: `p.sample = false; p.id = 'p1';
      Object.assign(p.stories.fa, { engine: 'ollama', model: 'llama3.1:8b', analyzedAt: '2026-12-02T09:30:00.000Z', textEdited: '2026-12-03T08:00:00.000Z' });
      Object.assign(p.stories.fb, { engine: 'claude', analyzedAt: '2026-12-02T09:30:00.000Z', textEdited: '2026-12-01T08:00:00.000Z' });
      Object.assign(p.stories.fc, { engine: 'api', model: 'claude-sonnet-4-5', analyzedAt: '2026-12-02T09:30:00.000Z' });
      Object.assign(p.stories.o1, { engine: 'quick', model: null, analyzedAt: '2026-12-02T09:00:00.000Z' });
      p.stories.fa.author = '';` },
  { name: 'engine-null-or-unknown', mutate: `p.stories.fa.engine = null; p.stories.fb.engine = 'mystery'; p.stories.fb.model = 'm1'; p.stories.fc.engine = 'quick'; p.stories.fc.model = 'ignored';` },
  { name: 'char-no-breakdown', mutate: `for (const a of p.stories.fa.al.chars) { a.kept = []; a.lost = []; a.added = []; }` },
  { name: 'char-renamed-and-note-only', mutate: `const fc = p.stories.fc; fc.an.chars[0].name = 'Ro'; const a = fc.al.chars.find(x => x.o && !x.f); if (a) a.note = 'Gone.'; fc.al.chars.forEach(x => { if (x.f && !x.o) x.note = ''; });` },
  { name: 'html-escape', mutate: `p.sample = false; p.id = 'p1'; const f = p.stories.fa; f.title = 'Wake <i>&</i> "Dawn" \\'s end, a very long title indeed'; f.author = '<b>me</b>';
      f.engine = 'ollama'; f.model = '<img src=x>'; f.analyzedAt = '2026-12-02T09:30:00.000Z'; f.an.events[0].weight = 'odd<w>'; p.stories.o1.an.themes.push('<t>');` },
  { name: 'zero-major', mutate: `for (const e of p.stories.o1.an.events) if (e.weight === 'major') e.weight = 'minor';` },
  { name: 'no-canon-events', mutate: `p.stories.o1.an.events = []; for (const id of p.ficIds) { const al = p.stories[id].al; for (const b of Object.values(al.beats)) { b.o = null; b.rel = 'new'; } al.omitted = {}; }` },
  { name: 'no-divergence-text', mutate: `for (const id of p.ficIds) { p.stories[id].al.divergence = ''; p.stories[id].al.verdict = ''; }` },
  { name: 'all-same', mutate: `const f = p.stories.fa; const o = p.stories.o1; const fev = f.an.events; f.al.beats = {}; o.an.events.forEach((e, i) => { if (fev[i]) f.al.beats[fev[i].id] = { o: e.id, rel: 'same', sim: 1, note: '' }; }); fev.forEach(e => { if (!f.al.beats[e.id]) f.al.beats[e.id] = { o: null, rel: 'new', sim: 0, note: '' }; }); f.al.omitted = {}; o.an.events.forEach((e, i) => { if (!fev[i]) f.al.omitted[e.id] = ''; });` },
];
