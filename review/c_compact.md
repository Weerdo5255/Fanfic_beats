
### C0 [high] Account mode: a save still running when a merge lands writes the copy it took before the merge, undoing the other tab's change
@ /home/user/fanfic_beats/index.html:831
P: saveAccount builds all document bodies once at the start (accountDocs(p)) and then awaits each set() in turn. The project document p_ comes last and is written on every save, because `updated` always changes. syncLive/externalProjectChange is not chained behind saveChain, so rebaseLive can merge another tab's change into P while this save is running. rebaseLive replaces fields (P.ficIds = ids, ps.an = t.an) instead of editing them in place, so the bodies already built still point at the old values. The save then writes p_ with the old ficIds/name/hidden, and any s_X document this tab changed with X's old an/al, on top of what the other tab just stored.
 - real=true: FIX: Keep a merge counter. If a merge changed the open project while an account save was running, do not reset the base to the copy taken before the merge, and save again so the merged state is written.

1. Line 869: `let pbase = null;` becomes `let pbase = null; let mergeN = 0;`
2. Line 898, in rebaseLive: `if (changed) {` becomes `if (changed) { mergeN++;`
3. Line 1030, in saveNow: `if (store.kind === 'account') { const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec); }` becomes:
`if (store.kind === 'account') { const n = mergeN, rec = serialize(p); await saveAccount(p); if (p === P) { if (n === mergeN) setBase(rec); else queueSave(); } }`

How this works: the base stays as the stored copy that rebaseLive set. The save queued next writes P's merged ficIds, an and al over the stale documents, because store.sig still holds the stale signatures from line 834. A's later results are then merged normally.

Checked: I applied this patch through page interception, without editing the repo (/tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-save-race/t_fix.js). Stored p_ ends as [F,G], a fresh tab lists both fanfics, B takes A's R2, and R2 stays stored after B edits F's title.

What the fix does not cover: account writes are still last-writer-wins with no transaction. Stored p_ lacks G until the queued save runs, about 0.6 s plus the write time. The fix only makes sure the stale write is followed by a correct one.
 - real=true: FIX: In `syncLive` (index.html line 948), in account mode, queue a save after any merge that changed P. That rewrites the merged state once the in-flight save has finished (`saveChain` runs saves in order), and the diff against the stale `store.sig` rewrites `p_` and the changed `s_*` documents, deleting any document whose story the merge removed:

  const rb = rebaseLive(cur);
  if (rb && rb.changed) { render(); if (store.kind === 'account') queueSave(); }

I checked this by patching the page as served in my test (t_fix.js in the same folder); I did not edit the repository. Both variants then end with G in the stored `ficIds`, R1 kept, a fresh tab showing both fanfics, and B's base containing G. It also settles: the other tab merges, saves once more, and the next merge finds nothing changed.

The stale copy is still stored for about 600 ms plus the write time. If that window is unacceptable, use this instead in `saveNow`'s account branch: count the merges that change P (a counter bumped in `rebaseLive` when `changed`), and repeat `rec = serialize(p); await saveAccount(p)` until no merge landed during the pass. Call `setBase(rec)` only after a pass that no merge interrupted.

### C1 [high] Account mode: setBase(rec) after the awaited save resets pbase to a pre-merge snapshot, so later job results are ignored and then overwritten
@ /home/user/fanfic_beats/index.html:1030
P: saveNow's account branch takes rec = serialize(p) before `await saveAccount(p)` and calls setBase(rec) only afterwards. If rebaseLive ran during that await (a broadcast or a job step), setBase(rec) throws away the base it set and puts back the values from before the merge. P now holds the merged values but pbase says the old ones, so those fields look as if this tab changed them. Every later remote change to them is discarded as a conflict that this tab wins. loadAccount has also reset store.sig to the stored copy, so this tab's next save writes its stale value back. There is a second trigger with a single tab: rec shares the an/al objects with P, so a beat edit made in place during a slow save makes the base claim a value that was never stored. A job step's syncLive before the next save then reverts that edit.
 - real=true: FIX: In saveNow (index.html:1030), take a deep snapshot before the await. Only adopt it as the base if no merge reset pbase while the save was running:

if (store.kind === 'account') { const b0 = pbase, rec = JSON.parse(JSON.stringify(serialize(p))); await saveAccount(p); if (p === P && pbase === b0) setBase(rec); }

How each part works:
- Every setBase creates a new pbase object, so `pbase === b0` is true only when no rebaseLive ran during the await. If one did, the base it set from the stored copy stays.
- The deep copy stops edits made in place during the save from leaking into the base.

Verified with t.js fix: R2 is kept in storage, A and B.

Optional hardening, not required for this bug: at saveAccount:834, docs that were not written keep their pre-merge hash and overwrite the sig that loadAccount refreshed. One way to fix it is to replace `next[k] = h` for unwritten docs with the current `(store.sig[p.id]||{})[k]` value. That stops a tab from rewriting stale copies of documents it never changed.
 - real=true: FIX: In /home/user/fanfic_beats/index.html:
1. Line 869: `let pbase = null, pgen = 0;`
2. In rebaseLive (around line 898), count only merges that changed something: `if (changed) { pgen++; const s = ui.sel; ...`
3. Line 1030, take the base from a snapshot made before the await, and do not overwrite a merge that happened during the save:
`if (store.kind === 'account') { const g = pgen, rec = JSON.parse(JSON.stringify(serialize(p))); await saveAccount(p); if (p === P) { if (g === pgen) setBase(rec); else queueSave(); } }`
The deep copy fixes the in-place an/al case. The pgen check keeps the base that rebaseLive set. queueSave() writes this tab's edits and the merged values once more, which also repairs a doc that the in-flight save overwrote with stale contents. I tested this change against both scenarios and it fixes them.

### C2 [high] Account mode: another tab's save can overwrite a stored job result, and the job still says Done
@ index.html:1030
P: Fix 3 makes sure the result is written before the job is marked done. In account mode, though, saveNow writes with saveAccount and never reads what is stored first, unlike the browser path, where idbSaveLive reads, merges and writes in one transaction. saveAccount (line 832) writes every whole document whose hash differs from this tab's store.sig. A story document holds title, author, an, al and analyzedAt together. So if tab B changes any field of a story whose analysis tab A has just stored, and B has not synced yet, B writes that story's document back with its old an/al. A then syncs and takes the stored values, so A loses the result too.
 - real=true: FIX: In saveNow's account branch (index.html line 1030), merge the stored copy into the open project before writing:

    if (store.kind === 'account') { if (p === P) await syncLive(); const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec); }

How it works:
- syncLive calls loadAccount, which resets store.sig[pid] to the stored documents' hashes, and then rebaseLive.
- rebaseLive takes other tabs' changes into P and keeps this tab's own unsaved edits. Here that means B keeps its new title but takes A's stored an, al and analyzedAt.
- saveAccount then writes only the documents that differ from what is stored. rec is serialized after the merge, so setBase records the merged state.

It does not deadlock inside withProject, which holds lockProject, because syncLive does not take the lock.

I checked this by patching the page as it was served; no file in the repo was changed. With the patch:
- Stale mode stored title 'Ivy (renamed in B)' with an=true and al=true, and A kept the result.
- Race mode stored the same, both tabs showed an=true and al=true, and the job finished with no 're-analysed' note.

A gap remains: the account storage has no transactions, so a write can still land between the read and the write. Closing that fully would mean keeping the analysis fields (an, al, analyzedAt, engine, model) in their own document, so that an edit to a story's details never rewrites them.
 - real=true: FIX: In saveNow's account branch (index.html line 1030), read the stored project and rebase onto it before writing the open project, the way idbSaveLive does:

```js
if (store.kind === 'account') {
  if (p === P && pbase && pbase.pid === p.id) { const cur = await loadAccount(p.id); if (cur && p === P) { const rb = rebaseLive(cur); if (rb && rb.changed) render(); } }
  const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);
}
```

loadAccount resets store.sig[pid] to what is actually stored. So saveAccount then writes only the documents this tab changed, each with the other tab's fields merged in.

I checked this by patching the served page in flight (/tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-save/t2fix.js, repo files untouched):
- Stale mode: stored and A keep an=true, al=true with the new title.
- Race mode, 2 of 2 runs: stored, A and B all agree on an=true, al=true, title 'Ivy (renamed in B)'. The job has no 're-analysed' note.

The account store has no transactions or conditional writes, so this shrinks the window to one load-to-write gap rather than closing it. Do not wrap it in lockProject: withProject holds that lock while it awaits flushSave, so it would deadlock.

### C3 [medium] Account mode: syncLive has no version, so a load read before this tab's own save landed reverts the user's saved edit
@ /home/user/fanfic_beats/index.html:947
P: In browser storage, syncLive skips the merge when rev is unchanged, and IndexedDB transaction order makes that safe. In account mode it always runs rebaseLive(loadAccount(pid)), which treats the loaded copy as newer than pbase. loadAccount reads the whole project, text chunks included, so its response is slow. If a job step's syncLive (getProject or withProject) starts the read and the user's small save completes and calls setBase(rec) before the response arrives, the pre-save snapshot differs from the new base on exactly the fields the user just saved. rebaseLive then copies the old values into P, sets store.sig to the stale state and clears undo. If the user edits the same document again before another sync repairs it, the old value is written back.
 - real=true: FIX: In syncLive (index.html, around lines 943-948), stop using a read in account mode if the base was set while it was out, and read again. Every save and every merge calls setBase, which assigns a new pbase object, so a change in pbase's identity detects it:

  const p0 = P, pid = P.id, b0 = pbase;
  ...
  if (store.kind === 'browser' && (cur.rev || 0) === pbase.rev) return;
  if (store.kind === 'account' && pbase !== b0) return syncLive();   // a save or another read set the base while this read was out: the copy may be older

