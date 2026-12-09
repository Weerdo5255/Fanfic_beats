const { chromium } = require('playwright');
const U = 'http://127.0.0.1:8788/';
const ORIG = `Mara Vell runs the lighthouse on Grey Rock with her brother Tam. A storm wrecks a ship on the reef and Mara rows out to save the only survivor, a stranger called Ivo who says he is a cartographer. Tam distrusts him and searches his bag, finding maps of the island's caves marked with crosses. Mara confronts Ivo, who admits he is hunting a smuggler's hoard that his father died looking for. She decides to help him because the lighthouse is failing and they need money. Tam secretly warns the harbour master, Odile, who sends men to watch the rock. In the caves Mara and Ivo find the hoard, but also the bones of Ivo's father, killed by the smugglers. Odile arrives and reveals she was the smugglers' leader all along; she wants the hoard for herself. Tam, horrified, turns on Odile and helps Mara and Ivo escape through a flooded tunnel. Odile drowns when the tide rises. Mara uses the treasure to repair the lighthouse, Ivo stays to map the coast, and Tam becomes the new harbour master.`;
const FIC = `In this version Tam is the one who rows out in the storm and saves Ivo, a stranger who claims to be a cartographer. Mara distrusts him and finds his maps of the caves. Ivo confesses he is looking for the hoard that killed his father. Tam agrees to help him for the money. Mara goes to Odile the harbour master for advice, and Odile tells her the smugglers are long gone. In the caves Tam and Ivo find nothing but the bones of Ivo's father. Odile follows them and holds them at gunpoint, but Mara has already called the coastguard, who arrest Odile. There is no treasure; Ivo buries his father and leaves on the next boat, and Mara and Tam keep the lighthouse running.`;
const FIC2 = `Mara Vell keeps the Grey Rock light alone after her brother leaves for the city. One winter night she pulls a half-drowned woman, Ivy, from a wreck. Ivy is a treasure hunter with maps of the caves. They fall in love while searching. Odile the harbour master tries to buy the lighthouse to get at the caves. Mara refuses. In the caves they find the hoard and the bones of Ivy's mother. Odile confesses to the old murder and is taken away. Mara and Ivy restore the lighthouse together.`;
(async () => {
  const b = await chromium.launch(); const pg = await b.newPage({ viewport: { width: 1280, height: 900 } });
  const errs = []; pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); });
  await pg.goto(U); await pg.waitForTimeout(1500);
  console.log('status:', await pg.textContent('#status'));
  await pg.click('#t-sources'); console.log('sources lede:', (await pg.textContent('#tabBody .lede')).slice(0, 160));
  // new project
  await pg.click('#bNew'); await pg.fill('#dsName', 'Lighthouse test'); await pg.fill('#dsStoryTitle', 'The Grey Rock Light'); await pg.fill('#dsText', ORIG);
  console.log('engine options:', await pg.$$eval('#dsEngSel option', os => os.map(o => o.value + (o.disabled ? '(off)' : ''))));
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.waitForTimeout(400);
  console.log('models:', await pg.$$eval('#dsModel option', os => os.map(o => o.value + ':' + o.textContent)));
  await pg.click('#dsGo'); await pg.waitForTimeout(300);
  console.log('toast:', await pg.textContent('#toast'));
  // add two fics right away (queue)
  for (const [t, x] of [['Tam Rows Out', FIC], ['Ivy', FIC2]]) {
    await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', t); await pg.fill('#dsText', x);
    console.log('add engine default:', await pg.inputValue('#dsEngSel'));
    await pg.click('#dsGo'); await pg.waitForTimeout(200);
  }
  console.log('badge:', await pg.textContent('#jobsBadge'), 'pill:', await pg.isVisible('#job'), await pg.textContent('#jobL'));
  await pg.click('#bJobs'); await pg.waitForTimeout(300);
  console.log('panel rows:', await pg.$$eval('#jpList .jrow', rs => rs.map(r => r.querySelector('b').textContent + ' | ' + r.querySelector('.jst').textContent + ' | ' + r.querySelectorAll('.note')[1].textContent)));
  for (let i = 0; i < 60; i++) { const live = await pg.$$eval('#jpList .jrow', rs => rs.filter(r => /queued|running|waiting/.test(r.className)).length); if (!live) break; await pg.waitForTimeout(500); }
  console.log('final rows:', await pg.$$eval('#jpList .jrow', rs => rs.map(r => r.querySelector('b').textContent + ' | ' + r.querySelector('.jst').textContent + ' | ' + r.querySelectorAll('.note')[1].textContent)));
  await pg.click('#jpClose');
  console.log('finding:', await pg.textContent('#finding'));
  console.log('tiles:', await pg.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 90))));
  console.log('zoom label:', await pg.textContent('#zLvl'));
  await pg.screenshot({ path: 's1.png' });
  console.log('ERRORS', errs);
  await b.close();
})();
