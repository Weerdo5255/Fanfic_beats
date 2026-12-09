// Scenario list shared by the Chrome golden run (chrome-golden.py) and the node replay (load.mjs).
// Each scenario: a name, how to build the project from makeSample(), ui.zoom, ui.fic, and (display mode only) sel/availW.
// mutate(p) receives a fresh makeSample() project and may change it.
var MAP_SCENARIOS = [
  { name: 'z1-default', zoom: 1, fic: 'fa' },
  { name: 'z0.5', zoom: 0.5, fic: 'fa' },
  { name: 'z1.5', zoom: 1.5, fic: 'fa' },
  { name: 'z2', zoom: 2, fic: 'fa' },
  { name: 'z3', zoom: 3, fic: 'fb' },
  { name: 'z4', zoom: 4, fic: 'fc' },
  { name: 'z12', zoom: 12, fic: 'fa' },
  { name: 'z1-nofic', zoom: 1, fic: null },
  { name: 'z2-hidden-fb', zoom: 2, fic: 'fc', mutate: 'p.hidden = ["fb"];' },
  { name: 'z1.5-stale-and-unanalysed', zoom: 1.5, fic: 'fb', mutate: 'p.stories.fb.al.stale = true; delete p.stories.fc.an; delete p.stories.fc.al;' },
  { name: 'z1-no-fics', zoom: 1, fic: null, mutate: 'p.ficIds = []; delete p.stories.fa; delete p.stories.fb; delete p.stories.fc;' },
  { name: 'z1-one-fic', zoom: 1, fic: 'fb', mutate: 'p.ficIds = ["fb"]; delete p.stories.fa; delete p.stories.fc;' },
  { name: 'z1.5-escapes-and-long-titles', zoom: 1.5, fic: 'fa', mutate: 'p.name = "Tom & Jerry <\\"quoted\\"> it\'s a very long project name that goes on"; p.stories.o1.title = "The Tragedy of Romeo & Juliet, Prince of <Verona>"; p.stories.fa.title = "A \\"fic\\" with a very very long title that will not fit in the lane head"; p.stories.o1.an.events[0].title = "Brawl <in> the \\"streets\\" & the Prince\'s decree about peace and death"; p.stories.fb.an.events[0].title = "Ромео и Джульетта — 東京 🌹 beat";' },
  { name: 'z2-many-new-beats', zoom: 2, fic: 'fc', mutate: 'for (const e of p.stories.fc.an.events.slice(0, 6)) p.stories.fc.al.beats[e.id] = { o: null, rel: "new", sim: 0, note: "made new" };' },
  { name: 'z1-crowded-original', zoom: 1, fic: 'fa', mutate: 'const ev = p.stories.o1.an.events; for (let i = 0; i < 30; i++) ev.push({ id: "x" + i, pos: 50 + (i % 5) * .2, weight: i % 3 ? "major" : "minor", fn: "subplot", title: "Extra crowded beat number " + i, summary: "s", chars: [], drivers: [], outcome: "" }); p.stories.fa.al.stale = true;' },
  { name: 'z8-edge-positions', zoom: 8, fic: 'fa', mutate: 'const ev = p.stories.o1.an.events; ev[0].pos = 0; ev[ev.length - 1].pos = 100; const fe = p.stories.fa.an.events; fe[0].pos = 0; fe[fe.length - 1].pos = 100;' },
  // display mode (exp=false): for reference only; the page keeps this code
  { name: 'display-w900-z1-sel-canon', display: true, availW: 898, zoom: 1, fic: 'fa', sel: { t: 'c', id: 'e11' } },
  { name: 'display-w500-z2-sel-fic', display: true, availW: 498, zoom: 2, fic: 'fb', sel: { t: 'f', fid: 'fb', id: 'e3' } },
  { name: 'display-w1200-z1-auto', display: true, availW: 1198, zoom: 1, fic: 'fa', sel: 'auto' }
];
if (typeof module !== 'undefined') module.exports = MAP_SCENARIOS;
