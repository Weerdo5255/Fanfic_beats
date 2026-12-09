// Edits: select a beat, edit it (Enter saves), rematch a fic beat, add a beat, delete a beat, undo (button and
// Ctrl+Z), rename, hide a lane, edit a text (only changed fields), remove a fanfic and undo, and edits of the example
// becoming a project of their own.
const L = require('./lib');

(async () => {
  const t = new L.T('s03 edits and undo');
  await L.ctl('/start', { fresh: true });
  await L.ctl('/delay', { claude: 0, ollama: 0 });
  await L.launch();
  const pg = await L.open(t);

  // the example: a lane click makes a project of its own
  await pg.click('#laneChips .chip >> nth=1');
  await pg.waitForFunction(() => !P.sample);
  let s = await L.state(pg);
  t.check(s.pid !== 'example' && s.name === 'Romeo and Juliet: three fics compared', 'hiding a lane in the example makes a project', s);
  t.eq(await pg.evaluate(() => P.hidden), ['fb'], 'lane fb hidden');
  t.eq(await pg.$$eval('#laneChips .chip', c => c.map(x => x.getAttribute('aria-pressed'))), ['true', 'false', 'true'], 'chip pressed states');
  t.check(/Saved on this computer/.test(s.status), 'status saved', s.status);
  t.check(await pg.$eval('#bUndo', b => b.disabled), 'a lane click is not undoable (as in the browser version)', '');
  const lanes = await pg.$$eval('#map .lanehead', x => x.length);
  t.eq(lanes, 3, 'map shows the original and two lanes');
  t.check(await pg.evaluate(() => lsGet('cbm:last')) === s.pid, 'cbm:last is the new project', '');
  const list = await pg.$$eval('#projSel option', o => o.map(x => x.textContent));
  t.eq(list, ['Romeo and Juliet: three fics compared', 'Example: Romeo and Juliet'], 'project list');
  await pg.click('#laneChips .chip >> nth=1');
  await pg.waitForFunction(() => P.hidden.length === 0);
  // open the example again: its next edit makes another project, and that edit can be undone
  await pg.selectOption('#projSel', 'example');
  await pg.waitForFunction(() => P.sample);
  t.check(/^Example project\./.test(await pg.textContent('#status')), 'example open again', await pg.textContent('#status'));
  await pg.fill('#pname', 'From the example');
  await pg.press('#pname', 'Enter');
  await pg.waitForFunction(p0 => !P.sample && P.id !== p0 && P.name === 'From the example', s.pid);
  await pg.waitForFunction(() => !$('#bUndo').disabled);
  t.check(true, 'undo enabled after renaming the example', '');
  t.eq((await pg.$$eval('#projSel option', o => o.map(x => x.textContent))).length, 3, 'two projects and the example listed');
  await pg.click('#bUndo');
  await pg.waitForFunction(() => P.name === 'Romeo and Juliet: three fics compared');
  t.check(await L.waitToast(pg, /^Undone\.$/), 'Undone. toast', '');
  t.check(await pg.$eval('#bUndo', b => b.disabled), 'undo disabled again', '');
  t.check(await pg.evaluate(() => !P.sample), 'undo keeps the project (not the example)', '');

  // select a canon beat on the map and edit it; Enter in the title saves
  await pg.click('#map [data-k="c|e3"]');
  t.check(/^3/.test(await pg.textContent('#detail .dnum')), 'detail shows canon beat 3', await pg.textContent('#detail .dnum'));
  await pg.click('#detail button[data-act="editbeat"]');
  t.check(await pg.isVisible('#dlgBeat'), 'beat dialog open', '');
  t.eq(await pg.textContent('#dbTitle'), 'Edit canon beat', 'dialog title');
  await pg.fill('#dbLabel', 'A brand new title');
  await pg.selectOption('#dbWeight', 'major');
  await pg.press('#dbLabel', 'Enter');
  await pg.waitForFunction(() => !$('#dlgBeat').open);
  await pg.waitForFunction(() => P.stories.o1.an.events.find(e => e.id === 'e3').title === 'A brand new title');
  t.check(true, 'Enter in the beat title saved the beat', '');
  t.eq(await pg.evaluate(() => P.stories.o1.an.events.find(e => e.id === 'e3').weight), 'major', 'weight saved');
  t.check(/A brand new title/.test(await pg.textContent('#detail h3')), 'detail shows the new title', '');
  t.check(await pg.evaluate(() => ui.sel && ui.sel.t === 'c' && ui.sel.id === 'e3'), 'the edited beat stays selected', '');
  // rematch a fic beat: fa's first beat to canon 2 as inverted
  const fe = await pg.evaluate(() => P.stories.fa.an.events[0].id);
  await pg.click(`#map [data-k="f|fa|${fe}"]`);
  await pg.click('#detail button[data-act="editbeat"]');
  t.eq(await pg.textContent('#dbTitle'), 'Edit or rematch beat', 'fic beat dialog title');
  t.check(await pg.isVisible('#dbMatchBox'), 'match box shown', '');
  await pg.selectOption('#dbMatch', 'e2'); await pg.selectOption('#dbRel', 'inverted'); await pg.fill('#dbNote', 'Hand-made match');
  await pg.click('#dbOk');
  await pg.waitForFunction(fe => { const b = P.stories.fa.al.beats[fe]; return b.o === 'e2' && b.rel === 'inverted' && b.note === 'Hand-made match'; }, fe);
  t.check(true, 'rematch stored', '');
  t.check(/Inverted/.test(await pg.textContent('#detail')), 'detail shows Inverted', '');
  // the score changed with the rematch
  // add a beat to the original
  await pg.click('#map [data-k="c|e3"]');
  await pg.click('#detail button[data-act="addbeat"]');
  t.eq(await pg.textContent('#dbTitle'), 'Add a beat', 'add-beat dialog');
  t.check(await pg.isHidden('#dbDel'), 'no delete button for a new beat', '');
  await pg.fill('#dbLabel', 'An added beat'); await pg.fill('#dbSum', 'Something happens.');
  const nEv = await pg.evaluate(() => P.stories.o1.an.events.length);
  await pg.click('#dbOk');
  await pg.waitForFunction(n => P.stories.o1.an.events.length === n + 1, nEv);
  const added = await pg.evaluate(() => ui.sel);
  t.check(added && added.t === 'c' && /An added beat/.test(await pg.textContent('#detail h3')), 'the added beat is selected', added);
  // delete it
  await pg.click('#detail button[data-act="editbeat"]');
  await pg.click('#dbDel');
  await pg.waitForFunction(n => P.stories.o1.an.events.length === n, nEv);
  t.check(await L.waitToast(pg, /^Beat deleted\. Undo is above the map\.$/), 'delete toast', '');
  // undo with Ctrl+Z (focus on the page body)
  await pg.evaluate(() => document.activeElement.blur());
  await pg.keyboard.press('Control+z');
  await pg.waitForFunction(n => P.stories.o1.an.events.length === n + 1, nEv);
  t.check(true, 'Ctrl+Z brought the deleted beat back', '');
  // Ctrl+Z inside a text field does not undo the project
  await pg.focus('#pname');
  const rev0 = await pg.evaluate(() => P.rev);
  await pg.keyboard.press('Control+z');
  await L.sleep(400);
  t.eq(await pg.evaluate(() => P.rev), rev0, 'Ctrl+Z in a text field changes no project');
  await pg.evaluate(() => document.activeElement.blur());

  // rename
  await pg.fill('#pname', 'Renamed project');
  await pg.press('#pname', 'Enter');
  await pg.waitForFunction(() => P.name === 'Renamed project');
  await pg.waitForFunction(() => [...$('#projSel').options].some(o => o.textContent === 'Renamed project'));
  t.check(true, 'rename stored and listed', '');
  // a blank name puts the stored one back
  await pg.fill('#pname', '   ');
  await pg.press('#pname', 'Enter');
  await L.sleep(200);
  t.eq(await pg.inputValue('#pname'), 'Renamed project', 'blank rename restores the name');
  // undo the rename
  await pg.click('#bUndo');
  await pg.waitForFunction(() => P.name === 'Romeo and Juliet: three fics compared');
  t.eq(await pg.inputValue('#pname'), 'Romeo and Juliet: three fics compared', 'undo puts the name back in the field');

  // hide a lane, then show it again
  await pg.click('#laneChips .chip >> nth=2');
  await pg.waitForFunction(() => P.hidden.includes('fc'));
  t.eq(await pg.$$eval('#map .lanehead', x => x.length), 3, 'hidden lane is not drawn');
  await pg.click('#laneChips .chip >> nth=2');
  await pg.waitForFunction(() => !P.hidden.includes('fc'));
  t.eq(await pg.$$eval('#map .lanehead', x => x.length), 4, 'lane drawn again');

  // edit a text: title only (the dialog loads the text first)
  await pg.click('#t-sources');
  await pg.click('#tabBody button[data-act="edittext"][data-sid="fc"]');
  await pg.waitForFunction(() => $('#dsText').value !== 'Loading…' && !$('#dsSave').disabled);
  t.check((await pg.inputValue('#dsText')).length > 100, 'edit dialog loaded the text', '');
  const reqs = [];
  pg.on('request', r => { if (/\/ops\/edit_story/.test(r.url())) reqs.push(r.postDataJSON()); });
  await pg.fill('#dsStoryTitle', 'A new fic title');
  await pg.click('#dsSave');
  await pg.waitForFunction(() => P.stories.fc.title === 'A new fic title' && !$('#dlgStory').open);
  t.check(reqs.length === 1 && reqs[0].title === 'A new fic title' && !('text' in reqs[0]) && !('author' in reqs[0]), 'only the changed field is sent', reqs);
  t.check(await pg.evaluate(() => !!P.stories.fc.an), 'a title edit keeps the analysis', '');
  // edit the text and re-analyse (quick from the dialog)
  await pg.click('#tabBody button[data-act="edittext"][data-sid="fc"]');
  await pg.waitForFunction(() => !$('#dsSave').disabled);
  await pg.fill('#dsText', 'Juliet wakes early and leaves Verona with Romeo. They live quietly in Mantua.\r\nTybalt never finds them.');
  await pg.selectOption('#dsEngSel', 'quick');
  await pg.click('#dsGo');
  await pg.waitForFunction(() => !$('#dlgStory').open);
  await pg.waitForFunction(() => P.stories.fc.words === 17 && P.stories.fc.an && P.stories.fc.an.events.length < 6, null, { timeout: 15000 });
  t.check(true, 'text edited and re-analysed', '');
  // remove a fanfic and undo it (back at its old place)
  await pg.click('#tabBody button[data-act="removefic"][data-sid="fb"]');
  t.check(await pg.isVisible('#dlgConfirm'), 'remove asks first', '');
  await pg.click('#dcYes');
  await pg.waitForFunction(() => !P.ficIds.includes('fb'));
  t.check(await L.waitToast(pg, /^Removed\. Undo is above the map\.$/), 'remove toast', '');
  await pg.click('#bUndo');
  await pg.waitForFunction(() => P.ficIds.includes('fb'));
  t.eq(await pg.evaluate(() => P.ficIds), ['fa', 'fb', 'fc'], 'undo puts the fanfic back in its place');
  // a cancelled confirmation removes nothing
  await pg.click('#tabBody button[data-act="removefic"][data-sid="fb"]');
  await pg.keyboard.press('Escape');
  await L.sleep(300);
  t.eq(await pg.evaluate(() => P.ficIds), ['fa', 'fb', 'fc'], 'Escape on the confirmation removes nothing');
  // add a fanfic to the project with the quick engine, then a story with only an author change
  t.check(!pg.errors.length, 'no console errors', pg.errors);
  await L.shot(pg, 's03-after-edits');
  await L.browser.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
