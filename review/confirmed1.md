
### C0 [high/medium] Account mode: a save still running when a merge lands writes the copy it took before the merge, undoing the other tab's change
file /home/user/fanfic_beats/index.html:831  sources fix:merge
PROBLEM: saveAccount builds all document bodies once at the start (accountDocs(p)) and then awaits each set() in turn. The project document p_ comes last and is written on every save, because `updated` always changes. syncLive/externalProjectChange is not chained behind saveChain, so rebaseLive can merge another tab's change into P while this save is running. rebaseLive replaces fields (P.ficIds = ids, ps.an = t.an) instead of editing them in place, so the bodies already built still point at the old values. The save then writes p_ with the old ficIds/name/hidden, and any s_X document this tab changed with X's old an/al, on top of what the other tab just stored.
SCENARIO: Tested with a mocked window.claude db shared by two tabs, with document writes in tab B taking 2.5 s each (t_acct.js). 1) B renames the original story; its save starts writing s_<orig>. 2) A adds fanfic G and stores a job-style result on fanfic F (withProject). 3) B merges both straight away (B shows G and the new result). 4) B's save finishes by writing p_ with ficIds [F]: G is gone from the stored ficIds. Its s_G document is still there but orphaned, so a fresh tab shows only 'Tam Rows Out'. If B had also edited F, the same path writes F's old an/al over A's job result. A then merges B's save and loses the change in its own view as well. Nothing repairs it unless B happens to save again. The same mechanism can also bring back a fanfic that A deleted: B rewrites s_F with no text chunks.
  VOTE real=true sev=high: The bug is real. I traced it in the code and reproduced it, running a copy of the reporter's t_acct.js against my own server on port 9500. Output: stored p_ ficIds after B's save were [F] without G, s_G was still stored, and a fresh tab C listed only 'Tam Rows Out'. The copy is at /tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-save-race/t_acct.js.

How it happens, step by step:
1. B edits the project. queueSave sets `P.updated = nowIso()` (line 1014), so the p_ document changes on every save. flushSave chains `saveNow(p)` onto saveChain (line 1024).
2. saveNow, account branch (line 1030): `const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);`. Nothing is merged at save time.
3. saveAccount (lines 831-832) builds every body once: `const docs = accountDocs(p)`. It then runs `await store.col.doc(k).set(body)` one document at a time. p_ is built last at line 826 as `{ ... name: p.name, ficIds: p.ficIds, hidden: p.hidden || [] }`. That stores a reference to the current ficIds array. The story bodies (storyBody, line 806) hold references to the current an/al objects and copies of title and the other string fields.
4. While those writes are pending, A saves and broadcasts. B's bc handler calls externalProjectChange, which runs `await lockProject(pid, syncLive)` (line 2456). That lock is pLocks, which is separate from saveChain (lines 1011, 2318), so syncLive runs during B's save.
5. syncLive calls loadAccount (line 945). loadAccount resets `store.sig[pid]` (line 848). syncLive then calls rebaseLive(cur), which assigns new values instead of editing in place:
   - line 883: `P[k] = T[k]`
   - line 889: `ps[k] = t[k]` (this gives F the new al object)
   - line 887: `P.stories[sid] = t` (this adds G)
   - line 895: `P.ficIds = ids` (a new array [F,G])
   - line 897: `setBase(T)`
   B now shows G and A's result, as the reporter saw.
6. B's loop continues with the bodies it built in step 3. p_ is written with the old [F] array. If B had also changed F, s_F is written with F's old al. Line 834 then sets `store.sig[pid] = next` from those stale bodies.
7. Back in saveNow, `setBase(rec)` (line 1030) resets pbase to the copy taken before the merge.

Result: the stored p_ drops G. Its s_G document is still stored, but hydrate (line 815) filters G out of ficIds, so a fresh tab does not list it.

Step 7 causes a second, lasting loss, which the same run confirmed. B's base for F.al is now the old value, while P holds R1. When A stores R2, B's rebaseLive sees `hv(o.al) !== bh` and treats R1 as B's own edit, so it ignores R2 (output: 'B shows R1'). When B later edits F's title, s_F is written with R1 over R2 (output: 'stored F.al.marker R1 | A shows R1').

Conditions: account mode only. Browser mode uses the atomic idbSaveLive. B's save must span several document writes while A's save and broadcast arrive and B's loadAccount finishes. That window is realistic: the leader tab writes job results while the user edits in another tab, and re-analysing the original changes every fanfic's s_ document.
  FIX: Keep a merge counter. If a merge changed the open project while an account save was running, do not reset the base to the copy taken before the merge, and save again so the merged state is written.

1. Line 869: `let pbase = null;` becomes `let pbase = null; let mergeN = 0;`
2. Line 898, in rebaseLive: `if (changed) {` becomes `if (changed) { mergeN++;`
3. Line 1030, in saveNow: `if (store.kind === 'account') { const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec); }` becomes:
`if (store.kind === 'account') { const n = mergeN, rec = serialize(p); await saveAccount(p); if (p === P) { if (n === mergeN) setBase(rec); else queueSave(); } }`

How this works: the base stays as the stored copy that rebaseLive set. The save queued next writes P's merged ficIds, an and al over the stale documents, because store.sig still holds the stale signatures from line 834. A's later results are then merged normally.

Checked: I applied this patch through page interception, without editing the repo (/tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-save-race/t_fix.js). Stored p_ ends as [F,G], a fresh tab lists both fanfics, B takes A's R2, and R2 stays stored after B edits F's title.

What the fix does not cover: account writes are still last-writer-wins with no transaction. Stored p_ lacks G until the queued save runs, about 0.6 s plus the write time. The fix only makes sure the stale write is followed by a correct one.
  VOTE real=true sev=high: The bug is real. I reproduced it, and I found nothing in the code that prevents it.

Code path in /home/user/fanfic_beats/index.html:
- Line 1030: `saveNow`'s account branch takes `rec = serialize(p)`, then `await saveAccount(p)`, then `setBase(rec)`. It never re-reads what is stored and never checks whether P changed while it was saving.
- Line 831: `saveAccount` builds every body once (`accountDocs(p)`, l.819-828) and then awaits each `set()` in turn.
- Line 827: the project body holds references to the live values (`ficIds: p.ficIds`, `hidden: p.hidden`), and `storyBody` (l.808) holds references to `an`/`al`. `p_` comes last and is always written because `updated` changes on every save.
- Lines 2454-2456: `externalProjectChange` runs `lockProject(pid, syncLive)`. That chain is `pLocks`, not `saveChain`. A user-edit save (`queueSave`, then `flushSave`, then `saveChain`) is not under `pLocks`, so a sync can run in the middle of it.
- Lines 941-949: `syncLive` has no guard for a save in progress. It only skips on a rev match in browser mode, and account mode has no rev.
- Lines 880-898: `rebaseLive` replaces values (`P.ficIds = ids` at l.890, `ps[k] = t[k]` at l.886, `P[k] = T[k]` at l.883). The bodies already built keep the old values, so the remaining `set()` calls write the copy taken before the merge.
- Line 1030 also matters after the save: `setBase(rec)` resets the base to the pre-merge copy.

The browser path is not affected: `idbSaveLive` reads, merges and writes in one transaction.

Reproduction (/tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-save/t.js): a shared mocked `window.claude` db, with tab B's first `set` held open on purpose.
1. B renames the original story. Its save calls `set(s_orig)` and waits there.
2. A stores a result on fanfic F (marker R1) through `withProject`, then adds fanfic G. The stored `p_` now has G.
3. B merges straight away: B's view shows G and R1.
4. B's write is released. B then calls `set(p_)` with `ficIds [F]`, and the stored `p_` loses G. `s_G` is still stored but orphaned, and a fresh tab shows only "Tam Rows Out".
5. Variant where B also renamed F in the same save: B rewrites `s_F` without R1. The stored marker is undefined, A's view reverts to undefined after it merges B's save, and a fresh tab shows no result. Only B still holds R1 in memory, with no save queued. Closing B loses the result.

One small correction to the report: the lost G in `ficIds` would also be rewritten by A's next save, because A's `store.sig`, set by `loadAccount`, differs from A's `P`. But A's view of F reverts too, so the job result is restored only if B saves again.
  FIX: In `syncLive` (index.html line 948), in account mode, queue a save after any merge that changed P. That rewrites the merged state once the in-flight save has finished (`saveChain` runs saves in order), and the diff against the stale `store.sig` rewrites `p_` and the changed `s_*` documents, deleting any document whose story the merge removed:

  const rb = rebaseLive(cur);
  if (rb && rb.changed) { render(); if (store.kind === 'account') queueSave(); }

I checked this by patching the page as served in my test (t_fix.js in the same folder); I did not edit the repository. Both variants then end with G in the stored `ficIds`, R1 kept, a fresh tab showing both fanfics, and B's base containing G. It also settles: the other tab merges, saves once more, and the next merge finds nothing changed.

The stale copy is still stored for about 600 ms plus the write time. If that window is unacceptable, use this instead in `saveNow`'s account branch: count the merges that change P (a counter bumped in `rebaseLive` when `changed`), and repeat `rec = serialize(p); await saveAccount(p)` until no merge landed during the pass. Call `setBase(rec)` only after a pass that no merge interrupted.

### C1 [high/medium] Account mode: setBase(rec) after the awaited save resets pbase to a pre-merge snapshot, so later job results are ignored and then overwritten
file /home/user/fanfic_beats/index.html:1030  sources fix:merge
PROBLEM: saveNow's account branch takes rec = serialize(p) before `await saveAccount(p)` and calls setBase(rec) only afterwards. If rebaseLive ran during that await (a broadcast or a job step), setBase(rec) throws away the base it set and puts back the values from before the merge. P now holds the merged values but pbase says the old ones, so those fields look as if this tab changed them. Every later remote change to them is discarded as a conflict that this tab wins. loadAccount has also reset store.sig to the stored copy, so this tab's next save writes its stale value back. There is a second trigger with a single tab: rec shares the an/al objects with P, so a beat edit made in place during a slow save makes the base claim a value that was never stored. A job step's syncLive before the next save then reverts that edit.
SCENARIO: Same mock run (t_acct.js). After B's slow save finishes, A stores a second result on F (al marker R2). Storage has R2 and A shows R2, but B keeps showing R1 because it treats R1 as its own change. B then changes only F's title. Its save writes s_F with al R1, storage goes back to R1, and A merges that and shows R1 as well. A's second job result is lost everywhere. A realistic example: re-analysing an already compared fanfic in tab A (the analysis result, then the comparison result) while the user edits anything in tab B.
  VOTE real=true sev=high: The bug is real. I traced it through the code and reproduced it with a mocked window.claude db shared by two Playwright tabs, then confirmed that the fix below removes it.

Code path, tab B with the project open in account mode:
1. B makes an edit. queueSave runs flushSave, which chains saveNow on saveChain (index.html:1024). That chain is separate from pLocks.
2. saveNow, line 1030: `const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);`. serialize/storyBody (806) copies `an: s.an, al: s.al` by reference, so rec holds F.al = R0 and still points at P's objects.
3. While saveAccount is waiting on doc writes (831-834), tab A's withProject stores R1 on F and broadcasts. B's handler calls externalProjectChange, which runs `lockProject(pid, syncLive)` (2456). Nothing makes this wait for saveChain. syncLive calls loadAccount, which sets `store.sig[pid] = sigOf(stored)` (848), then calls rebaseLive. At 889, O.al equals the base and T.al (R1) does not, so `ps[k] = t[k]` puts R1 into P. At 897, setBase(T) moves the base to R1.
4. saveAccount finishes. It sets `store.sig[p.id] = next` (834) from pre-merge hashes, then saveNow runs setBase(rec) (1030). The base for F:al goes back to hv(R0) while P holds R1, so F.al now looks like B's own unsaved change.
5. A stores R2 and broadcasts. In B's rebaseLive, hv(O.al = R1) differs from the base (R0), so the stored R2 is skipped as a conflict B wins. setBase(T) then records R2 as the base, while P keeps R1.
6. B makes any later save, even an unrelated one. loadAccount reset store.sig to the stored R2, so B's s_F doc (R1) differs from it and saveAccount writes s_F with R1. A then syncs: its P and base are both R2 and T is R1, so A takes R1. R2 is lost in every tab.

Reproduction: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-acct-setbase/t.js. B's writes take 1.5 s each and reads are fast.
- Unfixed: during the save B shows R1 with base equal to P. After the save the base no longer matches P. After R2, storage has R2 and A shows R2, but B shows R1. After B renames only the project, storage is R1 and A shows R1. So any later edit in B is enough to cause the loss, not only an edit to F.
- With the fix patched in (`node t.js fix`): R2 survives in storage, in A and in B.

The second trigger is also real. Edits change an/al in place (mutate/saveBeat, 2709-2721), and rec shares those objects. An edit made during a slow save is therefore recorded in the base even if it was never stored. If a syncLive (withProject/getProject at 2311/2328, or a broadcast) runs before the edit's own save, rebaseLive reverts the edit and clears undo.

How likely: account mode only. The merge has to land inside another save in the same tab, and the poisoned field has to change again before that tab saves on its own. When the tab does save first, it heals. So it depends on timing, but when it happens a model result is lost silently.
  FIX: In saveNow (index.html:1030), take a deep snapshot before the await. Only adopt it as the base if no merge reset pbase while the save was running:

if (store.kind === 'account') { const b0 = pbase, rec = JSON.parse(JSON.stringify(serialize(p))); await saveAccount(p); if (p === P && pbase === b0) setBase(rec); }

How each part works:
- Every setBase creates a new pbase object, so `pbase === b0` is true only when no rebaseLive ran during the await. If one did, the base it set from the stored copy stays.
- The deep copy stops edits made in place during the save from leaking into the base.

Verified with t.js fix: R2 is kept in storage, A and B.

Optional hardening, not required for this bug: at saveAccount:834, docs that were not written keep their pre-merge hash and overwrite the sig that loadAccount refreshed. One way to fix it is to replace `next[k] = h` for unwritten docs with the current `(store.sig[p.id]||{})[k]` value. That stops a tab from rewriting stale copies of documents it never changed.
  VOTE real=true sev=high: I found no guard against this, and I reproduced both triggers in Chromium.

The code path:
- index.html:1030, the account branch of saveNow, runs `const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);`. The only check is `p === P`. rebaseLive edits P in place (line 891 `ps[k] = t[k]`, line 884 `P[k] = T[k]`), so P is still the same object after a merge and the check passes.
- syncLive (lines 941-949) is not ordered with saves. Saves go through saveChain (lines 1011-1025). syncLive is reached from externalProjectChange (line 2456, inside `lockProject`), getProject (line 2311) and withProject (line 2328). lockProject is a separate per-project chain and never waits on saveChain. So a load can finish and rebaseLive can run while `await saveAccount(p)` is still writing documents one at a time (lines 830-834).
- rebaseLive ends with `setBase({ ...T })` (line 897), so the base then matches storage. When the save finishes, `setBase(rec)` puts back the values from before the merge. Each merged field then has P = merged value and base = old value, so it looks like this tab's own edit.
- loadAccount (line 848) has meanwhile set store.sig[pid] to the stored copy. On a later merge, rebaseLive treats the remote value as a conflict this tab wins (line 891 requires `hv(o[k]) === bh`). The next saveAccount then finds the doc differs from store.sig and writes the stale value back.
- The second trigger: storyBody/serialize (lines 803-808) copy `an` and `al` by reference. setBase(rec) hashes them only after the await, so an in-place beat edit made during the save (saveBeat at line 2709, via mutate) ends up in the base even though the save may have written the value from before the edit.

Reproduction (account mode with a mocked window.claude db; files in /tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-setbase/):
- Two tabs, t_acct.js and t_nofix2.js: after B's slow save, storage and A hold R2 but B shows R1. After any later save in B, storage goes back to R1 and A merges R1 too, so A's second job result is lost in every tab.
- t_fix.js, the same run with the fix below: B shows R2 and storage keeps R2.
- One tab, t_inplace.js. Steps: rename (save S1 is slow), edit a beat in place during S1, then a sync whose read was answered after S1 finished. Unfixed: the beat edit disappears from the page, and the next unrelated save removes it from storage. Fixed: the edit is kept.

Limits: it needs a load to finish while a save is in progress, which is realistic given per-document network round trips. It only affects account mode; idbSaveLive merges and saves in one transaction. A separate, inherent problem also showed up in the same run: in account mode, B's slow save wrote p_ with stale ficIds over A's change. The current setBase(rec) happens to repair that one; the fix below repairs it too through the queued re-save.
  FIX: In /home/user/fanfic_beats/index.html:
1. Line 869: `let pbase = null, pgen = 0;`
2. In rebaseLive (around line 898), count only merges that changed something: `if (changed) { pgen++; const s = ui.sel; ...`
3. Line 1030, take the base from a snapshot made before the await, and do not overwrite a merge that happened during the save:
`if (store.kind === 'account') { const g = pgen, rec = JSON.parse(JSON.stringify(serialize(p))); await saveAccount(p); if (p === P) { if (g === pgen) setBase(rec); else queueSave(); } }`
The deep copy fixes the in-place an/al case. The pgen check keeps the base that rebaseLive set. queueSave() writes this tab's edits and the merged values once more, which also repairs a doc that the in-flight save overwrote with stale contents. I tested this change against both scenarios and it fixes them.

### C2 [high/medium] Account mode: another tab's save can overwrite a stored job result, and the job still says Done
file index.html:1030  sources fix:savefirst
PROBLEM: Fix 3 makes sure the result is written before the job is marked done. In account mode, though, saveNow writes with saveAccount and never reads what is stored first, unlike the browser path, where idbSaveLive reads, merges and writes in one transaction. saveAccount (line 832) writes every whole document whose hash differs from this tab's store.sig. A story document holds title, author, an, al and analyzedAt together. So if tab B changes any field of a story whose analysis tab A has just stored, and B has not synced yet, B writes that story's document back with its old an/al. A then syncs and takes the stored values, so A loses the result too.
SCENARIO: Tested with a fake window.claude that keeps per-document storage in localStorage (/tmp/claude-0/s/774633803909/scratchpad/wf/fix3-save/t2.js, fakeclaude.js). Tabs A (leader) and B both have project X open. A analyses fanfic 'Ivy' with the claude engine. In B the user renames Ivy just as A writes the result. B's 600 ms debounced save fires before B's sync finishes (the sync needs listProjects and then loadAccount, two storage round trips). End state in storage: an=null, analyzedAt=null, al present (a comparison with no analysis). A shows the same. B still shows an=true in memory, so the two tabs disagree. The job is 'done' with the note 'one of the texts was re-analysed meanwhile'. The result was lost on 2 of 2 runs. With a tab that missed the broadcast (the same stale-tab case t10 passes in browser mode), renaming the fanfic in B wipes A's stored an and al every time.
  VOTE real=true sev=high: The bug is real, and I reproduced it on my own ports, 9520-9522.

How it happens, in index.html:
1. In account mode, saveNow (line 1030) runs `const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);`. It never reads what is stored first. In browser mode, idbSaveLive (lines 906-922) reads the stored copy and calls rebaseLive when the rev differs, then writes, all in one transaction. The account branch has no rev and no read.
2. saveAccount (lines 831-832) compares each document's hash with this tab's own `store.sig[p.id]`, which was set by this tab's last loadAccount (line 848) or saveAccount (line 834). It writes every document whose hash differs. accountDocs (line 823) puts the whole storyBody (title, author, engine, model, analyzedAt, textEdited, an, al) into one `s_<sid>` document. So renaming Ivy in tab B changes that document's hash, and B writes the entire document back with the an, al and analyzedAt it last knew.
3. Tab A, the queue leader, stores its result through withProject: syncLive, then fn(P), then flushSave, then saveAccount (lines 2328-2331). It then broadcasts through savedList (line 1046). B takes A's result in only through externalProjectChange (lines 2454-2456): first `await listProjects()`, then `lockProject(pid, syncLive)`, then loadAccount, which are separate storage round trips. B's debounced save (queueSave line 1018, then flushSave, then saveNow) does not wait for that sync. A tab that never gets the broadcast never syncs at all: the only sync triggers are the broadcast and withProject, with no polling or focus sync. That covers another browser or device using the same account storage, since BroadcastChannel does not reach it.
4. Once B's stale story document is stored and A syncs (line 945, then rebaseLive line 889), A has not changed an or al since its base (`hv(o[k]) === bh`) while the stored value differs. So A copies B's stale values into P (`ps[k] = t[k]`). A loses the result too.
5. The job already finished as done (line 2291), because withProject resolved once the first write succeeded.

Reproduced with the reporter's fake window.claude (copied to /tmp/claude-0/s/774633803909/scratchpad/wf/judge-acct-overwrite/t2.js):
- Stale-tab mode: before B's rename, the stored Ivy had an=true, al=true and a timestamp. After B's rename save it had an=false, al=false, analyzedAt=null, and A then showed an=false.
- Race mode, with the broadcast intact and 250 ms storage latency, 2 of 2 runs: the stored Ivy ended with an=false, al=true, at=null, which is a comparison with no analysis. A showed an=false while B showed an=true. The job was 'done' with the note 'one of the texts was re-analysed meanwhile'.

The result is lost silently while the job shows Done, and the two tabs disagree, so this counts as high under the rubric. The trigger is narrow, though: account mode, plus an edit to the same story in another tab within the round-trip window, or from a tab or device that misses the broadcast. In that second case the loss happens every time.
  FIX: In saveNow's account branch (index.html line 1030), merge the stored copy into the open project before writing:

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
  VOTE real=true sev=medium: The bug is real. I found no guard against it, and I reproduced it with my own servers on ports 9520, 9521 and 9522.

Code path (index.html):
- In account mode, saveNow at line 1030 is `const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);`. Nothing reads storage before writing. The browser path, idbSaveLive at lines 906-922, reads, rebases and writes in one IDB transaction, keyed on rev.
- saveAccount (lines 830-835) compares each document's hash against store.sig[pid], which is this tab's last read or write. Any document that differs gets written whole. A story document (accountDocs, lines 819-828, built from storyBody at line 806) holds title, author, an, al, analyzedAt, engine, model and textEdited together. So when tab B changes any field of a story, it rewrites that story's an/al with whatever B last loaded.
- User edits go through mutate (lines 1076-1081), then queueSave (600 ms debounce), then flushSave and saveNow. Nothing syncs on that path.
- Tab B takes in tab A's result only after A has finished saving. A's savedList (line 1046) posts the broadcast. B then runs externalProjectChange (lines 2454-2457), which does listProjects and then lockProject(syncLive) and loadAccount: two storage round trips before rebaseLive runs.
- syncLive (line 947) has no rev check in account mode. Its rebaseLive then treats B's stale write as "the other tab changed an" and copies an=null into A's P (line 889). If A's own compare step then runs alignJob (lines 2397-2401), it sees analyzedAt changed, marks the comparison stale and writes al without an. The job still finishes as done.

Guards I looked for and did not find:
- No lock between the two chains: saves run on saveChain, syncs on pLocks.
- No visibility or focus sync. Line 3130 only flushes.
- No rev or conditional write in the account store.
- withProject's syncLive (line 2328) only protects the leader's own read before fn runs. It does nothing about B's later write.

