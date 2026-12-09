// Engine settings (save, test, a bad key, an unreachable Ollama, restore); copy a fanfic from another project;
// exports (json, svg, png, html, md, csv) downloaded and checked; import of the json; delete a project.
const L = require('./lib');
const fs = require('fs');
const path = require('path');

async function download(pg, kind) {
  await pg.click('#bExport');
  const [d] = await Promise.all([pg.waitForEvent('download', { timeout: 20000 }), pg.click(`#xList [data-x="${kind}"]`)]);
  const p = path.join(L.OUT, 'dl-' + d.suggestedFilename());
  await d.saveAs(p);
  return { name: d.suggestedFilename(), path: p, buf: fs.readFileSync(p) };
}

(async () => {
  const t = new L.T('s05 settings, copy, files, delete');
  await L.ctl('/start', { fresh: true });
  await L.ctl('/delay', { claude: 0, ollama: 0 });
  await L.launch();
  const pg = await L.open(t);

  // ---- engine settings
  await pg.click('#t-sources');
  await pg.click('#tabBody button[data-act="engines"]');
  t.check(await pg.isVisible('#dlgEng'), 'engine settings dialog open', '');
  await pg.waitForFunction(() => $('#engMsg').textContent === '');
  t.check(/^Ready\./.test(await pg.textContent('#esApi')), 'Claude API ready', await pg.textContent('#esApi'));
  t.check(/^Running \(version 0\.5\.7-mock\) with 2 models installed\./.test(await pg.textContent('#esOll')), 'Ollama running', await pg.textContent('#esOll'));
  t.eq(await pg.inputValue('#eaModel'), 'claude-opus-5-5', 'API model field');
  t.check(/a key ending …-key is saved|a key ending .*key is saved/.test(await pg.textContent('#engBody')), 'saved key hint, no key in the page', await pg.$eval('#eaKey', n => n.placeholder));
  const envPath = await pg.evaluate(() => SRV.cfg.envFile.path);
  t.check(fs.existsSync(envPath), '.env path shown', envPath);
  const env0 = fs.readFileSync(envPath, 'utf8');
  t.check(/Settings are saved to/.test(await pg.textContent('#engFile')), 'settings file note', await pg.textContent('#engFile'));
  // nothing changed
  await pg.click('#engSave');
  t.eq(await pg.textContent('#engMsg'), 'Nothing has changed.', 'nothing to save');
  // change effort and the context size, save with Enter in a field
  await pg.selectOption('#eaEffort', 'medium');
  await pg.fill('#eoCtx', '8192');
  await pg.press('#eoCtx', 'Enter');
  await pg.waitForFunction(() => $('#engMsg').textContent === 'Saved to .env.');
  const env1 = fs.readFileSync(envPath, 'utf8');
  t.check(/ANTHROPIC_EFFORT=medium/.test(env1) && /OLLAMA_NUM_CTX=8192/.test(env1) && /^# lab settings/.test(env1), '.env written with the comment kept', env1);
  t.eq(await pg.evaluate(() => [SRV.cfg.anthropic.effort, SRV.cfg.ollama.numCtx]), ['medium', 8192], 'config updated in the page');
  // the test button
  await pg.click('[data-etest="anthropic"]');
  await pg.waitForFunction(() => /^[✓✗]/.test($('#etAnthropic').textContent), null, { timeout: 30000 });
  t.check(/^✓ /.test(await pg.textContent('#etAnthropic')), 'Claude API test passes', await pg.textContent('#etAnthropic'));
  await pg.click('[data-etest="ollama"]');
  await pg.waitForFunction(() => /^[✓✗]/.test($('#etOllama').textContent), null, { timeout: 30000 });
  t.check(/^✓ /.test(await pg.textContent('#etOllama')), 'Ollama test passes', await pg.textContent('#etOllama'));
  // a bad key: test saves first, then fails
  await pg.fill('#eaKey', 'sk-bad-key');
  await pg.$eval('#etAnthropic', n => { n.textContent = ''; });
  await pg.click('[data-etest="anthropic"]');
  await pg.waitForFunction(() => /^[✓✗]/.test(($('#etAnthropic') || {}).textContent || ''), null, { timeout: 30000 });
  t.check(/^✗ /.test(await pg.textContent('#etAnthropic')), 'bad key: test fails', await pg.textContent('#etAnthropic'));
  t.check(/^Not working: /.test(await pg.textContent('#esApi')), 'status: not working', await pg.textContent('#esApi'));
  t.check(/ANTHROPIC_API_KEY=sk-bad-key/.test(fs.readFileSync(envPath, 'utf8')), 'the new key was saved before the test', '');
  // the engine pickers follow: api not usable
  await pg.click('#dlgEng button[value="cancel"]');
  await pg.waitForFunction(() => !SRV.cfg.engines.api.ok);
  t.check(/Analyses run with <b>Ollama/.test(await pg.innerHTML('#tabBody .lede')) || /Ollama/.test(await pg.textContent('#tabBody .lede')), 'Sources names Ollama as the engine now', await pg.textContent('#tabBody .lede'));
  // an unreachable Ollama
  await pg.click('#tabBody button[data-act="engines"]');
  await pg.waitForFunction(() => $('#engMsg').textContent === '');
  await pg.fill('#eoHost', 'http://127.0.0.1:9599');
  await pg.click('#engSave');
  await pg.waitForFunction(() => $('#engMsg').textContent === 'Saved to .env.');
  await pg.waitForFunction(() => /^Not reachable at/.test($('#esOll').textContent), null, { timeout: 30000 });
  t.check(true, 'Ollama not reachable shown', await pg.textContent('#esOll'));
  // restore: key and host
  await pg.fill('#eaKey', 'test-key');
  await pg.fill('#eoHost', 'http://127.0.0.1:9592');
  await pg.selectOption('#eaEffort', 'high');
  await pg.fill('#eoCtx', '16384');
  await pg.click('#engSave');
  await pg.waitForFunction(() => $('#engMsg').textContent === 'Saved to .env.');
  await pg.waitForFunction(() => SRV.cfg.engines.api.ok && SRV.cfg.ollama.ready === true, null, { timeout: 30000 });
  t.check(/^Ready\./.test(await pg.textContent('#esApi')), 'restored: Claude API ready', await pg.textContent('#esApi'));
  await pg.click('#dlgEng button[value="cancel"]');
  // a second page learns of settings changes through the config event
  const p2 = await L.open(t);
  await pg.click('#tabBody button[data-act="engines"]');
  await pg.waitForFunction(() => $('#engMsg').textContent === '');
  await pg.fill('#eaModel', 'claude-sonnet-4-6');
  await pg.click('#engSave');
  await p2.waitForFunction(() => SRV.cfg.anthropic.model === 'claude-sonnet-4-6', null, { timeout: 10000 });
  t.check(true, 'other page got the new model through the config event', '');
  await pg.fill('#eaModel', 'claude-opus-5-5');
  await pg.click('#engSave');
  await pg.waitForFunction(() => $('#engMsg').textContent === 'Saved to .env.' && SRV.cfg.anthropic.model === 'claude-opus-5-5');
  await pg.click('#dlgEng button[value="cancel"]');
  await p2.close();

  // ---- copy a fanfic from another project
  const pidA = await L.newProject(pg, { name: 'Project A', eng: 'quick' });
  await L.addFic(pg, { title: 'Tam Rows Out', text: L.FIC, eng: 'quick', author: 'A. Writer' });
  await pg.waitForFunction(() => Object.values(SC).filter(Boolean).length === 1, null, { timeout: 20000 });
  const pidB = await L.newProject(pg, { name: 'Project B', eng: 'quick' });
  await pg.waitForFunction(() => P.stories[P.originalId].an, null, { timeout: 20000 });
  await pg.click('#bAddFic');
  await pg.click('#dsTabs [data-dt="other"]');
  await pg.waitForFunction(() => $('#dsOtherList [data-copy]'));
  const listed = await pg.$$eval('#dsOtherList label', ls => ls.map(l => l.textContent));
  t.check(listed.length === 4 && /Tam Rows Out/.test(listed[0]) && /Project A · A\. Writer/.test(listed[0]) && listed.slice(1).every(x => /Example project/.test(x)), 'other project fanfic listed, then the example fanfics (as fix3)', listed);
  t.check(!listed.some(x => /Project B/.test(x)), 'this project not listed', listed);
  await L.clearToasts(pg);
  await pg.click('#dsOtherList [data-copy="0"]');
  await pg.waitForFunction(() => P.ficIds.length === 1);
  t.check(await L.waitToast(pg, /^Added “Tam Rows Out”\.$/), 'Added toast', await L.toasts(pg));
  await pg.waitForFunction(() => Object.values(SC).filter(Boolean).length === 1, null, { timeout: 20000 });
  t.check(true, 'copied fanfic compared with this original', '');
  t.eq(await pg.evaluate(() => P.stories[P.ficIds[0]].author), 'A. Writer', 'author copied');

  // ---- exports
  await pg.waitForFunction(() => !sendN);
  const ex = {};
  for (const k of ['json', 'svg', 'png', 'html', 'md', 'csv']) ex[k] = await download(pg, k);
  t.eq(Object.values(ex).map(x => x.name), ['project-b.json', 'project-b-beat-map.svg', 'project-b-beat-map.png', 'project-b-report.html', 'project-b-report.md', 'project-b-beat-matrix.csv'], 'file names');
  const pj = JSON.parse(ex.json.buf.toString('utf8'));
  t.check(pj.format === 'canon-beat-mapper' && pj.version === 1 && pj.project.name === 'Project B' && Object.values(pj.project.stories).every(s => typeof s.text === 'string' && s.text.length > 50), 'json project file with texts', Object.keys(pj));
  const svg = ex.svg.buf.toString('utf8');
  t.check(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="\d+" height="\d+"/.test(svg) && /Project B/.test(svg), 'svg export', svg.slice(0, 120));
  const png = ex.png.buf;
  t.check(png.slice(1, 4).toString() === 'PNG' && png.length > 10000, 'png export is a PNG', png.length);
  const pw = png.readUInt32BE(16), ph = png.readUInt32BE(20), sw = Number(/width="(\d+)"/.exec(svg)[1]), sh = Number(/height="(\d+)"/.exec(svg)[1]);
  t.check(Math.abs(pw / ph - sw / sh) < 0.02 && pw >= sw, 'png has the svg proportions', { pw, ph, sw, sh });
  const html = ex.html.buf.toString('utf8');
  t.check(/^<!DOCTYPE html>/i.test(html) && /<svg/.test(html) && /Project B/.test(html), 'html report with the map', html.slice(0, 80));
  const md = ex.md.buf.toString('utf8');
  t.check(/^# Project B/.test(md) && /Tam Rows Out/.test(md), 'markdown report', md.slice(0, 80));
  const csv = ex.csv.buf.toString('utf8');
  t.check(/^﻿?"?#"?,/.test(csv) || /^﻿?[^\n]*Tam Rows Out/.test(csv), 'csv matrix header names the fic', csv.split('\n')[0]);
  // P23: the report at zoom 2 carries a print figure
  await pg.evaluate(() => zoomTo(2));
  const h2 = await download(pg, 'html');
  t.check(h2.buf.length > html.length, 'zoomed html report is bigger (print figure added)', [html.length, h2.buf.length]);
  await pg.evaluate(() => zoomTo(1));
  // exports of the example and of an unanalysed original
  // ---- import the json (a new id, the name marked imported because the id is taken)
  await pg.setInputFiles('#openFile', ex.json.path);
  await L.waitToast(pg, /^Opened “/);
  const imp = await L.state(pg);
  t.check(imp.pid !== pidB && /Project B/.test(imp.name), 'imported as another project', imp);
  t.check((await L.toasts(pg)).some(x => /^Opened “Project B( \(imported\))?”\.$/.test(x)), 'Opened toast', await L.toasts(pg));
  t.eq(imp.nf, 1, 'imported project has its fanfic');
  // junk file
  const junk = path.join(L.OUT, 'junk.json'); fs.writeFileSync(junk, '{"hello": 1}');
  await pg.setInputFiles('#openFile', junk);
  const jt = await L.waitToast(pg, /^ERR /);
  t.check(/not a Canon Beat Mapper project|project file/i.test(jt), 'junk file refused', jt);
  t.eq((await L.state(pg)).pid, imp.pid, 'junk import keeps the open project');

  // ---- delete the imported project
  await pg.click('#t-sources');
  await pg.click('#tabBody button[data-act="delproject"]');
  t.check(/Delete this project\?/.test(await pg.textContent('#dcTitle')), 'delete asks first', '');
  await pg.click('#dcYes');
  await L.waitToast(pg, /^Project deleted\.$/);
  await pg.waitForFunction(id => P.id !== id && !P.sample, imp.pid);
  const after = await L.state(pg);
  t.check(after.pid === pidB, 'the newest remaining project opens', after);
  const names = await pg.$$eval('#projSel option', o => o.map(x => x.textContent));
  t.eq(names, ['Project B', 'Project A', 'Example: Romeo and Juliet'], 'list after delete');
  const gone = await L.api('GET', `/api/projects/${imp.pid}?client=0123456789abcdef0123456789abcdef`);
  t.eq(gone.status, 410, 'deleted project answers 410');
  // the example cannot be deleted: Close example opens the newest project
  await pg.selectOption('#projSel', 'example');
  await pg.waitForFunction(() => P.sample);
  await pg.click('#t-sources');
  t.eq(await pg.textContent('#tabBody button[data-act="delproject"]'), 'Close example', 'example has Close example');
  await pg.click('#tabBody button[data-act="delproject"]');
  await pg.waitForFunction(() => !P.sample);
  t.eq((await L.state(pg)).pid, pidB, 'Close example opens the newest project');
  t.check(!pg.errors.length, 'no console errors', pg.errors);
  await L.browser.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