Also recommended: keep a stale read from overwriting the signature cache. A stale cache can make saveAccount skip a write when the user sets a field back to its old value before the next read. Make saveAccount end with `store.sig[p.id] = next; store.wn = (store.wn || 0) + 1;`. In loadAccount, record `const wn = store.wn;` before the query, and change line 848 to `if (store.wn === wn) store.sig[pid] = sigOf(h);`.

I tested both changes in the served page only; the repository file was not touched. The reproduction then shows "after the read returned: shown Grey Rock (renamed)" and "after editing the author: stored title Grey Rock (renamed) author W. Someone". The account-mode test t_acct.js gives the same output as before the change. The retry ends because saves are debounced, and each completed read sets the base only once.
 - real=true: FIX: Count account saves and read again when one finished while syncLive was reading. The read may predate that save, and reading again also replaces store.sig, which loadAccount set from the stale read.

  let acctSaves = 0;
  async function syncLive(n = 0) {
    ...
    const p0 = P, pid = P.id, seq = acctSaves;
    ...
    if (store.kind === 'browser' && (cur.rev || 0) === pbase.rev) return;
    if (store.kind === 'account' && seq !== acctSaves) { if (n < 3) await syncLive(n + 1); return; }   // this tab saved during the read: it may predate that save
    const rb = rebaseLive(cur); ...

and in saveNow (line 1030): `await saveAccount(p); acctSaves++; if (p === P) setBase(rec);`

I checked this patch by serving a patched page through a route, without editing the repo. Both reproductions now keep the rename in storage and on screen. The reporter's cross-tab account test (t_acct.js) gives the same output with and without the patch.

### C4 [medium] A project deleted in another tab is brought back by any save from a tab that still has it open
@ /home/user/fanfic_beats/index.html:914
P: deleteProject posts no broadcast, so other tabs keep the project open and keep it in their project lists. syncLive returns without doing anything when the stored record is missing (`if (!cur ...) return`). idbSaveLive treats a missing record as a new project and writes this tab's full copy with rev 1, even though pbase shows the project existed (pbase.pid === p.id, rev > 0). The leader's withProject for the open project takes the same path, so a job that finishes after the delete also restores it. This is the original bug again (a stale copy written over another tab's change), and here the change was the deletion.
 - real=true: FIX: This takes three small changes in index.html:

1. Broadcast the delete. In deleteProject, right after `await removeProject(id);` (line 2887), add:
   `bcPost({ t: 'project', pid: id });`

2. Refuse to recreate a record this tab knows was stored.
   - Browser mode, in idbSaveLive's onsuccess before `out = serialize(p)`:
     `if (!cur && p === P && pbase && pbase.pid === p.id && pbase.rev > 0) throw { code: 'gone' };`
     This line is inside the existing try, so the transaction aborts and the promise rejects with that error.
   - Account mode, at the top of saveAccount: `if (Object.keys(prev).length && !(await store.col.where('pid','==',p.id).limit(1).get()).docs.length) throw { code: 'gone' };`
   - In saveNow's catch: on `e.code === 'gone'`, call projectGone() and return false.

3. Close a project that another tab deleted. In syncLive, replace the early return for a missing record with:
   `if (!cur) { if (P === p0 && pbase && pbase.pid === pid && (pbase.rev > 0 || store.sig[pid])) projectGone(); return; }`
   projectGone() does the following:
   - Clears saveTimer and pendingSave.
   - Removes the id from projList.
   - Shows the toast 'This project was deleted in another tab.'
   - Opens projList[0], or the example project if the list is empty, the same way deleteProject's last line does.

withProject's open-project path then fails with save_failed/gone instead of writing the project back.
 - real=true: FIX: Two parts. Part 1 is the essential guard; part 2 tells other tabs.

1. In idbSaveLive (index.html ~913), before computing `out`, refuse to recreate a project this tab knows was stored:
   `if (!cur && p === P && pbase && pbase.pid === p.id) { err = { code: 'gone', message: 'This project was deleted in another tab.' }; try { tx.abort(); } catch (e2) { } return; }`
   pbase.pid === p.id is only ever set after the project was read from storage or written to it (openProject, idbSaveLive, rebaseLive, the account save), so a new, imported or example-derived project is unaffected. withProject then fails the job instead of writing the project back, because saveNow returns false and it throws.
   Account mode needs the same check in saveNow's account branch: when `p === P && pbase && pbase.pid === p.id`, first confirm the p_ document still exists (for example with a where('pid','==',p.id) query, or by checking for meta as loadAccount does). If it is gone, throw { code: 'gone' } instead of calling saveAccount.

2. In deleteProject, after removeProject succeeds, call `bcPost({ t: 'project', pid: id })`. In syncLive, when `!cur && pbase && pbase.pid === pid && P === p0`, close the project in this tab: clear pendingSave and saveTimer, and also clear the store.sig entry in account mode. Then open projList[0] or the example, with a toast saying it was deleted in another tab, instead of returning silently.

### C5 [medium] A result that lands while the beat dialog is open makes Save or Delete change a different beat
@ index.html:2706
P: openBeatDlg stores only { sid, eid } in ui.edit, and event ids are positional (e1..eN, assigned at lines 1293/1341/1587). saveBeat and deleteBeat later look up eid in the story's current events. A queued analysis that lands through withProject, or another tab's re-analysis merged through rebaseLive (which the fix now merges at once, even while a dialog is open; before the fix it skipped them), replaces s.an with new events numbered e1..eN again. The same id then names a different beat, so the dialog's title, summary, weight, function and position overwrite the wrong beat, and Delete removes the wrong beat (for the original it also resets the matches that point at it). If the new analysis is shorter, a stray new beat is added instead. rebaseLive clears ui.sel but not ui.edit, and nothing closes the dialog or checks that the analysis changed. If the merge deleted the story, saveBeat throws a TypeError after pushUndo. The queue makes results arrive at any time (jobs run in the background, results come from other tabs).
 - real=true: FIX: When the dialog opens, record which analyses it was built from. Before saving or deleting, refuse if either has been replaced. Every path that brings in another analysis assigns a new `an` object: the job's `t.an = an` and rebaseLive's `ps[k] = t[k]`. saveBeat itself only changes `s.an` in place. So an identity check is enough.

In openBeatDlg (line 2682):
  const o0 = orig();
  ui.edit = { sid, eid: e ? e.id : null, an: s.an, oan: o0 ? o0.an : null };

Add next to it:
  function beatDlgStale() {
    const s = P.stories[ui.edit.sid], o = orig();
    if (s && s.an === ui.edit.an && (o ? o.an : null) === ui.edit.oan) return false;
    $('#dlgBeat').close(); render();
    toast('This story was analysed again while the dialog was open, so nothing was changed. Open the beat again.', true);
    return true;
  }

In saveBeat, after the empty-title check and before `$('#dlgBeat').close()`: `if (beatDlgStale()) return;`
In deleteBeat, first line: `const { sid, eid } = ui.edit; if (beatDlgStale()) return; $('#dlgBeat').close();`

The check on the original's analysis (oan) covers a fanfic dialog whose match list (#dbMatch) holds the old canon ids. The `!s` case also prevents the TypeError when the story was removed by a merge.
 - real=true: FIX: Remember which analysis object the dialog was opened on, and refuse to save or delete if it has changed. This also covers a story that was deleted meanwhile.

In openBeatDlg (2682):
  ui.edit = { sid, eid: e ? e.id : null, an: s.an };

At the top of saveBeat (after reading the label) and of deleteBeat:
  const { sid, eid, an } = ui.edit; const s0 = P.stories[sid];
  if (!s0 || s0.an !== an) { $('#dlgBeat').close(); toast('That story changed in the meantime (re-analysed or removed), so the beat was not changed. Open it again.', true); render(); return; }

Why the identity check is reliable:
- Every way the analysis is replaced assigns a new object: withProject's `t.an = an`, and rebaseLive's `ps[k] = t[k]`, which runs only when the stored hash differs.
- An unchanged analysis keeps the same object.
- Nothing else in the tab can replace it while the modal is open.

Optional: in rebaseLive's `if (changed)` block, and after withProject's fn, close #dlgBeat when ui.edit.sid is among the touched stories. The guard above is the minimum that prevents the wrong-beat write.

### C6 [low] Any merge that changes something clears the undo history, so 'Removed. Undo is above the map.' cannot be undone
@ /home/user/fanfic_beats/index.html:901
P: rebaseLive sets ui.undo = [] whenever it brings in a change. In a tab that is not the leader, every job result the leader stores for this project triggers such a merge. A fanfic removal that the confirmation dialog and toast promise can be undone 'straight after' becomes impossible to undo without notice: the text and analysis are gone unless the user had exported a file.
 - real=true: FIX: In rebaseLive, keep the undo stack and apply the incoming changes to each snapshot in it, instead of clearing it. An undo then takes back only this tab's own step and keeps the other tab's change.

- Line 882: `let changed = false; const touched = new Set(), took = [];`
- Line 883: `{ P[k] = T[k]; changed = true; took.push(['p', k]); }`
- Line 886: `if (known) { delete P.stories[sid]; changed = true; touched.add(sid); took.push(['del', sid]); }`
- Line 887: `if (!known) { P.stories[sid] = t; changed = true; touched.add(sid); took.push(['add', sid]); }`
- Line 889: `{ ps[k] = t[k]; changed = true; touched.add(sid); took.push(['s', sid, k]); }`
- Replace line 901 (`ui.undo = [];`) with:
```js
const cp = v => v === undefined ? v : JSON.parse(JSON.stringify(v));
for (const u of ui.undo) for (const [op, a, k] of took) {   // keep undo; put the other tab's change into each snapshot
  if (op === 'p') u[a] = cp(T[a]);
  else if (op === 'del') { delete u.stories[a]; u.ficIds = u.ficIds.filter(x => x !== a); }
  else if (op === 'add') { if (!u.stories[a]) { u.stories[a] = cp(T.stories[a]); if (T.stories[a].role === 'fanfic' && !u.ficIds.includes(a)) u.ficIds.push(a); } }
  else if (u.stories[a]) u.stories[a][k] = cp(T.stories[a][k]);
}
```

I tested this by patching the page in the browser (no repository file was changed; the patch is /tmp/claude-0/s/774633803909/scratchpad/wf/judge-undo-merge/fixpatch.js and the test is t_fix.js in the same folder). After the merge B still had undo de
 - real=true: FIX: Keep the undo history, but carry the other tab's changes into each saved undo copy, so an undo takes back only this tab's step. In index.html, add this function and replace line 901 (`ui.undo = [];`) with `rebaseUndo(T, b);`. The local `b` still holds the old base after setBase, because setBase puts a new object in pbase.

function rebaseUndo(T, b) {
  const cp = v => v === undefined ? v : JSON.parse(JSON.stringify(v));
  for (const s of ui.undo) {
    for (const k of PKEYS) if (k !== 'ficIds' && hv(T[k]) !== b.h['@' + k]) s[k] = cp(T[k]);
    for (const sid of b.sids) if (!T.stories[sid]) delete s.stories[sid];               // removed there
    for (const [sid, t] of Object.entries(T.stories)) {
      if (!b.sids.has(sid)) { s.stories[sid] = cp(t); continue; }                      // added there
      const ss = s.stories[sid]; if (!ss) continue;
      for (const k of SKEYS) if (hv(t[k]) !== b.h[sid + ':' + k]) ss[k] = cp(t[k]);    // changed there
    }
    s.ficIds = [...s.ficIds.filter(id => s.stories[id]), ...T.ficIds.filter(id => s.stories[id] && !s.ficIds.includes(id))];
    for (const st of Object.values(s.stories)) if (st.role === 'fanfic' && !s.ficIds.includes(st.id)) s.ficIds.push(st.id);
  }
}

The values are copied rather than shared with P because later edits change P's stories in place. I injected this into the page and re-ran the scenario. Tab B kept undo depth 1. Undo brought back "Fic one", and the stored project and tab A both still had the new analysis of

### C7 [medium] Every progress save now makes follower tabs rebuild the Scores/Sources tab and the hero tiles, every 1 to 2 s
@ index.html:2510
P: The fix makes touch() save a running job's progress at most every 1.2 s, and each save calls jobsChanged(), which broadcasts {t:'jobs'}. Each follower that receives it calls scheduleJobsUi(true). The 'big' path then runs renderHero(), which sets #tiles innerHTML with no keepFocus. On the Scores or Sources tab it also runs renderTab(), which replaces #tabBody innerHTML. Before the fix, followers only got these messages on status changes, because the progress debounce never fired while text streamed. Now they arrive throughout every streamed model call. The jobs panel is protected by its jobsSig check, but the tab body and the tiles are not.
 - real=true: FIX: In the follower's BroadcastChannel handler (index.html line 2460), ask for the big re-render only when something the hero or tab shows has changed (which jobs exist and their status), not on progress-only saves. renderJobsUi/updJobDyn still run on every message, so the progress text in the panel, the pill and the [data-jl] lines stays current.

const jobsShape = () => Q.jobs.map(j => [j.id, j.status, j.ord, j.kind, j.pid, j.sid, j.error, j.finished].join('|')).join('\n');
...
if (m.t === 'jobs') { Q.paused = lsGet('cbm:qpaused') === '1'; Q.conc = clamp(Number(lsGet('cbm:qconc')) || 1, 1, 3); const was = jobsShape(); await reloadJobs(); scheduleJobsUi(jobsShape() !== was); pump(); }
 - real=true: FIX: Send whether the change was a status change, and do the big re-render only for those.

Line 2202:
let jobsBcT = null, jobsBcBig = false; const jobsChanged = (big = true) => { jobsBcBig = jobsBcBig || big; clearTimeout(jobsBcT); jobsBcT = setTimeout(() => { const b = jobsBcBig; jobsBcBig = false; bcPost({ t: 'jobs', big: b }); }, 100); };

touch(), lines 2208-2209:
const go = b => { clearTimeout(saveTimers[j.id]); delete saveTimers[j.id]; saveJob(j).then(() => jobsChanged(b)); };
if (big) go(true); else if (!saveTimers[j.id]) saveTimers[j.id] = setTimeout(() => go(false), 1200);

Follower handler, line 2460: replace `scheduleJobsUi(true)` with `scheduleJobsUi(m.big !== false)`.

Every other `jobsChanged()` caller keeps the default `true`. Coalesced messages keep `big` if any of them had it, so status changes still refresh the tiles and tabs. Progress-only saves update just the jobs pill, the panel and the `data-jdyn`/`data-jl` text.

### C8 [medium] After a reload, a resumed Ollama job sizes its requests before /api/config arrives, so it uses num_ctx 16384 whatever is configured and drops its checkpoint
@ index.html:1148
P: engLimits('ollama') reads SRV.cfg.ollama.numCtx and falls back to 16384 when SRV.cfg is null. pump() holds back 'claude' jobs while aiState is 'checking', but it starts 'ollama' jobs right away (line 2265). start() fires probeServer(true) without awaiting it (line 3172); that request (GET /api/config?probe=1) waits for fresh server-side probes, including an Anthropic models.list call, up to 10 s. initQueue/lead() usually finish first (after initStore and listProjects, line 3180), so a job that resumes after a reload, or a queued job left by a closed tab, calls llmExtract or llmAlign while SRV.cfg is still null. The extract checkpoint key (hash|lim.part|deep, line 1316) and the align key/windows (which depend on lim.align) then differ from the ones saved, so llmExtract/llmAlign throw the checkpoint away, and the rest of the job runs with part sizes for the wrong context size.
 - real=true: FIX: Make sure the page has the server's settings before sizing a request. Add a helper next to engLimits (index.html ~1146):

  async function srvLimits(eng) { if (eng === 'ollama' && !SRV.cfg) await probeServer(false); return engLimits(eng); }

Then use it in index.html:1308 (`const lim = await srvLimits(ctx.eng); const text = story.text.trim();`) and in index.html:1422 (split out `const lim = await srvLimits(ctx.eng);` before the other declarations).

This works because `probeServer(false)` calls `/api/config` without `probe=1`, and the server answers that at once from state.cfg (server.mjs:961), which always holds numCtx. So the job does not wait for the Anthropic probe.

An alternative is to gate the queue the same way Claude jobs are gated. Set a flag when the first probe returns, `probeServer(true).then(on => { SRV.checked = true; pump(); ... })` at index.html:3172, and skip `isSrvEng(j.eng) && !SRV.checked` jobs in pump() at index.html:2265.
 - real=true: FIX: Make server-engine jobs wait for the first config probe before they size their requests.

1. In start(), keep the startup probe's promise. Replace line 3172's `probeServer(true).then(on => {...})` with:
   `SRV.first = probeServer(true); SRV.first.then(on => {...});`
   (Add `first: null` to the SRV object at line 1099.)
2. In runJob, at the top of the try (line 2289, before the jobAnalyse/jobCompare call), add:
   `if (isSrvEng(j.eng) && SRV.first) await SRV.first;`

Why this is enough:
- start() sets SRV.first synchronously, before initStore, so it exists before any pump() runs.
- probeServer has its own 25 s timeout and returns quickly in file:// mode or on claude.ai.
- A cancel during the wait still works: ctl is aborted, and llmJSON throws 'cancelled' on its first check.

An equivalent alternative: in pump(), skip ollama/api jobs until a flag set in the startup probe's .finally is true, and call pump() from that .finally.

### C9 [medium] Without navigator.locks (any non-secure origin) every tab leads, so the original hand-off bug still happens
@ index.html:2450
P: When navigator.locks is missing, initQueue calls lead() directly in every tab. Web Locks is limited to secure contexts, so this happens whenever the page is served over plain http on a host other than localhost. The server supports that setup (HOST=0.0.0.0 plus ALLOWED_HOSTS). Each tab then becomes a leader. lead() resets every job stored as 'running' to 'queued' and runs it again, even though another live tab is running it. Leaders also keep their own in-memory copies (reloadJobs only adds new ids) and write them back, which is exactly the stale-overwrite behaviour the fix was meant to remove.
 - real=true: FIX: Without Web Locks, don't share the job queue across tabs: each tab keeps its own in-memory queue, so no tab takes over or runs another tab's jobs. Change one line in initQueue (index.html:2436):

  try { Q.db = navigator.locks && navigator.locks.request ? store.idb || await withTimeout(idbOpen(), 5000) : null; await reloadJobs(); } finally { qLoaded(); }

Line 2449 can stay as it is: with Q.db null it goes to `else lead()`. lead() then skips the stored jobs, and touch/saveJob/reloadJobs/enqueue already handle a null Q.db. Project saves still merge across tabs through the projects store. I checked this by rewriting the served page with the change: with no locks, tab B no longer runs A's job (one /api/llm call), and Stop in A sticks. The cost is that queued jobs don't survive a reload on such origins.

Optional hardening for the rare case where navigator.locks.request rejects while IndexedDB works: use `.catch(() => { Q.db = null; Q.jobs = Q.jobs.filter(j => Q.unsaved.has(j.id)); lead(); })` instead of `.catch(lead)`, so lead() doesn't take over other tabs' 'running' jobs.

If the queue must persist on non-secure origins, the alternative is a heartbeat lease in localStorage for leader election (write, re-check, renew every few seconds, hand over when the lease expires). That is more code.
 - real=true: FIX: Smallest correct fix, in initQueue at index.html line 2436: when Web Locks is unavailable, don't share the stored queue between tabs, so each tab runs only its own jobs in memory. For example, after Q.db is opened:

  if (!(navigator.locks && navigator.locks.request)) Q.db = null;   // no safe way to elect a single leader: keep this tab's queue to itself

Every Q.db use already handles null: saveJob, dropJobs, touch and reloadJobs return early, and enqueue takes the leader path. The panel then correctly says "This queue lasts only while the page is open", and beforeunload warns about live jobs. Also change `.catch(lead)` on line 2449 to `.catch(() => { Q.db = null; lead(); })`, so a failed lock request doesn't make every tab a leader of the shared queue either.

If jobs must stay shared and resumable in that setup, the alternative is a localStorage lease ('cbm:qlead' = {tab, t}): the leader refreshes it every couple of seconds and clears it on pagehide, and other tabs call lead() only once the lease has expired. That is a larger change.

### C10 [low] Commands sent while the queue changes hands are silently dropped
@ index.html:2461
P: Followers send commands once over BroadcastChannel, and a tab only acts on them once Q.leader is true. Nothing retries them. A command sent after the old leader stops but before the new tab finishes lead()'s IndexedDB read is lost, and the sender's UI gives no sign. There is a related gap: lead() sets Q.leader = true and then resets 'running' jobs one at a time, awaiting saveJob between them. A cancel for a job still marked 'running' in that window finds no AbortController (line 2410) and does nothing, and the job is then reset to 'queued' and run.
 - real=true: FIX: Have the followers keep recent commands and let the new leader replay them, and reset stale 'running' jobs before any await.

1) Line 2461: replace the cmd branch with:
  else if (m.t === 'cmd') { if (Q.leader) jobCmd(m.op, m.id, m.arg); else { const now = Date.now(); Q.early = (Q.early || []).filter(c => now - c.at < 3000); Q.early.push({ op: m.op, id: m.id, arg: m.arg, at: now }); } }

2) In lead(), replace lines 2445-2446 with:
  Q.paused = lsGet('cbm:qpaused') === '1'; Q.conc = clamp(Number(lsGet('cbm:qconc')) || 1, 1, 3);   // pause/conc may have been sent while no tab led
  const stale = Q.jobs.filter(j => j.status === 'running'); for (const j of stale) { j.status = 'queued'; j.step = ''; }   // its tab closed mid-job: resume from the checkpoint
  Q.leader = true;
  for (const c of (Q.early || []).splice(0)) if (Date.now() - c.at < 3000 && c.op !== 'up' && c.op !== 'down') jobCmd(c.op, c.id, c.arg);   // commands sent while no tab led
  for (const j of stale) await saveJob(j);