Reproduced with copies of the reporter's script: /tmp/claude-0/s/774633803909/scratchpad/wf/verify-acct-save/t2.js, using fakeclaude.js (per-document storage in localStorage, 250 ms latency in race mode).
- Stale mode (B misses the broadcast): stored Ivy goes from an=true,al=true to an=false,al=false after B renames it. A's view loses the result too.
- Race mode, 2 of 2 runs (B listening, rename made while A's save is under way): stored an=false, al=true, analyzedAt=null. B's memory still has an=true, A's has an=false. The job is done with the note 're-analysed meanwhile'.

Why medium rather than high: the consequence is a silent loss of a paid LLM result. But in one browser it needs an edit to the same story (title, author, beats, a match) whose debounced save lands in a window of roughly a second around the job's save. The fully stale variant needs a tab that never gets the broadcast, in practice a second device on the same account. Main already had that cross-device behaviour, since its account save was the same with no merge at all.
  FIX: In saveNow's account branch (index.html line 1030), read the stored project and rebase onto it before writing the open project, the way idbSaveLive does:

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

### C3 [medium/medium] Account mode: syncLive has no version, so a load read before this tab's own save landed reverts the user's saved edit
file /home/user/fanfic_beats/index.html:947  sources fix:merge
PROBLEM: In browser storage, syncLive skips the merge when rev is unchanged, and IndexedDB transaction order makes that safe. In account mode it always runs rebaseLive(loadAccount(pid)), which treats the loaded copy as newer than pbase. loadAccount reads the whole project, text chunks included, so its response is slow. If a job step's syncLive (getProject or withProject) starts the read and the user's small save completes and calls setBase(rec) before the response arrives, the pre-save snapshot differs from the new base on exactly the fields the user just saved. rebaseLive then copies the old values into P, sets store.sig to the stale state and clears undo. If the user edits the same document again before another sync repairs it, the old value is written back.
SCENARIO: Tested with one tab (t_acct_stale.js), where the mock's query response takes 2 s and reflects the state when it was issued. T.syncLive() runs, as each job step does. The user renames the original story and the save completes: storage and screen show the new title. When the read returns, the screen shows the old title again and undo is empty. The user then sets the story's author, and storage ends up with the old title. The original title stays and the rename is lost. How likely this is in real use depends on the real backend: a read must be able to reflect state from before a write that finished before the read's response arrived.
  VOTE real=true sev=medium: The bug is real. I traced it in /home/user/fanfic_beats/index.html and reproduced it in Chromium. The unfixed page gave exactly the reported result: the saved title went back to the old one, undo was emptied, and after the author edit storage held the old title. With the fix below the rename survives.

Path, step by step:
1. A job step calls getProject (line 2311: `await syncLive()`), which is not under any lock, or withProject (line 2328), whose lock (lockProject) does not cover the user's own saves. A message from another tab also starts a sync, through externalProjectChange at line 2456. syncLive records `const p0 = P, pid = P.id` (943) and starts `await loadAccount(pid)` (945). loadAccount fetches every document of the project, text chunks included: `store.col.where('pid','==',pid).get()` (837).
2. While that read is out, the user renames the story. mutate -> queueSave -> 600 ms later flushSave -> saveNow (1030): `const rec = serialize(p); await saveAccount(p); if (p === P) setBase(rec);`. saveAccount writes only the changed s_<sid> document and sets `store.sig[p.id] = next` (834). setBase now holds the hash of the new title (874-877).
3. The read comes back with the copy from before the save. loadAccount sets `store.sig[pid] = sigOf(h)` (848), so the signature cache is now stale too. In syncLive, line 946 passes: P is still p0 and pbase.pid === pid. Line 947 checks the version only in browser storage (`if (store.kind === 'browser' && (cur.rev || 0) === pbase.rev) return;`), so account mode goes straight to rebaseLive(cur) (948).
4. In rebaseLive, line 889 reads `if (hv(o[k]) === bh && hv(t[k]) !== bh) { ps[k] = t[k]; ...}`. Here o.title (the new title) equals the base (the new title), and t.title (the old title) does not. So P gets the old title back and changed = true. Line 897 `setBase({ ...T, rev })` makes the stale copy the new base, and line 901 `ui.undo = []` empties undo. render() then shows the old title.
5. The user next edits the same story, for example its author. saveAccount builds the s_<sid> document from P, which now has the old title and the new author. Its hash differs from the stale signature, so the whole document is written (832) and storage gets the old title back. The rename is lost.

Reproduction: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-acct-stale-sync/t.js, a copy of the reporter's test on port 9530. The mocked query takes a snapshot when it is issued and answers 2 s later. Unfixed output: "save done: stored Grey Rock (renamed) | shown Grey Rock (renamed)", then "after the read returned: stored Grey Rock (renamed) | shown Grey Rock | undo 0", then "after editing the author: stored title Grey Rock".

Realism: a read sent before a write may legitimately reflect the state before that write even when its answer arrives after the write's confirmation. Any store that handles requests in parallel can do this, and the bulky read with text chunks makes it more likely. Browser storage is safe because transaction order and the rev check protect it.

Same root cause, other triggers:
- Two overlapping syncLive calls (a job's getProject and a message from another tab) that return out of order. The older one reverts what the newer one brought in.
- A stale read landing during a job's save, which can revert the job's an/al results in P.

Limits:
- If another sync runs before the next edit to that document, it repairs P (the base is old, P is old, storage is new, so the new value is taken).
- It needs a timing race, hence medium.

Separately, the account save not merging other tabs' changes (seen in t_acct.js) is a different issue. The fix below neither causes nor fixes it: t_acct.js gives the same output before and after the fix.
  FIX: In syncLive (index.html, around lines 943-948), stop using a read in account mode if the base was set while it was out, and read again. Every save and every merge calls setBase, which assigns a new pbase object, so a change in pbase's identity detects it:

  const p0 = P, pid = P.id, b0 = pbase;
  ...
  if (store.kind === 'browser' && (cur.rev || 0) === pbase.rev) return;
  if (store.kind === 'account' && pbase !== b0) return syncLive();   // a save or another read set the base while this read was out: the copy may be older

Also recommended: keep a stale read from overwriting the signature cache. A stale cache can make saveAccount skip a write when the user sets a field back to its old value before the next read. Make saveAccount end with `store.sig[p.id] = next; store.wn = (store.wn || 0) + 1;`. In loadAccount, record `const wn = store.wn;` before the query, and change line 848 to `if (store.wn === wn) store.sig[pid] = sigOf(h);`.

I tested both changes in the served page only; the repository file was not touched. The reproduction then shows "after the read returned: shown Grey Rock (renamed)" and "after editing the author: stored title Grey Rock (renamed) author W. Someone". The account-mode test t_acct.js gives the same output as before the change. The retry ends because saves are debounced, and each completed read sets the base only once.
  VOTE real=true sev=medium: I found no guard that prevents this. In /home/user/fanfic_beats/index.html, syncLive (941-950) only has an ordering check for browser storage, at line 947 (`store.kind === 'browser' && rev === pbase.rev`). In account mode it always calls rebaseLive(loadAccount(pid)). rebaseLive (880-904) copies any field where P still matches pbase but the loaded copy does not (line 889). It then calls setBase(stale) (897) and clears undo (901). saveNow's account branch (1030) calls setBase(rec) as soon as saveAccount finishes. The user's debounced save (queueSave/flushSave, 1012-1026) does not go through lockProject. So nothing stops a save from finishing while getProject's syncLive (2311), withProject's syncLive (2328, inside lockProject but not ordered with saves) or externalProjectChange (2456) is still waiting on loadAccount. When a read that started before the save returns after setBase, the pre-save values look like another tab's change and get written into P. loadAccount (848) also sets store.sig to the stale snapshot, so the next saveAccount writes the old values back for any document that changes.

I reproduced it with a mocked window.claude store whose queries return the data as it was when they were issued. The reporter's one-tab test gave the reported result: the rename was saved, then the screen reverted when the read returned, undo was empty, and editing the author stored the old title. A worse path needs no second edit. The read takes 800 ms and writes take 40 ms. withProject applies a job result (f.al) while the user renames that fanfic. The rename is saved, then the stale sync reverts it in P, and the job's save at 2330-2331 writes the fanfic document with the old title. The rename is lost in storage. Scripts: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-acct-sync-norev/t.js and t2.js.

This only happens if the real claude.ai storage can deliver a read's response after a later write from the same tab has finished, and its API makes no ordering promise. Separate requests over postMessage or HTTP can finish out of order, and a full-project query with 60 KB text chunks is much slower than a small set(). So the case is plausible, but it depends on timing and the backend. That is why I rate it medium.
  FIX: Count account saves and read again when one finished while syncLive was reading. The read may predate that save, and reading again also replaces store.sig, which loadAccount set from the stale read.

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

### C4 [medium/high] A project deleted in another tab is brought back by any save from a tab that still has it open
file /home/user/fanfic_beats/index.html:914  sources fix:merge
PROBLEM: deleteProject posts no broadcast, so other tabs keep the project open and keep it in their project lists. syncLive returns without doing anything when the stored record is missing (`if (!cur ...) return`). idbSaveLive treats a missing record as a new project and writes this tab's full copy with rev 1, even though pbase shows the project existed (pbase.pid === p.id, rev > 0). The leader's withProject for the open project takes the same path, so a job that finishes after the delete also restores it. This is the original bug again (a stale copy written over another tab's change), and here the change was the deletion.
SCENARIO: Tested (t_del.js). Tab A and tab B both have 'Delete me' open. B deletes it: the record is gone and B's list shows only 'Keep me'. A, which was not told, renames it. The record is back with rev 1, and B's list shows 'Delete me (edited in A)' again. In account mode the same steps (A toggles a lane) recreate only the p_ document. A fresh tab then opens 'Acct test' with 0 stories and an originalId that points at nothing, an empty broken project (t_acct_del.js).
  VOTE real=true sev=medium: The bug is real. I reproduced it in browser mode with Playwright: my own server on port 9540, script at /tmp/claude-0/s/774633803909/scratchpad/wf/del-verify/t.js. I traced account mode by reading the code.

Code path (index.html):
1. Tab B deletes. deleteProject (2881-2890) runs `jobCmd('cancelwhere', ...)`, then `await removeProject(id)` (2887). That calls `idbDel(id)`, or in account mode deletes every doc with that pid. It then filters its own projList and opens another project. It never calls bcPost, so tab A hears nothing. A broadcast alone would not be enough: externalProjectChange (2454-2457) would refresh A's list and call syncLive, and syncLive does nothing when the record is missing (line 948: `if (!cur || P !== p0 || !pbase || pbase.pid !== pid) return;`). Tab A keeps P open with `pbase = { pid, rev: N>0 }`.
2. Tab A edits the project (rename, lane toggle, or anything else that calls mutate). That runs queueSave, then flushSave, then saveNow (1028-1031), then idbSaveLive(P) (906-921):
   `const cur = g.result;` gives undefined.
   `if (cur && p === P && pbase ...) rb = rebaseLive(cur);` is skipped.
   `out = serialize(p); out.rev = ((cur && cur.rev) || 0) + 1; os.put(out);` writes A's full copy with rev 1.
   pbase showed the record existed (rev > 0), but nothing checks it.
3. savedList (1045-1050) then sends `bcPost({t:'project', pid})`. In tab B, externalProjectChange calls listProjects, and the deleted project shows up again.

Observed output: after the delete, the record was gone and B's list was ['Keep me'] while A still had 'Delete me' open. After A renamed it, the store held `{"name":"Delete me (edited in A)","rev":1,"n":4}` and B's list was ['Delete me (edited in A)', 'Keep me'].

Account mode: saveAccount (830-835) writes only the docs whose hash differs from `store.sig[p.id]`. A loaded the project earlier, so its sig still lists every doc (removeProject clears store.sig only in tab B). A rename or lane toggle changes only the hash of `p_<id>`, so only that doc is written back. loadAccount (836-849) later finds the meta with no story or text docs. hydrate (814-818) then empties ficIds, and originalId points at a story that does not exist. The result is an empty, broken project that cannot be repaired from the UI: 'addfic' returns early when `!orig()` (3036).

One part of the report is overstated. deleteProject cancels that project's jobs through cancelwhere before it removes the project, so the claim that "a job that finishes after the delete also restores it" only applies in a narrow race. Edits in the open tab trigger the bug reliably.

Resurrecting a deleted project also happened before this change: HEAD~1's saveNow did a plain `idbPut(serialize(p))`. But the new cross-tab merge code (pbase, idbSaveLive, syncLive) exists to stop stale tabs from overwriting other tabs' changes, and it does not cover deletion. Medium is right: the deleted project silently comes back, and in account mode it comes back as a broken shell.
  FIX: This takes three small changes in index.html:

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
  VOTE real=true sev=medium: The bug is real. I tried to refute it and found nothing that prevents it. I also reproduced it myself in browser storage mode on port 9540 (script: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-del-resurrect/t.js). After B deletes the project, the record is gone and B's list is ['Keep me']. After A renames it, the record is back with rev 1, named 'Delete me (edited in A)', and B's list shows it again. There were no page errors.

Why nothing stops it (all in /home/user/fanfic_beats/index.html):
- deleteProject (2881-2891) only calls jobCmd('cancelwhere') and removeProject (988-991), then filters its own projList. It posts no BroadcastChannel message. The only project message is in savedList (1046). bc.onmessage (2458-2463) has no delete case, and there is no 'storage' or focus listener that would re-check. So A keeps P open with pbase.pid === P.id and rev > 0.
- syncLive (946): `if (!cur || ...) return;`. A missing record is ignored, so withProject (2328) and getProject (2311) carry on with the stale P.
- idbSaveLive (913-916): `cur && ...` guards only the rebase. When cur is undefined it still runs out.rev = 0 + 1 and os.put(out), so this tab's full copy is written back. Nothing checks that pbase shows the record used to exist. By contrast, idbUpdate (931) throws 'gone' when the record is missing, so only the open-project path has this hole.
- saveNow then calls savedList, which broadcasts 'project'. B's externalProjectChange runs listProjects, and the project reappears in B's list.
- Account mode: saveAccount (830-835) compares against A's own store.sig[p.id], which B's delete did not clear (B only deletes its own store.sig entry, 989). So a lane toggle or rename rewrites only the p_ document. loadAccount (836-848) in a fresh tab then gets meta with no s_ or x_ documents: a project with no stories whose originalId points at nothing, as the report says.
- Jobs: cancelwhere aborts the running job, but the abort only takes effect inside the model calls (1191, 1217, 1228). A job already inside withProject on the open project (2327-2331) still writes the project back. That part is a narrower race. The user-edit path is the deterministic one.

This is not new: on main, saveNow did a blind idbPut / saveAccount, so it also brought deleted projects back. But this branch adds the cross-tab merge specifically to stop stale-copy writes, and pbase already holds what is needed to notice the deletion. Severity medium: it needs two tabs open on the same project, but the result is an unwanted resurrection, and in account mode a broken empty project.
  FIX: Two parts. Part 1 is the essential guard; part 2 tells other tabs.

1. In idbSaveLive (index.html ~913), before computing `out`, refuse to recreate a project this tab knows was stored:
   `if (!cur && p === P && pbase && pbase.pid === p.id) { err = { code: 'gone', message: 'This project was deleted in another tab.' }; try { tx.abort(); } catch (e2) { } return; }`
   pbase.pid === p.id is only ever set after the project was read from storage or written to it (openProject, idbSaveLive, rebaseLive, the account save), so a new, imported or example-derived project is unaffected. withProject then fails the job instead of writing the project back, because saveNow returns false and it throws.
   Account mode needs the same check in saveNow's account branch: when `p === P && pbase && pbase.pid === p.id`, first confirm the p_ document still exists (for example with a where('pid','==',p.id) query, or by checking for meta as loadAccount does). If it is gone, throw { code: 'gone' } instead of calling saveAccount.

2. In deleteProject, after removeProject succeeds, call `bcPost({ t: 'project', pid: id })`. In syncLive, when `!cur && pbase && pbase.pid === pid && P === p0`, close the project in this tab: clear pendingSave and saveTimer, and also clear the store.sig entry in account mode. Then open projList[0] or the example, with a toast saying it was deleted in another tab, instead of returning silently.

### C5 [medium/high] A result that lands while the beat dialog is open makes Save or Delete change a different beat
file index.html:2706  sources fix:merge,find:queue
PROBLEM: openBeatDlg stores only { sid, eid } in ui.edit, and event ids are positional (e1..eN, assigned at lines 1293/1341/1587). saveBeat and deleteBeat later look up eid in the story's current events. A queued analysis that lands through withProject, or another tab's re-analysis merged through rebaseLive (which the fix now merges at once, even while a dialog is open; before the fix it skipped them), replaces s.an with new events numbered e1..eN again. The same id then names a different beat, so the dialog's title, summary, weight, function and position overwrite the wrong beat, and Delete removes the wrong beat (for the original it also resets the matches that point at it). If the new analysis is shorter, a stray new beat is added instead. rebaseLive clears ui.sel but not ui.edit, and nothing closes the dialog or checks that the analysis changed. If the merge deleted the story, saveBeat throws a TypeError after pushUndo. The queue makes results arrive at any time (jobs run in the background, results come from other tabs).
SCENARIO: Reproduced in Chromium with the Ollama mock. The original is analysed (e2 'A storm wrecks a ship', e3 'Tam distrusts him and searches'). Add a sentence at the start of the text and queue a re-analysis. While it runs, open the beat dialog on e3 ('Tam distrusts him…') and change the label to 'EDITED BY USER'. The job lands (the dialog stays open), then click OK. Result: e3 is now 'EDITED BY USER', but in the new analysis e3 was 'A storm wrecks a ship'. That beat's text is lost, and the beat the user meant (now e4) is unchanged. Cross-tab variant (t_beat.js): tab B opens the dialog for original beat e3 ('Mara confronts Ivo…'), tab A changes the original's text and re-analyses it, B merges while its dialog is open (new e3 = 'In the caves they find the…'), B edits the summary and clicks Save; the stored analysis now has e3 = 'Mara confronts Ivo… [B]' without any warning.
  VOTE real=true sev=medium: The bug is real. I traced the code and reproduced it in Chromium (script: /tmp/claude-0/s/774633803909/scratchpad/wf/beatdlg/t.js, which runs a static server on port 9550 and is killed afterwards).

1. openBeatDlg, index.html:2679-2697. It stores only `ui.edit = { sid, eid: e ? e.id : null };` (2682), then opens the dialog with `$('#dlgBeat').showModal()` (2697). The "Edit beat" / "Edit or rematch" buttons in renderDetail (2027, 2039) are offered even while that story has a job queued or running.

2. Event ids depend on position. They are reassigned on every analysis: `evs.forEach((e, i) => e.id = 'e' + (i + 1))` (1293), the same at 1341, and `id: 'e' + (i + 1)` in quickExtract (1587).

3. A result can land while the dialog is open in two ways:
   - Same tab: jobAnalyse calls withProject (2325-2346). For the open project this runs `pushUndo(); const r = fn(P); queueSave(); render();`, and fn does `t.an = an` (2360) and `ui.sel = null`.
   - Another tab: the 'project' message calls externalProjectChange (2454), then lockProject(syncLive) (941-951), then rebaseLive (880-903). For each changed field this does `ps[k] = t[k]` (889), which replaces `s.an`. On a change it clears ui.sel, ui.fic and ui.undo, but not ui.edit.

   Nothing closes #dlgBeat: the only `.close()` calls on it are in saveBeat and deleteBeat (2707, 2724). Nothing clears ui.edit or compares it with the new analysis.

4. saveBeat (2705-2721) runs `const { sid, eid } = ui.edit`, then `let e = eid ? s.an.events.find(x => x.id === eid) : null`. This finds whichever new beat now has the old id. It then writes the dialog's title, summary, weight, fn and pos over it, and for a fanfic also writes s.al.beats[e.id]. If the id no longer exists, `if (!e) {...push}` adds a stray beat instead. deleteBeat (2723-2731) filters on the same stale eid, so it deletes the wrong beat. For the original it also resets fanfic matches with `b.o === eid` (only for comparisons that are not stale). If the merge removed the story, `s.an` is read on undefined inside mutate, after pushUndo, and throws a TypeError.

Reproduction (same tab, quick engine): the original had e2 'Tam distrusts him…' at 25%. I prepended a sentence to its text, opened the dialog on e2, changed the label to 'EDITED BY USER', and queued a re-analysis. The job landed and the dialog stayed open with ui.edit still {eid:'e2'}. The new e2 was 'A storm wrecks a ship on…'. After clicking Save beat, the stored analysis had e2 = 'EDITED BY USER' with the old e2's summary and pos (25). The new 'A storm wrecks a ship' beat was gone. No warning was shown.

It can be undone only if the user notices, so it is medium: wrong results are saved silently. Part of this already existed on main, where an inline analysis could also land while the dialog was open. The background queue, multi-tab jobs and the new immediate cross-tab merge make it much easier to hit, and the cross-tab path is new.
  FIX: When the dialog opens, record which analyses it was built from. Before saving or deleting, refuse if either has been replaced. Every path that brings in another analysis assigns a new `an` object: the job's `t.an = an` and rebaseLive's `ps[k] = t[k]`. saveBeat itself only changes `s.an` in place. So an identity check is enough.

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
  VOTE real=true sev=medium: The bug is real. I looked for anything that would stop it and found nothing.

- index.html:2682: openBeatDlg stores only `ui.edit = { sid, eid }`. It keeps nothing that identifies which analysis the dialog was opened against.
- Event ids are positional. They are reassigned as e1..eN on every analysis: llmExtract at 1293, the chunk merge at 1341 and quickExtract at 1587.
- saveBeat (2705-2721) and deleteBeat (2723-2731) look the id up again in whatever `P.stories[sid].an` holds when the button is clicked. Neither checks that the analysis is still the one the dialog was opened on.

The analysis can be replaced while the modal dialog is open, by two paths:
1. Same tab: a job lands through withProject (2325-2345), which runs `pushUndo(); fn(P); queueSave(); render()`. In jobAnalyse (2355-2363), fn does `t.an = an`. The job runs in the background, and showModal does not block script.
2. Cross-tab: the BroadcastChannel 'project' message calls externalProjectChange (2454-2456), which runs lockProject -> syncLive -> rebaseLive (880-910). rebaseLive copies the other tab's `an` into P whenever this tab has not changed that field, which is true while the dialog is open and unsaved. idbSaveLive (914) can also call rebaseLive.

Nothing on any of these paths closes #dlgBeat or resets ui.edit:
- rebaseLive clears only ui.sel, ui.fic and ui.undo.
- withProject's fn clears only ui.sel.
- The only bulk close, at 2759, is in openEngDlg.
- render() does not touch dialogs.

So clicking OK writes the dialog's title, summary, weight, function and position onto whichever beat now has that id. If the new analysis has fewer beats, the find returns null and a stray beat is pushed instead (2710). Delete removes the wrong beat; for a fanfic it also deletes that beat's match. If the merge removed the story, `s.an` throws a TypeError inside mutate, after pushUndo has already run (1076-1079).

Two details in the report are overstated:
- After the original is re-analysed, every fanfic's al is marked stale, and deleteBeat skips stale alignments. The "resets matches that point at it" part therefore does not happen in that particular scenario.
- The same-tab case partly existed on main: analyse() could replace s.an while the dialog was open. The queue (background and retried jobs, results from other tabs) and the new immediate cross-tab merge make it much more likely, and the cross-tab path is new.

These do not change the core finding: the edit silently lands on the wrong beat.
  FIX: Remember which analysis object the dialog was opened on, and refuse to save or delete if it has changed. This also covers a story that was deleted meanwhile.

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

### C6 [low/high] Any merge that changes something clears the undo history, so 'Removed. Undo is above the map.' cannot be undone
file /home/user/fanfic_beats/index.html:901  sources fix:merge
PROBLEM: rebaseLive sets ui.undo = [] whenever it brings in a change. In a tab that is not the leader, every job result the leader stores for this project triggers such a merge. A fanfic removal that the confirmation dialog and toast promise can be undone 'straight after' becomes impossible to undo without notice: the text and analysis are gone unless the user had exported a file.
SCENARIO: Tested (t_undo.js). Tab B removes 'Fic one' as the Remove button does: undo depth 1, button enabled. Leader tab A finishes a quick analysis of another fanfic in the same project. B merges, and now has undo depth 0 with the Undo button disabled. 'Fic one' cannot be recovered.
  VOTE real=true sev=low: The bug is real. I traced it in the code and reproduced it.

Code path in /home/user/fanfic_beats/index.html:
1. Tab B (a follower) clicks Remove on "Fic one". Line 3049 shows the confirmation "You can undo straight after.", then calls `mutate(p => { p.ficIds = ...; delete p.stories[sid]; })` and shows the toast 'Removed. Undo is above the map.'. `mutate` (1076-1081) calls `pushUndo()`, so `ui.undo.length` becomes 1, then `queueSave()`. After 600 ms, `saveNow` runs `idbSaveLive` (906-922). Nothing else has been stored, so there is no rebase, and `setBase(out)` records the new state.
2. Leader tab A stores the result of a job on "Fic two" in the same project. If A has the project open, this goes through `withProject` (2325-2333): `syncLive`, then `fn`, then `flushSave`, then `saveNow` and `savedList`. If A does not have it open, it goes through `idbUpdate` and `savedList` (2338). Either way, `savedList` (1046) calls `bcPost({ t: 'project', pid })`.
3. In B, `bc.onmessage` (2462) calls `externalProjectChange` (2454-2456), which runs `lockProject(pid, syncLive)`. `syncLive` (941-949) sees that `cur.rev` is not `pbase.rev` and calls `rebaseLive(cur)`.
4. In `rebaseLive` (880-904), line 889 runs for Fic two's `an`/`al`/`analyzedAt`/`engine`. B's value still equals the base value and the stored value differs, so it runs `ps[k] = t[k]; changed = true`. Then line 901 runs `if (changed) { ... ui.undo = []; }`, and render (1703) disables `#bUndo`.

The same clearing also happens through `idbSaveLive` (line 914) when the leader writes during B's 600 ms save delay.

Reproduction: a copy of t_undo.js in /tmp/claude-0/s/774633803909/scratchpad/wf/judge-undo-merge/ printed "B after remove: undo 1 button disabled false", then "B after the leader stored a job result: undo 0 button disabled true fics ['Fic two']". After `T.undo()`, the fics were still only ['Fic two']. Fic one's text and analysis cannot be recovered, and the removal that the dialog and toast promised could be undone cannot be undone. My own server could not bind 9560 because another review process already held that port. The page was served by that process from the same /home/user/fanfic_beats/index.html, and I did not touch the process.

This is new in this change: HEAD~1 never clears undo except when a project is opened or created. Severity is low: it only happens with two tabs open on the same project, it only affects undoing something the user confirmed, and the Undo button does become disabled, though nothing tells the user why.
  FIX: In rebaseLive, keep the undo stack and apply the incoming changes to each snapshot in it, instead of clearing it. An undo then takes back only this tab's own step and keeps the other tab's change.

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

I tested this by patching the page in the browser (no repository file was changed; the patch is /tmp/claude-0/s/774633803909/scratchpad/wf/judge-undo-merge/fixpatch.js and the test is t_fix.js in the same folder). After the merge B still had undo depth 1 with the button enabled. Undo brought back "Fic one", and both the stored copy and tab A kept Fic two's new analysis (its analyzedAt was later than before the job). No page errors.
  VOTE real=true sev=low: The bug is real; I found nothing that prevents it. In /home/user/fanfic_beats/index.html, rebaseLive (lines 880-905) sets `ui.undo = []` at line 901 whenever a merge brings in any change. The comment there shows this was deliberate: each undo entry is a full copy of the project (snapshot(), lines 1067-1070), and undo() (lines 1082-1088) restores it whole, so an old copy would also take back the other tab's change.

Paths that reach the clear in a non-leader tab:
- A job result written by the leader tab goes through withProject → idbUpdate (lines 2325-2345). savedList then sends a 'project' message on the BroadcastChannel. The other tab handles it in externalProjectChange → lockProject(syncLive) (lines 2454-2456) → rebaseLive → changed=true, because the story's an, engine, model and analyzedAt fields differ → ui.undo = [].
- The same happens in that tab's own save when the stored rev has moved: idbSaveLive, line 961.

Nothing protects the undo stack or tells the user. There is no toast, no trash or "recently removed" list (searched for trash, restore and removed), and the only check is `#bUndo.disabled = !ui.undo.length` (line 1703). Meanwhile the Remove fanfic action (line 3049) promises "You can undo straight after." and then shows "Removed. Undo is above the map." The delete-beat toast (line 2730) makes the same promise.

Reproduced in Chromium (/tmp/claude-0/s/774633803909/scratchpad/wf/judge-undo-clear/t_fix.js, server on 9560, quick engine):
1. Tab A is the leader. Tab B removes "Fic one": undo depth 1.
2. Tab A finishes a quick analysis of "Fic two".
3. Tab B now has undo depth 0 and the Undo button is disabled. "Fic one" (its text and analysis) cannot be recovered.

This happens whenever the user works in a second tab while the first tab runs jobs for the same project, which is normal because every job queued from tab B runs in leader tab A. The removal was confirmed, though, and the data is lost only if no file was exported, so severity is low.
  FIX: Keep the undo history, but carry the other tab's changes into each saved undo copy, so an undo takes back only this tab's step. In index.html, add this function and replace line 901 (`ui.undo = [];`) with `rebaseUndo(T, b);`. The local `b` still holds the old base after setBase, because setBase puts a new object in pbase.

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

The values are copied rather than shared with P because later edits change P's stories in place. I injected this into the page and re-ran the scenario. Tab B kept undo depth 1. Undo brought back "Fic one", and the stored project and tab A both still had the new analysis of "Fic two", with no page errors. If keeping the history is not wanted, the fallback is to keep the clear but show a toast when non-empty history is dropped. That would at least stop the "Undo is above the map" promise from failing silently.

### C7 [medium/high] Every progress save now makes follower tabs rebuild the Scores/Sources tab and the hero tiles, every 1 to 2 s
file index.html:2510  sources fix:leader
PROBLEM: The fix makes touch() save a running job's progress at most every 1.2 s, and each save calls jobsChanged(), which broadcasts {t:'jobs'}. Each follower that receives it calls scheduleJobsUi(true). The 'big' path then runs renderHero(), which sets #tiles innerHTML with no keepFocus. On the Scores or Sources tab it also runs renderTab(), which replaces #tabBody innerHTML. Before the fix, followers only got these messages on status changes, because the progress debounce never fired while text streamed. Now they arrive throughout every streamed model call. The jobs panel is protected by its jobsSig check, but the tab body and the tiles are not.
SCENARIO: Tab A runs an Ollama job. Tab B is open on the Scores tab, shows the same project, and is a follower. In B, open 'How the scores are worked out', select some text, or Tab-focus a fanfic tile. Reproduced with Playwright (scratchpad wf/fix2-handoff/t1.js). While the job stayed in the same step and only the character count rose (760 -> 1840), one progress-only broadcast closed the <details>, cleared the selection and moved focus from the tile button to <body>. #tabBody was replaced once per broadcast. This repeats for as long as jobs stream in another tab, which can be many minutes.
  VOTE real=true sev=medium: The bug is real. I traced the code and reproduced it on my own ports (9570/9571/9572).

How it happens, in index.html:
1. The leader tab's stream callbacks call touch(j, false). Line 2277: `chars: c => { j.chars = c; ...; touch(j, false); }`.
2. touch() is a throttle, not a debounce. Lines 2208-2209: `const go = () => { ...; saveJob(j).then(jobsChanged); }; if (big) go(); else if (!saveTimers[j.id]) saveTimers[j.id] = setTimeout(go, 1200);`. While text streams, the timer fires every 1.2 s, saves the job and calls jobsChanged().
3. Line 2202: jobsChanged sends `bcPost({ t: 'jobs' })` 100 ms later. The message does not say whether it is a status change or only progress.
4. The follower handles it at line 2460: `if (m.t === 'jobs') { ...; await reloadJobs(); scheduleJobsUi(true); pump(); }`. It always asks for the big render.
5. Line 2510, the big render: `renderJobsUi(); if (b && P) { renderHero(); if (ui.tab === 'sources' || ui.tab === 'scores') keepFocus(renderTab); ... }`.
   - renderHero (line 1743) runs `$('#tiles').innerHTML = tiles.join('')`, with no keepFocus.
   - renderTab (line 2048) replaces `#tabBody` innerHTML. On Scores, howHtml (line 2066) rebuilds `<details class="how">` closed.
   - keepFocus (line 2503) only restores elements that have data-jact or data-act. Tile buttons only have data-tile (line 1740), so their focus falls to `<body>`.
   - The jobsSig check (line 2529) protects only #jpList.

Reproduction: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-follower-rerender/t2.js, with the mock Ollama delay set to 150. While the job stayed in "Reading the story..." and only the character count changed (200 -> 520 -> 840 -> 1160 -> 1480), each broadcast came about 1.2 s after the last. Each one replaced #tabBody and #tiles in follower tab B. The first progress-only broadcast closed the open details and moved focus from BUTTON.tile to BODY. A selection made in B is cleared too (the reporter's t1.js, also re-run). There were no page errors.

This repeats for every streamed model call in any other tab. It happens whatever project B shows, because renderHero runs whenever P is set. Nothing is lost, but expanded content keeps closing and keyboard and screen-reader users keep losing focus, so medium is right.
  FIX: In the follower's BroadcastChannel handler (index.html line 2460), ask for the big re-render only when something the hero or tab shows has changed (which jobs exist and their status), not on progress-only saves. renderJobsUi/updJobDyn still run on every message, so the progress text in the panel, the pill and the [data-jl] lines stays current.

const jobsShape = () => Q.jobs.map(j => [j.id, j.status, j.ord, j.kind, j.pid, j.sid, j.error, j.finished].join('|')).join('\n');
...
if (m.t === 'jobs') { Q.paused = lsGet('cbm:qpaused') === '1'; Q.conc = clamp(Number(lsGet('cbm:qconc')) || 1, 1, 3); const was = jobsShape(); await reloadJobs(); scheduleJobsUi(jobsShape() !== was); pump(); }
  VOTE real=true sev=medium: The report is real. I found nothing in the code that stops it.

Leader side, index.html:2205-2209. `touch(j, false)` is called on every streamed progress event (lines 2274-2278). `ctx.chars` is called from line 1203, and server.mjs:34 sends progress at most every 500 ms. On the first such call `touch` sets a 1.2 s timer, and further calls do not reset it, so it throttles rather than debounces. When the timer fires it runs `saveJob(j).then(jobsChanged)`. `jobsChanged` (line 2202) posts `{t:'jobs'}` 100 ms later. While a model call streams, a follower therefore gets a broadcast about every 1.3 s, even when only `chars`, `sub` or `prog` changed.

Follower side, line 2460. The handler always runs `reloadJobs()` and then `scheduleJobsUi(true)`. It has no signature check and no check that the job belongs to the open project. With `big` set, `go` (line 2510) calls:
- `renderHero()`, which replaces `#tiles` innerHTML at line 1743 without `keepFocus`.
- On the Scores or Sources tab, `keepFocus(renderTab)`. `renderTab` replaces `#tabBody` innerHTML at line 2048. `keepFocus` (2501-2506) only restores focus to `[data-jact]` and `[data-act]` elements. Tile buttons only have `data-tile`. The `<details class="how">` open state (2066) and the text selection are not kept at all.

The `jobsSig` check (2529) protects only `#jpList`. The leader is not affected, because its own `touch(j, false)` calls `scheduleJobsUi(false)`.

I checked the follower side in Chromium with no server (script in /tmp/claude-0/s/774633803909/scratchpad/wf/judge-progress-broadcast-rerender/t2.js). Tab B was a follower on Scores with the details open, the h2 text selected and a tile focused. Tab A posted one `{t:'jobs'}` message, which is exactly what a progress save sends. Before: `open:true`, selection kept, focus on `BUTTON.tile`. After: `open:false`, selection empty, focus on `BODY`, and both `#tabBody` and `#tiles` were replaced once each.

The Sources tab has no inputs, so no typed text is lost. Hero tiles are rebuilt on every tab, even when the follower shows a different project. Medium is the right severity.

A side note: ports 9570 and 9571 were already in use by another session's server (its env file is in the judge-follower-rerender folder). My mocks and server failed with EADDRINUSE and exited. Before I noticed, my t1.js run used that other server's page once. I killed nothing.
  FIX: Send whether the change was a status change, and do the big re-render only for those.

Line 2202:
let jobsBcT = null, jobsBcBig = false; const jobsChanged = (big = true) => { jobsBcBig = jobsBcBig || big; clearTimeout(jobsBcT); jobsBcT = setTimeout(() => { const b = jobsBcBig; jobsBcBig = false; bcPost({ t: 'jobs', big: b }); }, 100); };

touch(), lines 2208-2209:
const go = b => { clearTimeout(saveTimers[j.id]); delete saveTimers[j.id]; saveJob(j).then(() => jobsChanged(b)); };
if (big) go(true); else if (!saveTimers[j.id]) saveTimers[j.id] = setTimeout(() => go(false), 1200);

Follower handler, line 2460: replace `scheduleJobsUi(true)` with `scheduleJobsUi(m.big !== false)`.

Every other `jobsChanged()` caller keeps the default `true`. Coalesced messages keep `big` if any of them had it, so status changes still refresh the tiles and tabs. Progress-only saves update just the jobs pill, the panel and the `data-jdyn`/`data-jl` text.

### C8 [medium/high] After a reload, a resumed Ollama job sizes its requests before /api/config arrives, so it uses num_ctx 16384 whatever is configured and drops its checkpoint
file index.html:1148  sources fix:leader,find:llm
PROBLEM: engLimits('ollama') reads SRV.cfg.ollama.numCtx and falls back to 16384 when SRV.cfg is null. pump() holds back 'claude' jobs while aiState is 'checking', but it starts 'ollama' jobs right away (line 2265). start() fires probeServer(true) without awaiting it (line 3172); that request (GET /api/config?probe=1) waits for fresh server-side probes, including an Anthropic models.list call, up to 10 s. initQueue/lead() usually finish first (after initStore and listProjects, line 3180), so a job that resumes after a reload, or a queued job left by a closed tab, calls llmExtract or llmAlign while SRV.cfg is still null. The extract checkpoint key (hash|lim.part|deep, line 1316) and the align key/windows (which depend on lim.align) then differ from the ones saved, so llmExtract/llmAlign throw the checkpoint away, and the rest of the job runs with part sizes for the wrong context size.
SCENARIO: Set OLLAMA_NUM_CTX=32768. Analyse a 170k-character original with Ollama: it runs as 'Mapping part 1 of 3', and the cp is saved after part 1. Reload the tab while /api/config?probe=1 takes 800 ms, a normal round trip for the Anthropic probe when an API key is set. Reproduced in t2.js: the job restarted as 'Mapping part 1 of 7', redoing work already done; with no delay it correctly resumed at 'part 2 of 3'. With a smaller num_ctx it overflows: reproduced with Playwright (/tmp/claude-0/s/774633803909/scratchpad/wf/model-client/race.js) with OLLAMA_NUM_CTX=4096, a slow Claude API endpoint and a 13,000-character original. Before the reload the job was on 'Mapping part 2 of 4' with checkpoint key …|4000|; after the reload engLimits ran at about 400 ms with cfg:false, the job dropped the checkpoint and sent the whole 13k text in one request, about 4k tokens into a 4096-token context. Real Ollama would then cut the reply short (job fails as 'truncated') or truncate the prompt (wrong result, and the server's warning is dropped by the page).
  VOTE real=true sev=medium: The bug is real. I traced the code and reproduced both scenarios.

**How the code gets there**
- `start()` at index.html:3172 calls `probeServer(true)` without awaiting it. That request is `GET /api/config?probe=1` (index.html:1104).
- On the server, `handleConfig` (server.mjs:956-960) waits on `Promise.all(PROVIDERS.map(p => probe(p, { since })))` before it answers. That includes `probeAnthropic`, which is an Anthropic `models.list` call with a 10 s timeout (server.mjs:579). So when an API key is set, the page waits a full network round trip. `SRV.cfg` is only set when that answer arrives (index.html:1108).
- Meanwhile `start()` goes on: `await initStore(); await listProjects(); ... finally { await initQueue(); }` (index.html:3174-3180).
- `lead()` turns any `running` job back into `queued` (index.html:2449) and calls `pump()`.
- `pump()` holds back only Claude jobs: `if (j.eng === 'claude' && aiState === 'checking') continue;` (index.html:2265). An Ollama job goes straight to `runJob`, then `jobAnalyse`, then `llmExtract`.
- `llmExtract` evaluates `engLimits(ctx.eng)` once (index.html:1308). While `SRV.cfg` is still null, `engLimits` uses `Number(SRV.cfg && SRV.cfg.ollama && SRV.cfg.ollama.numCtx) || 16384` (index.html:1148).
- With the 16384 fallback, the job takes one of two wrong paths:
  - If the text is within the fallback `max`, it takes the single-request path (index.html:1309) and sends the whole text in one request.
  - Otherwise `key = hashStr(text)+'|'+lim.part+...` (index.html:1316) no longer matches the saved checkpoint key. Line 1317 replaces `ctx.cp` with an empty one, and `ctx.save()` overwrites `j.cp`.
- `llmAlign` has the same problem: `lim = engLimits(ctx.eng)` at index.html:1422 decides between one request and windows, and the window count is part of the checkpoint key.
- The server still sends its own `num_ctx: o.numCtx` to Ollama (server.mjs:659). So these parts are sized for 16384 whatever is configured.

**Reproduction**
The other agent's servers were on my ports, so I intercepted every request with Playwright instead (no ports used). Script: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-ollama-numctx-race/routed.js
- **numCtx 4096, 13k-character text:** before the reload the job was on "Mapping part 2 of 4" with key `…|4000|`.
  - Probe delay 0: it resumed correctly at part 2 of 4.
  - Probe delay 300 ms or 800 ms: `engLimits` ran at about 200 ms with `cfg:false`. The job switched to "Reading the story…" and sent a single 15,011-character prompt (about 4,700 tokens at the page's 3.2 characters per token) into a 4096-token context.
- **numCtx 32768, 170k-character text:** before the reload, "part 2 of 3" with part 1 saved. After the reload it restarted at "part 1 of 7" and made 8 requests, redoing the saved work.

**Consequences**
- num_ctx above 16384: work already done is thrown away and the rest runs in smaller parts.
- num_ctx below 16384: prompts overflow the context. Real Ollama then either cuts the reply off (the server throws `truncated` at server.mjs:728) or cuts the start of the prompt. In the second case the server only adds `result.warning` (server.mjs:734), and index.html never reads `warning`, so the user silently gets a wrong analysis.

**When it happens:** the page is reloaded or reopened while an Ollama job is queued or running, an API key is set (or Ollama is slow to answer), and `OLLAMA_NUM_CTX` is not 16384. That is realistic but narrow, so medium.
  FIX: Make sure the page has the server's settings before sizing a request. Add a helper next to engLimits (index.html ~1146):

  async function srvLimits(eng) { if (eng === 'ollama' && !SRV.cfg) await probeServer(false); return engLimits(eng); }

Then use it in index.html:1308 (`const lim = await srvLimits(ctx.eng); const text = story.text.trim();`) and in index.html:1422 (split out `const lim = await srvLimits(ctx.eng);` before the other declarations).

This works because `probeServer(false)` calls `/api/config` without `probe=1`, and the server answers that at once from state.cfg (server.mjs:961), which always holds numCtx. So the job does not wait for the Anthropic probe.

An alternative is to gate the queue the same way Claude jobs are gated. Set a flag when the first probe returns, `probeServer(true).then(on => { SRV.checked = true; pump(); ... })` at index.html:3172, and skip `isSrvEng(j.eng) && !SRV.checked` jobs in pump() at index.html:2265.
  VOTE real=true sev=medium: Nothing guards against this, and I reproduced it.

Code path (index.html):
- Line 1099: SRV.cfg starts as null.
- Line 1148: when SRV.cfg is null, engLimits('ollama') falls back to num_ctx 16384.
- Line 3172: start() calls probeServer(true) without awaiting it. That request is GET /api/config?probe=1. In server.mjs (handleConfig, line 957) it waits for fresh Anthropic and Ollama probes. probeAnthropic calls models.list with a 10 s timeout, so it takes a network round trip whenever a key is set.
- Meanwhile start() goes on through initStore, listProjects and openProject to initQueue (line 3180). Then lead() (line 2446) turns 'running' jobs back into 'queued' and calls pump().
- pump() (line 2265) only holds back 'claude' jobs while aiState is 'checking'. runJob, jobAnalyse (line 2356), alignJob (line 2396), llmExtract (line 1308) and llmAlign (line 1422) never check SRV.cfg or wait for the probe. serverLLM does not either.
- So a resumed Ollama job calls engLimits before the config arrives. The extract checkpoint key (hash|lim.part|deep, line 1316) and the align key (hash|wins.length, line 1436) then don't match, and the checkpoint is replaced (lines 1317 and 1437). The job runs with 16384-based sizes.
- If num_ctx is below 16384, the text can even take the single-request path (line 1309, lim.max of about 26.6k characters).
- The server attaches a 'warning' when the prompt fills the context (server.mjs line 734), but index.html never reads 'warning', so the problem is silent.
- The fallback equals the server default (16384), so only a non-default OLLAMA_NUM_CTX is affected.
- Hand-off to another tab is not affected, because a long-open tab has already loaded SRV.cfg.

Reproduction (my ports 9580-9582, scratch /tmp/claude-0/s/774633803909/scratchpad/wf/judge-ollama-cfg-race/race.js):
- Setup: a mock Anthropic /v1/models that answers after 1.5 s, OLLAMA_NUM_CTX=4096, and a 13k-character original analysed with Ollama.
- Before the reload: 'Mapping part 2 of 4', checkpoint key ...|4000|, prompts of about 5.7k characters.
- After the reload: engLimits ran at 222 ms with cfg:false. The job sent one prompt of 14,949 characters, about 4.6k tokens for a 4096-token context, as 'Reading the story...', and threw away the part 1 checkpoint.
- The mock Ollama accepted it, so the job finished 'done'. Real Ollama would truncate the prompt (wrong result, warning dropped) or cut off the reply (the job fails as 'truncated').
- With a larger num_ctx the effect is wasted work redoing finished parts.

I stopped every process I started.
  FIX: Make server-engine jobs wait for the first config probe before they size their requests.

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

### C9 [medium/high] Without navigator.locks (any non-secure origin) every tab leads, so the original hand-off bug still happens
file index.html:2450  sources fix:leader
PROBLEM: When navigator.locks is missing, initQueue calls lead() directly in every tab. Web Locks is limited to secure contexts, so this happens whenever the page is served over plain http on a host other than localhost. The server supports that setup (HOST=0.0.0.0 plus ALLOWED_HOSTS). Each tab then becomes a leader. lead() resets every job stored as 'running' to 'queued' and runs it again, even though another live tab is running it. Leaders also keep their own in-memory copies (reloadJobs only adds new ids) and write them back, which is exactly the stale-overwrite behaviour the fix was meant to remove.
SCENARIO: Reproduced in t3.js/t3d.js: the page was opened as http://lan.test:9210 (isSecureContext false, navigator.locks undefined). Tab A starts an Ollama analysis, then tab B opens. Both tabs had the job in Q.running, so two model calls ran at once. Stop in A set it to 'cancelled' in A, B kept running it, and IndexedDB ended with the cancelled job stored as 'done'. Queued jobs can also run twice, and a job that one leader starts shows as 'running' forever in the other leader, because reloadJobs in a leader never updates jobs it already has.
  VOTE real=true sev=medium: The bug is real. I traced it in index.html and reproduced it on my own.

Code path:
- index.html:2449-2450 `if (Q.db && navigator.locks && navigator.locks.request) navigator.locks.request('cbm-queue', ...).catch(lead); else lead();`. Web Locks is [SecureContext], so on plain http with a non-loopback host (http://<LAN name or IP>:8787, which server.mjs allows through HOST plus ALLOWED_HOSTS at server.mjs:171-172 and 981-988) `navigator.locks` is undefined. Every tab then calls lead(). IndexedDB and BroadcastChannel ('cbm-jobs', line 796) still work there, so every tab shares the same jobs store.
- lead(), 2437-2447: reads every stored job, sets `Q.leader = true`, then runs `for (const j of Q.jobs) if (j.status === 'running') { j.status = 'queued'; ... await saveJob(j); }` and calls pump(). So a second tab opened while tab A is running a job takes that job back to 'queued'. pump (2240-2252) passes it because blockedBy only looks at this tab's copies, and runJob calls the model a second time.
- reloadJobs, 2431: `if (Q.leader) { for (const r of list) if (!jobById(r.id)) Q.jobs.push(r); }`. A leader never updates a job it already holds. The two leaders keep diverging copies and each writes its own back through touch/saveJob.
- jobCmd, 2401-2405: a leader carries out Stop locally and never broadcasts it (`if (!Q.leader) bcPost(...)`). Stop in A aborts only A's run. If B holds a stale 'running' copy with no controller, `c` is undefined and Stop does nothing. 'remove' refuses running jobs.

Reproduced with Playwright in /tmp/claude-0/s/774633803909/scratchpad/wf/judge-nolocks-leader/rep.js and rep2.js. The page was opened as http://lan.test:9590 (isSecureContext false, navigator.locks undefined) on my server, with the mock Ollama.
- Tab A starts an Ollama analysis and tab B opens: both are leaders, both have the job in Q.running, and each tab sent its own POST /api/llm (A:1, B:1).
- Stop in A: A shows 'cancelled' and B keeps running. IndexedDB ends with the job stored as 'done', and B applies the result to the project.
- Variant (rep2.js), B already open when A starts a job: B picks the job up as 'running' and keeps it that way after A finishes (stored 'done'). Stop in B does nothing, and B's blockedBy treats the stale copy as running, so B's own pump will not start later jobs on that text.
- Control, same script at http://127.0.0.1:9590 (secure): B is a follower, only one /api/llm call is made, and the job stays 'cancelled'.

Older browsers without Web Locks (Safari before 15.4, Firefox before 96) behave the same way even on localhost.

Medium is right: the main setup (localhost or 127.0.0.1) is unaffected. Where it does happen, the user pays for duplicate model calls, Stop is ignored, and a cancelled job's result is still applied.
  FIX: Without Web Locks, don't share the job queue across tabs: each tab keeps its own in-memory queue, so no tab takes over or runs another tab's jobs. Change one line in initQueue (index.html:2436):

  try { Q.db = navigator.locks && navigator.locks.request ? store.idb || await withTimeout(idbOpen(), 5000) : null; await reloadJobs(); } finally { qLoaded(); }

Line 2449 can stay as it is: with Q.db null it goes to `else lead()`. lead() then skips the stored jobs, and touch/saveJob/reloadJobs/enqueue already handle a null Q.db. Project saves still merge across tabs through the projects store. I checked this by rewriting the served page with the change: with no locks, tab B no longer runs A's job (one /api/llm call), and Stop in A sticks. The cost is that queued jobs don't survive a reload on such origins.

Optional hardening for the rare case where navigator.locks.request rejects while IndexedDB works: use `.catch(() => { Q.db = null; Q.jobs = Q.jobs.filter(j => Q.unsaved.has(j.id)); lead(); })` instead of `.catch(lead)`, so lead() doesn't take over other tabs' 'running' jobs.

If the queue must persist on non-secure origins, the alternative is a heartbeat lease in localStorage for leader election (write, re-check, renew every few seconds, hand over when the lease expires). That is more code.
  VOTE real=true sev=medium: The bug is real. I looked for anything that would stop it and found nothing.

How it happens, in index.html:
- Line 2449 asks Web Locks for leadership only when `navigator.locks` exists. Otherwise line 2450 calls `lead()` straight away. The `.catch(lead)` on line 2449 also makes a tab lead whenever the lock request fails.
- `lead()` (lines 2437-2448) sets `Q.leader = true`. Line 2446 then resets every stored 'running' job to 'queued' without checking whether another tab is still running it.
- `pump()` (line 2258) only checks `Q.leader` and `Q.ready`. There is no lease, owner field or heartbeat on a job.
- In a leader tab, `reloadJobs` (line 2431) only adds job ids it doesn't already have. Leaders never take in each other's status changes, so each keeps writing its own copy back through `touch` and `saveJob` (lines 2205-2209, 2200).
- `jobCmd` (line 2407) handles commands locally in any leader. A cancel in one tab only aborts that tab's own controller.

Web Locks only works in secure contexts. The server supports plain-http LAN use: HOST=0.0.0.0 plus ALLOWED_HOSTS (server.mjs lines 47-48, 171-172, 984-987, and the warning at 1124-1128 telling users to add names to ALLOWED_HOSTS). So opening the page as http://<machine-name>:8787 from another device is a supported setup, and there `isSecureContext` is false and `navigator.locks` is undefined.

My own reproduction (/tmp/claude-0/s/774633803909/scratchpad/wf/judge-nolocks-b/t.js) used Chromium with lan.test mapped to 127.0.0.1. My server and mocks could not start because another judge already held ports 9590-9592, so the test ran against that judge's servers, which were already set up for lan.test.
- Tab A reported isSecureContext=false, navigator.locks missing, Q.leader=true, and started the Ollama analysis.
- Tab B opened while it ran. B also had Q.leader=true and the same job id in Q.running, so two model calls ran at once.
- At the end, A's copy was 'done' after 1 attempt and B's copy was 'done' after 2 attempts.

file:// is not affected: in Chromium it is a secure context and navigator.locks.request works there (checked with f.js).

Consequences: duplicate model calls that cost money, Stop not honoured across tabs (the reporter saw a cancelled job end up stored as 'done'), and jobs shown in the wrong state forever in the other leader. Results still go through `withProject`'s merge, so project data is not lost. That makes medium the right severity, not high.
  FIX: Smallest correct fix, in initQueue at index.html line 2436: when Web Locks is unavailable, don't share the stored queue between tabs, so each tab runs only its own jobs in memory. For example, after Q.db is opened:

  if (!(navigator.locks && navigator.locks.request)) Q.db = null;   // no safe way to elect a single leader: keep this tab's queue to itself

Every Q.db use already handles null: saveJob, dropJobs, touch and reloadJobs return early, and enqueue takes the leader path. The panel then correctly says "This queue lasts only while the page is open", and beforeunload warns about live jobs. Also change `.catch(lead)` on line 2449 to `.catch(() => { Q.db = null; lead(); })`, so a failed lock request doesn't make every tab a leader of the shared queue either.

If jobs must stay shared and resumable in that setup, the alternative is a localStorage lease ('cbm:qlead' = {tab, t}): the leader refreshes it every couple of seconds and clears it on pagehide, and other tabs call lead() only once the lease has expired. That is a larger change.

### C10 [low/medium] Commands sent while the queue changes hands are silently dropped
file index.html:2461  sources fix:leader
PROBLEM: Followers send commands once over BroadcastChannel, and a tab only acts on them once Q.leader is true. Nothing retries them. A command sent after the old leader stops but before the new tab finishes lead()'s IndexedDB read is lost, and the sender's UI gives no sign. There is a related gap: lead() sets Q.leader = true and then resets 'running' jobs one at a time, awaiting saveJob between them. A cancel for a job still marked 'running' in that window finds no AbortController (line 2410) and does nothing, and the job is then reset to 'queued' and run.
SCENARIO: Three tabs: A leads and runs a job, B and C follow. Close A and click Stop on the job in C at the same moment. Reproduced 2 out of 2 times in t4.js: the job resumed in B and kept running. In t4b.js, B became leader about 12 ms after A's close() resolved, and a Stop sent 30 ms later did work, so the window is short. 'cancelwhere' (sent on project delete or fanfic remove) and 'clear' are lost the same way.
  VOTE real=true sev=low: Code path (index.html):
- In C, which is not the leader, Stop calls jobCmd('cancel', id). At line 2407, `if (!Q.leader) { bcPost({ t: 'cmd', op, id, arg }); scheduleJobsUi(true); return; }` sends the command once. It sends nothing else: no ack, no retry, no optimistic status. bcPost (line 797) is a plain postMessage, and a BroadcastChannel never delivers to its own sender.
- A is closing, so it no longer receives messages. Its 'cbm-queue' lock is released only after its document is gone.
- B has its lock request granted and runs lead() (lines 2437-2448). lead() awaits `jobStore('readonly', s => s.getAll())` (line 2440) and possibly saveJob for `mine` (line 2442). Only after that does it reach `Q.leader = true` (line 2445).
- If the cmd arrives during that window, B's handler at line 2461, `else if (m.t === 'cmd' && Q.leader) jobCmd(...)`, ignores it because Q.leader is still false. Nothing stores or replays it.
- lead() then reaches line 2446, `if (j.status === 'running') { j.status = 'queued'; ... await saveJob(j); }`, so the job A was running goes back to queued. pump() at line 2447 then runs it from its checkpoint.

So the Stop is lost. 'cancelwhere' (line 2886 for project delete, line 3049 for fanfic remove) and 'clear' are lost the same way. A lost 'pause' is worse than the report says. The sender has already written localStorage (line 2405). lead() never re-reads it, and B only re-reads it when another tab's 'jobs' message arrives (line 2460). So the new leader runs unpaused while the followers read '1' and show the queue as paused.

Second gap (line 2410): it happens only with more than one 'running' job (concurrency 2-3, or quick jobs). The first running job is flipped to 'queued' synchronously, right after Q.leader = true and before the first await. A cancel for a later running job that arrives during an earlier job's saveJob await finds `j.status === 'running'` with no entry in Q.running, so nothing happens. That job is then reset to 'queued' and run.

Verified in Chromium on ports 9600-9602, using a routed copy of the page with a 1.5 s delay injected before lead()'s getAll (scripts in /tmp/claude-0/s/774633803909/scratchpad/wf/judge-cmd-handoff/). A leads and runs a job; A closes; C sends a cancel while B's Q.leader is false. Result: B became leader, the job showed 'running' in B's Q.running, and it finished 'done'.

Why low severity: the real window is the lock hand-off plus one IndexedDB read, about 10-20 ms (the reporter's t4b measured 12 ms). A person would have to act in another tab within milliseconds of the leader tab closing. The consequence is a job that keeps running, which the UI still shows as Running, so the user can press Stop again. Nothing is corrupted: for a deleted project or removed fanfic, the job fails with 'gone' when withProject/idbUpdate runs (line 929), after wasting model time.
  FIX: Have the followers keep recent commands and let the new leader replay them, and reset stale 'running' jobs before any await.

1) Line 2461: replace the cmd branch with:
  else if (m.t === 'cmd') { if (Q.leader) jobCmd(m.op, m.id, m.arg); else { const now = Date.now(); Q.early = (Q.early || []).filter(c => now - c.at < 3000); Q.early.push({ op: m.op, id: m.id, arg: m.arg, at: now }); } }

2) In lead(), replace lines 2445-2446 with:
  Q.paused = lsGet('cbm:qpaused') === '1'; Q.conc = clamp(Number(lsGet('cbm:qconc')) || 1, 1, 3);   // pause/conc may have been sent while no tab led
  const stale = Q.jobs.filter(j => j.status === 'running'); for (const j of stale) { j.status = 'queued'; j.step = ''; }   // its tab closed mid-job: resume from the checkpoint
  Q.leader = true;
  for (const c of (Q.early || []).splice(0)) if (Date.now() - c.at < 3000 && c.op !== 'up' && c.op !== 'down') jobCmd(c.op, c.id, c.arg);   // commands sent while no tab led
  for (const j of stale) await saveJob(j);

Before Q.ready is set, jobCmd's pump() returns early. saveJob serializes the job when it is called, so a replayed cancel is the state that gets stored. The replayed ops are cancel, cancelwhere, remove, clear, now, retry (guarded by !jobLive), and pause/conc (absolute values). All are idempotent if the old leader had already applied them. up/down are relative, so they are skipped to avoid moving a job twice.
  VOTE real=true sev=low: I found nothing that prevents this. The window is milliseconds long, so the report's "low" is right.

Gap 1 (command lost while no tab is leader):
- In a follower, jobCmd (index.html:2404-2407) only posts {t:'cmd'} once and returns. For 'pause' and 'conc' it also writes localStorage, but nothing is stored for cancel, cancelwhere, clear, remove or retry.
- The receiving handler at 2461 runs the command only when `Q.leader` is true, and otherwise drops it.
- There is no retry, buffer or acknowledgment. The only bcPost callers are lines 1046, 2202 and 2407, and there is no pagehide/unload hand-off (the beforeunload at 3129 only covers the no-IDB case).
- lead() (2437-2447) sets `Q.leader = true` only after an awaited jobs getAll (2440) and saveJob calls for this tab's unsaved jobs (2442).
- So a command sent between the old leader's last event-loop turn and line 2445 reaches no tab that acts on it.
- lead() also does not re-read cbm:qpaused or cbm:qconc. A lost 'pause' therefore leaves the new leader with a stale Q.paused until some other tab posts 'jobs'.

Gap 2 (cancel lost during the reset loop):
- Line 2446 sets each stale 'running' job back to 'queued' one at a time, with `await saveJob(j)` between them.
- A cancel arriving between iterations finds status 'running' and no AbortController in Q.running (2410), so it does nothing. pump() returns because Q.ready is false (2258). The loop then resets the job to 'queued' and runs it.
- With one running job there is no window: the first stale job is reset synchronously right after `Q.leader = true`. So this gap needs concurrency 2 or 3.

How I checked: I ran Playwright against my own server and mocks (ports 9600-9602) with the windows artificially widened (script: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-cmd-handoff-2/t.js).
- Mode 'one': C sent Stop while B's Q.leader was still false. The job kept running in B and finished 'done'.
- Mode 'two': concurrency 2, two running jobs. C sent Stop after B had reset the first job, while the second still read 'running' and Q.leader was true. The second job was reset to queued and finished 'done'.

Consequences are minor:
- A lost Stop leaves the job shown as running, so the user can click Stop again.
- A lost cancelwhere means the job later fails with 'gone' instead of writing anything (2350, 2359, 2390, 2398), at the cost of some model calls.
- A lost clear leaves finished jobs listed.
- A lost pause leaves the tabs disagreeing about whether the queue is paused.
No data is lost.
  FIX: Two small changes in index.html.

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

### C11 [low/high] Reloads and leader hand-offs use up a job's transient-retry attempts
file index.html:2286  sources fix:leader,find:queue
PROBLEM: runJob increments j.attempts on every start, including restarts from a checkpoint after lead() reset an interrupted job from 'running' to 'queued' (line 2446), which leaves attempts unchanged. The retry rule (line 2296: attempts <= 3, with waits of [30 s, 2 min, 5 min][attempts-1]) and the 'attempt N of 4' text count these interruptions as failed attempts.
SCENARIO: A long Ollama job is running (attempts = 1). The user reloads the page twice, and the job resumes from its checkpoint each time (attempts = 3). Ollama then answers 503 (overloaded). The job waits 5 minutes instead of 30 s and shows 'attempt 4 of 4'. The next transient error fails it for good, so it gets one retry instead of three. With three reloads or leader-tab closes, the first transient error (an Ollama timeout or a server restart) fails the job at once. After a single reload, the first transient error waits 2 minutes instead of 30 s and the UI says 'attempt 3 of 4'.
  VOTE real=true sev=low: The bug is real. I traced it through /home/user/fanfic_beats/index.html.

1. **Job starts.** pump() (2257-2268) calls runJob(j). Line 2286 runs `j.status = 'running'; ... j.attempts++;`, so attempts goes from 0 to 1. Line 2287 calls `touch(j, true)`. In the leader tab, touch() (2205-2209) calls saveJob(j) at once, so IndexedDB now holds `{status:'running', attempts:1}`.
2. **Page reloads or the leader tab closes.** Nothing changes the stored job on the way out. The only unload handler (3129) just shows a prompt when there is no database, and visibilitychange (3130) only calls flushSave() for the project.
3. **The new leader takes over.** lead() reads every job from IndexedDB (2440-2442). Line 2446 runs `for (const j of Q.jobs) if (j.status === 'running') { j.status = 'queued'; j.step = ''; await saveJob(j); }`. That resets status and step but leaves attempts at 1. pump() then calls runJob again, and line 2286 runs `j.attempts++` a second time, giving 2. The job resumes from its checkpoint (`j.cp || j.phase ? 'Resuming…'`), but the restart still counts as a failed attempt. Nothing else resets attempts: grep finds it only at 2223 (create = 0), 2286 (++), 2296-2297 (read) and 2413 (manual Retry = 0).
4. **A transient error arrives.** TRANSIENT (1178) includes 'overloaded', 'timeout' and 'unreachable'. Line 2296 requires `j.attempts <= 3`, and line 2297 sets `retryAt = Date.now() + [30e3, 120e3, 300e3][j.attempts - 1]`. Line 2472 shows `attempt ${j.attempts + 1} of 4`.
   - After 1 reload (attempts = 2): waits 120 s instead of 30 s and shows 'attempt 3 of 4'.
   - After 2 reloads (attempts = 3): waits 300 s and shows 'attempt 4 of 4'. The next transient error has attempts = 4, fails the `<= 3` check and goes to 'failed' (2299).
   - After 3 reloads (attempts = 4): the first transient error fails the job at once.

Each step matches the report. A related effect: because only manual Retry resets attempts, successful automatic retries also use up the budget for later model calls in the same long job.

Severity is low. Nothing is lost: manual Retry (2413) sets attempts back to 0 and keeps j.cp, so the job resumes from its checkpoint. The effect is longer backoff waits, a wrong 'attempt N of 4' label, and a job that can fail early.
  FIX: Smallest fix: in lead() at line 2446, give back the attempt that the interrupted run used:

  for (const j of Q.jobs) if (j.status === 'running') { j.status = 'queued'; j.step = ''; j.attempts = Math.max(0, (j.attempts || 0) - 1); await saveJob(j); }

Alternative of the same size: count only transient failures, not starts. This also stops successful retries from using up the budget. Remove `j.attempts++` from line 2286, and on line 2296 change the check to `j.attempts < 3` and increment before computing the wait:

  else if (TRANSIENT.has(c) && j.attempts < 3 && !(...)) { j.attempts++; j.status = 'waiting'; j.retryAt = Date.now() + [30e3, 120e3, 300e3][j.attempts - 1]; ... }

The waits (30 s, 2 min, 5 min), the 'attempt N of 4' text at line 2472 and the fail-after-the-fourth-try limit all stay exactly as they are today when there are no interruptions.
  VOTE real=true sev=low: The bug is real. I looked for something that would prevent it and found nothing.

How it happens, in index.html:
- **Line 2286:** `runJob` runs `j.attempts++` every time a job starts, then calls `touch(j, true)` (line 2287). Line 2209 sends that straight to `saveJob` (line 2200), so the higher count is written to the IndexedDB 'jobs' store at once, with status 'running'.
- **Line 2446:** when a tab becomes leader (after a reload or after the old leader tab closes), `lead()` resets each 'running' job with `j.status = 'queued'; j.step = ''` and does not touch `attempts`. `pump()` (lines 2257-2268) then calls `runJob` again, which adds one more.
- **The only resets:** `attempts` goes back to 0 only at creation (line 2223) and on a manual retry (line 2413). Nothing resets it after a successful model call or when an interrupted job is put back in the queue.
- **No unload handler:** the only `beforeunload` handler (line 3129) handles the no-IndexedDB case and does not touch jobs.
- **The retry rule:** line 2296 checks `j.attempts <= 3`, line 2297 picks the wait with `[30e3,120e3,300e3][j.attempts-1]`, and line 2472 shows "attempt ${j.attempts+1} of 4". All three treat each interruption as a failed attempt.

Checking the report's example:
- An Ollama 503 becomes the code 'overloaded' (server.mjs:609), which is in the transient set (index.html:1178).
- Start, then two reloads: attempts = 3. The 503 then gives a 5-minute wait and "attempt 4 of 4". The retry makes attempts = 4, so the next transient error fails the job for good.
- After three interruptions, attempts = 4 when the job restarts, so its first transient error fails it at once.

Counting restarts gives no protection either. `attempts` only limits transient retries, not restarts, so a job that crashes its tab every time would be restarted forever anyway. The extra count is pure miscounting, not a deliberate safeguard.

Severity is low. Jobs fail or wait sooner than they should, the "attempt N of 4" text is wrong, and a manual Retry recovers. No data is lost.
  FIX: At index.html line 2446, take back the attempt that the interrupted run used, so the restart in runJob counts it only once:

`for (const j of Q.jobs) if (j.status === 'running') { j.status = 'queued'; j.step = ''; j.attempts = Math.max(0, (j.attempts || 0) - 1); await saveJob(j); }`

This also works when the interrupted run was itself a transient retry. For example, attempts = 2 goes back to 1, and the restart brings it to 2 again, the same as if nothing had interrupted it.

### C12 [medium/high] Account-to-browser fallback mid-queue makes jobs for other account projects fail as 'removed' and throws away their model output
file index.html:1037  sources fix:savefirst
PROBLEM: saveNow's fallback for invalid_argument (existing behaviour) sets store.kind = 'browser' for the whole session. withProject's closed path (2338-2340) and getProject/loadProject (984-985) pick storage from the current store.kind. So a job for any project that is not open, and was read from the account, ends with idbUpdate finding no record there: {code:'gone'}. The job is not marked done, so fix 3's rule holds, but the message is wrong, the paid model call is wasted, and Retry fails the same way for the rest of the session. Results stored by the open path after the switch go to the browser copy. On the next visit initStore picks account mode again and never reads that copy, while the queue in IndexedDB lists those jobs as Done.
SCENARIO: Tested (t2.js fallback). Account mode, a slow claude-engine job analysing project Z, Z not open. The open project X's save is refused with invalid_argument, so the status reads 'kept in this browser' and store.kind becomes browser. Z's job then fails with 'The project or text was removed.' Z is still in the account and its original has no analysis.
  VOTE real=true sev=medium: The bug is real. I traced it in the code and reproduced it in Chromium.

**Code path:**
1. Account mode, so `store.kind === 'account'`. A claude-engine job runs for project Z, which is not open. `jobAnalyse` (2348) calls `getProject(Z)`. Since `P.id !== Z`, it runs `flushSave()` and then `loadProject(Z)` (2310-2315). Line 984 runs `if (store.kind === 'account') return loadAccount(id);`. Z loads and `llmExtract` starts.
2. The user edits the open project X. `queueSave` -> `flushSave` -> `saveNow(X)`. `saveAccount` throws `{code:'invalid_argument'}`. Line 1036-1037 runs: `store.idb = store.idb || await idbOpen(); store.kind = 'browser'; pbase = null; await idbSaveLive(p); ... setStatus('saved', 'Your account storage refused the save, so this project is kept in this browser.'); return true;`. This switch already existed on main (old line 818) and covers the whole session.
3. The model call for Z finishes. `withProject(Z, fn)` (2325) skips the open-project branch because `P.id !== Z`. Line 2338 runs `if (store.kind === 'browser') { const u = await idbUpdate(pid, fn); ...`. In `idbUpdate`, `os.get(Z)` finds nothing in IndexedDB, so line 931 runs `if (!g.result) throw { code: 'gone' };`. The transaction aborts and the promise rejects with `{code:'gone'}`. Line 2341 rethrows `'gone'` unchanged.
4. In `runJob` (2294-2302), `'gone'` is not in `TRANSIENT` (1178), so the job gets `j.status = 'failed'` and the message `'The project or text was removed.'` (2181). The model's analysis is discarded. In the single-call path it was never checkpointed. In the multi-part path the parts stay in `j.cp`.
5. Retry in the same session fails before any model call. `getProject` -> `loadProject` line 985 (`idbGet(Z)` returns null) -> `throw { code: 'gone' }` at 2350. It keeps failing until a reload brings back account mode.

**Reproduction:** I ran the reporter's scenario with my own ports (9620/9621/9622), using `/tmp/claude-0/s/774633803909/scratchpad/wf/judge-acct-fallback-gone/t2.js fallback` with a fake `window.claude` whose `set` throws `invalid_argument` for the project doc. Output: `save ok true store browser status Your account storage refused the save...`, then `Z job [{"s":"failed","c":"gone","e":"The project or text was removed."}]`, and `Z stored in account {"an":false}`.

**Scope:**
- Z is not lost. Its account copy is untouched, but the paid model output is thrown away and the message is wrong.
- The report's second point is not new. After the fallback, results and edits for the open project go only to the browser copy, which the next account-mode visit never reads. On main the fallback already did this to the user's own edits; the queue only adds Done entries on top.
- The trigger is uncommon: the account store must refuse a save with `invalid_argument`. Because of that I rate it medium, not high.
  FIX: When the account is still connected (`store.col` is set), let closed-project reads and writes fall back to the account if this browser has no copy of the project. Two edits in index.html:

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
  VOTE real=true sev=medium: The bug is real. I found nothing that prevents it, and I reproduced it.

Code path:
- index.html:1036-1037 is the fallback in saveNow. When the account refuses a save with invalid_argument, it sets `store.kind = 'browser'` for the whole session. Only the one project it was saving gets written to IndexedDB. This fallback was already in 0b84710 (line 817-818).
- index.html:2190-2310 is the new queue. Jobs live in IndexedDB whatever the storage mode, and nothing in pump, runJob or enqueue looks at the storage mode or reacts to the fallback.
- A job for a project Z that is not open reads Z through getProject -> loadProject (984-985) and writes the result through withProject's closed path (2338-2340). Both choose storage from the current store.kind.
- After the fallback, a job that is already running reaches idbUpdate (931). IndexedDB has no record for Z, so it throws {code:'gone'}. withProject passes 'gone' through unchanged (2341), so the job fails with the 'gone' message, "The project or text was removed." (2181), and the model output is discarded.
- Retry fails the same way: loadProject -> idbGet returns null -> line 2350 throws 'gone'. This lasts for the rest of the session.
- There is no flag or special path for projects that live in the account after the fallback (grep for 'fallback' and 'store.kind =' finds nothing).

Reproduction: I ran a copy of the fix3-save t2.js 'fallback' mode with a fake window.claude, using my own ports 9620/9621/9622 (/tmp/claude-0/s/774633803909/scratchpad/wf/judge-fallback-gone-b/t2.js). A claude-engine job for project Z (not open) was running. Project X's save was refused, save returned true, store.kind became 'browser' and the status read 'kept in this browser'. Z's job then ended `failed`, errCode 'gone', "The project or text was removed.". Z's original is still in account storage with an:false.

One part of the report I don't count as a new bug: open-project results going to the browser copy, which the next visit (back in account mode) does not read. That is how the fallback already behaved before this change, and the status line tells the user.

Why medium: no user data is lost, because Z in the account is untouched. But every queued job for another account project fails with a wrong message until reload, and the model calls already in flight (up to the concurrency limit) are wasted. The fallback is also fairly likely to be set off by the queue itself, because a large analysis result is exactly what can make the account refuse the story document.
  FIX: After the fallback, choose storage per project instead of from the session-wide store.kind:

1. Add a helper near store (index.html ~804):
`const kindFor = pid => store.kind === 'browser' && store.col && !(store.local && store.local.has(pid)) ? 'account' : store.kind;`

2. In saveNow, record each project that is now kept in the browser. In the fallback (1037), before `await idbSaveLive(p)`, add `(store.local = store.local || new Set()).add(p.id);`. In the browser branch (1031), add `if (store.local) store.local.add(p.id);` so projects created after the fallback also count as browser projects.

3. In loadProject (984-985), use `const k = kindFor(id);` and test `k === 'account'` / `k === 'browser'` instead of store.kind.

4. In withProject's closed path (2338-2340), use `const k = kindFor(pid);` and branch on k instead of store.kind.

With this, a job for a project that is not open and still lives in the account reads it with loadAccount and saves the result with saveAccount, while the project that fell back keeps using IndexedDB.

### C13 [low/medium] Account closed path: save_failed can leave part of the result stored
file index.html:2339  sources fix:savefirst
PROBLEM: For a project that is not open in account mode, the result goes through saveAccount, which writes documents one after another and has no rollback. If a write fails partway, the job gets save_failed, but the documents written before the failure stay changed. For a re-analysis of the original, the stored original can end up with its new beats while some fanfics' comparisons are not marked stale. Those comparisons still point at the old event ids but show as current, which is wrong. Or everything except the project document is stored while the job says 'could not be saved' and no compare jobs are queued. The open path recovers, because P and the old store.sig make the next save write the rest. The closed path drops its copy, so nothing completes the write unless the user retries.
SCENARIO: Tested (t4.js project). Account mode. Re-analyse the original of closed project X (3 stories) with the claude engine and make the write of the project document fail. Writes: the fanfic Tam's document (stale=true) OK, the original's document (new an) OK, then the project document fails. The job ends 'failed / save_failed', yet the new beats and the stale flag are stored and no compare jobs exist. If instead a fanfic document after the original's fails (the order depends on story ids), that fanfic keeps an alignment that is not flagged stale against the new beats.
  VOTE real=true sev=low: The partial write is real. Trace, account mode, project X not open (P is another project or null), re-analysing X's original:

1. jobAnalyse (index.html:2358) calls withProject(j.pid, fn). P is not X, so the open branch is skipped and 2339 runs: `const p = await loadAccount(pid); ... r = fn(p); p.updated = nowIso(); await saveAccount(p); savedList(p);`. loadAccount (850) sets store.sig[pid] to the stored state's hashes.

2. fn (2359-2362) gives the original its new an, engine, model and analyzedAt, and for every fanfic with an alignment sets `f.al.stale = true`. That changes the original's s_ document, each such fanfic's s_ document, and the p_ document (because of `updated`).

3. saveAccount (830-835) writes one document at a time with no rollback: `for (const [k, body] of Object.entries(docs)) { ... if (prev[k] !== h) await store.col.doc(k).set(body); ... }`. store.sig[p.id] is only set after the loop. accountDocs (819-828) adds the story documents in Object.values(p.stories) order, which is the order loadAccount got them back from the storage query (857). The p_ document always comes last. So if a set() throws partway, the documents already written stay changed.

4. The catch at 2341 turns the error into `{ code: 'save_failed' }`. The throw leaves jobAnalyse before 2367, so phase is not set to 'align' and no compare jobs are added (2368-2378). save_failed is not in TRANSIENT (1178), so runJob (2299-2300) marks the job 'failed' with "The result could not be saved." The p from step 2 is dropped. Nothing writes the rest later: the project is not open, so there is no pending save, and the next loadAccount reads the partial state and re-hashes it.

What ends up stored:
- If p_ fails (it is always last): the new beats and all stale flags are stored, but the job says the result could not be saved and no compare jobs are queued. This is misleading, but the stored data is consistent.
- If the original's document comes before a fanfic's in the query order and that fanfic's write fails: the original has its new beats, and that fanfic's alignment is not flagged stale. Staleness is only read from the flag (scoreFic 1655 `if (!oa || !fa || !al || al.stale) return null;`, and 1975, 2032, 2688). Event ids are renumbered from e1 on every analysis (1293, 1341, 1587), so the old al.beats[*].o now match the wrong new beats. The scores, matrix and map then show wrong matches as current.

The open path is different: P keeps the result and the old store.sig, so the next save writes the rest (only if the tab stays open).

Why only low: a storage write has to fail partway through a run of writes. The wrong-results variant also needs that failure to be transient (network or rate limit) and to hit a fanfic's document after the original's. A size-limit failure would hit the original's growing document, not a fanfic's flag-only change. Clicking retry re-applies the result from the checkpoint and repairs it. I am confident in the mechanics; I traced them from the code and did not run them.
  FIX: Write the original's story documents last among the stories, so a partial write can only leave comparisons flagged stale against the old beats (safe, the user is asked to compare again), never unflagged against new beats. The p_ document already comes after all stories. In accountDocs (index.html:821), change
`for (const s of Object.values(p.stories)) {`
to
`for (const s of Object.values(p.stories).sort((a, b) => (a.id === p.originalId) - (b.id === p.originalId))) {`
Array sort is stable, and sigOf/saveAccount look documents up by key, so nothing else depends on this order. This covers both the closed path and an open tab that closes before its next save. Optional, so the job is not reported as failed when everything but p_ was stored: on the closed account path (2339), catch a saveAccount error and set the job to 'waiting' with a short retryAt instead of 'failed', so the write is redone automatically.
  VOTE real=true sev=low: The bug is real. I found no guard, rollback or later repair that prevents it.

- index.html:830-835, saveAccount: each changed document is written with its own `await store.col.doc(k).set(body)`. There is no batch and no rollback. `store.sig[p.id]` is only updated after every write succeeds, so a failure partway leaves the earlier writes stored.
- accountDocs (index.html:820-829) writes the stories in `Object.values(p.stories)` order, then the project doc `p_` last. loadAccount (index.html:837-849) builds `p.stories` in the order the query returns the documents, so whether the original's doc comes before or after the fanfics' docs is arbitrary.
- For a re-analysis of the original, the result function (index.html:2359-2362) changes several separate documents: the original's `s_` doc (new `an` and `analyzedAt`), each fanfic's `s_` doc that has a comparison (`al.stale = true`), and `p_` (`updated`).
- index.html:2339 handles a project that is not open in account mode: `const p = await loadAccount(pid); r = fn(p); ...; await saveAccount(p);`. On an exception, line 2341 turns it into `save_failed` and the in-memory copy `p` is discarded. `save_failed` is not in TRANSIENT (index.html:1178), so runJob (index.html:2296-2299) marks the job failed and does not retry it. `j.phase` never reaches `'align'`, so no compare jobs are queued (index.html:2367-2378).
- Nothing else catches the mismatch. The app treats a comparison as out of date only when `al.stale` is set (index.html:1655, 1780, 1852, 1975, 2032, 2140). An alignment does not record which analysis of the original it was made against. So if the original's doc is written and a later fanfic doc fails, that fanfic's comparison shows as current while pointing at event ids from the old analysis. Those ids may now name different beats, which gives wrong results.
- Opening the project later just loads this mixed state. Only a manual Retry (jobCmd retry keeps `j.cp`) runs the result function again and finishes the writes.
- The open-project path does not lose its copy: `P` keeps the change, saveNow does not call setBase after a failure, and the next save compares against the old signature and writes the remaining documents.

It is low severity because it needs a storage write on claude.ai to fail partway through (network, quota or rate limit), and the job does show as failed with a Retry option.
  FIX: Make every partial write safe by writing the original's story document after the fanfics' documents. Then a failure partway can only leave fanfics flagged stale (a safe state that also happens when a job fails). It can never leave a new analysis of the original stored next to comparisons that are not flagged stale. In accountDocs (index.html:822), change

  for (const s of Object.values(p.stories)) {

to

  for (const s of Object.values(p.stories).sort((a, b) => (a.id === p.originalId) - (b.id === p.originalId))) {

The `p_` document is already written last. A compare result and a fanfic re-analysis each change a single story document, so they need no change. A Retry of the failed job then completes the write as before.

### C14 [low/high] Open path: after save_failed the result stays in P, and a later unrelated save stores it while the job stays failed
file index.html:2330  sources fix:savefirst
PROBLEM: On the open path fn(P) runs and render() is called before the save result is known. When flushSave() returns false the job fails, but P keeps the result and nothing is rolled back. The next save from any user edit or any other job stores it. The job and the story line ('Last analysis failed: The result could not be saved') say the opposite of what is stored. For the original, the fanfics' al.stale flags get stored but no compare jobs were queued. Retry runs the model again for single-request texts.
SCENARIO: Tested (t1.js T1). The open project, browser mode, one failing put. The job is 'failed / save_failed', the in-memory analyzedAt is new and the stored one is old, so it is unsaved for now. Any later queueSave/flushSave writes all of P, including that result, and the job stays failed.
  VOTE real=true sev=low: The bug is real. I traced it in the code and reproduced it in Chromium on a scratch copy of index.html, using the quick engine, browser storage and one failing IDB put.

How it happens:
1. index.html:2358-2366 (jobAnalyse) calls withProject(j.pid, fn). The fn changes the story in place: `t.an = an; ... t.analyzedAt = j.started`. When the story is the original, it also sets `f.al.stale = true` on every fanfic.
2. index.html:2327-2330 is the path for the open project: `pushUndo(); const r = fn(P); queueSave(); render();`. So P holds the result and shows it before anything is stored.
3. flushSave (1021-1026) clears the pending save with `pendingSave = null` and chains saveNow(P). idbSaveLive's put fails. idbSaveLive calls setBase only in oncomplete (917), so pbase stays old. saveNow's catch (1039-1041) only sets the status line and returns false. Nothing puts the change back in P or arms the save again.
4. Line 2331 throws save_failed. That code is not in TRANSIENT (1178), so runJob (2296-2300) marks the job 'failed' and the 'retry soon' path is skipped. For the original, the throw comes before the addJob block, so no compare jobs are queued.
5. P's fields now differ from pbase, so P counts as having a local change. The next queueSave/flushSave (any edit, another job's withProject, enqueue's flushSave) runs serialize(P) in idbSaveLive and writes the result. rebaseLive keeps it as this tab's change.
6. storyJobText (2482) calls lastFailed(pid, sid, s.analyzedAt) (2198). analyzedAt is j.started, which is earlier than j.finished. So the 'Last analysis failed: The result could not be saved…' line stays after the result is stored.

Measured results, before the fix:
- Fanfic analysis: job failed/save_failed. In memory, analyzedAt was the new time; in storage, the old one. After an unrelated rename and save, storage held the new analyzedAt, the job was still failed, the story line still said it failed and the status line said 'Saved to this browser'.
- Original analysis: in memory, stale was [true,true,true]; in storage, [false,false,false]. After the rename it was stored as [true,true,true], with 0 compare jobs.

Consequences: there is no data loss and the stored analysis is valid. But the job record and the story line contradict what is shown and later stored. Retry runs the model again. For the original, stale flags get stored with no comparisons queued. That is why the severity is low.

Scope: this affects only the open-project path. On the not-open path (idbUpdate, or loadAccount/saveAccount), fn runs on a copy, so nothing is left behind in memory.

Caveat, a separate existing problem: saveAccount writes one doc at a time, so in account mode a failed save can still leave part of it stored.
  FIX: In withProject's open-project branch (index.html:2330-2332), note which story fields fn changed. If the save fails, put back only those fields that still hold fn's value, then throw.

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

`was` is snapshot()'s deep copy, so the in-place `f.al.stale = true` shows up as a change and is put back. structuredClone keeps P from sharing objects with the undo entry.

I checked the fix in a scratch copy. Fanfic case: memory and storage both keep the old analyzedAt, and they stay that way after a later save. Original case: stale stays [false,false,false] in memory and storage. With no failure, the job still finishes 'done' and queues its 3 comparisons.

Alternative, if the result should be kept rather than discarded: treat it as applied to the open project. Return without throwing, set a job note such as 'not saved yet', and arm the save again (pendingSave = P in saveNow's catch when p === P). This drops the 'resolves only once stored' contract, so the rollback above fits the current design better.

Scratch files: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-savefirst-open/t2.js, /tmp/claude-0/s/774633803909/scratchpad/wf/judge-savefirst-open/t3.js, /tmp/claude-0/s/774633803909/scratchpad/wf/judge-savefirst-open/site/index-fixed.html
  VOTE real=true sev=low: The bug is real. I looked for a rollback, a reload of P, or a save retry that would undo or explain the result, and found none.

The open path is index.html:2327-2333. It runs `pushUndo(); const r = fn(P); queueSave(); render();` and then `if (!(await flushSave())) throw { code: 'save_failed', ... }`. Nothing takes fn's changes back out of P:
- When saveNow fails (1028-1041), it only sets the status line and returns false. pbase keeps the pre-result base, because setBase runs only in idbSaveLive's oncomplete (919).
- runJob's catch (around 2290-2303) only marks the job failed and shows a toast. It does not reload the project.
- syncLive/rebaseLive (880-904, 941-951) keep the result. For those fields P's hash differs from the base, so they count as this tab's own unsaved change.
- The visibilitychange flushSave (3130) does nothing, because pendingSave is already null.

So any later save writes all of P with the result in it: mutate→queueSave (1076-1081), or another job's withProject on the same project. The job stays failed. The story line comes from storyJobText/lastFailed (2198, 2482). lastFailed compares against `since = s.analyzedAt`, which is j.started, while j.finished is later. So "Last analysis failed: The result could not be saved…" stays on screen after the result has been stored.

For an original, the throw at 2331 comes before the compare jobs are queued (2367-2376). The fanfics' al.stale flags are still saved and no comparisons are queued. On Retry, j.phase is not 'align', so the model runs again. For a single-request text there is no checkpoint (1309-1314), so that is a full new model call.

The non-open path is atomic by contrast: idbUpdate (924-939) aborts the transaction, so a failed save there stores nothing.

I reproduced this in Chromium against my own server on port 9640, with the quick engine and one failing `projects` put (QuotaExceededError):
- Re-analysing the original gave job `failed/save_failed`, a new in-memory analyzedAt, and the old analyzedAt in storage. The fanfic was stale in memory and not stale in storage.
- I then made an unrelated rename through mutate. After it, the stored analyzedAt was the new one and the fanfic's stale flag was stored. No compare job was queued and the job was still failed. The status line said "Saved to this browser", while the story line still said "Last analysis failed: The result could not be saved. Storage is full…".

There is no data loss: only stale job/status messages, comparisons not auto-queued, and a possible paid re-run on Retry. So severity is low.

Script: /tmp/claude-0/s/774633803909/scratchpad/wf/judge-savefirst/t.js. I stopped the server afterwards.
  FIX: In withProject's open path (index.html:2330-2331), keep a copy of P before fn runs. If the save fails, put back every story field fn changed that nothing has changed since, so a later save cannot store a result the job reports as not saved:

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

### C15 [low/high] pushUndo runs before fn, so a job that throws 'gone' leaves an undo step that does nothing
file index.html:2330  sources fix:savefirst
PROBLEM: withProject's open path calls pushUndo() and then fn(P). When fn throws {code:'gone'} because the text was removed, nothing changes, but the snapshot stays on top of ui.undo. The next Undo shows the toast 'Undone' and changes nothing. The user has to press it again to undo their real last action.
SCENARIO: Tested (t3.js). Add a fanfic with 'Save and analyse' (Ollama), then press Undo while the job runs. The fanfic goes and the job is not cancelled. The job fails with 'gone', and ui.undo grows from 1 to 2. The next undo() gives the 'Undone' toast with no change to the project.
  VOTE real=true sev=low: The bug is real; I reproduced it in Chromium.

How it happens:
1. index.html:3049 cancels a fanfic's jobs when the fanfic is removed (jobCmd('cancelwhere', ...)). undo() at 1082-1088 cancels nothing. So undoing "add fanfic" removes the story from P while its analyse job keeps running.
2. When the model call returns, jobAnalyse calls withProject(j.pid, fn) at 2358. P is the open project, so the open path at 2327-2330 runs: `await syncLive();` returns early at 947 because the stored rev equals pbase.rev, so ui.undo is not cleared at 901. Then line 2330 runs `pushUndo(); const r = fn(P); queueSave(); render();`.
3. pushUndo (1070) does `ui.undo.push(snapshot())`, a copy of the current state. fn then throws at its first statement, `if (!t) throw { code: 'gone' }` (2359). The same happens in alignJob's fn at 2398. queueSave and render are skipped, and nothing removes the snapshot.
4. The next undo() at 1084 pops that snapshot and puts it back in place of P. Nothing changes except `updated`, and the toast still says 'Undone'.

Reproduced with mock Ollama on ports 9650-9652 (/tmp/claude-0/s/774633803909/scratchpad/wf/judge-undo-gone/t.js):
- After analysing the original: undo stack 1.
- After adding fanfic 'Tam' with Ollama: 2.
- After Undo while the job ran: 1, fanfic gone.
- The job failed with errCode 'gone'.
- Undo stack is 2 again.
- The next undo() left the project the same apart from `updated`, and the stack went back to 1.

So the user has to press Undo twice to undo their real last action. No data is lost, so low severity.
  FIX: Take the snapshot before fn runs, but push it only once fn has returned. At index.html:1070 make pushUndo take an optional snapshot:
  function pushUndo(s = snapshot()) { ui.undo.push(s); if (ui.undo.length > 20) ui.undo.shift(); }
and at index.html:2330 replace `pushUndo(); const r = fn(P); queueSave(); render();` with:
  const u = snapshot(); const r = fn(P); pushUndo(u); queueSave(); render();
Both fn callbacks (2359, 2398) throw 'gone' as their first statement, before they change anything, so skipping the push on a throw is correct.
  VOTE real=true sev=low: The bug is real. In index.html line 2330, withProject's path for an open project runs `pushUndo(); const r = fn(P); queueSave(); render();`. pushUndo (line 1070) adds a deep snapshot to ui.undo straight away. If fn throws, the snapshot is never removed. Nothing before or after this call guards against that:
- Both callbacks throw {code:'gone'} before they change anything: jobAnalyse at line 2359 (`const t = p.stories[j.sid]; if (!t) throw { code: 'gone' };`) and alignJob at line 2398. So the extra snapshot is the same as the current state.
- runJob's catch (lines 2293-2303) marks the job failed and shows a toast, but never pops ui.undo. Nothing else in withProject or lockProject does either.
- undo() (lines 1082-1088) pops without checking, puts the snapshot back into P and always shows 'Undone'. Since the snapshot equals P, the user sees the toast and nothing changes. They have to press Undo again to reach their real last action.
- Nothing cancels the job in the report's scenario. Only the 'removefic' action calls jobCmd('cancelwhere') (line 3049). undo() does not, so undoing the add of a fanfic with a job running leaves the job running, and it reaches withProject with the story gone.
- If another tab removes the story, rebaseLive clears ui.undo (line 901) during syncLive. pushUndo then puts the no-op step onto the empty stack, so the Undo button is enabled but does nothing.
- If the story is already missing when the job starts, getProject throws 'gone' at line 2350 before withProject runs, so no step is added. The bug only shows when the story disappears while the model call is running, which is the reported case.

The consequence is a phantom undo step with a misleading 'Undone' toast. No data is lost, so the severity is low.
  FIX: In withProject (index.html line 2330), take the snapshot before fn runs and push it only if fn returns without throwing. Replace
  pushUndo(); const r = fn(P); queueSave(); render();
with
  const s = snapshot(); const r = fn(P); ui.undo.push(s); if (ui.undo.length > 20) ui.undo.shift(); queueSave(); render();
snapshot() makes a deep copy, so fn's changes do not affect it. This is better than popping in a catch, because pushUndo has already dropped the oldest entry when the stack holds 20.

### C16 [low/high] (Outside fix 4) A fanfic re-analysis skips its comparison because the original has a job, and nothing compares it if that job then fails or is cancelled
file index.html:2384  sources fix:order
PROBLEM: Fix 4 does not cause this. It is the closest real case to 'a compare job blocked forever by a failed or cancelled original job'. jobAnalyse (fanfic branch) checks whether any live job exists on the original. If one does, it skips alignment with the note 'it will be compared when the original is done' and finishes. The comparison only happens if that original job later succeeds and runs the insertion at lines 2368-2377. If the original job fails, gives up after its transient retries, or is cancelled, no compare job is ever created. The fanfic keeps al = null, which line 2362 cleared.
SCENARIO: Original O and fanfic F are both analysed. With conc=1, click Re-analyse on F, then Re-analyse on O, so the queue is [A_F, A_O]. A_F runs, saves F's new beats and sets F.al = null. A_O is queued, so A_F ends as 'done' with the note 'it will be compared when the original is done'. Now cancel A_O, or let it fail (for example an empty result, bad_request, or a model that does not exist). F is never compared. O still has its old, valid analysis, so a comparison was possible. The Sources card shows the generic 'Compare again' warning, so the user can recover by hand, but the promise in the job note is broken.
  VOTE real=true sev=low: I traced this by reading the code; I did not run it. With conc=1, Re-analyse on F creates A_F, which starts running. Re-analyse on O then creates A_O with a later ord, and A_O stays queued (pump line 2266, active >= Q.conc).

How A_F ends:
- blockedBy (line 2212) does not hold A_F back, because A_O has a different sid and A_F is an analyse job, not a compare.
- jobAnalyse (fanfic) calls withProject at line 2358. Line 2362 runs `else t.al = null;`, so F's matches are cleared and saved.
- info.origReady is true because O still has its old `an`, so line 2381 does not return.
- At line 2383, j.role is 'fanfic' and sid !== oid.
- Line 2384 runs `if (Q.jobs.some(k => k !== j && jobLive(k) && k.pid === j.pid && k.sid === j.oid)) { j.note = 'it will be compared when the original is done'; return; }`. A_O is queued, so jobLive is true, and A_F returns without calling alignJob.
- runJob (line 2291) marks A_F done and shows the toast with that note.

Only one code path creates a compare job on its own: lines 2368-2377, inside jobAnalyse for the original, and it runs only after A_O's extraction and withProject succeed. Every other addJob/enqueue('compare') call is a user action (lines 2677, 3039, 3043).

When A_O does not succeed:
- Cancel while queued: jobCmd line 2411 sets status 'cancelled' and does nothing else.
- Failure: an empty result throws at line 2357; bad_request, model_not_found and similar errors are thrown from llmExtract. runJob (lines 2295-2303) sets 'cancelled', 'failed', or 'waiting' then 'failed' after 3 attempts. None of these branches looks at the deferred fanfic.
- Result: F keeps al = null even though O still has a valid analysis.

Recovery and severity: the Sources card computes stale = `!s.al || s.al.stale` (line 2140) and shows the 'The original changed since this was compared' warning and a 'Compare again' button (line 2145). The user can fix it by hand, and Retry on A_O also leads to the compare. Nothing is lost beyond matches that were deliberately cleared, but the promise in the job note is broken. Severity: low.
  FIX: At index.html line 2384, queue the compare job now instead of only promising it. Put it right after the original's live job. blockedBy keeps the compare waiting while that job is live. If the original succeeds, line 2372 sees that F already has a live job and does not add a second one; the compare then runs against the new beats. If the original fails or is cancelled, the compare is no longer blocked and runs against the old, still valid analysis. Replace line 2384 with:

  const ok = Q.jobs.filter(k => k !== j && jobLive(k) && k.pid === j.pid && k.sid === j.oid).pop();
  if (ok) {
    const r = addJob({ kind: 'compare', pid: j.pid, pname: j.pname, sid: j.sid, stitle: j.stitle, role: 'fanfic', oid: j.oid, eng: j.eng, model: j.model, deep: false, ord: ok.ord });
    if (!r.dup) { const live = Q.jobs.filter(k => jobLive(k) && k !== r.job); live.splice(live.indexOf(ok) + 1, 0, r.job); setOrder(live); touch(r.job, true); }
    j.note = 'it will be compared when the original is done'; return;
  }

This uses the same insert-and-setOrder pattern as line 2377. Using the last live job on the original (`.pop()`) means the compare waits for all of them.
  VOTE real=true sev=low: I looked for a guard that would prevent this and found none, and I reproduced it.

The code path, in /home/user/fanfic_beats/index.html:
- Line 2362: the fanfic branch of jobAnalyse sets `t.al = null`.
- Line 2384: it then skips alignment whenever a live job (queued, running or waiting, per UNFIN at 2192) exists on `j.oid`. It sets the note 'it will be compared when the original is done', returns, and runJob marks the job 'done'.
- Lines 2368-2377: the only automatic follow-up is in the original's success branch, which adds compare jobs for analysed fanfics that have no live job of their own.
- Lines 2291-2307: runJob's catch and failure path only sets the status to 'cancelled', 'waiting' or 'failed'. Nothing creates compare jobs when an original analyse job fails or is cancelled.
- jobCmd 'cancel' (2409-2411) only aborts the job or marks it cancelled.
- Line 3039 ('realign') and line 2677 are user actions, not automatic.

The only recovery is by hand: the Sources card (line 2140 sets `stale` when `!s.al`, and 2144 shows the 'Compare again' warning and button), or retrying the failed original job and having it succeed.

Ordering does not prevent it. blockedBy (2212) does not hold an analyse job behind the original, so with A_F queued before A_O, A_F runs first and finds A_O live.

Reproduced with Playwright against my own mock servers (ports 9660-9662, Ollama engine, conc=1):
1. The project starts with the original and fanfic F analysed and compared (fAl=true).
2. I queued a re-analysis of F, then of the original.
3. F's job ended 'done' with the note 'it will be compared when the original is done'. A_O was then running, and the stored F had al=null.
4. I cancelled A_O. The queue went idle with no compare job, and the stored F still had al=null.

The original kept its old, valid analysis, so a comparison was possible. The page shows 'Compare again', so nothing is lost and the user can fix it by hand. Only the promise in the job note is broken, so low severity.

Script and logs: /tmp/claude-0/s/774633803909/scratchpad/wf/refute-orig-cancel/t.js. I stopped all three servers I started.
  FIX: In jobAnalyse (index.html line 2384), queue the comparison behind the original job instead of only writing the note:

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

### C17 [medium/high] After Retry, resume or a backoff wait, analyzedAt is the job's first start time, so a fresh analysis is flagged as out of date or as failed
file index.html:2360  sources fix:order,find:queue
PROBLEM: jobAnalyse stores t.analyzedAt = j.started. runJob sets j.started only once (`j.started = j.started || nowIso()`, line 2286), and the 'retry' op (line 2413), resuming after a reload or hand-off (line 2446) and the 30 s / 2 min / 5 min waits all leave it unchanged. Each new run reads the story text again in getProject (and the checkpoint is keyed by a hash of the text), but the stored timestamp is from the first run, which may be minutes or days earlier. Two checks compare against analyzedAt and both get it wrong: tabSources (line 2141) shows 'The text was edited after the last analysis' whenever textEdited > analyzedAt, and lastFailed(..., since = analyzedAt) (line 2482) can surface an older failure. The 'analysed <date>' label is wrong, and elapsed() also counts from the first start, so a 6 s run that was idle in between reads 'Done in 2 h …'.
SCENARIO: Reproduced in Chromium with the Ollama mock. Analyse the original, re-analyse it with Ollama, and press Stop while it runs (the job is now cancelled; started = 17:14:22.7). Edit the original's text (textEdited = 17:14:24.7), then press Retry on the stopped job. The job analyses the edited text and is done, but analyzedAt = 17:14:22.7, earlier than textEdited. The Sources tab shows 'The text was edited after the last analysis.' under the new analysis. The same happens when the user fixes the text after a 'prompt_too_large' or 'refused' failure and presses Retry, or edits the text while a job waits to retry. Second effect: job J1 on F fails at 10:00, job J2 on F with another engine fails at 10:05, and at 10:10 the user retries J1 and it succeeds; analyzedAt is 10:00, so lastFailed returns J2 and the card shows a red 'Last analysis failed: …' under a text that was just analysed successfully.
  VOTE real=true sev=medium: The bug is real. I traced the reported scenario through the code in index.html.

1. **First run sets the start time once.** "Re-analyse" calls `addJob` (L2223), which creates the job with `started: null`. `runJob` (L2286) then does `j.started = j.started || nowIso()`, so `started = T1`.
2. **Stop leaves it alone.** `jobCmd('cancel')` (L2410) aborts the job, and `runJob`'s catch block sets `j.status = 'cancelled'` (L2295) and `finished` (L2305). `started` is still T1, and `phase` is still `''` because the job never reached `phase = 'align'` at L2367.
3. **The edit records a later time.** `submitStory` in edit mode (L2664) runs `if (changed) s.textEdited = nowIso();`, so `textEdited = T2 > T1`.
4. **Retry leaves it alone.** The retry op (L2413) runs `Object.assign(j, { status: 'queued', attempts: 0, error: null, errCode: null, finished: null, retryAt: 0, note: '' })`. `started` is not touched. When `runJob` runs again, L2286 keeps T1 because `j.started || ...` short-circuits.
5. **The new text is analysed.** `jobAnalyse` takes the `j.phase !== 'align'` branch. `getProject` (L2349) returns the edited text. `llmExtract` builds its checkpoint key from the text: `key = hashStr(text) + ...` (L1316). The key no longer matches, so L1317 throws away the old checkpoint and the edited text is analysed from scratch.
6. **The old time is stored.** `withProject` (L2360) runs `t.analyzedAt = j.started`, which is T1.
7. **The warning appears.** In `tabSources` (L2141), `edited = s.an && s.textEdited && s.analyzedAt && s.textEdited > s.analyzedAt` is true because T2 > T1. `pend` is false because the job is done, so the card shows "The text was edited after the last analysis." under a fresh analysis of that same text. `engineLabel` (L2134) also shows T1 as the analysis date.

Two other paths reach step 6 with the same old `started`:
- A job waiting to retry after a transient error (L2297) runs `runJob` again later.
- A job resumed after a reload or hand-off is just set back to queued (L2446).

In both, if the user edits the text while the job waits (the Edit text button stays available while a job is pending), the later run reads the new text but stores the first start time.

**Second effect:** `lastFailed` (L2198) keeps a failed job only if `String(j.finished) > since`, and `storyJobText` (L2482) passes `s.analyzedAt` as `since`. Take J1 on F, which starts and fails around 10:00, and J2 on F with another engine, which fails at 10:05. J2 can be queued because `addJob`'s duplicate check (L2221) only looks at queued jobs. When J1 is retried at 10:10 and succeeds, `analyzedAt` is still about 10:00, so J2's 10:05 failure passes the filter. The card then shows a red "Last analysis failed: …" under a successful analysis.

The `elapsed()` problem (L2469) is real but only cosmetic.

No data is lost, but the user sees wrong warnings and a wrong date in a realistic flow, so medium severity is right.
  FIX: In `jobAnalyse`, take the timestamp at the moment the text is read, not when the job first started. There is no `await` between `getProject` returning and `src` capturing the text, so this time matches the text that gets analysed:

```js
const p0 = await getProject(j.pid); const s0 = p0 && p0.stories[j.sid];
if (!s0) throw { code: 'gone' };
const src = { title: s0.title, text: s0.text }; const readAt = nowIso();
...
t.an = an; ...; t.analyzedAt = readAt;   // was: j.started
```

This covers Retry, backoff waits and resume after a reload or hand-off. Edits made during the run still show the warning correctly, because `textEdited > readAt`. `lastFailed` then uses the time of the run that succeeded.

Optional: to also fix the "Done in 2 h" display, add `started: null` to the `Object.assign` in the retry op at L2413.
  VOTE real=true sev=medium: I found nothing that prevents this. In index.html, runJob (line 2286) sets `j.started = j.started || nowIso()`, so a job's start time is only recorded on its first run. Nothing resets it later:
- the 'retry' op (line 2413) resets status, attempts, error, errCode, finished, retryAt and note, but not started;
- lead() (lines 2444-2446) only turns a 'running' job back into 'queued';
- the 'now' op only sets retryAt = 0;
- the 30 s / 2 min / 5 min backoff path (lines 2295-2296) leaves started alone.

Every run, retried or resumed, reads the story text again through getProject in jobAnalyse (line 2352). The extract checkpoint is keyed by hashStr(text) (line 1316), so edited text is analysed from scratch. The result is still stamped `t.analyzedAt = j.started` (line 2360), which is the first run's start time.

submitStory (line 2664) sets `s.textEdited = nowIso()` when the text changes and does not touch existing jobs. So this sequence is enough: a job runs and then stops, fails or waits to retry; the user edits the text; the job runs again (Retry, backoff, or resume after hand-off). The new analysis covers the edited text, yet analyzedAt < textEdited. tabSources (line 2141) compares the two ISO strings and shows "The text was edited after the last analysis." The warning is only hidden while a job is pending, and none is once this one is done.

lastFailed(pid, sid, since = analyzedAt) (lines 2198 and 2482) shows any failed job with finished > since. So the report's J1/J2 case holds: J1 is retried and succeeds, its analyzedAt is J1's original 10:00 start, J2 finished at 10:05, and J2's failure appears under a fresh, successful analysis.

Two smaller effects: elapsed() (line 2469) counts from the first start, so "Done in …" includes idle time, and the "analysed <date>" label in engineLabel shows the old time.

alignJob only compares analyzedAt values for equality (oSig/fSig), so changing the stamp does not break it. No data is lost; the warnings and labels are wrong, so medium.
  FIX: In jobAnalyse, take the timestamp in the current run, just before the text is read, and store that instead of j.started:

  if (j.phase !== 'align') {
    const readAt = nowIso();
    const p0 = await getProject(j.pid); ...
    ... t.analyzedAt = readAt; ...

The time is taken before getProject, as j.started is on a first run, so an edit made while the job runs is still flagged. Resumes in the 'align' phase skip this branch, and their extract result is already stored, so they are unaffected.

Optional, for the "Done in" figure: also set j.started = nowIso() in the 'retry' op's Object.assign.

### C18 [low/high] On Node 20/22, a pipelined /api/llm request is not aborted when its connection drops, so it holds a slot and runs the model to completion
file server.mjs:404  sources fix:stream
PROBLEM: openStream (lines 404-405) notices a disconnect in two ways: the res 'close' listener, and a one-time check of req.socket.destroyed / res.destroyed when the stream opens. With HTTP/1.1 pipelining, the second request's ServerResponse waits in Node's state.outgoing and is not attached to the socket yet. When the socket closes, Node 22.23.5 (and Node 20, which has the same _http_server code) emits 'close' only on the response attached to the socket (onServerResponseClose). It does not emit it on the queued one. req 'close' does not help either: in Node 22 it fires as soon as the body has been read. If the connection drops after openStream has run for the queued request, nothing ever aborts its AbortController. It waits in the semaphore, gets the slot once the first request is aborted, calls Ollama or the Claude API and streams to a response nobody will read until generation finishes. Node 24.22.3 does emit 'close' on the queued response, so there the same request is cancelled while still in the semaphore queue.
SCENARIO: Reproduced on Node 22 against the real server.mjs, with OLLAMA_CONCURRENCY=1 and a stub Ollama that streams for 4 s and logs start/abort/finish. A raw-socket client writes two POST /api/llm requests (with x-cbm: 1) back to back on one connection and destroys the socket after 600 ms. Stub log: pipe-1 starts and is ABORTED at 0.6 s. pipe-2 then starts and 'ran to completion' (4 s). A normal fetch sent at 1.0 s got {type:'queued',ahead:1} and only started when pipe-2 finished. On Node 24 the same run shows pipe-2 never reaching the stub, and the later fetch starts at once. Consequence: an abandoned request keeps a concurrency slot and spends tokens or GPU time for a whole generation. Only a hand-written HTTP client that pipelines can trigger this. Chromium and other browsers do not pipeline HTTP/1.1, so the page itself cannot. Hence low severity. Listening on the socket's 'close' as well as res 'close' would cover it.
  VOTE real=true sev=low: The bug is real. I traced it and reproduced it on Node 22.23.5 (/opt/node22) against the unmodified /home/user/fanfic_beats/server.mjs.

Path:
1. handleLlm (server.mjs:828-831) runs `validateJob(await readJson(req))` and then `openStream(req, res)` for both pipelined requests. Node fires 'request' for the second one too: its ServerResponse is pushed to state.outgoing and is not attached to the socket, because socket._httpMessage is still res1.
2. openStream:404 `res.on('close', () => { if (!finished) ac.abort(); })` is the only abort trigger. Line 405 `if (req.socket.destroyed || res.destroyed) ac.abort();` runs once, while the socket is still alive, so it does nothing.
3. Line 836 `semaphores[job.provider].acquire(out.signal, ...)`: with OLLAMA_CONCURRENCY=1 (the default, line 59/187), request 2 waits in the queue.
4. The client destroys the socket. Node 22 emits 'close' only on socket._httpMessage (res1) through onServerResponseClose. res1 aborts, runOllama throws, `release()` (line 842) runs pump(), and the waiter for request 2 resolves with out.signal still not aborted.
5. runOllama (line 665ff) calls fetch /api/chat. `send` (line 407) quietly drops writes or buffers them, because `res.destroyed` is false for the unattached res2. Nothing ever aborts ctrl, so generation runs to the end, and the slot stays held until then.

Reproduction log (stub Ollama streams for 4 s, raw socket pipelines pipe-1 and pipe-2, destroys the socket at 0.6 s, then a fetch at 1.0 s): "START pipe-1 / ABORTED pipe-1 / START pipe-2 / FINISHED pipe-2 / START fetch-3". The fetch got `{"type":"queued","ahead":1}` and only started about 3.6 s later.

With the fix below applied to a scratch copy (/tmp/claude-0/s/774633803909/scratchpad/wf/pipeline-verify/server-fixed.mjs), pipe-2 never reaches the stub and fetch-3 starts at once.

Severity is low, as reported. Browsers do not pipeline HTTP/1.1, and the API requires the x-cbm header on a loopback-bound server, so only a hand-written pipelining client can trigger it. I did not test the Node 24 difference the report mentions, because only Node 22 is installed. It does not affect the verdict.
  FIX: In openStream (server.mjs:404), also abort on the socket's 'close', and remove that listener when the stream ends. Otherwise listeners pile up on keep-alive sockets.

  const gone = () => { if (!finished) ac.abort(); };
  res.on('close', gone);
  req.socket.on('close', gone); // a pipelined response not yet attached to the socket gets no 'close' of its own

and in end():
  end: () => {
    finished = true;
    req.socket.off('close', gone);
    clearInterval(ping);
    ...
  VOTE real=true sev=low: The bug is real. I could not find anything in the code that stops it, and I reproduced it on Node v22.23.5. package.json says engines node >=20, so Node 20 and 22 are supported.

How openStream (server.mjs 390-436) notices a dropped connection:
- Line 404: `res.on('close', ...)`.
- Line 405: a single check of `req.socket.destroyed || res.destroyed` when the stream opens.
- `send` (407-411) only checks `res.destroyed` and `res.writableEnded`.

handleLlm (828-850) calls openStream and then waits in `semaphores[provider].acquire(out.signal, ...)` (line 836). The Semaphore (341-379) only leaves its queue when the signal aborts.

What Node 22 does with a pipelined request:
- The second request's handler runs at once, but its ServerResponse waits in `state.outgoing` and is not attached to the socket.
- When the socket closes, only the attached response gets 'close' (onServerResponseClose is added in assignSocket). The waiting one never gets 'close', and `res.destroyed` stays false.
- `res.write` on a response with no socket just buffers.
- The first response never emits 'finish' on the dead socket, so the second response is never attached.
- Nothing calls `ac.abort()`. No server timeout covers this, and the Ollama idle timer does not fire while tokens keep streaming.

Reproduction (scratch dir /tmp/claude-0/s/774633803909/scratchpad/wf/pipeline-verify/):
- Setup: real server.mjs on port 9680, OLLAMA_CONCURRENCY=1, a stub Ollama that streams for 4 s and logs start, abort and finish.
- A raw socket sends two pipelined POST /api/llm requests with x-cbm: 1, then destroys the socket at 0.6 s.
- Stub log: pipe-1 starts at 1.50 s and is aborted at 2.09 s. pipe-2 then starts at 2.09 s and finishes at 6.11 s.
- A normal fetch sent at 1.0 s got `queued ahead:1` and only started at 6.11 s, after the abandoned pipe-2 had used the slot for its whole run.

Why low: browsers and undici's default fetch do not pipeline. The host check and the x-cbm header check mean only a hand-written local client can cause this. The cost is one concurrency slot held, plus tokens or GPU time, for one generation.
  FIX: In openStream (server.mjs), also listen for 'close' on the socket, and remove that listener when the response ends so keep-alive sockets do not pile up listeners:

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

### C19 [low/high] 'Last comparison failed' stays on a fanfic after a newer comparison succeeds
file index.html:2198  sources find:queue
PROBLEM: storyJobText shows lastFailed(pid, sid, s.analyzedAt): the latest failed job for the story that finished after the story's analysis time. A successful comparison does not change the fanfic's analyzedAt, and a 'Compare again' (or a compare added by the original's re-analysis) is a new job. So the old failed compare job still counts, and the red error line stays under a fanfic whose comparison is now fresh. It goes away only on 'Clear finished' or a re-analysis of the fanfic. The same happens when a fanfic's analyse job fails in its compare step (phase 'align'): analyzedAt is that job's start, so 'Last analysis failed' stays after a later successful 'Compare again'.
SCENARIO: I reproduced this in Chromium with the Ollama mock. Analyse the original and a fanfic. enqueue('compare', fid, { eng: 'ollama', model: 'missing-model' }) fails with model_not_found. Then 'Compare again' with the default model finishes (al is fresh, jobs: compare:failed, compare:done). The Sources tab still shows the red line 'Last comparison failed: That model is not installed in Ollama…'.
  VOTE real=true sev=low: The bug is real. I traced it through index.html and checked the logic in a small node script at /tmp/claude-0/s/774633803909/scratchpad/wf/lastfailed/t.js.

1. A failing compare job (C1, e.g. missing model). runJob (2295-2305) sets `j.status = 'failed'; j.error = errMsg(e, j.eng)` and then `if (!jobLive(j)) j.finished = nowIso();`. C1 stays in Q.jobs; only 'remove' and 'clear' in jobCmd (2415, 2424) take jobs out.

2. Clicking 'Compare again'. Line 3039 runs `else if (act === 'realign') enqueue('compare', sid);`. enqueue calls addJob (2220-2226), whose duplicate check only matches `j.status === 'queued'`, so a new job C2 is pushed. The failed C1 is not retried or replaced.

3. C2 finishes. alignJob (2389-2401) only does `f2.al = al;` inside withProject, so the fanfic's analyzedAt does not change. analyzedAt is only written by jobAnalyse at 2360 (`t.analyzedAt = j.started`). runJob then sets C2 to 'done' with a finished time.

4. The Sources tab draws the line. tabSources at 2143 calls `storyJobText(s.id)`, and updJobDyn at 2538 does the same. storyJobText (2478-2484) finds no pending job, then calls `lastFailed(P.id, sid, s && s.analyzedAt)`. lastFailed (2198) is `for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'failed' && (!since || String(j.finished) > since)) r = j;`. Both times are ISO strings from nowIso (468), and C1.finished is later than analyzedAt, so it returns C1. Nothing checks for a later successful job, so the page shows the red 'Last comparison failed: ...' line (marked 'bad' at 2144 and 2538) even though al is fresh.

The second case in the report also holds. In a fanfic's analyse job, withProject sets `t.analyzedAt = j.started` (2360) and then `j.phase = 'align'` (2366). If alignJob then throws, the job fails with finished later than started, which equals analyzedAt. lastFailed returns it, and a later successful 'Compare again' does not clear it.

The line only goes away after 'Clear finished' or 'Remove' of the failed job, a 'Retry' of that same job (2413 resets it to queued and it then ends 'done'), or a re-analysis that moves analyzedAt forward. Severity is low: the message is wrong and misleading, but no data is lost and the queue is not stuck.
  FIX: Change lastFailed (index.html line 2198) so a failure stops counting once a later job for the same story has succeeded. A later done job of the same kind clears it. A later done compare also clears an analyse failure that happened in its compare step (phase 'align'):

function lastFailed(pid, sid, since) { let r = null; for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'failed' && (!since || String(j.finished) > since) && !Q.jobs.some(k => k.pid === pid && k.sid === sid && k.status === 'done' && k.finished > j.finished && (k.kind === j.kind || (k.kind === 'compare' && j.phase === 'align')))) r = j; return r; }

I checked this in node. A failed compare followed by a done compare no longer shows the line. An align-phase analyse failure followed by a done compare no longer shows it. A compare that fails after an earlier success still shows the line.
  VOTE real=true sev=low: The bug is real. Nothing in the code hides an old failure once a newer job for the same story succeeds.

- **index.html:2198.** `lastFailed(pid, sid, since)` returns any job with status 'failed' for that story whose `finished` is later than `since`. It never looks at 'done' jobs, so a later success does not hide an earlier failure.
- **index.html:2482.** `storyJobText` passes the story's `analyzedAt` as `since`. Its only other early exit is `pendingJob`, which applies only while a job is still queued, running or waiting.
- **index.html:2360.** `analyzedAt` changes in one place only: `jobAnalyse` sets it to `t.analyzedAt = j.started`. `alignJob` (2387-2401), which runs compare jobs, only sets `f2.al = al` and never touches `analyzedAt`. So a successful comparison leaves `since` unchanged, and an earlier failed compare job, which finished after the last analysis, still counts.
- **New jobs, not retries.** "Compare again" (3039), "Compare all again" (3043) and the compares added after the original is re-analysed (2373) all go through `enqueue`/`addJob` and create new jobs. The 'retry' command (2413) would reuse the failed job and clear its status, but these paths don't use it. The old failed job stays in `Q.jobs` and in IndexedDB until "Clear finished" or "Remove".
- **The "Last analysis failed" case.** A fanfic's analyse job that fails in its 'align' phase has already set `analyzedAt = j.started`, and its `finished` comes later. So that failure also passes the `since` test and stays after a successful "Compare again".
- **No other guard.** The only places that set or read status 'failed' are lines 2198, 2299, 2493 and 2498. None of them clears or hides an older failure when a later job succeeds.

The only harm is a misleading red error line on the Sources tab and in `updJobDyn` (2538). No data is lost, so low severity is right.
  FIX: In index.html line 2198, ignore a failure that a later successful comparison of the same story has replaced. Keep failures from the first phase of an analysis (phase !== 'align'): a later comparison does not undo those.

function lastFailed(pid, sid, since) {
  let ok = '', r = null;
  for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'done' && j.kind === 'compare' && String(j.finished) > ok) ok = String(j.finished);
  for (const j of Q.jobs) if (j.pid === pid && j.sid === sid && j.status === 'failed' && (!since || String(j.finished) > since) && ((j.kind === 'analyse' && j.phase !== 'align') || String(j.finished) > ok)) r = j;
  return r;
}

A successful analysis already sets a newer analyzedAt, which hides older failures, so only successful compare jobs need tracking here.

### C20 [low/high] Permanent provider errors such as HTTP 402 billing arrive as stream 'api_error' with no status, so the page retries them for about 7.5 minutes
file index.html:1206  sources find:queue,find:llm,find:server
PROBLEM: runJob means not to retry 4xx api_errors: !(c === 'api_error' && e.status && e.status < 500) (line 2296). The status is only set when the local server answers with a non-200 response. handleLlm in server.mjs always answers 200 and reports model failures as an NDJSON line { type: 'error', code, message } without a status, and serverLLM turns that line into { code, message }, so e.status is never set for model errors and every stream 'api_error' counts as transient (the page's TRANSIENT set includes 'api_error'). The server maps several permanent failures to api_error: an HTTP 402 billing error (PaymentRequiredError) from the Claude API (server.mjs line 520), other unmapped 4xx errors such as 422 (line 521), Ollama 4xx statuses other than 400/401/403/404/429 (line 610), and errors Ollama reports mid-stream (line 699).
SCENARIO: The Claude API key's account has a billing or spend-limit problem. The server maps HTTP 402 to code api_error and sends it as an NDJSON error line. The job goes to 'Retrying soon' three times and waits 30 s, 2 min and 5 min. That is about 7.5 minutes of retries before the job finally shows 'Failed' with the same message; it holds a concurrency slot while each retry runs and blocks later jobs on the same text and the jobs queued behind it. Every queued Claude API job does the same, one after another, before the user sees the billing error. The same happens with Ollama when it reports a load error mid-stream or answers an unusual 4xx.
  VOTE real=true sev=low: I traced the path in the code and confirmed the server side with a live run.

1. server.mjs: handleLlm (~line 829) calls openStream(req, res) before it calls the model. openStream (line 391) runs `res.writeHead(200, {...}); res.flushHeaders();`, so the HTTP status is 200 before any model call.
2. A 402 from the Claude API is an SDK PaymentRequiredError (error.js maps `[402, PaymentRequiredError]`). The SDK does not retry 402, and retryNotice (line 463) also treats 402 as not retryable. anthropicError line 520 returns `new LlmError('api_error', 'The Claude API reports a billing problem (HTTP 402): ...')`. LlmError (line 268) only takes a code and a message; it has no status. handleLlm's catch (line 847) sends `out.send({ type: 'error', code: err.code, message: err.message })`.
   - Live check: I ran a mock that always answers 402 on port 9702 and the server on 9700. POST /api/llm returned `HTTP/1.1 200 OK` and then the line `{"type":"error","code":"api_error","message":"The Claude API reports a billing problem (HTTP 402): Your credit balance is too low"}`.
3. index.html serverLLM: `res.ok` is true, so the non-200 branch at line 1192-1195 (the only place that sets `status: res.status`) is skipped. Line 1206 runs `else if (m.type === 'error') throw { code: m.code || 'api_error', message: m.message || '' };`, which has no status. The catch at line 1215 rethrows it because `e.code` is set. llmJSON (line 1234) rethrows anything that is not invalid_json.
4. jobAnalyse line 1355 also rethrows TRANSIENT codes, so the error reaches runJob.
5. runJob line 2296: `TRANSIENT.has('api_error')` is true (line 1178). `j.attempts <= 3` holds. `!(c === 'api_error' && e.status && e.status < 500)` is true because `e.status` is undefined. So line 2297 sets `j.status = 'waiting'` and `retryAt` to now + [30e3, 120e3, 300e3][attempts-1]. The job only fails on attempt 4. That is about 7.5 minutes of waiting, plus 3 pointless extra API calls, before 'Failed' is shown.

The 4xx exemption at line 2296 can therefore only work for errors the local server returns before streaming starts. It never sees a model-level 4xx. The same applies to unmapped Claude API 4xx errors (line 521, e.g. 422) and Ollama HTTP 4xx errors other than 400/401/403/404/429 (line 610). Mid-stream Ollama errors (line 699) also count, though those may sometimes really be transient.

Overstatements in the report: a 'waiting' job does not hold a concurrency slot. It only holds one while each retry runs. Through blockedBy (line 2212) it blocks only later jobs for the same project and story (and compare jobs whose `oid` matches), not the whole queue. Every queued Claude API job hits the same error on its own. The core claim holds: a permanent billing error is retried 3 times over about 7.5 minutes instead of failing at once. That is a misleading delay, not data loss, so low severity fits.
  FIX: Carry the provider's HTTP status through the stream so the page's existing 4xx exemption works.

In server.mjs:
- Give LlmError an optional status: `constructor(code, message, status) { super(message); this.code = code; if (status) this.status = status; }`.
- In anthropicError: return `new LlmError('api_error', ..., 402)` for PaymentRequiredError (line 520), and pass `status` for the generic APIError case (line 521).
- In ollamaHttpError line 610: `new LlmError('api_error', ..., status)`.
- In handleLlm line 847: `out.send({ type: 'error', code: err.code, message: err.message, ...(err.status ? { status: err.status } : {}) })`.

In index.html line 1206: `throw { code: m.code || 'api_error', message: m.message || '', status: Number(m.status) || undefined };`

Runjob line 2296 then marks 402, 422 and other 4xx api_error results as failed at once, while 5xx and status-less errors (connection drops, mid-stream errors) are still retried.

A simpler server-only alternative: map PaymentRequiredError and other 4xx APIErrors to a non-transient code such as 'bad_request' or a new 'billing' code that errMsg handles.
  VOTE real=true sev=low: I tried to refute this and could not. The bug is real.

Code path:
- server.mjs:520-522 (`anthropicError`) maps PaymentRequiredError (402) and every other unmapped APIError, such as 422 and the 408/409 cases left after the SDK's own retries, to `new LlmError('api_error', msg)`. `LlmError` (line 263) has a code and a message but no status.
- server.mjs:610 (`ollamaHttpError`) and 699 (a mid-stream `obj.error`) do the same for Ollama.
- `handleLlm` (server.mjs:833-848) has already sent a 200 with the NDJSON stream. In its catch it sends only `{type:'error', code, message}`.
- index.html:1206 (`serverLLM`) turns that line into `{ code, message }` with no `status`. The only place that sets `status` is line 1194, which handles a non-200 reply from the local server.
- `llmJSON` (1225-1238) only re-tries `invalid_json`, so the error reaches `runJob` unchanged.
- In `runJob` (2296), 'api_error' is in TRANSIENT (1178), and the guard `!(c === 'api_error' && e.status && e.status < 500)` can never apply to a stream error. So the job goes to 'waiting' with `retryAt` set 30 s, 2 min and 5 min after attempts 1-3, and only fails after the 4th attempt.

I checked this by running server.mjs on port 9700 against mock-anthropic on 9702 with `failNext(402)`. POST /api/llm answered HTTP 200 with the body `{"type":"start",...}` followed by `{"type":"error","code":"api_error","message":"The Claude API reports a billing problem (HTTP 402): Mock failure"}`, which has no status. The README (line 100) says jobs retry only "when a model is busy or the connection drops". A billing error or a 422 is neither, so these retries go against the documented behaviour.

Two things the report overstates, which is why it stays low:
1. The user does see the message right away. While the job waits, its row shows j.error, e.g. "...billing problem (HTTP 402)... Trying again in 30 s (attempt 2 of 4)" (line 2472), and the status line shows it too (line 2481). There is no failure toast until the end, and there is a Cancel button.
2. A waiting job does not hold a concurrency slot between retries. `pump` (2262) skips waiting jobs whose `retryAt` is in the future before it counts `active`. During the wait it only blocks later jobs on the same text, or comparisons that need that original, through `blockedBy`.

A 402 is not billed, so the cost is about 7.5 minutes of delay per job before it fails.
  FIX: Pass the upstream HTTP status through the stream so the guard that already exists in `runJob` works:

1. server.mjs:263: `class LlmError extends Error { constructor(code, message, status) { super(message); this.code = code; if (status) this.status = status; } }`
2. server.mjs:520: `new LlmError('api_error', ..., 402)`
3. server.mjs:521: `new LlmError('api_error', ..., status)`
4. server.mjs:610: `new LlmError('api_error', ..., status)`
5. server.mjs:847: `out.send({ type: 'error', code: err.code, message: err.message, status: err.status })`
6. index.html:1206: `else if (m.type === 'error') throw { code: m.code || 'api_error', message: m.message || '', status: Number(m.status) || 0 };`

Also keep 408 and 409 retryable, since the SDK treats them as retryable. In index.html:2296, change the guard to `!(c === 'api_error' && e.status && e.status < 500 && e.status !== 408 && e.status !== 409)`.

With this change, 5xx errors and Ollama's mid-stream errors (no status) are still retried, while 402, 422 and other 4xx errors fail at once.

### C21 [low/medium] enqueue reads the story before an await and the project after it, so a project switch files the job under the wrong project
file index.html:2232  sources find:queue
PROBLEM: enqueue reads s = P.stories[sid] and then awaits flushSave(). After that it builds the job from the current P: pid: P.id, pname: P.name, oid: P.originalId, with the old sid and s.title. If the user opens another project during the save, the job is filed under the new project with a story id that does not exist there. The job fails with 'The project or text was removed.' and the analysis the user asked for is never queued.
SCENARIO: On claude.ai (account storage, where each save is several network writes), click 'Analyse all not yet analysed' on a project with several texts. The loop awaits enqueue, and each enqueue awaits flushSave. Pick another project in the project menu during the loop. The enqueue that is waiting in flushSave at that moment adds a job with pid = the new project and the old sid, and that job fails as 'gone'.
  VOTE real=true sev=low: The bug is real, but it does not happen the way the report describes. It needs one more event: a second save of the old project queued while the new project loads.

Code path in index.html, enqueue (2228-2252):
- 2232 `const s = P.stories[sid]; if (!s) return null;` reads the story from project A.
- 2240 `await flushSave();`
- 2242 and 2245 read `P` again after the await: `j.pid === P.id`, and `addJob({ kind, pid: P.id, pname: P.name, sid, stitle: s.title, role: s.role, oid: P.originalId, ... })`.

Why the literal scenario is safe (the enqueue that is waiting when the user switches):
- flushSave (1021-1026) returns the shared `saveChain`, and the chain only grows.
- openProject (2869-2879) first calls `await flushSave()`. It gets the same or a longer chain, registered after enqueue's await, so enqueue resumes first while `P` is still A.
- openProject sets `P = r` only after another await (`lockProject(id, ... loadProject(id))`, 2875).
- With nothing more pending, the rest of the queueall loop (3043) runs in microtasks before B loads. All jobs go to A.
- The control run confirmed this: switching during a 1.5 s save filed all three jobs under A, and all finished.

When it does fail:
- A save of A is added to saveChain after openProject's flushSave call and before a later enqueue's flushSave. For example, a running job's result lands through withProject (2293-2296: `pushUndo(); fn(P); queueSave(); ... flushSave()`) while A is still open during B's load.
- That later enqueue reads `s` from A, then awaits the new save (C2).
- loadProject(B) finishes first and sets `P = B`.
- enqueue resumes and builds the job with B's id, name and originalId, but A's sid and title.
- jobAnalyse (2349-2350) calls `getProject(j.pid)`, gets B, and `p0.stories[j.sid]` is undefined, so it throws `{ code: 'gone' }`. The job fails with "The project or text was removed."

Reproduced in Chromium (browser storage, project saves delayed 1.5 s to stand in for account storage, quick engine):
1. Pending edit in A.
2. Click 'Analyse all not yet analysed'.
3. Choose B in #projSel.
4. A withProject on A (standing in for a job result) lands.
Result: job `{pid: B, pname: 'Project B', sid: 'sx1', stitle: 'Fic one', status: 'failed', err: 'The project or text was removed.'}`. The next text was skipped without a message, since `P.stories[sid]` is null in B. The completion toast still counted the failed job as queued.

No data is lost or damaged. The misfiled job throws before writing anything, because story ids are random. The window needs three things together: a pending save, a project switch, and a job result landing on the old project. So the severity is low.

Scratch files: /tmp/claude-0/s/774633803909/scratchpad/wf/enqueue-race/race.js (control run and race run) and /tmp/claude-0/s/774633803909/scratchpad/wf/enqueue-race/race_fixed.js (the same race with the fix patched in through the route; the job goes to A and finishes as done).
  FIX: In enqueue (index.html), keep the project object read before the await and use it, not `P`, afterwards. The job is then filed under the project the user asked about, even if it is no longer open; withProject already handles projects that are not open.

2232: `const p0 = P, s = p0.stories[sid]; if (!s) return null;`
2242: `... j.kind === kind && j.pid === p0.id && j.sid === sid ...`
2245: `const { job, dup } = addJob({ kind, pid: p0.id, pname: p0.name, sid, stitle: s.title, role: s.role, oid: p0.originalId, eng, model, deep });`

Verified with the race test: the job goes to project A and finishes. A separate, smaller issue remains: once `P` changes, the queueall loop at 3043 still skips the old project's remaining texts without a message. To fix that too, let enqueue take the project id from the caller instead of reading `P` again on each pass.
  VOTE real=true sev=low: The bug is real, but only in a narrower case than the report describes. The exact scenario in the report does not happen.

Why the reported scenario does not happen (switching to another stored project while the loop waits in flushSave):
- openProject (index.html:2869-2875) starts with its own `await flushSave()`. That returns the same saveChain promise the waiting enqueue is on, or a longer one. The enqueue registered on it first, so it resumes first and files its job under the old project.
- P is replaced only after loadProject finishes. That is an IndexedDB or window.claude read, which completes in a later task. The rest of the "Analyse all" loop (index.html:3043) runs as microtasks before then. In a tab that is not the leader, each enqueue yields at saveJob, so P can change between two enqueues. The next enqueue then reads the new P and returns null at line 2232. It never builds a mixed job.
- I checked this in Chromium. A 1.5 s delay was injected into saveNow and 0 or 300 ms into loadProject. Four runs (no save pending, save in flight, a faster load, and picking the project before clicking "Analyse all") all filed every job under its own project.

Where the bug does happen: the gap between line 2232 (`const s = P.stories[sid]`), the `await flushSave()` at 2240, and the use of P.id, P.name and P.originalId at 2242/2245 matters when P is assigned in the same step that follows a flushSave:
- openProject('example') sets `P = makeSample()` straight after its await (line 2871).
- importProject (line 2900) does the same.
- It also happens when a second save is chained onto saveChain after the click, for example a job result saved by withProject (lines 2330-2331).

Reproduced in two ways, with "Example: Romeo and Juliet" picked from #projSel:
- (a) Click "Analyse all". While enqueue 1 waits on a save, make one more edit, then pick the Example.
- (b) Make an edit, pick the Example while that save is still running, then click "Analyse all" on the old project, which is still on screen.

Both give a job `{pid:'example', pname:'Romeo and Juliet…', sid:'spAf0'}` whose sid belongs to the old project. getProject('example') then returns null, so the job fails as 'gone'.

Related problem in the same loop: the loop keeps going after P has changed. The next enqueue sees P.sample at line 2231 and calls materialize() and queueSave(). The Example is then saved as a new, unwanted project. This happened in all three runs that picked the Example.

Severity is low. It needs an Example or import switch, or a chained save, landing during a save that is already running, and the only cost is a failed job and a stray project copy. No user data is lost.
  FIX: In enqueue (index.html:2232), capture the project before the await and use the captured copy afterwards:
  const p = P; const s = P.stories[sid]; if (!s) return null;
then at 2242 use `j.pid === p.id` and at 2245 use `addJob({ kind, pid: p.id, pname: p.name, sid, stitle: s.title, role: s.role, oid: p.originalId, eng, model, deep })`.

Also stop the loop at 3043 once the user has switched project:
  let n = 0; const p0 = P; for (const x of list) if (P === p0 && await enqueue(...)) n++;

I tested both changes together. All runs filed every job under its own project, and the Example was no longer saved as a new project.

### C22 [high/medium] The page drops the server's 'context overflow' warning, so Ollama analyses of text that did not fit are saved without notice
file index.html:1205  sources find:llm
PROBLEM: serverLLM keeps the whole done line but only reads text, usage and model from it (lines 1205, 1221-1223). server.mjs:734 adds `warning` to the done line when prompt_eval_count reaches 98% or more of num_ctx, which means Ollama dropped the start of the prompt to make it fit. Nothing in index.html reads `warning` (grep finds no use). engLimits (1150-1151) sizes Ollama requests at 3.2 characters per token, so this warning is the only safety net when that estimate is wrong.
SCENARIO: Ollama engine with the default OLLAMA_NUM_CTX=16384, so engLimits allows about 26,600 characters per request. A Chinese, Japanese or Korean fanfic of 20,000-26,000 characters (common on AO3) is about 1-1.5 characters per token, so roughly 15-25k tokens, and with the instructions it overflows 16k. Ollama truncates the prompt from the front, which removes the instructions and the opening of the story. The schema still forces valid JSON, the reply arrives with done_reason 'stop', and the server attaches `warning`. llmExtract stores beats for the tail of the story only. The job reports 'Analysed …' with no warning, and scores and comparisons are computed from that partial map. The same happens to align and consolidation prompts that overflow, and to English text when engLimits used the wrong num_ctx (see the page-load num_ctx race finding).
  VOTE real=true sev=medium: Confirmed by reading the code. I did not run it, because the code path is clear and the server half is already covered by a test.

1. Server side. `runOllama` sends the request with `options: { num_ctx: o.numCtx, ... }` (server.mjs:659). After the stream ends, it sets `full = input >= 0.98 * o.numCtx` (727). It throws only when `done_reason === 'length'` (728-732). Otherwise it builds `result` and adds `if (full) result.warning = 'The prompt used ... so Ollama may have cut the start of the text to fit...'` (734). `handleLlm` then sends `out.send({ type: 'done', ...result })` (840), so the warning reaches the page. test/server.test.mjs:336 asserts `full.last.warning` matches /context/.

2. Page side. In `serverLLM`, the line handler keeps the whole message with `else if (m.type === 'done') done = m;` (index.html:1205). After the stream it does only `ctx.usage(done.usage); if (done.model) ctx.started(done.model); return done.text;` (1221-1223). `llmJSON` returns `parseLoose(...)` of that text (1235). `grep -n warning index.html` finds nothing, so the field is never read. `jobCtx` (2271-2282) has no hook for warnings either. `runJob` marks the job 'done' and shows the toast "Analysed “…”" (2290-2292).

3. Reachability. With the default num_ctx of 16384, `engLimits('ollama')` gives room = 16384 - 6553 = 9831, so max = floor(8331 * 3.2) = 26,659 characters (1146-1153). `llmExtract` sends any text up to `lim.max` in a single request (1308-1312). A CJK story of about 20-26k characters is roughly 15-26k tokens, depending on the tokenizer. `extractPrompt` puts the instructions before the story (1241ff), so a prompt that overflows has its instructions and opening cut by Ollama's front truncation (the default). Generation then continues through context shift, `done_reason` is 'stop', and the schema-constrained JSON still parses. The only signal is the warning that the page drops. The partial analysis is stored and used for scores and comparisons, and the job says 'Analysed' with no notice. The part-by-part path (1322) and the consolidate/align calls go through the same `serverLLM`, so they lose the warning the same way.

Severity: medium rather than high. This bug does not cause the overflow itself; it removes the only notice of it. Results are silently wrong in a realistic case (CJK text with the default settings), but the fix only makes the problem visible.
  FIX: Pass the warning from serverLLM to the job and show it when the job finishes. The result line and toast already display `j.note`, so attaching the warning there is enough.

1. In `jobCtx` (index.html ~2279), add a hook:
`warn: w => { if (typeof w === 'string' && w) { j.warn = w; touch(j, false); } },`

2. In `serverLLM`, after `ctx.usage(done.usage);` (1221), add:
`if (done.warning && ctx.warn) ctx.warn(String(done.warning));`

3. In `runJob`, after the job succeeds (just before the toast at 2292), add:
`if (j.warn) j.note = (j.note ? j.note + '; ' : '') + 'check the result: ' + j.warn;`
Then call the toast with `err = !!j.warn` so it stays up longer.

Also reset it at start: add `j.warn = '';` next to `j.error = null` in `runJob` (2286). The note is saved with the job and broadcast, and the done line (2474) shows it in every tab.

Optional: keep the warning in `ctx.cp` so it survives a resume between parts.
  VOTE real=true sev=high: The report is right. I looked for anything that reads the warning or stops the overflow first and found nothing.

1. The server sends the warning. In server.mjs, runOllama sets `full = input >= 0.98 * o.numCtx` (around line 726). It throws only when `done_reason === 'length'`. Otherwise it returns the result with `result.warning` attached (line 734), and handleLlm sends it as `out.send({ type: 'done', ...result })` (line 840). test/server.test.mjs:336 checks that `full.last.warning` is present on a 'done' line.

2. The page ignores it. In index.html, serverLLM keeps the 'done' line (line 1205) and then only calls `ctx.usage(done.usage)`, `ctx.started(done.model)` and `return done.text` (lines 1221-1223). `grep warning index.html` finds nothing. llmJSON passes the text to parseLoose, and the job ends in runJob (around line 2290) with status 'done' and the toast "Analysed …". Nothing in jobCtx (lines 2271-2283) carries a warning, and the job's note is set elsewhere for other purposes (lines 2378-2399).

3. Nothing upstream prevents the overflow. engLimits (lines 1146-1153) estimates 3.2 characters per token. With num_ctx 16384: room = 16384 - 6553 = 9831 tokens, and max = (9831 - 1500) * 3.2 = 26,659 characters. llmExtract (line 1309) sends any text up to that length as one request. Nothing in the page adjusts for CJK text, which runs about 1-1.5 characters per token. So a 20-26k character Chinese or Japanese text is about 15-25k tokens and goes out as a single request that overflows 16k. engLimits also falls back to 16384 when SRV.cfg is not loaded yet.

4. Ollama's default chat behaviour fills the gap silently. With truncate and shift on by default, it cuts tokens from the start of the prompt, keeping only a few. The page's prompts put the instructions before the story, so the instructions and the opening of the story are dropped. The JSON schema still forces a valid reply with done_reason 'stop', so neither the 'truncated' error path nor the invalid_json retry catches it. The partial map is saved as complete, and scores and comparisons are then computed from it. The same applies to align and consolidate prompts.

5. README.md:83 says "The app splits long stories ... into pieces that fit". That is not true for such texts, and the server warning was the only safety net.

I did not run it end to end; this is from reading the code.
  FIX: In index.html, serverLLM, right after `ctx.usage(done.usage); if (done.model) ctx.started(done.model);` and before `return done.text;`, add:

  if (done.warning) throw { code: 'truncated', message: done.warning };

'truncated' is not in TRANSIENT, so the job fails instead of saving a map built from a cut prompt. errMsg already shows a num_ctx hint for 'truncated' on Ollama. Optional follow-up: on this error, llmExtract and the align path could retry with smaller parts (for example halve lim.part). An extra hardening step is a lower characters-per-token figure in engLimits when the text is mostly CJK.

### C23 [medium/medium] An empty or unusable reply for one part or one compare window is saved as finished and leaves a silent gap
file index.html:1324  sources find:llm
PROBLEM: Single-request extraction throws 'empty' when no events come back. In the multi-part path, though, cleanAn on a reply such as {} or {"events":[]} gives an empty analysis that is stored in cp.parts[i] and checkpointed. The final 'empty' check only fails when every part is empty. llmAlign has the same problem: cp.done[k] = r || {} (line 1443) accepts a window whose beats array is empty or whose ids do not parse ("Fic 3", "3", "e3"). cleanAl then fills every missing fic beat with rel 'new', sim 0 and every canon beat with omitted, and stores the result as a normal comparison. cleanAl also keeps the first answer for each fic id without checking the window range, so an out-of-range id in window 0 overrides the window that actually lists that event.
SCENARIO: A small local Ollama model returns {"summary":"…","events":[]} for part 3 of 5 of a long original, or {"beats":[]} for compare window 2. The checkpoint marks that step done, so a retry does not redo it. The job ends 'done'. The timeline has no beats between, say, 40% and 60%, or the comparison shows every fic event in that window as invented with 0 similarity. Beats kept, invention and order scores are skewed, and the user sees no error.
  VOTE real=true sev=medium: I traced each part of the report through index.html and ran the extracted cleanAn and cleanAl on the reported inputs. Every claim matches the code, but the failure only happens when the model sends back an empty or wrongly numbered reply.

**Extraction**
1. On Ollama, a text longer than about 26k characters (numCtx 16384, lines 1146-1151) is split into parts.
2. Line 1324 stores whatever cleanAn returns: `cp.parts[i] = cleanAn(await llmJSON(...), { a, b }); await ctx.save();`
3. The schema allows an empty list. `SCH.extract.events` is `arr(...)` with no minItems (line 1166), so constrained decoding accepts `{"summary":"…","events":[]}`. The 'claude' engine uses no schema at all (line 1231), so a reply that renames the key also ends up empty.
4. cleanAn turns that into `{..., events: []}`. The object is truthy, so on resume `if (cp.parts[i]) continue;` at line 1322 skips that part.
5. The only emptiness check is line 1343, `if (!events.length) throw { code: 'empty' }`, and it fails only when every part is empty. Line 2357 makes the same all-parts check.
6. runJob (line 2291) then marks the job 'done', so the timeline has a gap and no error is shown. The single-request path, by contrast, throws on an empty result (line 1312).

**Compare windows**
1. Line 1443, `cp.done[k] = r && typeof r === 'object' && !Array.isArray(r) ? r : {}`, accepts `{"beats":[]}` (`SCH.alignBeats` has no minItems) and checkpoints it.
2. Line 1446 joins every window's beats with no check that each id falls inside its window.
3. In cleanAl, ids are parsed with `^F(\d+)$` (line 1452), and `if (!f || beats[f]) continue;` (line 1457) keeps the first entry for each id.
4. Line 1463 then marks every fic event that got no entry as `{o:null, rel:'new', sim:0}`. Line 1467 marks every canon event nothing matched as omitted.
5. alignJob stores that result as a normal comparison (line 2400).

**Test run** (`/tmp/claude-0/s/774633803909/scratchpad/wf/verify-empty-part/t.js`)
- `cleanAn({events:[]},{a:40,b:60})` returns a truthy object with `events: []`.
- An out-of-range F3 in window 0 wins over the correct F3 from window 1 (F3 ends up 'new' with note 'halluc').
- The id "Fic 3" does not parse, so every fic beat becomes 'new' with sim 0.

**Limits on the claim**
- It needs a misbehaving model: an empty array, ids in the wrong format, or ids outside the window. That is plausible for small local models under constrained decoding.
- The non-windowed compare path has no validation either, so the windowed path is no worse there.
- An empty part is not always an error. splitText (lines 1296-1303) can leave a tiny last part, and front matter can really contain no events. So throwing 'empty' for every empty part would make valid jobs fail.
  FIX: **Extraction (line 1324).** Do not store an empty reply for a part that has real text. Ask once more, then fail:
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
  VOTE real=true sev=medium: The report is real. I looked for a guard that would stop an empty part or window from being saved as finished and found none. I also ran cleanAn and cleanAl on sample replies in node (/tmp/claude-0/s/774633803909/scratchpad/wf/empty-part/t.js) to confirm.

**Extraction, index.html:1324**
- `cp.parts[i] = cleanAn(...)` is stored and checkpointed by `ctx.save()` at 1325 without checking the events.
- `cleanAn({summary:'x',events:[]},{a:40,b:60})` returns `{summary:'x',…,events:[]}`. That object is truthy, so on resume `if (cp.parts[i]) continue` (1322) skips the part for good.
- The only checks on empty results are 1343 (`if (!events.length)` over the merged parts) and jobAnalyse 2357 (`if (!an.events.length)`). Both fail only when every part is empty.
- Nothing upstream stops an empty list. SCH.extract (1157-1168) has no minItems, so constrained output from Ollama or the Claude API may legally return `events:[]`. llmJSON (1225-1238) only retries on invalid_json. jobAnalyse (2346-2366) stores `t.an = an` without any coverage check.

**Compare windows, index.html:1443**
- `cp.done[k] = r && typeof r === 'object' && !Array.isArray(r) ? r : {}` accepts `{beats:[]}` or beats with ids that do not parse.
- In cleanAl, line 1463 fills every missing fic event with `{o:null, rel:'new', sim:0}`, and 1467 marks every unused canon beat as omitted. I checked: `cleanAl({beats:[]},…)` makes every fic beat 'new' with sim 0.
- alignJob (2389-2400) stores `f2.al = al` with no check, so the job ends 'done' and no error is shown.

**Out-of-range ids win over the right window**
- Line 1446 merges all windows' beats in window order (`cp.done.flatMap`).
- cleanAl line 1457 keeps the first entry for each fic id (`if (!f || beats[f]) continue`) and never checks the window's range.
- I checked: window 0 inventing `{fic:'F3',rel:'new'}` while window 1 gives `{fic:'F3',canon:'O3',rel:'same',sim:.9}` ends with e3 = new, sim 0.

**What changed on this branch**
- On main, aiExtract already merged empty parts silently, with no throw at all, so part of this is older.
- This branch adds the checkpoint that makes an empty part permanent within a job.
- It also adds the windowed compare, which is where an empty window and the out-of-range override come from.
- The effect is a silent gap in the timeline, or a window of 'new' sim-0 beats, which skews the kept, invented and order scores with no error shown.
  FIX: 1. In llmExtract (index.html:1324), check the part before storing it:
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

### C24 [low/high] The compare checkpoint key holds only the number of windows, not where they start and end, so a resumed job can skip fic events
file index.html:1436  sources find:llm
PROBLEM: key = hashStr(full) + '|' + wins.length. The window bounds come from lim.align, which for Ollama depends on num_ctx. cp.done[k] is indexed by window number. After a resume where the bounds moved but the count stayed the same, finished windows are reused with their old ranges and the remaining windows use the new ranges. Fic events that fall between the two are never sent; cleanAl fills them with rel 'new' and sim 0. Overlapping events are kept from the first answer.
SCENARIO: A compare job with two windows, [F1..F10] and [F11..F20], finishes window 0 and then fails in window 1 ('truncated' or a transient error). The user changes OLLAMA_NUM_CTX in Engine settings, or the page-load race changes the limits, and retries. The new limits give windows [F1..F12] and [F13..F20], still two, so the key matches. Window 0 is reused (it covers F1..F10) and only F13..F20 are requested. F11 and F12 are stored as invented beats and nothing reports the gap. The extract key avoids this by including lim.part.
  VOTE real=true sev=medium: The bug is real. I traced it in /home/user/fanfic_beats/index.html.

1. Where the window bounds come from. llmAlign (1421) reads `lim = engLimits(ctx.eng)`. For Ollama, engLimits (1146-1151) works lim.align out of `SRV.cfg.ollama.numCtx`. The windows are built at 1431-1435 from `avail = Math.max(1500, lim.align - base)`, so their bounds depend on num_ctx.

2. The checkpoint key ignores those bounds. Line 1436 is `const key = hashStr(full) + '|' + wins.length;`. `full` is `alignPrompt(o, f, null)`, which only changes with the two texts. Line 1437 keeps the old cp whenever kind and key match. Line 1440 skips any window k with `cp.done[k]` set. Line 1446 joins every stored window's beats by index.

3. The checkpoint survives into the retry:
- The job context starts from it (`cp: j.cp`, 2273) and saves it after each window (`save: ... j.cp = ctx.cp`, 2280).
- A failure does not clear it (2293-2303).
- `retry` (2413) is `Object.assign(j, {status:'queued', attempts:0, ...})` and does not touch cp.
- A transient error moves the job to 'waiting' with cp kept (2297).

4. The trigger the app itself suggests. A 'truncated' error is not in TRANSIENT (1178), so the job fails. For Ollama the message (2175) says "Raise the context size (num_ctx) in Engines". Saving the settings sets `SRV.cfg = j` (2844), so the next run gets a larger lim.align.

5. Concrete numbers. I took the windowing code verbatim, with base = 11000 and 120 fic events of 400 chars each (script at /tmp/claude-0/s/774633803909/scratchpad/wf/align-cp-key/sim.js):
- num_ctx 16384 gives windows [0,47], [47,94], [94,120].
- num_ctx 18432 gives [0,56], [56,112], [112,120].

There are three windows both times, so the key matches. Say windows 0 and 1 finished (F1..F94) and window 2 was cut off. After raising num_ctx and retrying, only window [112,120] is requested. F95..F112 are never sent to the model.

6. What gets stored. In cleanAl, line 1463 (`if (!beats[e.id]) beats[e.id] = { o: null, rel: 'new', sim: 0, note: '' }`) fills the gap as invented beats with sim 0. Line 1467 may wrongly list as omitted the canon events those fic events matched. Nothing reports the gap.

If num_ctx is lowered instead, windows can overlap. Line 1457 (`if (!f || beats[f]) continue`) then keeps the first answer, which is mostly harmless.

The same thing can happen if num_ctx changes while a job waits 30 s to 5 min after a transient error. The extract path avoids this because its key includes lim.part (1316).

Severity: the stored results are silently wrong (scores drop and phantom new beats appear). It needs Ollama, a fic long enough for several windows, a failure after the first window, a num_ctx change and an unchanged window count. The app's own truncation message leads the user to that sequence, so I rate it medium rather than low.
  FIX: On index.html line 1436, put the window bounds in the key. The windows are contiguous from 0 to nF, so their end points identify them:

    const key = hashStr(full) + '|' + wins.map(w => w[1]).join(',');

A checkpoint is then reused only when every window has the same bounds. If the bounds change, the compare starts over. Checkpoints already saved under the old key format are simply discarded. A coarser alternative, mirroring the extract key, is `hashStr(full) + '|' + lim.align + '|' + wins.length`.
  VOTE real=true sev=medium: The bug is real. I found nothing that prevents it.

- **The key ignores the window bounds.** In llmAlign (index.html:1429-1437) the windows come from `lim.align`, which comes from engLimits('ollama') (1146-1151) and depends on SRV.cfg.ollama.numCtx. The key at 1436 is `hashStr(full) + '|' + wins.length`. `full` is alignPrompt(o, f, null) (1423), which does not depend on the limits, so the key records only how many windows there are, not where they start and end.
- **Finished windows are reused by position.** 1437 keeps ctx.cp when the key matches, and 1440 skips any k where cp.done[k] is set. So a window finished under the old bounds is reused, and the remaining windows are requested with the new bounds.
- **The gap is hidden.** cleanAl (1455-1463) fills every fic event that has no answer with `{o:null, rel:'new', sim:0}`. Where windows overlap, the first answer wins (`beats[f]` continue at 1457). Nothing reports the missing events.
- **Nothing resets the checkpoint.** ctx.cp comes from j.cp (2273). It is cleared only when the job finishes (2291) or switches to the align phase (2367). The retry command (2413) keeps j.cp, and so does the 'waiting' path (2296-2297), which resumes after 30 s, 2 min or 5 min.
- **The new limits do reach the leader tab.** saveEngines sets SRV.cfg = j (2844), and probeServer refreshes SRV.cfg every 60 s (1108, 3172).
- **The trigger is the app's own advice.** The 'truncated' message for Ollama (2175) says "Raise the context size (num_ctx) in Engines", which is exactly the change that triggers this before a retry.
- **Reproduced in a simulation.** I copied the window loop and engLimits into /tmp/claude-0/s/774633803909/scratchpad/wf/align-cpkey/w.js and ran it with 100 events of 250 characters and a base of 15000. At num_ctx 16384 the windows are [[0,59],[59,100]]. At num_ctx 20480 they are [[0,90],[90,100]]. Both have 2 windows, so the key matches.

Scenario: window 0 (F1..F59) finishes, then window 1 fails with 'truncated'. The user raises num_ctx to 20480 as the message suggests and clicks Retry. cp.done[0] is reused and only F91..F100 is requested. F60..F90 (31 events) are stored as 'new' with sim 0. The scores and the matrix are wrong and nothing warns the user.

It is the same if a transient error puts the job in 'waiting' and num_ctx changes before it resumes. The extract checkpoint avoids this because its key includes lim.part (1316).

Only Ollama is affected: other engines have a fixed align of 600000. The result can be fixed by comparing again, so I rate it medium rather than high. Compare jobs created from an analyse job (2373) run through the same alignJob path, so they are affected too.
  FIX: At index.html:1436, put the window bounds in the key instead of the window count:

const key = hashStr(full) + '|' + wins.map(w => w[1]).join(',');

Every window starts where the previous one ended, so the list of end indices fixes every bound. If the bounds change, the checkpoint is discarded and every window is requested again; if they do not, the finished windows are still reused. Checkpoints saved with the old key format stop matching once, and those jobs restart their comparison from the first window.

### C25 [low/high] Long stories can merge to more than 14 characters, and beats then point at characters that were dropped (also in main)
file index.html:1342  sources find:llm
PROBLEM: The part merge assigns ids c1..cN to every distinct name it sees across parts, but out.chars keeps only chars.slice(0, 14). Events keep chars and drivers that point at c15 and later. The UI shows raw ids ('c15') as character tags (charName falls back to the id). The full listing used in compare prompts writes 'undefined <why>' for those drivers (evListLine, line 1370). cleanAl can never map those characters.
SCENARIO: A novel-length original is split into 8 parts, each naming up to 12 characters, with name and alias variants such as 'Mara' and 'Mara Vell' counted separately. That gives more than 14 merged characters. Beats in later parts tag 'c17', and the compare prompt reads 'Why: undefined wants revenge'. Main has the same code, but this change restructured it and left the behaviour as it was.
  VOTE real=true sev=low: The bug is real, and main has it too: line 1342 is the same in HEAD. I traced the path for a long original read in parts.

1. llmExtract (index.html:1307) splits a text longer than lim.max into parts. Each part goes through cleanAn (1273). cleanAn keeps up to 14 characters per part (`A(r.characters).slice(0, 14)`, 1276) and gives them part-local ids c1..cN.

2. The merge loop (1325-1335) runs once per part. A name or alias it has not seen yet gets a new global id: `tgt = { ...c, id: 'c' + (chars.length + 1), ... }; chars.push(tgt);` (1330). So `chars` can grow without limit: c15, c16 and so on.

3. Events are remapped to those global ids at 1334: `chars: e.chars.map(c => remap[c]).filter(Boolean), drivers: e.drivers.map(d => ({ ...d, c: remap[d.c] })).filter(d => d.c)`. The filter only drops ids that did not remap. It never checks whether the id survives the cut.

4. Line 1342 then cuts the list: `chars: chars.slice(0, 14), events`. Nothing between 1342 and `return out` (1367) filters event chars or drivers. jobAnalyse (2356-2359) stores `an` on the story as it is (`t.an = an`).

The consequences claimed in the report all follow:
- charName (2008) is `(...find(c => c.id === id) || {}).name || id`. charsHtml and driversHtml (2009-2010) therefore show raw tags like 'c17'.
- evListLine (1370) builds `(an.chars.find(c => c.id === d.c) || {}).name + ' ' + d.why`. The compare prompt then says 'Why: undefined wants revenge'.
- cleanAl (1453) maps OC/FC numbers only into an.chars, so the dropped characters can never be compared.
- The quick-align path (1603) also falls back to the raw id.

The cut is first-seen order, so the characters dropped are the ones introduced late, such as a late antagonist, however important they are.

I confirmed this by running the real cleanAn from index.html plus a copy of the merge loop on 8 parts with 4 distinct characters each. That gave 32 merged characters, of which 14 were kept. Events in parts 4 to 8 pointed at c16, c17, c18, c20 and others, and the driver line read 'undefined wants revenge'. The scratch script is /tmp/claude-0/s/774633803909/scratchpad/wf/merge14/sim.js.

The trigger is realistic. A novel read in several parts easily names more than 14 distinct characters; alias splits are not even needed. Nothing crashes: every lookup has a fallback. The data loss is limited to character tags and drivers on some beats, so low severity is right.
  FIX: In llmExtract, right after `const out = {...}` at line 1342, drop references to characters that were not kept:

const keep = new Set(out.chars.map(c => c.id));
events.forEach(e => { e.chars = e.chars.filter(c => keep.has(c)); e.drivers = e.drivers.filter(d => keep.has(d.c)); });

Optional improvement: keep the most important 14 instead of the first 14. Count how often each id appears in events (chars plus drivers) and sort `chars` by that count before slicing. This is safe for cleanAl, because it maps OCn/FCn by list position and then reads `.id`, so ids do not need to stay in sequence.
  VOTE real=true sev=low: The bug is real; I found nothing that prevents it. In index.html, cleanAn (line 1276) keeps up to 14 characters for each part. In llmExtract's merge (lines 1329-1337), every name or alias not seen before gets a new id: 'c' + (chars.length + 1). Each part's event chars and drivers are then remapped to those merged ids, and only unmapped ones are filtered out (line 1337). The merged list can therefore grow past 14. For example, part 1 names 12 characters (c1..c12) and part 2 adds 9 new ones (c13..c21). Line 1342 then keeps only chars.slice(0, 14) but leaves events unchanged, so beats in part 2 still point at c15..c21. Nothing later cleans this up. The consolidate step (line 1365) only updates characters it finds. jobAnalyse (line 2356) stores `an` as it is, and no load or normalise step filters e.chars or e.drivers. What follows: charName (line 2008) falls back to the raw id, so the beat detail shows tags like 'c17'. evListLine (line 1370) does `(an.chars.find(...) || {}).name + ' ' + d.why`, so the compare prompt reads 'Why: undefined wants revenge'. The heuristic compare (line 1603) labels the token with the raw id. cleanAl (line 1453) maps OC/FC by index into an.chars, so the dropped characters can never be matched. HEAD has identical code (same line 1342 and the same remap), so this was there before the change. It is low severity: wrong labels and prompt text, no data loss.
  FIX: In llmExtract, after building `chars` and `events` (just before line 1342), keep 14 characters and drop references to the rest. Keeping the most-referenced characters is better than keeping the first-seen ones:

const refs = {}; events.forEach(e => { e.chars.forEach(c => refs[c] = (refs[c] || 0) + 1); e.drivers.forEach(d => refs[d.c] = (refs[d.c] || 0) + 1); });
const keep = chars.length > 14 ? chars.slice().sort((x, y) => (refs[y.id] || 0) - (refs[x.id] || 0)).slice(0, 14) : chars;
const ok = new Set(keep.map(c => c.id));
events.forEach(e => { e.chars = e.chars.filter(c => ok.has(c)); e.drivers = e.drivers.filter(d => ok.has(d.c)); });

Then use `chars: chars.filter(c => ok.has(c.id))` on line 1342, which keeps first-appearance order. Ids do not need to be contiguous, because cleanAl and listing address characters by index into an.chars. For a one-line fix instead: keep chars.slice(0, 14) and filter e.chars and e.drivers against the kept ids.

### C26 [low/medium] If the consolidation reply lists no valid beat ids, every major beat is demoted (also in main)
file index.html:1364  sources find:llm
PROBLEM: maj = new Set(syn.major). Weights are rewritten whenever maj.size > 0, even if none of its entries matches an event id. Every former major beat becomes 'minor' and nothing replaces it.
SCENARIO: For a multi-part extraction, the model's consolidation reply has "major": ["Mara rows out", "The cave collapses"] (titles) or ["E5","E9"] (capital E, which does not match the 'e5' ids). None match, so the story is left with zero major beats. The 'Major beats kept' meter shows 0/0, the major zoom tier is empty, and divergence detection, which looks for a major beat, falls back to any beat.
  VOTE real=true sev=low: The bug is real, and HEAD (main) has the same two lines. I confirmed it by reading the code, without running it.

How the code gets there:
- index.html:1314-1356: A text longer than lim.max is split into parts. Events from all parts are merged and sorted, then renumbered at 1340: `events.forEach((e, i) => e.id = 'e' + (i + 1))`. So the ids are lowercase 'e1'..'eN'.
- 1354: `cp.syn = await llmJSON(pr, ctx, SCH.consolidate) || {}`. The schema (1168) only says `major: strs`, so it does not limit values to real ids. On the 'claude' engine, llmJSON (1239) calls `AI.json(...)`, which uses no schema at all. Nothing else checks the values.
- 1363: `const maj = new Set(A(syn.major).map(x => S(x, 10)));`. S only trims and truncates (1270, trunc at 470). It does not lowercase or check the value. With ["E5","E9"] the set is {"E5","E9"}. With titles it is {"Mara rows…","The cave …"}. In both cases maj.size is 2.
- 1364: `if (maj.size) out.events.forEach(e => e.weight = maj.has(e.id) ? 'major' : e.weight === 'major' ? 'minor' : e.weight);`. `maj.has('e5')` is false for every event, so every event that the per-part extraction marked 'major' becomes 'minor', and none becomes 'major'.
- The reply is saved in the checkpoint (cp.syn, then ctx.save), so resuming the job gives the same result.

Effects:
- scoreFic (1664) counts majT = 0 and majK = 0.
- Retention changes, because WEIGHTW (1650) weights major 2 and minor 1. So the numbers are also wrong, not only the labels.
- The divergence search at 1684, `sorted.find(e => e.weight === 'major' && ...)`, always falls back to the first beat that is not 'same'.
- finding() (1718) reports "(0 major)".
- The major zoom tier (tierOf, 1769) is empty.

What triggers it: on a long story, the model's consolidation reply puts titles, upper-case ids or bare numbers in "major" instead of the 'e#' ids. The prompt asks for ids, so a good model rarely does this, but small Ollama models do it now and then. A partial miss (some real ids, some titles) demotes beats too, but some majors survive.

Severity is low: the results are wrong only when the model ignores the format.
  FIX: In index.html at lines 1363-1364, lowercase the ids, keep only ids that exist, and change weights only if at least one matched:

const ids = new Set(out.events.map(e => e.id));
const maj = new Set(A(syn.major).map(x => S(x, 10).toLowerCase()).filter(x => ids.has(x)));
if (maj.size) out.events.forEach(e => e.weight = maj.has(e.id) ? 'major' : e.weight === 'major' ? 'minor' : e.weight);

With this change, "E5" matches 'e5'. If the model returns only titles or other invalid entries, the set is empty and the per-part weights stay as they were.
  VOTE real=true sev=low: The bug is real, and main has the same two lines. In index.html at 1363-1364 the code is:
  const maj = new Set(A(syn.major).map(x => S(x, 10)));
  if (maj.size) out.events.forEach(e => e.weight = maj.has(e.id) ? 'major' : e.weight === 'major' ? 'minor' : e.weight);
The only check is maj.size. Nothing tests whether any entry matches an event id. Event ids are always lowercase 'e1'..'eN' (line 1338). S() (line 1270) only trims and truncates to 10 characters with trunc (line 470), so 'E5' stays 'E5', the number 5 becomes '5', and a title becomes a cut-off string with '…'. None of these match.

I looked for something that would prevent it and found nothing:
- SCH.consolidate (line 1168) types major as a plain array of strings, with no enum or pattern. The Claude API or Ollama format schema therefore does not restrict the values.
- The 'claude' engine calls AI.json with no schema at all (line 1233).
- llmJSON and parseLoose do no checking beyond JSON parsing.
- After llmExtract returns, nothing adds a 'major' back when none exist.

The rest of the parser tolerates these forms. cleanAl matches ids case-insensitively with /^O(\d+)$/i (line 1452), and cleanAn looks up character ids in lowercase (line 1287). The consolidation step is the outlier.

Consequences once every major is demoted:
- scoreFic gives majT = 0 (line 1664), so the major-beats meter shows 0/0.
- tierOf puts every former major in tier 2 (line 1769), so the major zoom tier is empty.
- Divergence detection finds no major beat and falls back to the first beat that is not 'same' (line 1684).
- finding() reports '0 major' (line 1718).

It only happens on the multi-part path (text longer than lim.max) and only when the model ignores the id format, which is most likely with small Ollama models. The reply is saved in cp.syn, so re-running the same job resumes from the checkpoint and gives the same result.
  FIX: At index.html line 1363, normalise each entry and keep only ids that exist, so a reply with no valid ids leaves the original weights alone:
  const ids = new Set(out.events.map(e => e.id));
  const maj = new Set(A(syn.major).map(x => { const m = /^e?(\d+)$/i.exec(S(x, 10)); return m ? 'e' + Number(m[1]) : ''; }).filter(id => ids.has(id)));
  if (maj.size) out.events.forEach(...); // line 1364 unchanged

### C27 [medium/high] HTML report shrinks the zoomed-in map to an unreadable strip
file index.html:2985  sources find:zoom
PROBLEM: exportSvg() (line 2931) now draws the map at the current zoom, so its width grows with zoom: plotW = (1280 - L - R) * zoom. buildHtml() puts that SVG in a <figure> whose CSS is `figure svg{max-width:100%;height:auto}` (in the template returned near line 2999). The browser therefore scales the whole map down to the page width. Before this change the export was always about 1280 px wide, so the report map showed at about 86% scale.
SCENARIO: Open the example project and zoom the timeline to 400% or 1200% (+ key, slider or Ctrl+wheel), then choose Export > HTML report. I rendered the report in Chromium. At 100% zoom the map is 1100x486 px (scale 0.86). At 400% it is 1100x162 px (scale 0.24). At 1200% it is 1100x56 px (scale 0.08), so 13 px labels draw at about 1 px. Screenshot: /tmp/claude-0/s/774633803909/scratchpad/wf/zoom-review/report-z12.png. Printing the report gives the same result. Anyone who zooms in to see details and then exports the report gets a map nobody can read.
  VOTE real=true sev=medium: The bug is real; I traced it and reproduced it. Note: the working tree is clean and the changes are already committed as HEAD c5f2bbf on claude/ollama-queue-zoom, so I compared against the earlier commit 0b84710.

Code path:
1. index.html:2931 `function exportSvg() { const { svg, W, H } = mapSVG(true, 1280); ... }`.
2. mapSVG (index.html:1783ff) now reads the zoom: `const z = ui.zoom, thr = thrOf(z);` ... `const fitW = exp ? 1280 : availW;` `const plotW = Math.round(Math.max((fitW - L - R) * Math.max(1, z), need(cShownEv), ...))`, `W = L + R + plotW` with L=178 and R=26. Export width at each zoom:
   - z=1: W=1280
   - z=2: W=2356
   - z=4: W=4508
   - z=12 (slider max is 3.585, i.e. 2^3.585): W=13116
   H barely grows: it is 566 to 662 with 3 lanes, because rowsN and LH change only at z>=2 and z>=1.5. At 0b84710 the width was `W = Math.max(1280, L + R + minPlot)`, so normally 1280.
3. buildHtml (index.html:2985) puts that SVG into `<figure>${svg}</figure>` (line 2996). The template's CSS (line 3002) is `body{...max-width:1100px...}figure{margin:20px 0;overflow-x:auto}figure svg{max-width:100%;height:auto}`. The CSS is unchanged from 0b84710. Because of `max-width:100%` plus `height:auto` with the viewBox, the browser scales the whole map down to 1100 px wide, so `overflow-x:auto` never comes into play.

Reproduction: I rendered that exact CSS in Chromium (scratch script /tmp/claude-0/s/774633803909/scratchpad/wf/verify-report-zoom/t.js). In every case the figure's scrollWidth equals its clientWidth, so it never scrolls.
   - 1280x566: shown at 1100x486, scale 0.86
   - 2356x662: shown at 1100x309, scale 0.47
   - 4508x662: shown at 1100x162, scale 0.24
   - 13116x662: shown at 1100x56, scale 0.084
These numbers match the report.

This is a realistic case. thrOf (line 1770) shows every beat only at z>=2: `z < 1 ? 3 : z < 2 ? 2 : 1`. The export dialog note at line 412 tells users to "zoom in first to include minor beats and small details", and the HTML report includes this graph. So a user who follows that advice gets a report map at 47% scale or smaller, with 13 px labels drawn at about 6 px (1 px at max zoom). PNG and SVG exports are not affected, because they keep their natural size. Before this change, maps only grew past 1280 px for projects with very many beats. Now it happens every time someone zooms in.
  FIX: In buildHtml (index.html:2985 and 3002), stop the report from shrinking a zoomed map to the page width. Let it keep its natural size and scroll inside the figure, which already has `overflow-x:auto`. For print, keep shrink-to-fit, because a scrolling box is clipped on paper.

Change line 2985 to `const md = buildMd(); const { svg, W } = exportSvg();`

In the template's style string on line 3002, replace `figure svg{max-width:100%;height:auto}` with `figure svg{display:block;max-width:${W > 1280 ? 'none' : '100%'};height:auto}` and extend the print rule to `@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}`.

With this change, the unzoomed 1280 px map still fits the page at 0.86 scale as before, and zoomed-in maps show at 100% with a horizontal scrollbar instead of becoming an unreadable strip.
  VOTE real=true sev=medium: The bug is real. I found nothing that prevents it.

1. index.html:2931 `exportSvg()` calls `mapSVG(true, 1280)` and passes no zoom of its own.
2. index.html:1784 `mapSVG` reads `z = ui.zoom`. At 1793-1795 `fitW = 1280` for exports, `plotW = max((fitW - L - R) * max(1, z), need(...), 300)` and `W = L + R + plotW`, with L=178 and R=26. That gives W = 204 + 1076*z: 1280 at 100%, 4508 at 400%, 13116 at 1200%. H stays about 566-662.
3. index.html:2985 `buildHtml()` puts that SVG in `<figure>` (line 2995). The template at line 3002 has `body{max-width:1100px}`, `figure{overflow-x:auto}` and `figure svg{max-width:100%;height:auto}`. `max-width:100%` wins over the scroll the figure seems meant to allow, so the browser shrinks the whole SVG to 1100 px.
4. Nothing else changes the size. `doExport('html')` at 3011 calls `buildHtml()` directly. No code resets or caps `ui.zoom` for the report, and the CSS has no other rule for the SVG. ZMAX = 12 (line 793), so 1200% can be reached.
5. On main, `mapSVG` used `W = max(1280, L+R+minPlot)`, so the report map was normally 1280 wide. The figure CSS has not changed. The zoom change is what makes this happen routinely.

I measured the report files in Chromium. At 1x the SVG is 1280x566 and shows at 1100x486 (scale 0.859). At 4x it is 4508x662 and shows at 1100x162 (0.244). At 12x it is 13116x662 and shows at 1100x56 (0.084). These sizes match the formula above. The export dialog note (line 412) says graphs use the current zoom, but nothing there makes this shrinking intended. The report then holds a map nobody can read. That is a feature misbehaving in a realistic case, with no data loss, so medium.
  FIX: In `buildHtml()` (index.html:2985), keep wide maps at full size inside the figure, which already has `overflow-x:auto`, so they scroll instead of shrinking. Still fit them to the page when printing.

1. Change `const { svg } = exportSvg();` to `const { svg, W } = exportSvg();`.
2. In the `<style>` of the template at line 3002, replace `figure svg{max-width:100%;height:auto}` with
`figure svg{max-width:${W > 1280 ? 'none' : '100%'};height:auto}`.
3. In the same template, add `figure svg{max-width:100%}` inside the existing `@media print{...}` block.

A print will still be small at high zoom. If that matters, a second option is to give `mapSVG` an optional zoom argument and have `buildHtml` draw its map at zoom 1. The PNG and SVG exports would keep the current zoom.

### C28 [medium/high] Pressing + / - / 0 while a beat on the map has focus sends focus to <body>
file index.html:3145  sources find:zoom
PROBLEM: The document keydown handler (lines 3145-3152) runs zoomStep()/zoomTo() even when focus is on a map station (an SVG <g tabindex=0>). zoomTo calls drawMap, which replaces #mapWrap.innerHTML, so the focused element is removed. Nothing puts focus back: keepFocus() only knows data-jact/data-act elements, and only the Enter/Space handler at line 3054 restores focus on a [data-k] element. Zooming also anchors on the middle of the view, not on the focused beat.
SCENARIO: Load the example at 1280 px wide and zoom to 300%. Tab to canon beat 13 (data-k c|e10), then press '='. Playwright shows document.activeElement is BODY and zoom is 4. The next Tab moves focus to canon beat 1 (c|e1), so a keyboard or screen-reader user loses their place every time they zoom with the keys the README documents.
  VOTE real=true sev=medium: The bug is real. I traced it in index.html and reproduced it in Chromium on the file:// example at 1280 px.

Code path, step by step:
1. Map stations are rendered as `<g class="st" data-k="c|e10" tabindex="0" role="button">` (lines 1845 and 1898), so a keyboard user can Tab to them.
2. Pressing '=' runs the document keydown handler at lines 3145-3152. `typing` is false because the active element's tag is `g`, not INPUT/TEXTAREA/SELECT. No modifier is held, `mapReady()` is true, and focus is not in #jobsPanel. So line 3149 `if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomStep(1); }` runs with no clientX.
3. `zoomStep` (line 1965) calls `zoomTo(next)`. Line 1957 then anchors on the middle of the view (`clientX == null ? wrap.clientWidth / 2`), not on the focused beat. Line 1962 calls `drawMap()`.
4. Line 1945 in `drawMap` does `wrap.innerHTML = ...`. This replaces every station node, so the focused `<g>` leaves the DOM and focus falls back to `<body>`.
5. Nothing puts focus back:
   - `keepFocus` (lines 2501-2506) only rebuilds selectors for `data-jact` / `data-act` elements, and it is not called on this path anyway.
   - The only code that restores focus on a `[data-k]` element is the Enter/Space handler on #mapWrap (line 3054), and it ignores other keys.
   - `zoomTo` itself does no focus handling. The same happens for '-' / '_' (line 3150) and '0' (line 3151).

Reproduction (unmodified file): zoom to 300%, focus `c|e10`, press '='. Zoom goes to 400% and `document.activeElement` is BODY. The next Tab focuses `c|e1` and scrollLeft jumps from 1230 to 0. Each '-' press also leaves focus on BODY. There were no page errors.

This is new in this change: `main` has no `zoomStep` or keyboard zoom, and README line 105 documents the + / - / 0 keys. It is not data loss, but a documented keyboard feature breaks for keyboard and screen-reader users every time, so medium.

Scratch files: /tmp/claude-0/s/774633803909/scratchpad/wf/verify-zoomkey-focus-9780/t.js (the test) and /tmp/claude-0/s/774633803909/scratchpad/wf/verify-zoomkey-focus-9780/fixed.html (a patched copy). Another agent was also writing to wf/zoomfocus, so I moved to this folder.
  FIX: There are two small edits. Both were tested on a scratch copy: focus stays on c|e10 through 300->400% and back down to 100%, the beat stays in view, and there are no page errors.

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
  VOTE real=true sev=medium: The bug is real. I found nothing that prevents it, and Playwright reproduces it.

Code path:
- index.html:3145-3152, the document keydown handler. Its `typing` check only matches INPUT, TEXTAREA or SELECT, or an open dialog. A focused map station is an SVG `<g class="st" tabindex="0">` (lines 1845 and 1898, tagName 'g'). So the guard does not fire, and '=' / '+' / '-' / '0' call zoomStep() or zoomTo().
- zoomTo (1955-1964) calls drawMap(). At line 1940 drawMap sets `wrap.innerHTML = ...`, which removes the focused `<g>` from the document, and focus falls back to `<body>`.
- Nothing puts focus back:
  - zoomTo and drawMap never look at document.activeElement.
  - keepFocus() (2501-2506) only rebuilds selectors for data-jact and data-act elements, and it is not called on this path anyway.
  - The only place that restores focus to a station is the #mapWrap Enter/Space handler (3054). It handles only Enter and Space.
  - The #zIn and #zOut buttons keep focus only because they sit outside #mapWrap.
- zoomStep is called without a clientX, so zoomTo anchors on the middle of the view (1958), not on the focused beat.

Playwright check (file://, 1280x900, the example project): I focused c|e1, then pressed Tab twice, so activeElement was g c|e3. After pressing '=', activeElement was BODY and the zoom went from 100% to 150%. The next Tab focused g c|e1, so the user's place was lost. No page errors. This is new with the zoom feature: commit 0b84710 has no keyboard zoom.
  FIX: Put focus back on the same beat in drawMap, so every redraw keeps it (key zoom, wheel, resize). In drawMap, just before the `wrap.innerHTML = ...` at line 1940, add:
  const fa = document.activeElement; const fk = fa && wrap.contains(fa) && fa.dataset ? fa.dataset.k : null;
Right after that line, add:
  if (fk) { const n = wrap.querySelector(`[data-k="${CSS.escape(fk)}"]`); if (n) n.focus({ preventScroll: true }); }
(SVG elements have dataset. If the beat becomes a notch with tabindex -1 after zooming out, focus() still works on it from script.)

Optional, so the zoom keeps the focused beat in view: in the keydown handler at 3149-3150, pass the station's centre as the anchor:
  const fs = document.activeElement && document.activeElement.closest && document.activeElement.closest('#mapWrap [data-k]'); const ax = fs ? (r => r.left + r.width / 2)(fs.getBoundingClientRect()) : undefined;
Then call zoomStep(1, ax) and zoomStep(-1, ax).

### C29 [medium/high] Pinned lane-name panel hides the beat that has keyboard focus
file index.html:212  sources find:zoom
PROBLEM: When the map is scrolled, .mapheads.on shows an opaque SVG about L-6 = 172 px wide over the left edge of the map (lines 212-214, updHeads at 1946). Nothing such as scroll-padding-left on #mapWrap, or a focus handler, keeps focused stations clear of it. A station under the panel is still inside the scroll area, so the browser does not scroll it into view on focus. It gets focus while staying hidden. revealSel accounts for L, but it only runs on activation, not on focus.
SCENARIO: Example project, 1280 px wide, zoom 300%, map scrolled to scrollLeft 1500 or 832. Press Shift+Tab repeatedly through the canon beats. Playwright measured focused beats c|d1 at x 109-137 and c|e4 at x 26-64 relative to the map, both completely under the 172 px panel, which was showing. The focus ring cannot be seen, which also fails WCAG 2.4.11 (focus not obscured). Tabbing forward into a lane whose first beat sits in the left 172 px of the view has the same result.
  VOTE real=true sev=medium: The bug is real. I traced the code and reproduced it in Chromium.

How the panel covers the map:
- In drawMap (index.html:1940) the panel is put inside the scroll box ahead of the map: `<div class="mapheads" id="mapHeads">${m.heads}</div>${m.svg}`.
- The panel is sticky and sits above the map: `.mapheads{position:sticky;left:0;...;z-index:3}` (212). Its SVG has `opacity:0` (213) until the panel gets class on, then `.mapheads.on svg{opacity:1;...}` (214).
- `updHeads()` (1946) adds on whenever `scrollLeft > 4`, and it runs on every scroll (3065).
- The panel SVG is opaque. It is `hw = L - 6` wide with a background rect: `<rect width="${hw}" height="${H}" fill="${col('bg')}"/>` (1925-1926). L is 178 when wide (1789), so the panel is 172 px. When narrow, L is 104 and the panel is 98 px.

Why focus lands under it:
- Stations are focusable: `<g class="st" ... tabindex="${exp ? -1 : 0}" role="button">` (1845, 1898).
- The only focus styling is `#map .st:focus-visible .ring{stroke:...}` (80).
- `.mapwrap` has no scroll-padding (77, 208-210), and nothing listens for focus or focusin on the map. The only keyboard handler (3054) handles Enter and Space.
- So when Tab moves focus, Chromium scrolls the station into view only if it is outside the scroll box. A station sitting in the left 172 px is inside the box, so the page does not scroll and the station stays under the panel.
- revealSel (1979-1990) does allow for L (`r.left < w.left + (wrap.scrollLeft > 4 ? L : 0)`), but it only runs from the click handlers (3021, 3024), not on focus.

Reproduction (Playwright, file://, example project, 1280 px wide):
- I clicked + until the zoom read 300%, set scrollLeft to 1500 (panel showed, 172 px), focused c|e11, then pressed Shift+Tab several times.
- c|e9 got focus at x 86-124 relative to the map, scrollLeft still 1500, and elementFromPoint at its centre returned the panel.
- c|e8 got focus at x -30 to 8, fully hidden.
- After the page scrolled to 812, c|e5 got focus at x 46-84, again under the panel.
- So the focused station, and its focus ring, cannot be seen.

Test check of the fix:
- I set `scrollPaddingLeft = '186px'` (L + 8) on #mapWrap at runtime, without editing the file, and ran the same steps.
- Chromium then scrolled each of those stations clear (for example c|e9 to x 663-701), and none was under the panel.

Remaining case: Chromium does not scroll an element that is already partly visible, so a station can still overlap the panel by a few pixels (c|e6 ended at x 168-206 against a 172 px panel). It is visible, but not perfectly clear.

Impact: keyboard users browsing a zoomed, scrolled map lose sight of where focus is (this fails WCAG 2.4.11). There is no data loss. Pressing Enter calls revealSel, which brings the station into view.
  FIX: In drawMap, right after `ui.mapGeo = m.geo;` (index.html around line 1942), add:

  wrap.style.scrollPaddingLeft = (m.geo.L + 8) + 'px';

This tells the browser to keep focused stations clear of the pinned panel when it scrolls them into view. Using L means it is right for both widths (178 wide, 104 narrow). It does not change revealSel or zoomTo, because those set the scroll position directly.

When scrollLeft is 0 it does no harm, since the plot always starts at x >= L.

If stations that are only partly covered must also be moved fully clear, also add this listener:

  mapWrap.addEventListener('focusin', e => { const g = e.target.closest && e.target.closest('.st'); if (!g || !ui.mapGeo || mapWrap.scrollLeft <= 4) return; const r = g.getBoundingClientRect(), w = mapWrap.getBoundingClientRect(), lim = w.left + ui.mapGeo.L + 8; if (r.left < lim) mapWrap.scrollLeft -= lim - r.left; });
  VOTE real=true sev=medium: I tried to refute this and could not. The working tree is clean; the zoom code is in HEAD commit c5f2bbf.

Why nothing prevents it:
- Map stations can take focus. The canon station at index.html:1845 and the fanfic station at 1898 both have tabindex="0".
- The lane-name panel covers the left of the map. `.mapheads` is `position:sticky;left:0;z-index:3` (line 212). Its SVG is L-6 px wide (line 1925, 172 px at desktop size) and has an opaque bg rect. Line 214 makes it fully visible whenever scrollLeft > 4 (updHeads, line 1946).
- There is no `scroll-padding` on `.mapwrap` (lines 77 and 208-210) and no focus or focusin handler on #mapWrap. The only keydown handler on the map (line 3054) handles Enter and Space. The global keydown handler (3145-3152) handles only + - 0 and Ctrl+Z.
- revealSel (1979-1988) does account for L, but it is only called from the click handlers (3021, 3024). Moving focus never calls it.
- Chromium only scrolls a focused element if it is outside the scroll area. It ignores sticky overlays, so a station under the panel gets focus without any scroll.

What I ran (file://, 1280x900, Example project, zoom 300%, map 3114 px wide inside a 1176 px view):
- Shift+Tab through all 72 stations from scrollLeft 1500, 832 and 600. Twelve of them got focus while lying wholly inside the left 172 px with the panel shown at opacity 1. Examples: c|d3 at x 109-137, c|e11 at -3 to 35, f|fa|e10 at 46-84, f|fb|e6 at 75-113.
- Forward Tab into c|d3 at scrollLeft 1191. The page did not scroll, and `elementFromPoint` at the station's centre returned the panel's `<text>`. A screenshot shows the focused station hidden under "Original / Romeo and Juliet".

Impact: a keyboard user loses sight of the focused beat (WCAG 2.4.11). Pressing Enter on it still works and brings it into view through revealSel, and no data is affected. So this is a visible misbehaviour of keyboard navigation in a normal zoomed view, not data loss.
  FIX: In drawMap (index.html:1942), right after `ui.mapGeo = m.geo;`, add `wrap.style.scrollPaddingLeft = m.geo.L + 'px';`.

L is already the width of the lane-name column and the left edge of the plot (`x0 = L`, line 1789), and the panel is L-6 px wide. Browsers apply scroll-padding when they scroll a focused element into view, so a focused station under the panel now gets scrolled out from under it. The setting does not change the explicit scrollTo/scrollLeft calls in zoomTo and revealSel. At scrollLeft 0 every station already sits at x >= L, so it causes no extra scrolling there.

I checked this with a patched copy in /tmp/claude-0/s/774633803909/scratchpad/wf/focus-panel/t3.js:
- In the same Shift+Tab sweeps, no focused station stays under the panel apart from about 3 px of the transparent hit circle on c|d2.
- Forward Tab into c|d3 now scrolls the map to scrollLeft 636, with the station at x 664.
- At zoom 100% nothing scrolls.

The other option is a focusin listener on #mapWrap that runs the same left-edge check revealSel uses.

### C30 [medium/high] A beat added or edited below the current zoom level is selected but not visible, and the whole map dims
file index.html:2721  sources find:zoom
PROBLEM: saveBeat sets ui.sel to the new or edited beat and calls render(), but never calls revealSel(). If the beat's weight is below thrOf(ui.zoom), mapSVG draws it only as an unhighlighted tick (line 1839, a 2.3 px dot with no selection ring). Because the selection is not auto (dimOK), every visible canon station drops to opacity .55 and every fic station to .3 (lines 1843 and 1883). So the map shows no selection at all while the detail strip shows the new beat. zoomTo has the same effect: if you zoom out with a beat selected, that beat becomes a tick and the whole map stays dimmed.
SCENARIO: At the default 100% zoom, use Add beat on the original, pick weight 'Small detail' and save. Or at 50% zoom, add a beat with the default weight 'Minor'. Playwright: the only node for the new beat's key has class 'st tick', the station opacities are {0.55, 0.3}, and the detail strip shows '13 A tiny new detail'. The map does not show the beat the user just added. Screenshot: /tmp/claude-0/s/774633803909/scratchpad/wf/zoom-review/addbeat.png. Second route: at 200% click detail beat d2, then zoom to 100%; the same dimmed map shows with only a tick for d2.
  VOTE real=true sev=medium: The bug is real. The zoom feature came in with commit c5f2bbf, which is now HEAD on claude/ollama-queue-zoom (the working tree is clean), so this is part of the change under review.

How the add-beat route fails, step by step in index.html:
1. The default zoom is 1 (line 794). `thrOf` at 1770 is `z < 1 ? 3 : z < 2 ? 2 : 1`, which gives 2. `tierOf` at 1769 gives 1 for weight 'detail', and the add dialog's default weight is 'minor' (line 2684), which is tier 2.
2. Submitting the dialog calls `saveBeat()` (line 3139). Line 2721 runs `ui.sel = { t: ..., fid: sid, id: newId }; render();`. There is no `revealSel()` call. `render()` (1697-1705) only calls `drawMap()` and `renderDetail()`.
3. In `mapSVG`, `cShownEv` (1790) keeps only events with `tierOf(e) >= thr`. The new detail beat is left out, so line 1839 draws it only as `<g class="st tick">`: a 2.3 px dot with no ring.
4. Line 1805: `dimOK = !!(sel && !sel.auto)` is true, because saveBeat's selection has no `auto` flag. So every visible canon station gets `dim = dimOK && !on && !rel` (1843), giving opacity .55, and every fic station gets `dimOK && !on && !lk` (1883), giving .3. Nothing visible is 'on', so no ring is drawn anywhere.
5. `renderDetail` still shows the new beat.

The station-click and goto paths (3021, 3024) both call `revealSel()`, and `revealSel` (1979-1990) exists to raise the zoom when `selTier(sel) < thrOf(ui.zoom)`. That shows the intended behaviour, and saveBeat skips it. The same happens at 50% zoom (threshold 3) with the default 'minor' weight, and when editing a beat down to a lower weight.

I reproduced it with Playwright on file:// using the example project at 100%. I clicked "Add beat", entered the title 'A tiny new detail', chose weight 'detail' and saved. Result: `{"h3":"A tiny new detail","ticks":1,"full":0,"ops":["0.55","0.3"],"rings":0}`, and the zoom label went from 8 to 9 smaller hidden. Script: /tmp/claude-0/s/774633803909/scratchpad/wf/verify-addbeat/t.js. Screenshot: /tmp/claude-0/s/774633803909/scratchpad/wf/verify-addbeat/shot.png.

The second route in the report is also accurate. `zoomTo` (1955-1964) only replaces the selection when it is auto (1961), so zooming out past a manually selected beat leaves the map dimmed with only a tick for that beat. The user chose to zoom out there, so that one is low severity. Nothing is lost in either case: the beat is saved, but the map gives no sign of it.
  FIX: In saveBeat (index.html line 2721), call revealSel after render:
  ui.sel = { t: P.stories[sid].role === 'original' ? 'c' : 'f', fid: sid, id: newId }; render(); revealSel();
revealSel raises ui.zoom to the beat's tier when needed, redraws the map and scrolls the station into view.

Optional, for the zoom-out route: in mapSVG (line 1805), dim only while the selected beat is drawn as a full station:
  const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr);
That stops the whole map from dimming when the selected beat is hidden by zooming out.
