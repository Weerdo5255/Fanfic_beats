// Scenarios for golden-exports.json. `mutate(p)` runs on a fresh makeSample() project before the exports are built.
// Most of the tabs harness scenarios are reused (they are data edge cases); the rest target the export formats.
import { TAB_SCENARIOS } from '../tabs-harness/scenarios.js';
const fromTabs = TAB_SCENARIOS.filter(s => !/^example-|^jobs$|^failed-then-done$|^fc-unanalysed-pending$|^engines-and-edits$|^engine-null/.test(s.name))
  .map(s => ({ name: 'tabs:' + s.name, mutate: s.mutate ? new Function('p', 'Q', s.mutate) : null }));
const firstKey = o => Object.keys(o)[0];
export const EXPORT_SCENARIOS = [
  ...fromTabs,
  { name: 'zoom3-fic-fb', zoom: 3, fic: 'fb' },
  { name: 'zoom12-wide', zoom: 12, fic: 'fc' },
  { name: 'zoom0.5', zoom: 0.5 },
  { name: 'csv-quoting', mutate: p => {
      const f = p.stories.fa; f.title = 'Wake, "Dawn"\nPart 2';
      f.al.beats[firstKey(f.al.beats)].note = 'line1\rline2';             // \r alone does not trigger quoting
      f.an.events[1].title = ' leading space, trailing ';
      f.al.omitted[firstKey(f.al.omitted)] = 'tab\there "quoted"';
      p.stories.o1.an.events[0].title = 'Brawl "in" Verona';
      p.stories.o1.an.events[1].fn = 'set,up';
    } },
  { name: 'md-pipes-asterisks', mutate: p => {
      const o = p.stories.o1; o.an.events[0].title = 'A | B';
      o.an.logline = 'Two *star* lovers **die**';
      o.an.summary = 'Has a ** lone pair and *one* star * here. <script>alert(1)</script> & co.';
      const f = p.stories.fb; f.title = 'Pipe | Title'; f.author = 'a*b*c';
      f.al.beats[firstKey(f.al.beats)].note = 'note | with | pipes';
      f.al.omitted[firstKey(f.al.omitted)] = '**bold** dropped | note';
    } },
  { name: 'multiline-text', mutate: p => {
      const o = p.stories.o1;
      o.an.summary = 'First para.\n\n1. Looks like a list\n2. Second\n- dash item\n# Heading-like\n| pipe | row |\n|---|\n## Scores fake\n   \n### h3 \n2) not a list\n-not a list either';
      o.an.events[2].summary = 'Line one\nline two of the summary';
      p.stories.fa.al.divergence = 'Departs here\nand continues';
      const fa = p.stories.fa; const nb = fa.an.events.find(e => { const b = fa.al.beats[e.id]; return !b || !b.o || b.rel === 'new'; });
      if (nb) nb.summary = 'Added beat\n- with a dash line';
      fa.al.chars[0].note = 'Note\n| looks | like | table |';
    } },
  { name: 'rounding-halves', mutate: p => {
      const ev = p.stories.o1.an.events; ev[0].pos = 2.5; ev[1].pos = 8.5; ev[2].pos = 12.5; ev[3].pos = 18.5; ev[ev.length - 1].pos = 98.5;
      const fe = p.stories.fa.an.events; fe[0].pos = 0.5; fe[1].pos = 6.5; fe[2].pos = 10.49999999999999; fe[3].pos = 14.5;
      const fc = p.stories.fc.an.events; fc[0].pos = 3.5000000000000004;
    } },
  { name: 'unicode-names', mutate: p => {
      p.name = 'Café 🎭 — 東京: «AU» crossover with a very long name indeed!!';
      p.stories.fc.title = '東京 Roasters 🎭'; p.stories.o1.author = '';
      p.stories.o1.an.events[3].title = 'Meeting 💘 at the feast';
    } },
  { name: 'name-slug-cut-at-dash', mutate: p => { p.name = 'a'.repeat(39) + ' b and more'; } },
  { name: 'name-symbols-only', mutate: p => { p.name = '!!! ???'; } },
  { name: 'empty-lists', mutate: p => {
      const o = p.stories.o1; o.an.themes = []; o.an.logline = ''; o.an.chars[0].traits = []; o.an.chars[0].motives = [];
      const f = p.stories.fa; f.al.themes = { shared: [], dropped: [], added: [] }; f.al.divergence = ''; f.al.verdict = ''; f.author = '';
    } },
  { name: 'null-fields', mutate: p => {
      const o = p.stories.o1; o.an.summary = null; o.an.themes.push(null);
      const f = p.stories.fa; f.al.beats[firstKey(f.al.beats)].note = null; f.al.omitted[firstKey(f.al.omitted)] = null;
      o.an.chars[1].motives = [null, 'x'];
    } },
  { name: 'lone-surrogate', mutate: p => { p.stories.fc.title = 'Roasters \ud83c'; p.stories.o1.an.events[0].title = 'Brawl \udfad end'; } },
  { name: 'table-line-ends-in-emoji', mutate: p => { p.stories.o1.an.summary = 'Intro\n| a | b \u{1F3AD}\n|x\n|\n\nafter'; } },
  { name: 'new-beat-without-entry', mutate: p => {
      const f = p.stories.fb; const e = f.an.events[2]; delete f.al.beats[e.id];             // !b: counts and lists as new
      const g = p.stories.fc; const e2 = g.an.events[1]; g.al.beats[e2.id] = { o: null, rel: 'altered', sim: 0, note: 'no o, rel kept' };
    } },
];