Before Q.ready is set, jobCmd's pump() returns early. saveJob serializes the job when it is called, so a replayed cancel is the state that gets stored. The replayed ops are cancel, cancelwhere, remove, clear, now, retry (guarded by !jobLive), and pause/conc (absolute values). All are idempotent if the old leader had already applied them. up/down are relative, so they are skipped to avoid moving a job twice.
 - real=true: FIX: Two small changes in index.html.

(1) Close gap 2. In lead(), mark every stale running job as queued before the first await, then save them. Replace line 2446 with:
  const stale = Q.jobs.filter(j => j.status === 'running');
  for (const j of stale) { j.status = 'queued'; j.step = ''; }
  for (const j of stale) await saveJob(j);
Keep `Q.leader = true` where it is (before this). Setting it later would let a 'jobs' message's reloadJobs replace Q.jobs during the loop.

(2) Close gap 1. Every tab keeps the commands it heard while not leader for about 5 s, and the tab that takes over replays them in order. up/down are excluded because they are not idempotent: if the old leader already handled one, replaying it would move the job twice. cancel, cancelwhere, pause, conc, clear, remove, now and retry are no-ops or harmless when repeated.
  const lateCmds = [];
  // in bc.onmessage, replacing line 2461:
  else if (m.t === 'cmd') {
    if (Q.leader) jobCmd(m.op, m.id, m.arg);
    else if (m.op !== 'up' && m.op !== 'down') {
      const now = Date.now(); lateCmds.push({ m, at: now });
      while (lateCmds.length && now - lateCmds[0].at > 5000) lateCmds.shift();
    }
  }
  // in lead(), after the reset loop:
  Q.ready = true;
  for (const { m, at } of lateCmds.splice(0)) if (Date.now() - at < 5000) jobCmd(m.op, m.id, m.arg);
  jobsChanged(); scheduleJobsUi(true); pump();

