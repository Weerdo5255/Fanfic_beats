// Deterministic stand-in for an LLM. It recognises the prompts that
// index.html sends (by marker strings) and returns objects in the shapes the
// page expects, built from the prompt itself. Used by both mock servers.

const FUNCS = ['setup', 'rising action', 'climax', 'resolution'];
const RELS = ['same', 'altered', 'inverted'];
// Capitalised words that are not names.
const NOT_NAMES = new Set(('The A An And But Or So If Then When While After Before As At By For From In Into On Of To With ' +
  'He She It They We You I His Her Its Their Our Your My This That These Those There Here What Who Why How ' +
  'One Two Three All Some No Not Yes Now Later Soon Meanwhile Finally At Once Even Still Yet Every Each ' +
  'Mr Mrs Ms Dr Sir Lady Lord Chapter Part Title Story').split(' '));

/** Build a fake reply object for a prompt. */
export function fakeReply(prompt) {
  const p = String(prompt ?? '');
  if (/STORY TEXT:\s*<<</.test(p)) return extraction(p);
  if (p.includes('Consolidate them into one view')) return consolidation(p);
  if (p.includes('ONLY the beats array')) return { beats: beatsFor(p) };
  if (p.includes('FANFIC:')) return alignment(p);
  return { ok: true };
}

function storyText(p) {
  const at = p.indexOf('STORY TEXT:');
  const open = p.indexOf('<<<', at);
  const close = p.lastIndexOf('>>>');
  if (open < 0) return '';
  return p.slice(open + 3, close > open ? close : undefined).trim();
}

function extraction(p) {
  const text = storyText(p);
  // Map positions into the part's range when the prompt is one part of a long story.
  let lo = 0, hi = 100;
  const part = /PART (\d+) of (\d+)/.exec(p);
  const range = /roughly (\d+(?:\.\d+)?)% to (\d+(?:\.\d+)?)%/.exec(p);
  if (part && range) { lo = Number(range[1]); hi = Number(range[2]); }

  // Characters: capitalised words that occur at least twice.
  const counts = new Map();
  for (const m of text.matchAll(/\b[A-Z][a-z]+\b/g)) {
    if (!NOT_NAMES.has(m[0])) counts.set(m[0], (counts.get(m[0]) || 0) + 1);
  }
  const names = [...counts].filter(([, n]) => n >= 2).map(([w]) => w).slice(0, 8);
  const characters = names.map((name, i) => ({
    id: 'c' + (i + 1), name, aliases: [],
    role: i === 0 ? 'protagonist' : i === 1 ? 'antagonist' : 'supporting',
    traits: ['determined', 'curious'], motivations: ['to see it through'], arc: 'static',
  }));
  const idOf = Object.fromEntries(characters.map(c => [c.name, c.id]));

  // Events: one per sentence, up to 40.
  const sentences = [];
  const re = /[^.!?]+[.!?]*/g;
  let m;
  while ((m = re.exec(text)) && sentences.length < 40) {
    const s = m[0].trim();
    if (/[A-Za-z]/.test(s)) sentences.push({ s, off: m.index + (m[0].length - m[0].trimStart().length) });
  }
  const len = Math.max(1, text.length);
  const events = sentences.map(({ s, off }, i) => {
    const n = i + 1;
    const chars = [...new Set((s.match(/\b[A-Z][a-z]+\b/g) || []).map(w => idOf[w]).filter(Boolean))];
    if (!chars.length && characters.length) chars.push('c1');
    return {
      id: 'e' + n,
      pos: Math.round((lo + (hi - lo) * off / len) * 10) / 10,
      title: s.split(/\s+/).slice(0, 5).join(' ').replace(/[.!?,;:]+$/, ''),
      summary: s.slice(0, 200),
      weight: n % 4 === 0 ? 'major' : n % 3 === 0 ? 'detail' : 'minor',
      function: FUNCS[i % FUNCS.length],
      chars,
      drivers: chars.length ? [{ c: chars[0], why: 'mock motive' }] : [],
      outcome: 'mock outcome',
    };
  });
  return {
    summary: sentences.length ? `A story of ${sentences.length} sentences. ${sentences[0].s}`.slice(0, 400) : 'An empty story.',
    logline: sentences.length ? sentences[0].s.slice(0, 160) : 'Nothing happens.',
    themes: ['mock', 'test'],
    characters,
    events,
  };
}

function consolidation(p) {
  const ids = [...p.matchAll(/^(e\d+) \|/gm)].map(m => m[1]);
  return {
    summary: 'Mock consolidated summary.',
    logline: 'Mock logline.',
    themes: ['mock'],
    major: ids.filter((_, i) => (i + 1) % 3 === 0),
    characters: [],
  };
}

const idsOf = (p, re) => [...p.matchAll(re)].map(m => Number(m[1]));

function beatsFor(p) {
  const canonCount = idsOf(p, /^O(\d+) \|/gm).length;
  return idsOf(p, /^F(\d+) \|/gm).map((n, i) => {
    const canon = n <= canonCount ? 'O' + n : null;
    return { fic: 'F' + n, canon, rel: canon ? RELS[i % RELS.length] : 'new', sim: 0.7, note: 'mock' };
  });
}

function alignment(p) {
  const oc = idsOf(p, /^OC(\d+)\b/gm), fc = idsOf(p, /^FC(\d+)\b/gm);
  const pairs = oc.slice(0, Math.min(oc.length, fc.length)).map((n, i) => ({ canon: 'OC' + n, fic: 'FC' + fc[i] }));
  const beats = beatsFor(p);
  const used = new Set(beats.map(b => b.canon).filter(Boolean));
  const omitted = idsOf(p, /^O(\d+) \|/gm).map(n => 'O' + n).filter(id => !used.has(id)).map(canon => ({ canon, note: 'mock' }));
  return {
    charMap: pairs,
    beats,
    omitted,
    characters: pairs.map(({ canon, fic }) => ({
      canon, fic, status: 'faithful', traitSim: 0.8, motiveSim: 0.7,
      keptTraits: [], lostTraits: [], newTraits: [], note: 'mock',
    })),
    themes: { shared: [], dropped: [], added: [] },
    divergence: 'mock divergence',
    verdict: 'mock verdict',
  };
}