### C11 [low] Reloads and leader hand-offs use up a job's transient-retry attempts
@ index.html:2286
P: runJob increments j.attempts on every start, including restarts from a checkpoint after lead() reset an interrupted job from 'running' to 'queued' (line 2446), which leaves attempts unchanged. The retry rule (line 2296: attempts <= 3, with waits of [30 s, 2 min, 5 min][attempts-1]) and the 'attempt N of 4' text count these interruptions as failed attempts.
 - real=true: FIX: Smallest fix: in lead() at line 2446, give back the attempt that the interrupted run used:

  for (const j of Q.jobs) if (j.status === 'running') { j.status = 'queued'; j.step = ''; j.attempts = Math.max(0, (j.attempts || 0) - 1); await saveJob(j); }

Alternative of the same size: count only transient failures, not starts. This also stops successful retries from using up the budget. Remove `j.attempts++` from line 2286, and on line 2296 change the check to `j.attempts < 3` and increment before computing the wait:

  else if (TRANSIENT.has(c) && j.attempts < 3 && !(...)) { j.attempts++; j.status = 'waiting'; j.retryAt = Date.now() + [30e3, 120e3, 300e3][j.attempts - 1]; ... }

The waits (30 s, 2 min, 5 min), the 'attempt N of 4' text at line 2472 and the fail-after-the-fourth-try limit all stay exactly as they are today when there are no interruptions.
 - real=true: FIX: At index.html line 2446, take back the attempt that the interrupted run used, so the restart in runJob counts it only once:

`for (const j of Q.jobs) if (j.status === 'running') { j.status = 'queued'; j.step = ''; j.attempts = Math.max(0, (j.attempts || 0) - 1); await saveJob(j); }`

This also works when the interrupted run was itself a transient retry. For example, attempts = 2 goes back to 1, and the restart brings it to 2 again, the same as if nothing had interrupted it.

### C12 [medium] Account-to-browser fallback mid-queue makes jobs for other account projects fail as 'removed' and throws away their model output
@ index.html:1037
P: saveNow's fallback for invalid_argument (existing behaviour) sets store.kind = 'browser' for the whole session. withProject's closed path (2338-2340) and getProject/loadProject (984-985) pick storage from the current store.kind. So a job for any project that is not open, and was read from the account, ends with idbUpdate finding no record there: {code:'gone'}. The job is not marked done, so fix 3's rule holds, but the message is wrong, the paid model call is wasted, and Retry fails the same way for the rest of the session. Results stored by the open path after the switch go to the browser copy. On the next visit initStore picks account mode again and never reads that copy, while the queue in IndexedDB lists those jobs as Done.
 - real=true: FIX: When the account is still connected (`store.col` is set), let closed-project reads and writes fall back to the account if this browser has no copy of the project. Two edits in index.html:

1) `loadProject` (lines 983-987):
```js
async function loadProject(id) {
  if (store.kind === 'browser') { const r = await idbGet(id); if (r) return hydrate(r); }
  return store.col ? loadAccount(id) : null;
}
```

2) The closed-project branch of `withProject` (lines 2338-2339):
```js
if (store.kind === 'browser' && (!store.col || await idbGet(pid))) { const u = await idbUpdate(pid, fn); r = u.r; savedList(u.out); }
else if (store.col) { const p = await loadAccount(pid); if (!p) throw { code: 'gone' }; r = fn(p); p.updated = nowIso(); await saveAccount(p); savedList(p); }
else throw { code: 'gone' };
```

Pure browser mode (no `store.col`) and normal account mode behave as before.

Verified: I injected this patch into the served page in the same Chromium test (`/tmp/claude-0/s/774633803909/scratchpad/wf/judge-acct-fallback-gone/t2fix.js fallback`, run with FIX=1). Z's job finished as done and the account copy of Z got its analysis (`an:true`).

Remaining limit: if this browser happens to hold an old copy of Z from earlier browser-mode use, that copy still takes precedence. A fuller fix would record which project ids actually fell back to the browser and route only those to IndexedDB, instead of switching `store.kind` for the whole session.
 - real=true: FIX: After the fallback, choose storage per project instead of from the session-wide store.kind:

1. Add a helper near store (index.html ~804):
`const kindFor = pid => store.kind === 'browser' && store.col && !(store.local && store.local.has(pid)) ? 'account' : store.kind;`

2. In saveNow, record each project that is now kept in the browser. In the fallback (1037), before `await idbSaveLive(p)`, add `(store.local = store.local || new Set()).add(p.id);`. In the browser branch (1031), add `if (store.local) store.local.add(p.id);` so projects created after the fallback also count as browser projects.

3. In loadProject (984-985), use `const k = kindFor(id);` and test `k === 'account'` / `k === 'browser'` instead of store.kind.

4. In withProject's closed path (2338-2340), use `const k = kindFor(pid);` and branch on k instead of store.kind.

With this, a job for a project that is not open and still lives in the account reads it with loadAccount and saves the result with saveAccount, while the project that fell back keeps using IndexedDB.

### C13 [low] Account closed path: save_failed can leave part of the result stored
@ index.html:2339
P: For a project that is not open in account mode, the result goes through saveAccount, which writes documents one after another and has no rollback. If a write fails partway, the job gets save_failed, but the documents written before the failure stay changed. For a re-analysis of the original, the stored original can end up with its new beats while some fanfics' comparisons are not marked stale. Those comparisons still point at the old event ids but show as current, which is wrong. Or everything except the project document is stored while the job says 'could not be saved' and no compare jobs are queued. The open path recovers, because P and the old store.sig make the next save write the rest. The closed path drops its copy, so nothing completes the write unless the user retries.
 - real=true: FIX: Write the original's story documents last among the stories, so a partial write can only leave comparisons flagged stale against the old beats (safe, the user is asked to compare again), never unflagged against new beats. The p_ document already comes after all stories. In accountDocs (index.html:821), change
`for (const s of Object.values(p.stories)) {`
to
`for (const s of Object.values(p.stories).sort((a, b) => (a.id === p.originalId) - (b.id === p.originalId))) {`
Array sort is stable, and sigOf/saveAccount look documents up by key, so nothing else depends on this order. This covers both the closed path and an open tab that closes before its next save. Optional, so the job is not reported as failed when everything but p_ was stored: on the closed account path (2339), catch a saveAccount error and set the job to 'waiting' with a short retryAt instead of 'failed', so the write is redone automatically.
 - real=true: FIX: Make every partial write safe by writing the original's story document after the fanfics' documents. Then a failure partway can only leave fanfics flagged stale (a safe state that also happens when a job fails). It can never leave a new analysis of the original stored next to comparisons that are not flagged stale. In accountDocs (index.html:822), change

  for (const s of Object.values(p.stories)) {

to

  for (const s of Object.values(p.stories).sort((a, b) => (a.id === p.originalId) - (b.id === p.originalId))) {

The `p_` document is already written last. A compare result and a fanfic re-analysis each change a single story document, so they need no change. A Retry of the failed job then completes the write as before.

### C14 [low] Open path: after save_failed the result stays in P, and a later unrelated save stores it while the job stays failed
@ index.html:2330
P: On the open path fn(P) runs and render() is called before the save result is known. When flushSave() returns false the job fails, but P keeps the result and nothing is rolled back. The next save from any user edit or any other job stores it. The job and the story line ('Last analysis failed: The result could not be saved') say the opposite of what is stored. For the original, the fanfics' al.stale flags get stored but no compare jobs were queued. Retry runs the model again for single-request texts.
 - real=true: FIX: In withProject's open-project branch (index.html:2330-2332), note which story fields fn changed. If the save fails, put back only those fields that still hold fn's value, then throw.

Do not restore the whole undo snapshot. A rebaseLive merge inside the failed idbSaveLive may already have taken in another tab's change, and a full restore would undo it. Replace:

        pushUndo(); const r = fn(P); queueSave(); render();
        if (!(await flushSave())) throw { code: 'save_failed', message: $('#status').textContent.replace(/^Save failed: /, '') };
        return r;

with:

        pushUndo(); const was = ui.undo[ui.undo.length - 1]; const r = fn(P);
        const did = []; for (const s of Object.values(P.stories)) { const o = was.stories[s.id]; if (o) for (const k of SKEYS) { const h = hv(s[k]); if (h !== hv(o[k])) did.push([s.id, k, h]); } }
        queueSave(); render();
        if (!(await flushSave())) {
          // not stored, so the job fails: take its change back out of the open project (a field changed again since is left alone)
          if (P && P.id === pid) { for (const [sid, k, h] of did) { const s = P.stories[sid]; if (s && hv(s[k]) === h) s[k] = structuredClone(was.stories[sid][k]); } if (ui.undo[ui.undo.length - 1] === was) ui.undo.pop(); render(); }
          throw { code: 'save_failed', message: $('#status').textContent.replace(/^Save failed: /, '') };
        }
        return r;

`was` is snapshot()'s deep copy, so the in-place `f.al.stale = true` shows u
 - real=true: FIX: In withProject's open path (index.html:2330-2331), keep a copy of P before fn runs. If the save fails, put back every story field fn changed that nothing has changed since, so a later save cannot store a result the job reports as not saved:

```js
pushUndo();
const before = hydrate(serialize(P));          // deep copy, since fn also changes objects in place (al.stale)
const r = fn(P);
const after = {}; for (const s of Object.values(P.stories)) for (const k of SKEYS) after[s.id + ':' + k] = hv(s[k]);
queueSave(); render();
if (!(await flushSave())) {
  if (P && P.id === pid) {                     // take the unsaved result back out of P; edits made since stay
    for (const s of Object.values(P.stories)) { const b = before.stories[s.id]; if (!b) continue;
      for (const k of SKEYS) { const h = hv(s[k]); if (h === after[s.id + ':' + k] && h !== hv(b[k])) s[k] = b[k]; } }
    render();
  }
  throw { code: 'save_failed', message: $('#status').textContent.replace(/^Save failed: /, '') };
}
return r;
```

A field is restored only if it still has the value fn gave it, so user edits and other tabs' merges made during the save stay.

One limit: in account mode, a saveAccount that fails part-way can already have written some docs. store.sig is not updated on failure, so the next save will not rewrite those reverted docs. That half-written case remains, but the fix does not make it worse.

### C15 [low] pushUndo runs before fn, so a job that throws 'gone' leaves an undo step that does nothing
@ index.html:2330
P: withProject's open path calls pushUndo() and then fn(P). When fn throws {code:'gone'} because the text was removed, nothing changes, but the snapshot stays on top of ui.undo. The next Undo shows the toast 'Undone' and changes nothing. The user has to press it again to undo their real last action.
 - real=true: FIX: Take the snapshot before fn runs, but push it only once fn has returned. At index.html:1070 make pushUndo take an optional snapshot:
  function pushUndo(s = snapshot()) { ui.undo.push(s); if (ui.undo.length > 20) ui.undo.shift(); }
and at index.html:2330 replace `pushUndo(); const r = fn(P); queueSave(); render();` with:
  const u = snapshot(); const r = fn(P); pushUndo(u); queueSave(); render();
Both fn callbacks (2359, 2398) throw 'gone' as their first statement, before they change anything, so skipping the push on a throw is correct.
 - real=true: FIX: In withProject (index.html line 2330), take the snapshot before fn runs and push it only if fn returns without throwing. Replace
  pushUndo(); const r = fn(P); queueSave(); render();
with
  const s = snapshot(); const r = fn(P); ui.undo.push(s); if (ui.undo.length > 20) ui.undo.shift(); queueSave(); render();
snapshot() makes a deep copy, so fn's changes do not affect it. This is better than popping in a catch, because pushUndo has already dropped the oldest entry when the stack holds 20.

### C16 [low] (Outside fix 4) A fanfic re-analysis skips its comparison because the original has a job, and nothing compares it if that job then fails or is cancelled
@ index.html:2384
P: Fix 4 does not cause this. It is the closest real case to 'a compare job blocked forever by a failed or cancelled original job'. jobAnalyse (fanfic branch) checks whether any live job exists on the original. If one does, it skips alignment with the note 'it will be compared when the original is done' and finishes. The comparison only happens if that original job later succeeds and runs the insertion at lines 2368-2377. If the original job fails, gives up after its transient retries, or is cancelled, no compare job is ever created. The fanfic keeps al = null, which line 2362 cleared.
 - real=true: FIX: At index.html line 2384, queue the compare job now instead of only promising it. Put it right after the original's live job. blockedBy keeps the compare waiting while that job is live. If the original succeeds, line 2372 sees that F already has a live job and does not add a second one; the compare then runs against the new beats. If the original fails or is cancelled, the compare is no longer blocked and runs against the old, still valid analysis. Replace line 2384 with:

  const ok = Q.jobs.filter(k => k !== j && jobLive(k) && k.pid === j.pid && k.sid === j.oid).pop();
  if (ok) {
    const r = addJob({ kind: 'compare', pid: j.pid, pname: j.pname, sid: j.sid, stitle: j.stitle, role: 'fanfic', oid: j.oid, eng: j.eng, model: j.model, deep: false, ord: ok.ord });
    if (!r.dup) { const live = Q.jobs.filter(k => jobLive(k) && k !== r.job); live.splice(live.indexOf(ok) + 1, 0, r.job); setOrder(live); touch(r.job, true); }
    j.note = 'it will be compared when the original is done'; return;
  }

This uses the same insert-and-setOrder pattern as line 2377. Using the last live job on the original (`.pop()`) means the compare waits for all of them.
 - real=true: FIX: In jobAnalyse (index.html line 2384), queue the comparison behind the original job instead of only writing the note:

```js
const oj = Q.jobs.find(k => k !== j && jobLive(k) && k.pid === j.pid && k.sid === j.oid);
if (oj) {
  const r = addJob({ kind: 'compare', pid: j.pid, pname: j.pname, sid: j.sid, stitle: j.stitle, role: 'fanfic', oid: j.oid, eng: j.eng, model: j.model, deep: false, ord: oj.ord });
  if (!r.dup) { const live = Q.jobs.filter(k => jobLive(k) && k !== r.job); live.splice(live.indexOf(oj) + 1, 0, r.job); setOrder(live); touch(r.job, true); }
  j.note = 'it will be compared when the original is done'; return;
}
```

Why this works:
- blockedBy (2212) makes a compare job wait while the original's job is running or ordered before it, so the comparison still runs after the original.
- If the original succeeds, its loop at 2372 sees that F already has a live job and does not add a duplicate. alignJob reads the new beats when it runs.
- If the original fails or is cancelled, the compare job is no longer blocked and runs against the original's previous analysis.
- alignJob's analyzedAt check still marks the result stale if anything changed in the meantime.

### C17 [medium] After Retry, resume or a backoff wait, analyzedAt is the job's first start time, so a fresh analysis is flagged as out of date or as failed
@ index.html:2360
P: jobAnalyse stores t.analyzedAt = j.started. runJob sets j.started only once (`j.started = j.started || nowIso()`, line 2286), and the 'retry' op (line 2413), resuming after a reload or hand-off (line 2446) and the 30 s / 2 min / 5 min waits all leave it unchanged. Each new run reads the story text again in getProject (and the checkpoint is keyed by a hash of the text), but the stored timestamp is from the first run, which may be minutes or days earlier. Two checks compare against analyzedAt and both get it wrong: tabSources (line 2141) shows 'The text was edited after the last analysis' whenever textEdited > analyzedAt, and lastFailed(..., since = analyzedAt) (line 2482) can surface an older failure. The 'analysed <date>' label is wrong, and elapsed() also counts from the first start, so a 6 s run that was idle in between reads 'Done in 2 h …'.
 - real=true: FIX: In `jobAnalyse`, take the timestamp at the moment the text is read, not when the job first started. There is no `await` between `getProject` returning and `src` capturing the text, so this time matches the text that gets analysed:

```js
const p0 = await getProject(j.pid); const s0 = p0 && p0.stories[j.sid];
if (!s0) throw { code: 'gone' };
const src = { title: s0.title, text: s0.text }; const readAt = nowIso();
...
t.an = an; ...; t.analyzedAt = readAt;   // was: j.started
```

This covers Retry, backoff waits and resume after a reload or hand-off. Edits made during the run still show the warning correctly, because `textEdited > readAt`. `lastFailed` then uses the time of the run that succeeded.

Optional: to also fix the "Done in 2 h" display, add `started: null` to the `Object.assign` in the retry op at L2413.
 - real=true: FIX: In jobAnalyse, take the timestamp in the current run, just before the text is read, and store that instead of j.started:

  if (j.phase !== 'align') {
    const readAt = nowIso();
    const p0 = await getProject(j.pid); ...
    ... t.analyzedAt = readAt; ...

The time is taken before getProject, as j.started is on a first run, so an edit made while the job runs is still flagged. Resumes in the 'align' phase skip this branch, and their extract result is already stored, so they are unaffected.

Optional, for the "Done in" figure: also set j.started = nowIso() in the 'retry' op's Object.assign.

### C18 [low] On Node 20/22, a pipelined /api/llm request is not aborted when its connection drops, so it holds a slot and runs the model to completion
@ server.mjs:404
P: openStream (lines 404-405) notices a disconnect in two ways: the res 'close' listener, and a one-time check of req.socket.destroyed / res.destroyed when the stream opens. With HTTP/1.1 pipelining, the second request's ServerResponse waits in Node's state.outgoing and is not attached to the socket yet. When the socket closes, Node 22.23.5 (and Node 20, which has the same _http_server code) emits 'close' only on the response attached to the socket (onServerResponseClose). It does not emit it on the queued one. req 'close' does not help either: in Node 22 it fires as soon as the body has been read. If the connection drops after openStream has run for the queued request, nothing ever aborts its AbortController. It waits in the semaphore, gets the slot once the first request is aborted, calls Ollama or the Claude API and streams to a response nobody will read until generation finishes. Node 24.22.3 does emit 'close' on the queued response, so there the same request is cancelled while still in the semaphore queue.
 - real=true: FIX: In openStream (server.mjs:404), also abort on the socket's 'close', and remove that listener when the stream ends. Otherwise listeners pile up on keep-alive sockets.

  const gone = () => { if (!finished) ac.abort(); };
  res.on('close', gone);
  req.socket.on('close', gone); // a pipelined response not yet attached to the socket gets no 'close' of its own

and in end():
  end: () => {
    finished = true;
    req.socket.off('close', gone);
    clearInterval(ping);
    ...
 - real=true: FIX: In openStream (server.mjs), also listen for 'close' on the socket, and remove that listener when the response ends so keep-alive sockets do not pile up listeners:

```js
  const gone = () => { if (!finished) ac.abort(); };
  res.on('close', gone);
  req.socket.on('close', gone); // a pipelined response may not be attached to the socket yet, so res 'close' may never fire
  if (req.socket.destroyed || res.destroyed) ac.abort();
  ...
    end: () => {
      finished = true;
      req.socket.off('close', gone);
      clearInterval(ping);
      ...
```

I tested this on a scratch copy with the same reproduction. pipe-2 never reaches Ollama. The fetch sent at 1.0 s starts at once (no queued message) and runs normally.

### C19 [low] 'Last comparison failed' stays on a fanfic after a newer comparison succeeds
@ index.html:2198
P: storyJobText shows lastFailed(pid, sid, s.analyzedAt): the latest failed job for the story that finished after the story's analysis time. A successful comparison does not change the fanfic's analyzedAt, and a 'Compare again' (or a compare added by the original's re-analysis) is a new job. So the old failed compare job still counts, and the red error line stays under a fanfic whose comparison is now fresh. It goes away only on 'Clear finished' or a re-analysis of the fanfic. The same happens when a fanfic's analyse job fails in its compare step (phase 'align'): analyzedAt is that job's start, so 'Last analysis failed' stays after a later successful 'Compare again'.
 - real=true: FIX: Change lastFailed (index.html line 2198) so a failure stops counting once a later job for the same story has succeeded. A later done job of the same kind clears it. A later done compare also clears an analyse failure that happened in its compare step (phase 'align'):

function lastFailed(pid, sid, since) { let r = null; for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'failed' && (!since || String(j.finished) > since) && !Q.jobs.some(k => k.pid === pid && k.sid === sid && k.status === 'done' && k.finished > j.finished && (k.kind === j.kind || (k.kind === 'compare' && j.phase === 'align')))) r = j; return r; }

I checked this in node. A failed compare followed by a done compare no longer shows the line. An align-phase analyse failure followed by a done compare no longer shows it. A compare that fails after an earlier success still shows the line.
 - real=true: FIX: In index.html line 2198, ignore a failure that a later successful comparison of the same story has replaced. Keep failures from the first phase of an analysis (phase !== 'align'): a later comparison does not undo those.

function lastFailed(pid, sid, since) {
  let ok = '', r = null;
  for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'done' && j.kind === 'compare' && String(j.finished) > ok) ok = String(j.finished);
  for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'failed' && (!since || String(j.finished) > since) && ((j.kind === 'analyse' && j.phase !== 'align') || String(j.finished) > ok)) r = j;
  return r;
}

A successful analysis already sets a newer analyzedAt, which hides older failures, so only successful compare jobs need tracking here.

### C20 [low] Permanent provider errors such as HTTP 402 billing arrive as stream 'api_error' with no status, so the page retries them for about 7.5 minutes
@ index.html:1206
P: runJob means not to retry 4xx api_errors: !(c === 'api_error' && e.status && e.status < 500) (line 2296). The status is only set when the local server answers with a non-200 response. handleLlm in server.mjs always answers 200 and reports model failures as an NDJSON line { type: 'error', code, message } without a status, and serverLLM turns that line into { code, message }, so e.status is never set for model errors and every stream 'api_error' counts as transient (the page's TRANSIENT set includes 'api_error'). The server maps several permanent failures to api_error: an HTTP 402 billing error (PaymentRequiredError) from the Claude API (server.mjs line 520), other unmapped 4xx errors such as 422 (line 521), Ollama 4xx statuses other than 400/401/403/404/429 (line 610), and errors Ollama reports mid-stream (line 699).
 - real=true: FIX: Carry the provider's HTTP status through the stream so the page's existing 4xx exemption works.

In server.mjs:
- Give LlmError an optional status: `constructor(code, message, status) { super(message); this.code = code; if (status) this.status = status; }`.
- In anthropicError: return `new LlmError('api_error', ..., 402)` for PaymentRequiredError (line 520), and pass `status` for the generic APIError case (line 521).
- In ollamaHttpError line 610: `new LlmError('api_error', ..., status)`.
- In handleLlm line 847: `out.send({ type: 'error', code: err.code, message: err.message, ...(err.status ? { status: err.status } : {}) })`.

In index.html line 1206: `throw { code: m.code || 'api_error', message: m.message || '', status: Number(m.status) || undefined };`

Runjob line 2296 then marks 402, 422 and other 4xx api_error results as failed at once, while 5xx and status-less errors (connection drops, mid-stream errors) are still retried.

A simpler server-only alternative: map PaymentRequiredError and other 4xx APIErrors to a non-transient code such as 'bad_request' or a new 'billing' code that errMsg handles.
 - real=true: FIX: Pass the upstream HTTP status through the stream so the guard that already exists in `runJob` works:

1. server.mjs:263: `class LlmError extends Error { constructor(code, message, status) { super(message); this.code = code; if (status) this.status = status; } }`
2. server.mjs:520: `new LlmError('api_error', ..., 402)`
3. server.mjs:521: `new LlmError('api_error', ..., status)`
4. server.mjs:610: `new LlmError('api_error', ..., status)`
5. server.mjs:847: `out.send({ type: 'error', code: err.code, message: err.message, status: err.status })`
6. index.html:1206: `else if (m.type === 'error') throw { code: m.code || 'api_error', message: m.message || '', status: Number(m.status) || 0 };`

Also keep 408 and 409 retryable, since the SDK treats them as retryable. In index.html:2296, change the guard to `!(c === 'api_error' && e.status && e.status < 500 && e.status !== 408 && e.status !== 409)`.

With this change, 5xx errors and Ollama's mid-stream errors (no status) are still retried, while 402, 422 and other 4xx errors fail at once.

### C21 [low] enqueue reads the story before an await and the project after it, so a project switch files the job under the wrong project
@ index.html:2232
P: enqueue reads s = P.stories[sid] and then awaits flushSave(). After that it builds the job from the current P: pid: P.id, pname: P.name, oid: P.originalId, with the old sid and s.title. If the user opens another project during the save, the job is filed under the new project with a story id that does not exist there. The job fails with 'The project or text was removed.' and the analysis the user asked for is never queued.
 - real=true: FIX: In enqueue (index.html), keep the project object read before the await and use it, not `P`, afterwards. The job is then filed under the project the user asked about, even if it is no longer open; withProject already handles projects that are not open.

2232: `const p0 = P, s = p0.stories[sid]; if (!s) return null;`
2242: `... j.kind === kind && j.pid === p0.id && j.sid === sid ...`
2245: `const { job, dup } = addJob({ kind, pid: p0.id, pname: p0.name, sid, stitle: s.title, role: s.role, oid: p0.originalId, eng, model, deep });`

Verified with the race test: the job goes to project A and finishes. A separate, smaller issue remains: once `P` changes, the queueall loop at 3043 still skips the old project's remaining texts without a message. To fix that too, let enqueue take the project id from the caller instead of reading `P` again on each pass.
 - real=true: FIX: In enqueue (index.html:2232), capture the project before the await and use the captured copy afterwards:
  const p = P; const s = P.stories[sid]; if (!s) return null;
then at 2242 use `j.pid === p.id` and at 2245 use `addJob({ kind, pid: p.id, pname: p.name, sid, stitle: s.title, role: s.role, oid: p.originalId, eng, model, deep })`.

Also stop the loop at 3043 once the user has switched project:
  let n = 0; const p0 = P; for (const x of list) if (P === p0 && await enqueue(...)) n++;

I tested both changes together. All runs filed every job under its own project, and the Example was no longer saved as a new project.

### C22 [high] The page drops the server's 'context overflow' warning, so Ollama analyses of text that did not fit are saved without notice
@ index.html:1205
P: serverLLM keeps the whole done line but only reads text, usage and model from it (lines 1205, 1221-1223). server.mjs:734 adds `warning` to the done line when prompt_eval_count reaches 98% or more of num_ctx, which means Ollama dropped the start of the prompt to make it fit. Nothing in index.html reads `warning` (grep finds no use). engLimits (1150-1151) sizes Ollama requests at 3.2 characters per token, so this warning is the only safety net when that estimate is wrong.
 - real=true: FIX: Pass the warning from serverLLM to the job and show it when the job finishes. The result line and toast already display `j.note`, so attaching the warning there is enough.

1. In `jobCtx` (index.html ~2279), add a hook:
`warn: w => { if (typeof w === 'string' && w) { j.warn = w; touch(j, false); } },`

2. In `serverLLM`, after `ctx.usage(done.usage);` (1221), add:
`if (done.warning && ctx.warn) ctx.warn(String(done.warning));`

3. In `runJob`, after the job succeeds (just before the toast at 2292), add:
`if (j.warn) j.note = (j.note ? j.note + '; ' : '') + 'check the result: ' + j.warn;`
Then call the toast with `err = !!j.warn` so it stays up longer.

Also reset it at start: add `j.warn = '';` next to `j.error = null` in `runJob` (2286). The note is saved with the job and broadcast, and the done line (2474) shows it in every tab.

Optional: keep the warning in `ctx.cp` so it survives a resume between parts.
 - real=true: FIX: In index.html, serverLLM, right after `ctx.usage(done.usage); if (done.model) ctx.started(done.model);` and before `return done.text;`, add:

  if (done.warning) throw { code: 'truncated', message: done.warning };

'truncated' is not in TRANSIENT, so the job fails instead of saving a map built from a cut prompt. errMsg already shows a num_ctx hint for 'truncated' on Ollama. Optional follow-up: on this error, llmExtract and the align path could retry with smaller parts (for example halve lim.part). An extra hardening step is a lower characters-per-token figure in engLimits when the text is mostly CJK.

### C23 [medium] An empty or unusable reply for one part or one compare window is saved as finished and leaves a silent gap
@ index.html:1324
P: Single-request extraction throws 'empty' when no events come back. In the multi-part path, though, cleanAn on a reply such as {} or {"events":[]} gives an empty analysis that is stored in cp.parts[i] and checkpointed. The final 'empty' check only fails when every part is empty. llmAlign has the same problem: cp.done[k] = r || {} (line 1443) accepts a window whose beats array is empty or whose ids do not parse ("Fic 3", "3", "e3"). cleanAl then fills every missing fic beat with rel 'new', sim 0 and every canon beat with omitted, and stores the result as a normal comparison. cleanAl also keeps the first answer for each fic id without checking the window range, so an out-of-range id in window 0 overrides the window that actually lists that event.
 - real=true: FIX: **Extraction (line 1324).** Do not store an empty reply for a part that has real text. Ask once more, then fail:
```js
let an;
for (let t = 0; t < 2; t++) {
  an = cleanAn(await llmJSON(extractPrompt(story.title, parts[i], { i, n, a, b, per }, ctx.deep), ctx, SCH.extract), { a, b });
  if (an.events.length || parts[i].trim().length < 1500) break;   // a tiny or non-story part may really have no events
  ctx.sub('No beats came back for this part; asking again…');
}
if (!an.events.length && parts[i].trim().length >= 1500) throw { code: 'empty' };
cp.parts[i] = an;
```
Throwing leaves the part out of cp.parts, so retrying the job asks again for that part only.

**Compare windows (lines 1442-1446).** Keep only beats whose id falls inside the window, and do not checkpoint a window that has none.
```js
const inWin = k => b => { const m = /^F(\d+)$/i.exec(String(b && b.fic || '').trim()); return !!m && +m[1] > wins[k][0] && +m[1] <= wins[k][1]; };
```
- After the llmJSON call: if `!A(r && r.beats).some(inWin(k))`, ask once more. If it is still empty, throw `{ code: 'invalid_json' }` (or a new code) before `cp.done[k]` is set.
- When joining: `raw = { ...cp.done[0], beats: cp.done.flatMap((r, k) => A(r && r.beats).filter(inWin(k))) };`. A stray id from one window then cannot override the window that actually lists that event.
 - real=true: FIX: 1. In llmExtract (index.html:1324), check the part before storing it:
```js
const an = cleanAn(await llmJSON(extractPrompt(...), ctx, SCH.extract), { a, b });
if (!an.events.length) throw { code: 'empty', message: `No beats came back for part ${i + 1} of ${n}.` };
cp.parts[i] = an;
```
The earlier parts stay checkpointed, so Retry starts again at this part.

2. In llmAlign (index.html:1442-1443), keep only beats inside this window's range and require at least one:
```js
const [s, e] = wins[k];
const obj = r && typeof r === 'object' && !Array.isArray(r) ? r : {};
const beats = A(obj.beats).filter(b => { const m = /^F(\d+)$/i.exec(String(b && b.fic || '').trim()); return m && +m[1] > s && +m[1] <= e; });
if (!beats.length) throw { code: 'empty', message: `No beat matches came back for part ${k + 1} of ${wins.length}.` };
cp.done[k] = { ...obj, beats };
```
This stops an empty or unparseable window from being checkpointed as done. It also stops a window from overriding another window's events through first-wins in cleanAl.

### C24 [low] The compare checkpoint key holds only the number of windows, not where they start and end, so a resumed job can skip fic events
@ index.html:1436
P: key = hashStr(full) + '|' + wins.length. The window bounds come from lim.align, which for Ollama depends on num_ctx. cp.done[k] is indexed by window number. After a resume where the bounds moved but the count stayed the same, finished windows are reused with their old ranges and the remaining windows use the new ranges. Fic events that fall between the two are never sent; cleanAl fills them with rel 'new' and sim 0. Overlapping events are kept from the first answer.
 - real=true: FIX: On index.html line 1436, put the window bounds in the key. The windows are contiguous from 0 to nF, so their end points identify them:

    const key = hashStr(full) + '|' + wins.map(w => w[1]).join(',');

A checkpoint is then reused only when every window has the same bounds. If the bounds change, the compare starts over. Checkpoints already saved under the old key format are simply discarded. A coarser alternative, mirroring the extract key, is `hashStr(full) + '|' + lim.align + '|' + wins.length`.
 - real=true: FIX: At index.html:1436, put the window bounds in the key instead of the window count:

const key = hashStr(full) + '|' + wins.map(w => w[1]).join(',');

Every window starts where the previous one ended, so the list of end indices fixes every bound. If the bounds change, the checkpoint is discarded and every window is requested again; if they do not, the finished windows are still reused. Checkpoints saved with the old key format stop matching once, and those jobs restart their comparison from the first window.

### C25 [low] Long stories can merge to more than 14 characters, and beats then point at characters that were dropped (also in main)
@ index.html:1342
P: The part merge assigns ids c1..cN to every distinct name it sees across parts, but out.chars keeps only chars.slice(0, 14). Events keep chars and drivers that point at c15 and later. The UI shows raw ids ('c15') as character tags (charName falls back to the id). The full listing used in compare prompts writes 'undefined <why>' for those drivers (evListLine, line 1370). cleanAl can never map those characters.
 - real=true: FIX: In llmExtract, right after `const out = {...}` at line 1342, drop references to characters that were not kept:

const keep = new Set(out.chars.map(c => c.id));
events.forEach(e => { e.chars = e.chars.filter(c => keep.has(c)); e.drivers = e.drivers.filter(d => keep.has(d.c)); });

Optional improvement: keep the most important 14 instead of the first 14. Count how often each id appears in events (chars plus drivers) and sort `chars` by that count before slicing. This is safe for cleanAl, because it maps OCn/FCn by list position and then reads `.id`, so ids do not need to stay in sequence.
 - real=true: FIX: In llmExtract, after building `chars` and `events` (just before line 1342), keep 14 characters and drop references to the rest. Keeping the most-referenced characters is better than keeping the first-seen ones:

const refs = {}; events.forEach(e => { e.chars.forEach(c => refs[c] = (refs[c] || 0) + 1); e.drivers.forEach(d => refs[d.c] = (refs[d.c] || 0) + 1); });
const keep = chars.length > 14 ? chars.slice().sort((x, y) => (refs[y.id] || 0) - (refs[x.id] || 0)).slice(0, 14) : chars;
const ok = new Set(keep.map(c => c.id));
events.forEach(e => { e.chars = e.chars.filter(c => ok.has(c)); e.drivers = e.drivers.filter(d => ok.has(d.c)); });

Then use `chars: chars.filter(c => ok.has(c.id))` on line 1342, which keeps first-appearance order. Ids do not need to be contiguous, because cleanAl and listing address characters by index into an.chars. For a one-line fix instead: keep chars.slice(0, 14) and filter e.chars and e.drivers against the kept ids.

### C26 [low] If the consolidation reply lists no valid beat ids, every major beat is demoted (also in main)
@ index.html:1364
P: maj = new Set(syn.major). Weights are rewritten whenever maj.size > 0, even if none of its entries matches an event id. Every former major beat becomes 'minor' and nothing replaces it.
 - real=true: FIX: In index.html at lines 1363-1364, lowercase the ids, keep only ids that exist, and change weights only if at least one matched:

const ids = new Set(out.events.map(e => e.id));
const maj = new Set(A(syn.major).map(x => S(x, 10).toLowerCase()).filter(x => ids.has(x)));
if (maj.size) out.events.forEach(e => e.weight = maj.has(e.id) ? 'major' : e.weight === 'major' ? 'minor' : e.weight);

With this change, "E5" matches 'e5'. If the model returns only titles or other invalid entries, the set is empty and the per-part weights stay as they were.
 - real=true: FIX: At index.html line 1363, normalise each entry and keep only ids that exist, so a reply with no valid ids leaves the original weights alone:
  const ids = new Set(out.events.map(e => e.id));
  const maj = new Set(A(syn.major).map(x => { const m = /^e?(\d+)$/i.exec(S(x, 10)); return m ? 'e' + Number(m[1]) : ''; }).filter(id => ids.has(id)));
  if (maj.size) out.events.forEach(...); // line 1364 unchanged

### C27 [medium] HTML report shrinks the zoomed-in map to an unreadable strip
@ index.html:2985
P: exportSvg() (line 2931) now draws the map at the current zoom, so its width grows with zoom: plotW = (1280 - L - R) * zoom. buildHtml() puts that SVG in a <figure> whose CSS is `figure svg{max-width:100%;height:auto}` (in the template returned near line 2999). The browser therefore scales the whole map down to the page width. Before this change the export was always about 1280 px wide, so the report map showed at about 86% scale.
 - real=true: FIX: In buildHtml (index.html:2985 and 3002), stop the report from shrinking a zoomed map to the page width. Let it keep its natural size and scroll inside the figure, which already has `overflow-x:auto`. For print, keep shrink-to-fit, because a scrolling box is clipped on paper.

Change line 2985 to `const md = buildMd(); const { svg, W } = exportSvg();`

In the template's style string on line 3002, replace `figure svg{max-width:100%;height:auto}` with `figure svg{display:block;max-width:${W > 1280 ? 'none' : '100%'};height:auto}` and extend the print rule to `@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}`.

With this change, the unzoomed 1280 px map still fits the page at 0.86 scale as before, and zoomed-in maps show at 100% with a horizontal scrollbar instead of becoming an unreadable strip.
 - real=true: FIX: In `buildHtml()` (index.html:2985), keep wide maps at full size inside the figure, which already has `overflow-x:auto`, so they scroll instead of shrinking. Still fit them to the page when printing.

1. Change `const { svg } = exportSvg();` to `const { svg, W } = exportSvg();`.
2. In the `<style>` of the template at line 3002, replace `figure svg{max-width:100%;height:auto}` with
`figure svg{max-width:${W > 1280 ? 'none' : '100%'};height:auto}`.
3. In the same template, add `figure svg{max-width:100%}` inside the existing `@media print{...}` block.

A print will still be small at high zoom. If that matters, a second option is to give `mapSVG` an optional zoom argument and have `buildHtml` draw its map at zoom 1. The PNG and SVG exports would keep the current zoom.

### C28 [medium] Pressing + / - / 0 while a beat on the map has focus sends focus to <body>
@ index.html:3145
P: The document keydown handler (lines 3145-3152) runs zoomStep()/zoomTo() even when focus is on a map station (an SVG <g tabindex=0>). zoomTo calls drawMap, which replaces #mapWrap.innerHTML, so the focused element is removed. Nothing puts focus back: keepFocus() only knows data-jact/data-act elements, and only the Enter/Space handler at line 3054 restores focus on a [data-k] element. Zooming also anchors on the middle of the view, not on the focused beat.
 - real=true: FIX: There are two small edits. Both were tested on a scratch copy: focus stays on c|e10 through 300->400% and back down to 100%, the beat stays in view, and there are no page errors.

(1) In zoomTo (index.html ~line 1962), remember the focused station before drawMap and focus its replacement afterwards. This also covers Ctrl+wheel and pinch while a station has focus:
```js
  const fk = wrap.contains(document.activeElement) && document.activeElement.dataset ? document.activeElement.dataset.k : null;
  drawMap();
  const g2 = ui.mapGeo; if (g && g2) { wrap.scrollLeft = g2.L + frac * g2.plotW - vx; updHeads(); }
  if (fk) { const n = $(`#mapWrap .st[data-k="${CSS.escape(fk)}"]`); if (n) n.focus(); }
```
The `.st[data-k]` selector also matches the hidden-beat tick (tabindex -1, still focusable by script) when zooming out hides the beat.

(2) In the document keydown handler (lines 3149-3150), anchor the zoom on the focused beat:
```js
  const fa = document.activeElement.closest && document.activeElement.closest('#mapWrap [data-k]'), fr = fa && fa.getBoundingClientRect(), fx = fr ? fr.left + fr.width / 2 : undefined;
  if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomStep(1, fx); }
  else if (e.key === '-' || e.key === '_') { e.preventDefault(); zoomStep(-1, fx); }
```
 - real=true: FIX: Put focus back on the same beat in drawMap, so every redraw keeps it (key zoom, wheel, resize). In drawMap, just before the `wrap.innerHTML = ...` at line 1940, add:
  const fa = document.activeElement; const fk = fa && wrap.contains(fa) && fa.dataset ? fa.dataset.k : null;
Right after that line, add:
  if (fk) { const n = wrap.querySelector(`[data-k="${CSS.escape(fk)}"]`); if (n) n.focus({ preventScroll: true }); }
(SVG elements have dataset. If the beat becomes a notch with tabindex -1 after zooming out, focus() still works on it from script.)

Optional, so the zoom keeps the focused beat in view: in the keydown handler at 3149-3150, pass the station's centre as the anchor:
  const fs = document.activeElement && document.activeElement.closest && document.activeElement.closest('#mapWrap [data-k]'); const ax = fs ? (r => r.left + r.width / 2)(fs.getBoundingClientRect()) : undefined;
Then call zoomStep(1, ax) and zoomStep(-1, ax).

### C29 [medium] Pinned lane-name panel hides the beat that has keyboard focus
@ index.html:212
P: When the map is scrolled, .mapheads.on shows an opaque SVG about L-6 = 172 px wide over the left edge of the map (lines 212-214, updHeads at 1946). Nothing such as scroll-padding-left on #mapWrap, or a focus handler, keeps focused stations clear of it. A station under the panel is still inside the scroll area, so the browser does not scroll it into view on focus. It gets focus while staying hidden. revealSel accounts for L, but it only runs on activation, not on focus.
 - real=true: FIX: In drawMap, right after `ui.mapGeo = m.geo;` (index.html around line 1942), add:

  wrap.style.scrollPaddingLeft = (m.geo.L + 8) + 'px';

This tells the browser to keep focused stations clear of the pinned panel when it scrolls them into view. Using L means it is right for both widths (178 wide, 104 narrow). It does not change revealSel or zoomTo, because those set the scroll position directly.

When scrollLeft is 0 it does no harm, since the plot always starts at x >= L.

If stations that are only partly covered must also be moved fully clear, also add this listener:

  mapWrap.addEventListener('focusin', e => { const g = e.target.closest && e.target.closest('.st'); if (!g || !ui.mapGeo || mapWrap.scrollLeft <= 4) return; const r = g.getBoundingClientRect(), w = mapWrap.getBoundingClientRect(), lim = w.left + ui.mapGeo.L + 8; if (r.left < lim) mapWrap.scrollLeft -= lim - r.left; });
 - real=true: FIX: In drawMap (index.html:1942), right after `ui.mapGeo = m.geo;`, add `wrap.style.scrollPaddingLeft = m.geo.L + 'px';`.

L is already the width of the lane-name column and the left edge of the plot (`x0 = L`, line 1789), and the panel is L-6 px wide. Browsers apply scroll-padding when they scroll a focused element into view, so a focused station under the panel now gets scrolled out from under it. The setting does not change the explicit scrollTo/scrollLeft calls in zoomTo and revealSel. At scrollLeft 0 every station already sits at x >= L, so it causes no extra scrolling there.

I checked this with a patched copy in /tmp/claude-0/s/774633803909/scratchpad/wf/focus-panel/t3.js:
- In the same Shift+Tab sweeps, no focused station stays under the panel apart from about 3 px of the transparent hit circle on c|d2.
- Forward Tab into c|d3 now scrolls the map to scrollLeft 636, with the station at x 664.
- At zoom 100% nothing scrolls.

The other option is a focusin listener on #mapWrap that runs the same left-edge check revealSel uses.

### C30 [medium] A beat added or edited below the current zoom level is selected but not visible, and the whole map dims
@ index.html:2721
P: saveBeat sets ui.sel to the new or edited beat and calls render(), but never calls revealSel(). If the beat's weight is below thrOf(ui.zoom), mapSVG draws it only as an unhighlighted tick (line 1839, a 2.3 px dot with no selection ring). Because the selection is not auto (dimOK), every visible canon station drops to opacity .55 and every fic station to .3 (lines 1843 and 1883). So the map shows no selection at all while the detail strip shows the new beat. zoomTo has the same effect: if you zoom out with a beat selected, that beat becomes a tick and the whole map stays dimmed.
 - real=true: FIX: In saveBeat (index.html line 2721), call revealSel after render:
  ui.sel = { t: P.stories[sid].role === 'original' ? 'c' : 'f', fid: sid, id: newId }; render(); revealSel();
revealSel raises ui.zoom to the beat's tier when needed, redraws the map and scrolls the station into view.

Optional, for the zoom-out route: in mapSVG (line 1805), dim only while the selected beat is drawn as a full station:
  const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr);
That stops the whole map from dimming when the selected beat is hidden by zooming out.
