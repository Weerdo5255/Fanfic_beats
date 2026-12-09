### P1 [medium] (account) saveAcct's repeat pass rewrites documents this tab never changed, overwriting a newer change from another tab (a stored job result is lost, or a deleted fanfic comes back)
@ /home/user/fanfic_fix/index.html:840
SCEN: Tabs A and B have the same project open in account mode, and B's account I/O is slow (reads 1000 ms, writes 1500 ms; also seen at 300/450 ms). B renames the original, so its pass 1 writes s_orig and then p_. During pass 1, A stores result R1 on fanfic F. B merges R1, which bumps pgen, so B starts pass 2. At the end of pass 1, saveAccount set store.sig to the hashes from before the merge, including for s_F, which B never wrote. Pass 2 therefore rewrites s_F with R1. If A stored R2 on F after B's merge read and before B's pass-2 write, R2 is overwritten. Output: 'writes ... 2127:A:s_(F) ... 3005:B:s_(F)', then 'end: stored F marker R1 | B shows R1 | A shows R1'. A's job had already reported Done. The window runs from about one read before the end of pass 1 until it ends (R2 stored at 2.1 to 3.0 s in a 3 s pass). Same cause, second outcome: if A adds fanfic G and then deletes it in that window, B's pass 2 writes s_G, x_G and a p_ that lists G. G is stored again and reappears in both tabs ('s_G stored true | p_ lists G true | A shows G true'). BEFORE kept R2 stored and kept G deleted in the same timing, so the fix introduced this. Scripts: /tmp/claude-0/s/774633803909/scratchpad/wf2/account/t_pass2.js and t_pass2_del.js (WHICH=after).
FIX: In saveAccount, for documents this pass did not write, keep the hash that a read made during the pass recorded (loadAccount refreshes store.sig while wn is unchanged), instead of the pre-merge hash. Replace `store.sig[p.id] = next;` with:
  const cur = store.sig[p.id] || {};   // a read that finished during this save recorded what is stored: keep that for documents not written here
  for (const k of Object.keys(next)) if (prev[k] === next[k] && k in cur) next[k] = cur[k];
  for (const k of Object.keys(cur)) if (!(k in next) && !(k in prev)) next[k] = cur[k];
  store.sig[p.id] = next;
Pass 2 then rewrites only p_ and the documents pass 1 wrote. Tested with PATCH=1: R2 stays stored and G stays deleted. The C0, C1 (both triggers), C2 race, C3 (both), C4 and C13 tests give the same results as AFTER without the patch.

 - vote real=True: The problem is real and the fix introduced it. I traced the code and reproduced it.

How it happens, in /home/user/fanfic_fix/index.html:
1. saveAcct (about line 1092) reads and merges what is stored, then runs saveAccount in a loop. It runs another pass whenever pgen changed during a pass.
2. saveAcct does not hold the project lock (it runs on saveChain). So a syncLive started by another tab's 'project' broadcast can read, merge and do pgen++ while pass 1 is still writing.
3. That mid-save read runs loadAccount. Because store.wn only goes up in saveAccount's finally, wn has not changed, so the read sets store.sig to what is stored, including F's new result R1.
4. At the end of pass 1, saveAccount (line 840) overwrites that with store.sig[p.id] = next. For documents this pass never wrote, next holds the hashes from before the merge.
5. Pass 2 therefore sees s_F as changed and writes R1 again, though this tab never changed F. If tab A stored R2 on F after B's merge read and before B's pass-2 write, R2 is overwritten. B then reads its own R1 back, sees nothing to merge, and broadcasts. A merges R1 over its own R2.
6. The same happens with a fanfic G that A adds and then deletes inside that window: B's pass 2 writes s_G, x_G and a p_ that lists G, so G comes back.

Reproduced with copies of the earlier scripts, with the AFTER server on port 9200 and BEFORE on 9201 (folder /tmp/claude-0/s/774633803909/scratchpad/wf2/pass2v):
- t_pass2.js AFTER: B rewrote s_F at 3003 ms; at the en
   vfix: In saveAccount (/home/user/fanfic_fix/index.html, line 840), keep the stored hashes that a read made during this save recorded, for every document this pass did not write or delete. Replace
    store.sig[p.id] = next;
with
    const cur = store.sig[p.id] || {};   // a read that finished during this save recorded what is stored: keep that for documents not written here
    for (const k of Object.keys(next)) if (prev[k] === next[k] && k in cur) next[k] = cur[k];
    for (const k of Object.keys(cur)) if (!(k in next) && !(k in prev)) next[k] = cur[k];
    store.sig[p.id] = next;

What this does:
- If no read finished during the save, cur is still prev and nothing changes.
- Documents this pass wrote keep the hash of what was written, so pass 2 still rewrites them when the merge changed them. That is the case pass 2 exists for.
- Documents this pass did not touch take the hash of what is stored, so pass 2 writes them only if this tab's own copy differs.
- Documents a read found that this tab did not know about (added in another tab) are recorded. They are not rewritten, and they are deleted only if the merged project no longer has them.

Verified: R2 stays stored and G stays deleted, and the t_c0, t_c1, t_c3 and t_c4 outcomes are unchanged.

 - vote real=True: I could not refute it, and it reproduces in AFTER. No guard prevents it.

How it happens, from the code in /home/user/fanfic_fix/index.html:
- saveAccount (lines 835-842) raises store.wn only in its finally block. So a loadAccount that starts and ends inside one pass still finds wn unchanged and records the stored hashes, including s_F with R1 (line 857).
- readLive accepts that read, because pbase only changes when a pass ends. rebaseLive merges R1 and raises pgen.
- At the end of the pass, line 840 replaces store.sig with `next`, the hashes from before the merge.
- saveAcct (lines 1093-1106) then runs pass 2, and saveAccount compares against those old hashes. s_F now differs, so pass 2 rewrites s_F with R1, a document this tab never changed.
- B's reads come from externalProjectChange (another tab's broadcast leads to syncLive, line 2616). That runs under lockProject, which saveAcct never takes, so the read can overlap the pass freely.

Reproduced with my copies on port 9300 (in /tmp/claude-0/s/774633803909/scratchpad/wf2/pass2-refute/):
- t_pass2.js, 1000/1500 ms: B writes s_F at 3005, after A stored R2 at 2137. End state: stored R1, B shows R1, A shows R1.
- Same at 300/450 ms: A stores R2 at 725, B overwrites it at 905, R1 is kept.
- t_pass2_del.js: B's pass 2 writes s_G and x_G after A deleted G. End state: s_G stored true, p_ lists G true, A shows G true.

The reporter's patch (PATCH=1) fixes both tests, but it has a gap. Its second loop adds keys from any read that en
   vfix: In saveAccount (/home/user/fanfic_fix/index.html line 840), take a hash a read recorded during the pass only when two things hold: this pass did not write or delete that document, and the open copy already holds that same value (so the read was merged). Replace `store.sig[p.id] = next;` with:

    const cur = store.sig[p.id];   // a read that finished during this pass recorded what is stored: keep that for documents this pass did not write, where the open copy already matches it
    if (cur && cur !== prev) { const now = sigOf(p); for (const k of Object.keys(cur)) if (prev[k] === next[k] && cur[k] === now[k]) next[k] = cur[k]; }
    store.sig[p.id] = next;

How each check works:
- `prev[k] === next[k]` is false for documents written or deleted in this pass, and true for keys only the read saw (undefined on both sides).
- `cur[k] === now[k]` skips hashes from a read that readLive threw away and never merged. This avoids the reporter's version deleting a fanfic another tab had just added.
- `cur !== prev` means sigOf runs only when a read actually ended during the pass.

### P2 [medium] (account) The list of projects kept in this browser (store.local / cbm:local) is not shared with tabs that are already open, so the project is still saved to and read from the account there, and the list can be overwritten
@ /home/user/fanfic_fix/index.html:807
SCEN: store.local is read from localStorage only in initStore. No 'storage' listener exists, and setLocal writes the tab's own copy of the list. Reproduced with t_fb.js:
(a) twotab: A and B have X open. A's save is refused, so X is kept in the browser. B still treats X as an account project: kind 'account', status 'Saved to your Claude account'. B renames X, the rename goes to the account copy, and A never sees it. A new tab reads the browser copy, so B's rename is lost ('new tab C ... name X').
(b) leader2: the queue runs in tab B, which opened first. After A's fallback, a re-analysis of X runs in B and is Done, but the result is written to the account copy. A and the browser copy keep the old analyzedAt, so the result is lost.
(c) overwrite: if B's own save of X is then refused, B's fallback clears pbase and writes its copy, read from the account, over A's browser copy without merging. A's later edit is reverted ('author' becomes '' in A and in a new tab).
(d) clobber: A keeps X locally and B keeps Y locally. B's setLocal writes ['Y'], which drops X. A new tab opens X from the stale account copy (name 'X', not 'X (kept locally, newer)').
BEFORE lost data in other ways here. (d) is new because cbm:local is new.
FIX: Keep the list shared across tabs (tested as /tmp/claude-0/s/774633803909/scratchpad/wf2/account/patchfb.js; all four cases then keep the change):
1) setLocal: re-read it first: `try { store.local = new Set(JSON.parse(lsGet('cbm:local') || '[]')); } catch (e) { }`, then add or delete pid and write.
2) Before initStore, add: `window.addEventListener('storage', async e => { if (e.key !== 'cbm:local' || !store.col) return; try { store.local = new Set(JSON.parse(e.newValue || '[]')); } catch (x) { return; } if (store.local.size && !store.idb) store.idb = await withTimeout(idbOpen(), 5000); listProjects(); });`. Tabs then switch to the browser copy. idbSaveLive and syncLive merge it in, because the account pbase.rev 0 differs from the browser copy's rev.
3) In saveNow's fallback, call setLocal(p.id, true) after `await idbSaveLive(p)`. Otherwise another tab can read the empty browser copy and treat the project as deleted. Clear pbase only if cbm:local did not already list p.id: `let shared = false; try { shared = JSON.parse(lsGet('cbm:local') || '[]').includes(p.id); } catch (x) { } if (p === P && !shared) pbase = null;`.

 - vote real=True: The code paths match the report. In /home/user/fanfic_fix/index.html, store.local is filled from localStorage 'cbm:local' only in initStore (line 1019), and nothing listens for 'storage' events. setLocal (line 807) writes the tab's own Set over the shared key. kindOf (line 806) uses that per-tab Set to pick where to read and write. It is used by saveNow, syncLive (through readLive), withProject's closed path (line ~2477), loadProject and listProjects. So when tab A's save is refused (invalid_argument), only A starts using IndexedDB for project X. When A then broadcasts {t:'project'}, tab B's externalProjectChange runs syncLive with kind 'account'. That reads the old account copy, so B sees no change, and B keeps saving to the account and running jobs against it. A new tab reads cbm:local and opens the browser copy, so whatever B wrote is lost.

I reproduced all four cases on AFTER, using copies of t_fb.js and common.js in /tmp/claude-0/s/774633803909/scratchpad/wf2/localsync/ with ports 9203-9205:
- twotab: B stays on kind 'account' and its rename goes to the account. New tab C shows name 'X', so the rename is lost.
- overwrite: A's author edit ends up as '' in A and in C. B's fallback set pbase=null, so idbSaveLive wrote B's account-based copy without merging.
- clobber: cbm:local becomes ['Y'], so C opens X from the account as 'X' instead of 'X (kept locally, newer)'.
- leader2: the job is Done, but the account copy gets the new analyzedAt while A2 and the browser copy keep
   vfix: Make cbm:local shared across tabs (index.html):

1) setLocal (line 807): re-read the list first.
function setLocal(pid, on) { try { store.local = new Set(JSON.parse(lsGet('cbm:local') || '[]')); } catch (e) { } if (on) store.local.add(pid); else store.local.delete(pid); lsSet('cbm:local', JSON.stringify([...store.local])); }

2) Just before `async function initStore()`, add a listener so other tabs switch the project to the browser copy. This also re-syncs the open project, so it does not depend on the order in which the BroadcastChannel message and the storage event arrive:
window.addEventListener('storage', async e => {
  if (e.key !== 'cbm:local' || !store.col) return;
  try { store.local = new Set(JSON.parse(e.newValue || '[]')); } catch (x) { return; }
  if (store.local.size && !store.idb) store.idb = await withTimeout(idbOpen(), 5000);
  await listProjects();
  if (P && !P.sample && store.local.has(P.id)) lockProject(P.id, syncLive);
});
(Another tab's base has rev 0, from the account, and the browser copy's rev is at least 1. So syncLive and idbSaveLive merge the browser copy in rather than overwrite it.)

3) The saveNow fallback (lines 1122-1125): publish the id only after the browser copy exists, so another tab never finds an empty record and calls projectGone, which would remove the id from the list. Keep pbase if another tab already moved the project here, so the write merges with that copy. Do not remove the id in the catch, because it might be another tab's entry

 - vote real=True: I could not refute it. Nothing in the AFTER copy keeps other tabs' list of browser-kept projects up to date. store.local is read from cbm:local only in initStore (index.html:1019). setLocal (807) writes the tab's own copy of the list without reading it first. There is no 'storage' listener. The only cross-tab path is the BroadcastChannel 'project' message: externalProjectChange (2614) calls listProjects and syncLive, which both use the tab's stale kindOf() and so read the account copy. cbm:local and setLocal are new in the fix diff, so (d) is new. In BEFORE, the fallback switched the whole tab to 'browser', so data was lost in other ways.

I reproduced it against the AFTER server on port 9303, using a copy of t_fb.js in /tmp/claude-0/s/774633803909/scratchpad/wf2/localsync/:
- twotab: after A's fallback, B shows kind 'account' and 'Saved to your Claude account'. B's rename goes to the account only, A never sees it, and new tab C opens the browser copy named 'X'.
- overwrite: B's own refused save clears pbase and overwrites A's browser copy without merging. A's author edit is reverted in A itself and in tab C.
- leader2: the job in leader B finishes as Done, but its result goes to the account copy (its analyzedAt changed). A and the browser copy keep the old analyzedAt.
- clobber: B writes cbm:local as ['Y'], which drops X. Tab C opens X from the stale account copy: name 'X', not 'X (kept locally, newer)'.

With the reporter's patch (patchfb.js), all four cases keep the change
   vfix: Refined fix, tested as /tmp/claude-0/s/774633803909/scratchpad/wf2/localsync/patchfb2.js. It passes twotab, overwrite, clobber, leader2 and t_race.js.

1) setLocal (807): read the shared list again first.
function setLocal(pid, on) { try { store.local = new Set(JSON.parse(lsGet('cbm:local') || '[]')); } catch (e) { }
  if (on) store.local.add(pid); else store.local.delete(pid); lsSet('cbm:local', JSON.stringify([...store.local])); }

2) Before initStore, add:
window.addEventListener('storage', async e => {
  if (e.key !== 'cbm:local' || !store.col) return;
  try { store.local = new Set(JSON.parse(e.newValue || '[]')); } catch (x) { return; }
  if (store.local.size && !store.idb) store.idb = await withTimeout(idbOpen(), 5000);
  if (P && !P.sample && store.local.has(P.id)) externalProjectChange(P.id); else listProjects();
});
The open project then merges in the browser copy at once. The account pbase has rev 0, which differs from the browser copy's rev, so syncLive and idbSaveLive merge it.

3) saveNow fallback (1123-1125):
store.idb = store.idb || await idbOpen();
let shared = false; try { shared = JSON.parse(lsGet('cbm:local') || '[]').includes(p.id); } catch (x) { }
if (p === P && !shared) pbase = null;
await idbSaveLive(p); setLocal(p.id, true); savedList(p); setStatus('saved', '...'); return true;
} catch (e2) { }
The catch is now empty. Calling setLocal(p.id, false) there could drop an entry another tab made.

4) saveAcct, after `await saveAccount(p); if (p !== P) return

### P3 [low] (account) Deleting a project kept in the browser leaves its older account copy, which comes back on the next load
@ /home/user/fanfic_fix/index.html:1052
SCEN: Project X was saved to the account, then a later save was refused, so X is kept in the browser. The user deletes X. removeProject takes the 'browser' branch: it removes the browser copy and clears the cbm:local entry, but the account documents remain ('account docs for X 3'). On reload (or the next listProjects), the account copy is listed and opens again with its pre-fallback name 'X'. Reproduced with t_fb.js del. BEFORE behaved the same, so the fix left this in place.
FIX: In removeProject, delete the account copy whenever the account is connected, then the browser copy:
  const k = kindOf(id);
  if (store.col) { const s = await store.col.where('pid', '==', id).get(); for (const d of s.docs) await store.col.doc(d.id).delete(); delete store.sig[id]; }   // a project kept in this browser can still have an older copy in the account
  if (k === 'browser') { await idbDel(id); if (store.local.has(id)) setLocal(id, false); }
Tested (in patchfb.js): 'account docs for X 0', and after reload X is no longer listed.

 - vote real=True: The problem is real. I traced the code in /home/user/fanfic_fix/index.html and reproduced it.

How it happens:
1. A save is refused with invalid_argument. saveNow (lines 1119-1124) adds the project to the cbm:local list (setLocal(p.id, true)) and writes it to IndexedDB. It never deletes the copy already in the account, so those documents stay, including the p_ project document under the old name.
2. The user deletes the project. In that tab, kindOf(id) returns 'browser', so removeProject (line 1052) runs only the browser branch: it deletes the IndexedDB copy and removes the id from cbm:local. The account documents are left alone. The confirm dialog only says the project goes from "this browser".
3. On the next listProjects (after a reload or in a new tab), line 1034 drops account documents only when their pid is in store.local. The pid was just removed from that list, so the old account copy is listed and opens again. loadProject then reads it through loadAccount, because kindOf is now 'account'.

I ran a copy of the earlier t_fb.js del script, unpatched, against the AFTER server on port 9206:
- After the delete: "account docs for X 3".
- After a reload (new tab): list "X", and the project reopened as "X" from the account (status "Saved to your Claude account").

BEFORE had the same problem. Its removeProject used store.kind, which the fallback switched to 'browser', and the account copy came back on reload. So the fix did not cause this, but it did not fix it either.

I also
   vfix: In /home/user/fanfic_fix/index.html, change removeProject (lines 1049-1053) so that it deletes the account copy whenever an account is connected, then deletes the browser copy:

async function removeProject(id) {
  const k = kindOf(id);
  if (store.col) { const s = await store.col.where('pid', '==', id).get(); for (const d of s.docs) await store.col.doc(d.id).delete(); delete store.sig[id]; }   // a project kept in this browser can still have an older copy in the account
  if (k === 'browser') { await idbDel(id); if (store.local.has(id)) setLocal(id, false); }
}

Delete the account copy first. If the browser copy and its cbm:local entry went first and the account delete then failed, the old copy would come back.

Optional: in deleteProject (around line 3060), the confirm text could name both places for a project kept in the browser.

 - vote real=True: I could not refute it. The problem happens in the AFTER copy (/home/user/fanfic_fix/index.html).

Why nothing stops it:
- When the account refuses a save, saveNow's fallback (lines 1119-1125) only calls setLocal(p.id, true) and writes the project to IndexedDB. It never deletes the account documents that earlier saves wrote.
- After that, kindOf(id) (line 806) returns 'browser'. removeProject (lines 1049-1052) uses if/else-if, so it takes only the 'browser' branch: it deletes the IndexedDB record and takes the id out of cbm:local. The account documents for that pid stay.
- listProjects (line 1034) hides account rows only while their pid is in store.local. Once the id is removed, the old account copy is listed again.
- deleteProject (line 3060) adds no extra cleanup. The confirm text says only "removed from this browser", so the user is never told an older copy is still in the account.

Reproduction: I copied t_fb.js into /tmp/claude-0/s/774633803909/scratchpad/wf2/fbdel-refute/ and ran it against the AFTER server on port 9306, with mock Ollama on 9307 and mock Claude on 9308.
- After the refused save, the account copy is still named "X" and the project is listed as "X (kept locally)".
- After the delete there are still 3 account docs for X.
- A new tab lists "X" and opens it from the account under its old name.

The proposed fix passes the same test: 0 account docs after the delete, and the new tab no longer lists X. It is safe in the other modes:
- store.col is set only in ac
   vfix: In removeProject (/home/user/fanfic_fix/index.html line 1051), delete the account copy whenever the account is connected, not only when the project is kept there, and make the browser step a separate if instead of else-if:

async function removeProject(id) {
  const k = kindOf(id);
  if (store.col) { const s = await store.col.where('pid', '==', id).get(); for (const d of s.docs) await store.col.doc(d.id).delete(); delete store.sig[id]; }   // a project kept in this browser can still have an older copy in the account
  if (k === 'browser') { await idbDel(id); if (store.local.has(id)) setLocal(id, false); }
}

Tested with the minimal patch /tmp/claude-0/s/774633803909/scratchpad/wf2/fbdel-refute/patchdel.js: 0 account docs for X after the delete, and a new tab no longer lists X.

### P4 [low] (account) Projects kept in the browser are listed for any Claude account that uses this browser
@ /home/user/fanfic_fix/index.html:1019
SCEN: cbm:local and the IndexedDB projects belong to the browser, not to an account. Alice's save is refused, so her project is kept in this browser. Bob then signs in to claude.ai with another account in the same browser profile and opens the app. In account mode, listProjects lists Alice's project and opens it: "bob: store account | project list [\"Alice's private project (kept in this browser)\"] | open Alice's private project ...". Bob can read, edit and delete it. In BEFORE, account mode never listed browser projects ('project list []'). Reproduced with t_uid.js; the mock gives each user its own collection.
FIX: Give each account its own list. In initStore's account branch: `store.lk = 'cbm:local:' + uid; try { store.local = new Set(JSON.parse(lsGet(store.lk) || '[]')); } catch (e) { }`. Use store.lk in setLocal, and in the storage listener if one is added. Tested with /tmp/claude-0/s/774633803909/scratchpad/wf2/account/patchuid.js: Bob's list is [] and he opens the example.

 - vote real=True: The problem is real, and I reproduced it in the AFTER copy. The C12 fix added a list of projects "kept in this browser". It is stored under one localStorage key, `cbm:local` (index.html:807 and :1019). That key, like IndexedDB, belongs to the browser origin, not to a Claude account. Account data, by contrast, is split per user with `db.collection('data/users/' + uid)`. In account mode, `initStore` loads `cbm:local` whatever the uid. `listProjects` (1033-1034) then lists every IndexedDB project named in that set. `kindOf` (806) sends those projects to `'browser'`, so `loadProject`, `saveNow` and `removeProject` act on them. A second account signed in to the same browser profile can therefore list, open, edit and delete the first account's projects. The app runs inside the claude.ai artifact runtime (`window.claude.use('db'/'user')`, `hot`), so different accounts opening the app in one browser profile share its origin storage.

In BEFORE, `listProjects` in account mode read only `store.col` (fanfic_beats/index.html:972-974), so this is new in AFTER.

How I reproduced it: AFTER `server.mjs` on port 9209, with my copy of `t_uid.js` and a mock that gives each uid its own collection. Alice's save is refused and her project is kept in the browser. Bob then signs in: `bob: store account | project list ["Alice's private project (kept in this browser)"] | open Alice's private project (kept in this browser)`.

With the proposed patch:
- Bob: `project list [] | open Romeo and Juliet: thr
   vfix: In /home/user/fanfic_fix/index.html, key the local-project list by account:
1) Line 805, the store object: add a default key so `setLocal` never writes to `"undefined"`: `const store = { kind: 'memory', col: null, idb: null, sig: {}, local: new Set(), wn: {}, lk: 'cbm:local' };`
2) Line 807: `function setLocal(pid, on) { if (on) store.local.add(pid); else store.local.delete(pid); lsSet(store.lk, JSON.stringify([...store.local])); }`
3) Line 1019, the account branch of `initStore`: `store.lk = 'cbm:local:' + uid; try { store.local = new Set(JSON.parse(lsGet(store.lk) || '[]')); } catch (e) { }`

Use `store.lk` in any storage-event listener added later. No migration is needed, because `cbm:local` exists only in the unreleased AFTER code.

 - vote real=True: I could not refute it. Nothing ties the 'cbm:local' list or the IndexedDB records to an account. initStore (index.html line 1019) reads the browser-wide key 'cbm:local' in the account branch without using uid. setLocal (line 807) writes the same key. kindOf (line 806) sends any pid in that set to IndexedDB. listProjects (lines 1033-1034) and otherFics (lines 1062-1063) then list those projects for whichever account is signed in. Nothing checks the owner on open or on remove: openProject reaches loadProject, which calls kindOf and then idbGet, and removeProject calls idbDel.

I re-ran the reporter's t_uid.js against the AFTER copy on my port 9309. The mock gives each uid its own collection.
- Without a fix, Alice's refused save is kept in the browser. Bob then signs in with store kind 'account', and his project list is ["Alice's private project (kept in this browser)"]. The app opens that project for him.
- With the per-uid patch, Bob's list is [] and he gets the example. When Alice comes back, she still sees and opens her project (kindOf gives 'browser'), and localStorage holds only 'cbm:local:alice'.

In BEFORE there is no 'cbm:local' at all. Account mode never lists IndexedDB projects, so this is a regression in the normal account path. Severity stays low for four reasons:
- It needs two accounts in one browser profile and a save the account refused.
- Anyone using that profile can already read browser storage.
- BEFORE already shows every IndexedDB project when the account
   vfix: Keep a separate local list for each account. In the store literal, add a default key so a call outside account mode cannot write a key named 'undefined': `const store = { kind: 'memory', col: null, idb: null, sig: {}, local: new Set(), wn: {}, lk: 'cbm:local' };`. In setLocal (line 807), use `lsSet(store.lk, JSON.stringify([...store.local]));`. In initStore's account branch (line 1019), use `store.lk = 'cbm:local:' + uid; try { store.local = new Set(JSON.parse(lsGet(store.lk) || '[]')); } catch (e) { }`. If a 'storage' event listener for this list is added later, it should also watch store.lk. I tested this with /tmp/claude-0/s/774633803909/scratchpad/wf2/uidrefute/t_uid2.js (PATCHUID=1, which uses /tmp/claude-0/s/774633803909/scratchpad/wf2/uidrefute/patchuid.js). Bob's list is [] and he opens the example. Alice still lists and opens her project from the browser.

### P5 [medium] (browser) Confirming 'Delete this project?' after another tab deleted that project deletes a different project
@ index.html:3062
SCEN: Tab A opens the 'Delete this project?' confirmation for X. Tab B deletes X. A's projectGone switches A to projList[0] ('Keep me') while the confirmation stays open. A clicks 'Delete project': deleteProject reads P.id only after the confirm returns, so it removes 'Keep me', not X. t_r2.js: BEFORE ends with stored ["Keep me"]. AFTER ends with stored [] ('A now has open: Keep me | A confirm still open true', then 'stored projects []'). Data loss of a project the user did not choose. Before the fix, P could not change while the modal was open.
FIX: In deleteProject, take the id before the confirmation: `const id = P.id; const ok = await confirmBox(...); if (!ok || !P || P.id !== id) return;` and drop the later `const id = P.id;`. Also close the project's dialogs in projectGone: `for (const d of ['#dlgConfirm','#dlgBeat','#dlgRun','#dlgExport']) if ($(d).open) $(d).close();`. Closing #dlgConfirm makes confirmBox resolve false. With both changes, t_r2 ends with stored ["Keep me"].

 - vote real=True: I reproduced it. The fix introduced this problem: it did not happen before.

How it happens in the AFTER copy (/home/user/fanfic_fix/index.html):
1. Tab A opens the confirmation. `deleteProject` (line 3058) waits on `confirmBox` and reads `const id = P.id` only after it returns.
2. Tab B deletes X and posts `{t:'project', pid:X}`.
3. Tab A runs `externalProjectChange`, then `lockProject(X, syncLive)`. `readLive` returns null, so `syncLive` (line 989) calls the new `projectGone(X)` (line 995). That sets P to the example project and, through a setTimeout, opens `projList[0]` ('Keep me'). The modal #dlgConfirm stays open.
4. A clicks 'Delete project'. `P.id` is now Keep me's id, so `jobCmd('cancelwhere')`, `removeProject` and `bcPost` all act on Keep me.

In the BEFORE copy, `syncLive` simply returned when the project was missing, so P could not change while the modal was open. If A clicked before `openProject` finished, P would be the example project and `deleteProject` would go on with id 'example'. That path is wrong too.

Reproduction: copies of the earlier scripts with my ports, in /tmp/claude-0/s/774633803909/scratchpad/wf2/delconfirm/ (t_r2.js; servers on 9220 BEFORE, 9221 AFTER, mock Ollama on 9222).
- BEFORE: A still has 'Delete me' open, confirm open; stored ["Keep me"].
- AFTER: A now has 'Keep me' open, confirm still open; stored []. The project the user did not choose is deleted.

Fix checks:
- With only the id fix (patch_id.js): stored ["Keep me"].
- With only the 
   vfix: The essential fix is in deleteProject (index.html around line 3058). Read the id before the confirmation, and stop if that project is no longer the open one when the user confirms:

  const id = P.id;
  const ok = await confirmBox('Delete this project?', ...same text..., 'Delete project');
  if (!ok || !P || P.id !== id) return;   // it was closed meanwhile (deleted in another tab)

Then remove the later `const id = P.id;` line.

This also covers the moment between projectGone and its delayed openProject, when P is the example project.

Optional (for a clearer UI, not needed for the data loss): at the start of projectGone's toast line, close the project's dialogs: `for (const d of ['#dlgConfirm','#dlgBeat','#dlgRun','#dlgExport']) if ($(d).open) $(d).close();`. confirmBox's `returnValue` is still '', so it resolves false, and the user no longer sees a stale confirmation that does nothing.

Verified in /tmp/claude-0/s/774633803909/scratchpad/wf2/delconfirm/:
- patch_id.js alone: t_r2 ends with stored ["Keep me"].
- patch_id.js + patch_close.js: also ["Keep me"], and the confirm is closed.
- Normal cancel and normal delete are unchanged.

 - vote real=True: I could not refute it. I reproduced it in the AFTER copy (/home/user/fanfic_fix/index.html) and found nothing that stops it.

Why it happens:
- deleteProject (line 3058) checks P.sample only before the confirmation. It reads `const id = P.id` only after `await confirmBox(...)` returns.
- While the confirmation is open, A gets B's message ({t:'project'}). That runs externalProjectChange, then lockProject(syncLive), then readLive. readLive returns null, so projectGone runs. projectGone was added by the fix.
- projectGone sets P = makeSample() and then calls openProject(projList[0].id) on a setTimeout. Nothing closes #dlgConfirm: its only onclose is confirmBox's own, and the only loop that closes all dialogs is in openEngDlg.
- So when the user clicks 'Delete project', the dialog text still names the deleted project, but P.id now belongs to 'Keep me', and that project gets deleted.
- In BEFORE, syncLive simply returned when the project was missing, so P could not change while the dialog was open.

Reproduction: I copied t_r2.js to /tmp/claude-0/s/774633803909/scratchpad/wf2/delrefute/ and ran it on ports 9320-9322.
- BEFORE: 'A now has open: Delete me', confirm still open, stored ["Keep me"].
- AFTER: 'A now has open: Keep me', confirm still open, stored []. A project the user never chose is gone.

The same thing happens with the other confirmBox caller, 'Remove this fanfic?' (line 3227). Both projects start from the example, so they share the story ids fa/fb/fc. In AFTER, confi
   vfix: In deleteProject (index.html ~3058), take the id before the confirmation and check it again afterwards:
```
const id = P.id;
const ok = await confirmBox('Delete this project?', ...);
if (!ok || !P || P.id !== id) return;
```
Then delete the later `const id = P.id;`.

In projectGone (~995), before the toast, close the dialogs that belong to the project:
```
for (const d of ['#dlgConfirm', '#dlgBeat', '#dlgRun', '#dlgExport']) if ($(d).open) $(d).close();
```
Closing #dlgConfirm makes confirmBox resolve false. That also covers the 'Remove this fanfic?' confirmation, which otherwise removes a story with the same id from the project that opens next.

The first change alone is enough for this report. The second one also covers removefic.

### P6 [low] (browser) The story dialog left open by projectGone submits into the next project
@ index.html:2829
SCEN: A has 'Add fanfic' (or 'Edit text') open for X when B deletes X. projectGone opens projList[0] but leaves #dlgStory open. On submit, submitStory adds to (or edits) the current P. t_r3.js: AFTER stores 'Keep me: ... | My new fic for Delete me' (the fic went into the other project). t_r3e.js (edit mode): projects copied from the example share story ids, so the retitle changed 'Wake Before Dawn' in 'Keep me' ('Keep me: Romeo and Juliet | Retitled in the dialog | ...'). With ids that differ, `s` is undefined, which throws a TypeError after pushUndo. Before the fix this path brought X back instead (C4).
FIX: In projectGone, add `if ($('#dlgStory').open && !(ui.dlg && ui.dlg.mode === 'newproject')) $('#dlgStory').close();`. To keep the user's text instead, store `pid: P.id` in ui.dlg in openStoryDlg and return early in submitStory when `d.mode !== 'newproject' && (!P || P.id !== d.pid)`. With the dialog-closing patch (patch_gone.js), t_r3 leaves 'Keep me' unchanged.

 - vote real=True: The problem is real in the AFTER copy (/home/user/fanfic_fix/index.html), and I reproduced it.

How it happens:
- When tab B deletes project X, it now broadcasts that. Tab A receives it and runs externalProjectChange, then syncLive, then projectGone(X) (lines 989 and 995-1004).
- projectGone sets P to the example, clears ui.edit (so the beat dialog is protected by beatDlgStale) and opens projList[0] after a 0 ms timeout.
- It never touches #dlgStory or ui.dlg. That modal dialog stays open with its old title and the user's text.
- On submit, submitStory (2811-2833) acts on whatever P is now:
  - 'addfic' adds the fic to the other project.
  - 'edit' runs `sid = d.sid; const s = P.stories[sid]` (line 2829) against the other project.
- The 'From another project' tab (copyFromOther) also writes into the current P.
- The only other code that changes P while the modal is open is the openProject that projectGone itself schedules, so projectGone is the one place to fix.

Reproduction: Playwright, AFTER copy on port 9223, BEFORE copy on 9224, mock Ollama on 9225. Scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf2/storydlg-gone/ (t_gone.js, common.js, patch_close.js).
- **addfic:** A now shows 'Keep me' with the 'Add a fanfic' dialog still open and the toast 'This project was deleted in another tab.' After submit, the store holds 'Keep me: o1=Romeo and Juliet | fa=Wake Before Dawn | fb=... | fc=... | s4a4qs62edge=My new fic for Delete me'. The fic went into the wrong project wi
   vfix: In projectGone (index.html, just before the line `toast('This project was deleted in another tab.', true);`, about line 1001), add:

  if ($('#dlgStory').open && !(ui.dlg && ui.dlg.mode === 'newproject')) $('#dlgStory').close();

A 'newproject' dialog does not depend on P, so it stays open. With this one line (my patch: /tmp/claude-0/s/774633803909/scratchpad/wf2/storydlg-gone/patch_close.js), all three cases (addfic, edit with shared ids, edit with distinct ids) leave 'Keep me' unchanged. The dialog is closed, nothing is added to the undo stack, and no page errors appear.

Optional, to keep the user's text and also cover the openProject race: set `ui.dlg = { mode, sid, pid: P.id }` in openStoryDlg. Then, in submitStory after the title/text checks, add `if (d.mode !== 'newproject' && (!P || P.id !== d.pid)) { $('#dlgStory').close(); toast('That project was closed or deleted, so nothing was saved.', true); return; }`. Do the same in copyFromOther, both before and after its `await fetchStory`.

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops this. projectGone (index.html:995-1005) closes nothing. It sets P = makeSample() and then calls setTimeout(openProject(projList[0].id)). openProject (3046) does not close dialogs either. submitStory (2811) reads ui.dlg = { mode, sid } from openStoryDlg (2781), which records neither the project id nor the project object, and then mutates whatever P is open at submit time. The only call sites of projectGone are syncLive (989) and saveNow's 'gone' path (1119). No other code closes #dlgStory.

I reproduced every variant against an AFTER server on port 9323, in two Playwright tabs. Tab A had the dialog open and tab B deleted the project. Scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf2/storydlg-refute/.
- t_add.js: the dialog stays open and 'Keep me' is now open. Clicking Add stores "Keep me: ... | My new fic for Delete me".
- t_edit_shared.js: both projects came from the example, so they share the story ids o1/f1... The edit retitled 'Wake Before Dawn' in 'Keep me' and replaced its text and author with the deleted project's text and author.
- t_edit_diff.js: the story id is unique to the deleted project. Submitting throws "Cannot read properties of undefined (reading 'text')". pushUndo has already run by then, so ui.undo goes from 0 to 1 and holds a step that does nothing.
- t_add_only.js: the deleted project was the only one, so the example stays open. Submitting materialises the example into a new stored project t
   vfix: The smallest fix is one line in projectGone (index.html ~1001), placed before the toast:
  if ($('#dlgStory').open && !(ui.dlg && ui.dlg.mode === 'newproject')) $('#dlgStory').close();
Tested by patching the page through a route. With it, t_add and t_edit_shared leave 'Keep me' unchanged, t_edit_diff throws nothing and adds no undo step, and t_add_only stores nothing.

A guard in submitStory is more robust. It also covers this tab's own deleteProject switching P while removeProject is still awaited. It compares the project object rather than the id, because materialize changes P.id but keeps the same object, and P is replaced only when the project changes:
  openStoryDlg: ui.dlg = { mode, sid, p: P };
  submitStory, right after `const d = ui.dlg;`:
  if (d.mode !== 'newproject' && d.p !== P) { $('#dlgStory').close(); toast('That project is no longer open, so nothing was saved.', true); return; }
Also tested: it gives the same results on all four scripts.

Patch helper: /tmp/claude-0/s/774633803909/scratchpad/wf2/storydlg-refute/patch.js (PATCH=close or PATCH=guard). All processes on ports 9323-9325 are stopped.

### P7 [medium] (browser) withProject's per-field rollback keeps an edited new analysis but restores analyzedAt and un-stales the fanfics' comparisons
@ index.html:2465
SCEN: The original is re-analysed and its fn result is in P. The save fails (quota; in account mode the window is several seconds of network). While that save is running, the user edits a beat of the new analysis. Rollback skips `an` (changed since) but restores analyzedAt, engine and model, and every fanfic's `al` (stale:true -> false). The user's own queued save then stores the new beats with the old analyzedAt and with old-beat comparisons shown as current, so beat ids e1..eN point at different beats. t_r1.js (the user edit runs inside the failing put): AFTER stored {at = old 19:10:22.681, e2 = new 'A storm wrecks a ship on...', userEdit true, ficStale false}, 'YES (inconsistent)'. BEFORE stored a consistent copy (new at, ficStale true).
FIX: Make the rollback all-or-nothing. Right after fn, record what fn changed: `const did = []; for (const s of Object.values(P.stories)) { const o = was.stories[s.id]; if (o) for (const k of SKEYS) { const h = hv(s[k]); if (h !== hv(o[k])) did.push([s, k, h]); } }`. On failure, use `if (did.every(([s, k, h]) => P.stories[s.id] === s && hv(s[k]) === h)) for (const [s, k] of did) s[k] = was.stories[s.id][k];` in place of the per-field loop. Read `was` at failure time, because rebaseUndo may have merged another tab's value into it. Tested by patching the page (patch_rb.js): t_r1 then stores a consistent copy (ficStale true), and t_c14 still rolls back (memAt = storedAt = the time before the job, undo 4).

 - vote real=True: The report is right, and I reproduced it twice, including once with real UI timing.

How it happens (index.html in /home/user/fanfic_fix):
- At line 2458 withProject records `after`. At 2463-2466 it puts back each field separately when that field still has fn's value.
- When the original is re-analysed, fn (lines 2501-2504) changes the original's an, engine, model and analyzedAt, and sets `al.stale = true` on every fanfic (in place).
- The user can still edit the new beats while the save is running. render() has already drawn them, and beatDlgStale only rejects a dialog opened before the analysis arrived. saveBeat or deleteBeat (mutate) then changes `an` only. The fanfics' `al` is left alone because it is already stale.
- When the save fails, `an` is kept, but analyzedAt, engine, model and every fanfic's `al` are put back, so stale goes from true to false.
- The user's queued save (mutate's 600 ms timer) runs after the rollback. If it fires during the failing save, it is chained behind it, and the rollback's await was registered first. That save stores new beats with the old analyzedAt, alongside old comparisons that still use the old beat ids e1..eN but look current. The "compare again" hint (line 2257) and every `!al.stale` check treat them as valid.
- A fanfic re-analysis has the same flaw: fn sets `t.al = null`, and the rollback brings back the old `al`, keyed by the old fanfic beat ids.

Reproductions (scripts in /tmp/claude-0/s/774633803909/scratchpad/wf2/rb_partial/):

   vfix: Make the rollback all-or-nothing, keyed by story id and value hash rather than object identity (index.html, withProject's open path).

1. Line 2458: replace
  const after = {}; for (const s of Object.values(P.stories)) for (const k of SKEYS) after[s.id + ':' + k] = hv(s[k]);
with
  const did = []; for (const s of Object.values(P.stories)) { const o = was.stories[s.id]; if (o) for (const k of SKEYS) { const h = hv(s[k]); if (h !== hv(o[k])) did.push([s.id, k, h]); } }

2. Lines 2463-2466: replace the per-field loop
  for (const s of Object.values(P.stories)) { const o = was.stories[s.id]; if (!o) continue; for (const k of SKEYS) { ... } }
with
  // all or nothing: once anything the job changed has been changed again (the user edited the new beats), keep its whole result
  if (did.every(([sid, k, h]) => !P.stories[sid] || hv(P.stories[sid][k]) === h)) for (const [sid, k] of did) { const s = P.stories[sid], o = was.stories[sid]; if (s && o) s[k] = o[k]; }

Keep reading `was` when the save fails, because rebaseUndo may have merged another tab's value into it. Keep the existing undo-splice and throw.

Do not test `P.stories[sid] === s`: undo() replaces story objects, and an edit followed by an undo inside the save window would then skip a rollback that is needed.

Tested with /tmp/claude-0/s/774633803909/scratchpad/wf2/rb_partial/patch_mine.js against t_r1.js, t_acct.js, t_undo.js and t_c14.js.

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops it.

The code path (index.html 2452-2475): withProject runs fn(P), records `after` hashes, then calls queueSave() and render() before the save result is known. So the new beats are on screen and editable for the whole save. On failure, the per-field loop puts back each field that still holds fn's value (h === after) and still differs from `was`.

Why no guard applies:
- A user edit to `an` (saveBeat or deleteBeat change s.an in place, so its hash changes) leaves `an` alone, but analyzedAt, engine, model and each fanfic's `al` are still put back.
- mutate() is never blocked while a save runs.
- beatDlgStale() only catches a dialog opened before fn ran. A dialog opened on the new beats passes it, because d.an === s.an.
- saveBeat and deleteBeat on the original skip fixOmitted while the fanfics are stale, so they leave `al` untouched and the rollback takes it.
- The user's own queued save is chained after the failing save. withProject's continuation (the rollback) runs first, so that save stores the mixed state.

Reproduced in the AFTER copy two ways (folder /tmp/claude-0/s/774633803909/scratchpad/wf2/rb_refute):
1. The reporter's t_r1.js (browser mode, the edit injected inside the failing IndexedDB put). Stored result: old analyzedAt, new beats including the user's edit, ficStale false. BEFORE stored a consistent copy.
2. A new real-UI test in account mode, t_acct_ui.js: 1500 ms latency, and the job's first write fails with
   vfix: In withProject's open-project branch (index.html around 2457-2467), roll back all of fn's change or none of it, and drop the undo step only when it does roll back.

Replace
  const after = {}; for (const s of Object.values(P.stories)) for (const k of SKEYS) after[s.id + ':' + k] = hv(s[k]);
with
  const did = []; for (const s of Object.values(P.stories)) { const o = was.stories[s.id]; if (o) for (const k of SKEYS) { const h = hv(s[k]); if (h !== hv(o[k])) did.push([s, k, h]); } }

and replace the failure block's body with:
  if (P && P.id === pid && !P.sample && did.every(([s, k, h]) => P.stories[s.id] === s && hv(s[k]) === h)) {
    for (const [s, k] of did) s[k] = was.stories[s.id][k];   // read `was` now: rebaseUndo may have merged another tab's value into it
    const i = ui.undo.lastIndexOf(was); if (i >= 0) ui.undo.splice(i, 1);
    render();
  }

If anything fn changed has been changed again (a beat edit, a removed story, an undo), nothing is rolled back. The result then stays whole and consistent, as in BEFORE: new analyzedAt, comparisons marked stale, undo step kept. The job still reports save_failed. Tested via /tmp/claude-0/s/774633803909/scratchpad/wf2/rb_refute/patch_rb.js, which leaves the undo splice outside the condition; keeping it inside is the one deliberate difference.

### P8 [low] (browser) In the tab that deletes, a job result landing right after the removal writes the project back (pbase = null turns the gone guard off)
@ index.html:3065
SCEN: deleteProject removes X, sets pbase = null, then opens projList[0]. Until that load finishes, P is still X. A job for X past its model call (cancel only aborts fetches) reaches withProject. syncLive returns because pbase is null, fn runs on P, and idbSaveLive sees `!cur` but `known` is false, so it writes X back. The job reports done. t_r4.js uses a hook on the delete broadcast to make the job's withProject call at that moment. AFTER: 'job: job done (pbase null, open Delete me; fn ran on Delete me) | stored ["Delete me (job result)","Keep me"]'. The window is short (until the next project has loaded).
FIX: Leave the deleted project at once: `pbase = null; P = makeSample(); bcPost(...)` in deleteProject. Any later withProject(X) then takes the closed path, where idbUpdate throws 'gone', and queueSave ignores the sample. With patch_gone.js, t_r4 gives 'job gone' and stored ["Keep me"]. A sturdier option is a set of deleted ids that idbSaveLive also checks (`if (!cur && (known || goneIds.has(p.id))) throw {code:'gone'}`).

 - vote real=True: The problem is real in /home/user/fanfic_fix/index.html, and it is slightly wider than the report says. I reproduced it with a real job, not only with the report's broadcast hook.

How it happens: deleteProject (line 3058) cancels the project's jobs with jobCmd('cancelwhere'), but that only aborts a fetch. A quick-engine job sleeping in its 20 ms pause still reaches withProject, and so does an LLM job whose withProject has already started. Line 3065 then sets pbase = null while P is still the deleted project X. The project switch only happens once openProject(projList[0]) has finished loading. With pbase null, both guards switch off: syncLive (line 988) returns without calling projectGone, and idbSaveLive (line 943) sets known to false. So `!cur && known` never throws, and os.put writes X back. saveNow then calls savedList, which puts X back into projList. The job ends 'done', and compare jobs it adds afterwards also write into the restored X through idbUpdate.

Reproduction (port 9229 serving AFTER, mock Ollama on 9230; scripts in /tmp/claude-0/s/774633803909/scratchpad/wf2/delwin/):
1. t_r4.js (the report's broadcast hook) on AFTER gives 'job done (pbase null, open Delete me; fn ran on Delete me)', with projList and stored both holding 'Delete me (job result)'. Confirmed.
2. t_quick.js is the natural case: a real quick-engine analyse job for X, with 'Delete project' clicked D ms after the job enters its 'Scanning' pause. On AFTER, D=14 to 20 regularly gave 'job done | projL
   vfix: In /home/user/fanfic_fix/index.html, mark the deleted project object, add the mark only after removeProject succeeds, and check it inside the save transaction:

```js
// next to `let pgen = 0;` (line 880)
const dropped = new WeakSet();   // project objects deleted in this tab: never write them back

// idbSaveLive (line 944), checked inside the transaction so a save queued behind the delete is caught
if (!cur && (known || dropped.has(p))) throw { code: 'gone' };

// deleteProject
const id = P.id, gp = P;                                   // was: const id = P.id;
...
dropped.add(gp); pbase = null; if (P === gp) P = makeSample(); bcPost({ t: 'project', pid: id });   // line 3065
```

Why each part:
- The check inside idbSaveLive covers case (b): a result applied to X before the delete whose write lands after it.
- `P = makeSample()` sends any later withProject(X) down the closed path, where idbUpdate throws 'gone'. It also stops saveNow's gone branch from calling projectGone, which would show 'deleted in another tab' and open the next project a second time.
- A WeakSet of the object, rather than a Set of ids, leaves re-importing a just-deleted project from its saved file working.
- Adding the mark only after removeProject succeeds means a failed delete does not block later saves.

For account mode, add `if (dropped.has(p)) throw { code: 'gone' };` at the top of saveAcct (untested).

Tested as /tmp/claude-0/s/774633803909/scratchpad/wf2/delwin/patch_ws.js.

 - vote real=True: I could not refute it. In the AFTER copy no guard stops a job's save from writing a project back after this tab deletes it.

Why it happens (index.html in /home/user/fanfic_fix):
- deleteProject (line 3065) sets `pbase = null` after removeProject. P stays X until openProject has loaded the next project.
- syncLive returns early when pbase is null (`!pbase` at line 992), so projectGone is never called.
- In idbSaveLive (lines 943-944), `known` needs pbase, so `!cur && known` is false and X is written again.
- Cancelling a job only aborts its fetches. Quick-engine jobs have no abort checks at all, and nothing in withProject or saveNow checks for cancellation.

Tests, from /tmp/claude-0/s/774633803909/scratchpad/wf2/delguard/t.js (app server on port 9329):
- `bc` (the reporter's hook on the delete broadcast): X comes back as "Delete me (job result)".
- `post` (no hook inside the delete; T.withProject(X) is called in a setTimeout right after the confirm click): the job's read lands after the delete, finds pbase null, fn runs on X and X is saved back.
- `quick` (no injection at all): a real quick-engine analysis of a 3 MB fanfic, with Delete confirmed while it computes (click 150-400 ms after it starts). X was written back with the job's analysis and comparison (`ficEngine: "quick"`, 24 beats, `al: true`), the toast said "Analysed ...", and the project reappeared in the list. This happened in 4 of 9 runs; the other 5 ended "cancelled". It happens whether the next project is large 
   vfix: Keep a set of ids this tab has deleted, and check it at write time, inside the save transaction:
1. Near `let pbase = null;` add: `const goneIds = new Set();   // projects this tab deleted: a late save must not write them back`
2. In deleteProject: `goneIds.add(id); pbase = null; bcPost({ t: 'project', pid: id });`
3. In idbSaveLive: `if (!cur && (known || goneIds.has(p.id))) throw { code: 'gone' };`
4. In saveAcct, inside the pass loop just before `await saveAccount(p);`: `if (goneIds.has(p.id)) throw { code: 'gone' };`
5. In importProject: `p.sample = false; p.updated = nowIso(); goneIds.delete(p.id);` (re-importing a deleted project's file is meant to bring it back).

Optional: in saveNow, use `if (p === P && !goneIds.has(p.id)) projectGone(p.id);` so the deleting tab does not show "This project was deleted in another tab."

Do not rely on `P = makeSample()` in deleteProject alone: a save queued before the switch still writes the project back.

### P9 [low] (browser) beatDlgStale refuses a legitimate save when another tab edited a different beat of the same text
@ index.html:2873
SCEN: B opens the dialog on e3 of the original. A edits the title of e5 and saves. B's merge replaces s.an with a new object (ps[k] = t[k]). B's Save is refused with the misleading toast 'analysed again or removed', and B's typed edits are lost. Beat ids only shift on re-analysis: saveBeat and deleteBeat never renumber. t_r5.js (a): BEFORE stored 'e3 has B's edit true | e5 Edited in A'. AFTER: 'false' plus that toast. The same over-refusal happens when the original is analysed for the first time while a fanfic dialog is open (oan null -> object).
FIX: Key the check on re-analysis, not on object identity. In openBeatDlg store `at: s.analyzedAt, oat: o0 ? o0.analyzedAt : null` (plus sid, eid, pid). In beatDlgStale return false when `s && s.an && s.analyzedAt === d.at && (o ? o.analyzedAt : null) === d.oat && (!d.eid || s.an.events.some(e => e.id === d.eid))`. Every re-analysis, undo and merge of a new analysis changes analyzedAt together with an. This relies on problem 3's fix, so that rollback cannot separate the two.

 - vote real=True: The main scenario is real, and I reproduced it in /tmp/claude-0/s/774633803909/scratchpad/wf2/beatstale/t.js. I used two tabs, with the AFTER copy on port 9232 and the BEFORE copy on 9233. The servers are stopped now.

How it happens: rebaseLive (/home/user/fanfic_fix/index.html:908) merges one field at a time. A beat edit in tab A changes the whole `an` field. When tab B has not changed `an` itself, its merge runs `ps[k] = t[k]`, so B's s.an becomes a new object. A's save broadcasts, and B runs externalProjectChange -> syncLive -> rebaseLive while its modal is still open. beatDlgStale (line 2873) then sees `s.an !== d.an`. It closes the dialog, drops the user's typing and shows 'analysed again or removed'.

Neither condition in that message is true. The beat ids are still valid:
- `an` is only replaced in jobAnalyse (line 2502), which sets analyzedAt at the same moment.
- saveBeat gives new beats a random id ('e'+rid).
- deleteBeat removes a beat without renumbering the others.

Results for case (a): A renames e5 while B's dialog is open on e3, then B edits e3's summary and saves.
- BEFORE: B's edit is stored and A's e5 title is kept.
- AFTER: B's edit is not stored, and B gets the 'analysed again or removed' toast.
- AFTER with the reporter's fix patched in through the page route: B's edit is stored and A's e5 title is kept.

The same over-refusal hits a fanfic dialog whenever another tab edits any canon beat, because the oan object is replaced.

The reporter's fix still re
   vfix: In /home/user/fanfic_fix/index.html, key the check on analyzedAt and on the ids still existing, not on object identity.

openBeatDlg (line 2848), replace the ui.edit line:
  const o0 = orig(); ui.edit = { sid, eid: e ? e.id : null, at: s.analyzedAt, oat: o0 ? o0.analyzedAt : null, pid: P.id };

beatDlgStale (line 2873), replace the first two lines:
  const d = ui.edit, s = d && P && P.id === d.pid && P.stories[d.sid], o = orig(), m = $('#dbMatch').value;
  if (s && s.an && s.analyzedAt === d.at && (o ? o.analyzedAt : null) === d.oat
      && (!d.eid || s.an.events.some(e => e.id === d.eid))                                            // the beat was not deleted meanwhile
      && ($('#dbMatchBox').hidden || !m || (o && o.an && o.an.events.some(e => e.id === m)))) return false;   // the chosen canon match still exists

Also update the comment above the function: beat ids only change when a text is analysed again, and every analysis sets analyzedAt together with `an`. Reword the toast as something like 'That text was analysed again, or this beat or its match was removed, while the dialog was open…'.

The match condition is needed. Without it, a canon beat deleted in another tab can be saved as a fanfic match that points at nothing, a case the current identity check already refuses. The fix depends on an and analyzedAt staying in step, which jobAnalyse guarantees (the only place `an` is assigned). Problem 3's fix should keep withProject's rollback restoring the two fields togethe

 - vote real=True: I could not refute it. Nothing in the AFTER copy prevents the refusal. In rebaseLive, each story field is taken as a whole: `an` is a single SKEY, so any edit to any beat in another tab changes hv(an) and replaces P.stories[sid].an with a new object (`ps[k] = t[k]`). BroadcastChannel then calls externalProjectChange, which runs syncLive and rebaseLive while B's dialog is still open (nothing defers this for an open dialog). When B clicks Save, beatDlgStale sees `s.an !== d.an`, closes the dialog, shows the "analysed again or removed" toast and drops what B typed. Beat ids are not renumbered by these edits. saveBeat sorts the events but keeps their ids and gives new beats 'e'+rid. deleteBeat only filters. Only the job result (line 2502) assigns a new analysis, and it sets analyzedAt at the same time. originalId never changes.

I reproduced it with /tmp/claude-0/s/774633803909/scratchpad/wf2/beatstale-refute/t.js on ports 9332-9334. Tab A made each edit through the real dialog while B's dialog was open on canon e3:
- (a) A edits e5's title: BEFORE stores B's e3 edit and A's e5 edit. AFTER refuses B (toast shown, B's edit not stored). With the reporter's fix, both edits are stored.
- (b) A adds a beat and (c) A deletes e6: same result as (a) in all three versions.
- (d) A re-analyses the original: the reporter's fix still refuses, as it should.

A fanfic dialog is refused the same way when another tab edits a canon beat's title (/tmp/claude-0/s/774633803909/scratchpad/wf2/beatsta
   vfix: Key the check on re-analysis, as the report proposes, and also check that the chosen canon match still exists.

In openBeatDlg (index.html ~2847):
  ui.edit = { sid, eid: e ? e.id : null, at: s.analyzedAt, oat: o0 ? o0.analyzedAt : null, pid: P.id };

In beatDlgStale (~2875):
  if (s && s.an && s.analyzedAt === d.at && (o ? o.analyzedAt : null) === d.oat && (!d.eid || s.an.events.some(e => e.id === d.eid))) return false;

In saveBeat, right after `if (beatDlgStale()) return;`, refuse a match that another tab deleted:
  const m = !$('#dbMatchBox').hidden && $('#dbMatch').value, o1 = orig();
  if (m && !(o1 && o1.an && o1.an.events.some(e => e.id === m))) { $('#dlgBeat').close(); render(); toast('The canon beat you matched was removed in another tab, so the beat was not changed. Open it again.', true); return; }

Testing (t.js, t2.js): with this change, an edit, add or delete of another beat in another tab no longer refuses Save. A re-analysis is still refused, and a deleted canon match is still refused. As the report says, this relies on an and analyzedAt always changing together. The only place that assigns a new analysis is the job result at line 2502, which sets both. In rebaseLive they could only come apart if this tab changed one of the two locally without the other. That would make the check refuse more than it needs to, never less.

### P10 [low] (browser) A comparison that lands while a fanfic beat's dialog is open is overwritten by Save (beatDlgStale does not cover al)
@ index.html:2890
SCEN: A fanfic's comparison is out of date, so the dialog opens with the match box hidden, and #dbMatch keeps its value from an earlier opening. The compare job (queued automatically after a re-analysis of the original) finishes while the dialog is open. The user changes only the title and saves. Because s.al is now fresh, saveBeat writes `$('#dbMatch').value`, which is left over from an earlier opening, into al.beats[eid]. t_r5.js (e): the new comparison had {"o":"e4","rel":"same","sim":0.71,...}; after Save it is {"o":"e5","rel":"same","sim":0.6,"note":""}. BEFORE and AFTER behave the same. With the box shown, a landing comparison is likewise replaced by the old prefilled match for that beat.
FIX: In openBeatDlg also store `al: s.al`. In saveBeat write the match only if the dialog showed it and the comparison is still the same one: `if (s.role === 'fanfic' && s.al && !s.al.stale && !$('#dbMatchBox').hidden && s.al === ui.edit.al) { ... }`. Title and other fields are still saved.

 - vote real=True: The problem is real, and I reproduced it in the AFTER copy through the normal queue flow, not by editing state by hand.

How it happens:
- openBeatDlg (index.html:2854-2861) shows and fills the match box only when the fic's comparison is fresh. When `s.al` is stale or null it hides #dbMatchBox and leaves #dbMatch, #dbRel and #dbNote as they were.
- A compare job's result comes in through alignJob, which sets `f2.al = al` (2548). withProject applies that to P in place, so `s.an` and `o.an` are the same objects as before.
- So beatDlgStale (2873) still returns false. It only compares `an` and the original's `an`, not `al`.
- saveBeat then checks `s.al && !s.al.stale` (2890), which is now true for the new comparison. It writes the leftover values from #dbMatch, #dbRel and #dbNote into `al.beats[eid]`.
- rebaseLive replaces only the keys that changed, so a comparison merged from another tab does the same. BEFORE has the same unguarded write (fanfic_beats line 2714).

Reproduction (/tmp/claude-0/s/774633803909/scratchpad/wf2/beatmatch-al/t.js and t2.js; mock Ollama on 9236, server on 9235; both stopped afterwards):
1. Built the original and the fic with the quick engine.
2. Re-analysed the original with Ollama. This marked the fic's comparison stale and queued its compare job automatically.
3. Opened fic beat e4 while that compare job was running. The match box was hidden and the select was empty.
4. The comparison came in with e4 = `{o:'e4',rel:'same',sim:0.7,note:'mock'}`.
5. I 
   vfix: index.html, openBeatDlg: right after the `if (isFic) { ... }` block (after line 2861), add:
  ui.edit.al = isFic ? s.al : null; ui.edit.m0 = isFic ? [$('#dbMatch').value, $('#dbRel').value, $('#dbNote').value.trim()].join('\n') : null;

saveBeat (line 2882): change the destructuring to
  const { sid, eid, al: al0, m0 } = ui.edit;

and line 2890 to
  if (s.role === 'fanfic' && s.al && !s.al.stale && al0 && (s.al === al0 || [$('#dbMatch').value, $('#dbRel').value, $('#dbNote').value.trim()].join('\n') !== m0)) {

What this does:
- Box hidden when the dialog opened: the match is never written.
- Same comparison as at opening: the match is written as before.
- A new comparison came in and the user left the match fields alone: the new comparison is kept.
- A new comparison came in and the user changed the match fields: the user's choice is written.

Title, summary, weight, function and position are saved in every case.

A simpler option is the reporter's `al0 && s.al === al0`. It also fixes the reported bug, but drops a deliberate rematch made while a comparison comes in.

 - vote real=True: I could not refute it, and I reproduced it in the AFTER copy through the normal path. No guard covers s.al. beatDlgStale (index.html:2873) compares only s.an, the original's an and the project id with what the dialog was opened on. alignJob (2545-2549) changes only f2.al, in place on the live P through withProject, so the fanfic's an stays the same object. Nothing closes #dlgBeat when a job lands; only render() runs. saveBeat (2890) then checks the current `s.al && !s.al.stale` rather than what the dialog showed, and writes `$('#dbMatch').value`. #dbMatch is only filled when the box is shown (2856-2860).

Steps I ran (scripts in /tmp/claude-0/s/774633803909/scratchpad/wf2/beatdlg-al/: t_al.js, t_norm.js, patch.js; mock Ollama on 9336, server.mjs from /home/user/fanfic_fix on 9335):
1. Made a project with the quick engine.
2. Re-analysed the original with Ollama. When it landed, the fanfic's comparison was marked stale and the automatic compare job started.
3. While that job ran, I clicked "Edit or rematch" on fanfic beat e2. The match box was hidden.
4. The comparison landed with e2 -> {"o":"e2","rel":"altered","sim":0.7,"note":"mock"}.
5. I changed only the title and clicked Save.

Results:
- No dialog opened earlier in the page, so #dbMatch was empty: the stored entry became {"o":null,"rel":"new","sim":0,"note":""}. The new match was wiped, and fixOmitted then marks canon e2 as omitted. This is worse than the reported case.
- An earlier dialog was cancelled with e4 picked: 
   vfix: In index.html, remember which comparison the dialog showed and write the match only against that same comparison.

1. In openBeatDlg, after `const isFic = ...` (line 2854), change
   `$('#dbMatchBox').hidden = !isFic;`
   to
   `ui.edit.al = isFic ? s.al : null; $('#dbMatchBox').hidden = !isFic;`

2. In saveBeat (line 2882), change
   `const { sid, eid } = ui.edit; const title = ...`
   to
   `const { sid, eid, al: al0 } = ui.edit; const title = ...`

3. At line 2890, change
   `if (s.role === 'fanfic' && s.al && !s.al.stale) {`
   to
   `if (s.role === 'fanfic' && s.al && !s.al.stale && s.al === al0) {   // only the comparison the dialog showed`

This also covers a hidden box: al0 is null whenever isFic was false. A separate `!$('#dbMatchBox').hidden` check is therefore not needed. Title, summary, weight, function and position are still saved.

Al objects are only replaced, never un-staled: a new comparison, a merge from another tab, or an undo each gives s.al a different identity. So the identity check is safe.

One remaining effect: if the box was shown and the user picked a match by hand, but a new comparison landed before Save, that rematch is skipped without notice. If the user should be told, add a toast after mutate when `s.role === 'fanfic' && al0 && P.stories[sid].al !== al0`, saying the match was left as the new comparison set it.

### queue C10 fixed=partly
/tmp/claude-0/s/774633803909/scratchpad/wf2/queue/c10.js. Mode 'one' (third tab C sends Stop while B is inside lead()): BEFORE ends 'done' (stored done); AFTER ends 'cancelled' (stored cancelled). Mode 'two' (Stop during the stale-job save loop): BEFORE resets the target to queued and it runs to 'done'; AFTER has already reset every stale job before the first await, and the cancel sticks ('cancelled', stored cancelled). Not covered: a command sent by the tab that is itself taking over is still dropped (c10x.js own: 'done' in both copies). The replay also introduces a new harm, listed under problems.

### P11 [low] (queue) Replayed lateCmds redo commands the old leader already carried out, undoing a later Stop or Resume
@ index.html:2602
SCEN: Needs three tabs: A leads, B and C follow. Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/queue/c10x.js. (retry) In C the user clicks Retry on a stopped job; A runs it. In A the user clicks Stop (a local action, so no cmd is broadcast); the job is 'cancelled'. Within 5 s A is closed. B takes over, replays C's 'retry' (the guard only skips 'done'), and the job runs again to 'done': AFTER makes 1 model request after A closed, BEFORE stays 'cancelled' with 0. (pause) C pauses, A resumes locally, A closes. B's lead() reads localStorage '0', then replays C's pause(true), so the queue is left paused and a new job stays 'queued' (BEFORE: not paused, job running). 'clear' and 'now' replays act the same way on jobs that finished or failed in the last 5 s.
FIX: Replay only commands that no leader acknowledged. In jobCmd's follower branch: `const m = { t: 'cmd', op, id, arg, cid: rid() }; bcPost(m); if (op !== 'up' && op !== 'down') lateCmds.push({ m, at: Date.now() });`. In bc.onmessage: `if (Q.leader) { jobCmd(m.op, m.id, m.arg); if (m.cid) bcPost({ t: 'ack', cid: m.cid }); }` and a new branch `else if (m.t === 'ack') { const i = lateCmds.findIndex(c => c.m.cid === m.cid); if (i >= 0) lateCmds.splice(i, 1); }`. Tested by patching the served AFTER page (ACK=1 in lib_h.js): retry stays 'cancelled' with 0 requests, pause stays false and the job runs, and c10.js one/two still end 'cancelled'.

 - vote real=True: The problem is real, and the C10 fix caused it. In /home/user/fanfic_fix/index.html, a tab that is not leading saves every 'cmd' it hears in lateCmds for 5 s (bc.onmessage, around line 2621). This happens even when the leading tab has already carried the command out. lead() then replays them all (line 2602). The only check skips 'retry' on a job that is 'done'. The comment says repeating a command is harmless. That is false when something changed after the first run: the leader's own Stop, Resume or Retry is never broadcast as a cmd, and neither is anything the tab that takes over did itself. BEFORE has no lateCmds, so none of these problems happen there.

I reproduced each case below with servers on ports 9240-9242. The scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf2/latecmd-judge/.
- retry (c10x.js): AFTER ends 'done', with 1 model request after A closed. BEFORE stays 'cancelled' with 0 requests. Same result twice.
- pause (c10x.js): AFTER leaves B paused, with localStorage at '1', and the new job stays 'queued'. BEFORE is not paused and the job runs.
- pauseB (c10y.js): C pauses, then the user resumes in B itself, then A closes. AFTER leaves B and C paused, so the user's own last action in the new leading tab is undone. BEFORE is not paused.
- cancelRetry (c10y.js): C stops a job, A retries it locally, then A closes. AFTER replays the Stop, and the job ends 'cancelled'. BEFORE resumes it to 'done'.

It is low severity because it needs at least three tabs, and th
   vfix: Replay only commands that no leading tab has acknowledged. All edits are in /home/user/fanfic_fix/index.html; rid and bcPost already exist.
(1) In jobCmd, replace the non-leader line with: `if (!Q.leader) { const m = { t: 'cmd', op, id, arg, cid: rid() }; bcPost(m); if (op !== 'up' && op !== 'down') lateCmds.push({ m, at: Date.now() }); scheduleJobsUi(true); return; }`. Keeping the tab's own command is optional for this bug. It covers the sender's own command being lost during the hand-off, and the ack makes keeping it safe.
(2) In bc.onmessage, change the leader branch to `if (Q.leader) { jobCmd(m.op, m.id, m.arg); if (m.cid) bcPost({ t: 'ack', cid: m.cid }); }`. Then add a branch: `else if (m.t === 'ack') { const i = lateCmds.findIndex(c => c.m.cid === m.cid); if (i >= 0) lateCmds.splice(i, 1); }`.
(3) Recommended: in lead()'s replay loop, also send an ack after running a replayed command: `{ jobCmd(m.op, m.id, m.arg); if (m.cid) bcPost({ t: 'ack', cid: m.cid }); }`. Without it, the other tabs still hold that command, and the same undo can happen at the next hand-off.
I tested (1) to (3) together by patching the served page (env ACK=1 ACK2=1 in the work folder's lib_h.js). Results: retry stays 'cancelled' with 0 requests; pause and pauseB stay unpaused and the job runs; cancelRetry finishes 'done'; c10 one/two and c10x own end 'cancelled'. Both copies are untouched, all servers are stopped, and ports 9240-9242 are free.

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops it.

- **Only one guard.** A follower stores every 'cmd' it hears in lateCmds (index.html:2621-2626), including commands the leader has already carried out. lead() replays anything younger than 5 s (2602-2605). The only check skips 'retry' on a job that is already 'done'.
- **Later actions are not recorded.** A Stop or Resume made in the leader tab itself is never broadcast as a 'cmd'. The same is true of a command a follower sends itself: it does not keep its own copy. So the replay can undo a later action in either case.
- **Pause is replayed for nothing.** jobCmd writes 'cbm:qpaused' to localStorage in the sending tab before it broadcasts, and lead() reads that value back. Replaying the pause therefore adds nothing and can only overwrite a later Resume.

I reproduced it with copies of c10x.js and lib_h.js in /tmp/claude-0/s/774633803909/scratchpad/wf2/latecmd-refute/. The AFTER server ran on 9342 with mock Ollama on 9340 and mock Claude on 9341.

- **retry:** AFTER: B replays C's retry and the job runs again to 'done', with 1 model request after A closed. BEFORE: the job stays 'cancelled' with 0 requests.
- **pause:** AFTER: B ends up paused, localStorage goes back to '1', and a new job stays 'queued'. BEFORE: not paused, and the job runs.

**The proposed ack fix has a gap.** Its retry, pause and own cases pass, and so do c10.js one and two. But a command that a new leader replays is never acknowledged, so other follow
   vfix: Replay only commands that no leader has acknowledged, and acknowledge replayed commands too (all in index.html).

1. jobCmd, follower branch (line 2554). Tag the command and keep the sender's own copy:
   if (!Q.leader) { const m = { t: 'cmd', op, id, arg, cid: rid() }; bcPost(m); if (op !== 'up' && op !== 'down') lateCmds.push({ m, at: Date.now() }); scheduleJobsUi(true); return; }

2. bc.onmessage, 'cmd' branch (line 2622). The leader acknowledges each command it carries out:
   if (Q.leader) { jobCmd(m.op, m.id, m.arg); if (m.cid) bcPost({ t: 'ack', cid: m.cid }); }
   Add a new branch before the 'project' branch:
   else if (m.t === 'ack') { const i = lateCmds.findIndex(c => c.m.cid === m.cid); if (i >= 0) lateCmds.splice(i, 1); }

3. lead()'s replay loop (lines 2602-2605). Also acknowledge replayed commands, so that a second hand-off within 5 s does not replay them again:
   for (const { m, at } of lateCmds.splice(0)) {
     const j = m.id ? jobById(m.id) : null;
     if (Date.now() - at < 5000 && !(m.op === 'retry' && j && j.status === 'done')) jobCmd(m.op, m.id, m.arg);
     if (m.cid) bcPost({ t: 'ack', cid: m.cid });
   }

Tested by patching the served AFTER page with ACK=2 in /tmp/claude-0/s/774633803909/scratchpad/wf2/latecmd-refute/lib_h.js. Results:
- c10x.js retry: stays 'cancelled', 0 model requests.
- c10x.js pause: not paused, and the new job runs.
- c10x.js own: 'cancelled'.
- c10.js one and two: 'cancelled'.
- c4.js (double hand-off): 'cancelled', 0 model r

### P12 [low] (queue) The tab taking over still drops its own commands sent during the hand-off (two-tab case of C10)
@ index.html:2558
SCEN: Two tabs: A leads, B follows. The user closes A, and while B is inside lead() (window widened to 1.5 s in the test) presses Stop in B. B's jobCmd only broadcasts the cmd (no other tab is listening) and does not put it in its own lateCmds, so the job resumes and runs to 'done'. Same result in BEFORE and AFTER (c10x.js own: 'B leader when the user presses Stop in B: false … final job status: done').
FIX: Covered by the ack change above: the follower branch of jobCmd also pushes its own command into lateCmds, so the tab that takes over replays it. With the patch, c10x.js own ends 'cancelled'.

 - vote real=True: The problem is real in the AFTER copy, and it was already there before the fixes. I traced it in /home/user/fanfic_fix/index.html and reproduced it.

Code path:
- jobCmd (line 2555): when the tab is not leader, it only calls bcPost({t:'cmd',...}) and returns. A BroadcastChannel never delivers a message back to the tab that sent it.
- lateCmds (line 2624): only bc.onmessage adds to it, so only commands heard from other tabs are kept.
- lead(): sets Q.leader=true at line 2601, after the IndexedDB read. Until then, every command the new tab sends itself goes only to the closed leader and is lost. lead() then turns the stale 'running' job back into 'queued' and pump() runs it to the end.

Reproduction (own copies in /tmp/claude-0/s/774633803909/scratchpad/wf2/c10-own-handoff/, ports 9243-9245):
- `c10x.js own`, with lead() slowed by 1.5 s, prints 'B leader when the user presses Stop in B: false', then 'job: running' and 'final job status: done'. AFTER and BEFORE give the same result.

How often it can happen:
- win.js measured the real gap, from the old leader's pagehide to Q.leader=true in the other tab, at 17-26 ms (5 runs, headless, small store). The user has to press Stop in that short gap, so it is rare. Severity stays low.
- The same loss also covers a command sent while the old leader is unloading.

Checking the proposed fix:
- The naive version (the follower only adds its own command to lateCmds, with no ack) fixes this case but adds a new 2-tab bug. Steps: Pause in B, th
   vfix: Three changes in /home/user/fanfic_fix/index.html. The follower keeps its own commands too, and the leader acknowledges each command it carries out, so only commands no leader handled get replayed.

1) jobCmd, line 2555, replace the follower branch with:
  if (!Q.leader) { const m = { t: 'cmd', op, id, arg, cid: rid() }; bcPost(m); if (op !== 'up' && op !== 'down') lateCmds.push({ m, at: Date.now() }); scheduleJobsUi(true); return; }

2) bc.onmessage, line 2622, the leader acknowledges what it handled:
  if (Q.leader) { jobCmd(m.op, m.id, m.arg); if (m.cid) bcPost({ t: 'ack', cid: m.cid }); }

3) bc.onmessage, a new branch before the 'project' one:
  else if (m.t === 'ack') { const i = lateCmds.findIndex(c => c.m.cid === m.cid); if (i >= 0) lateCmds.splice(i, 1); }

Optional: in lead()'s replay loop (line 2604), also call bcPost({ t: 'ack', cid: m.cid }) after jobCmd, so the other followers drop the commands that were just replayed.

Do not ship the version without the ack (the own push alone). It replays commands the old leader already carried out. For example, a Pause from the follower is replayed after a later Resume in the leader, and the queue ends paused.

 - vote real=True: I could not refute it. In the AFTER copy, the follower branch of jobCmd (index.html:2555, `if (!Q.leader) { bcPost({ t: 'cmd', op, id, arg }); scheduleJobsUi(true); return; }`) only broadcasts the command. lateCmds is filled only in bc.onmessage (2621-2626), and a BroadcastChannel does not deliver a message back to the tab that sent it. So if the leader's channel has already closed, the sending tab drops its own command. With two tabs, the sending tab is always the one that takes over. No guard covers this: lead() replays only lateCmds, and its stale-job reset turns the 'running' job back into 'queued'.

I reproduced it on my ports with copies of the scripts in /tmp/claude-0/s/774633803909/scratchpad/wf2/c10-own/.
- c10x.js own, with a 1.5 s delay added to lead(): AFTER (port 9344) and BEFORE (port 9345) both print 'B leader when the user presses Stop in B: false', and the job ends 'done'.
- win.js, no added delay: B became leader 16-17 ms after A.close() started. Stop in B at +0 ms still reached A and the job was cancelled. Stop at +5 ms was dropped (B not yet leader) and the job ran to 'done'. Stop at +20 ms and +60 ms worked.

So it really happens, but only in a natural window of about 10-15 ms. A person who closes A cannot click Stop in B that fast. Only a coincidence or a slow IndexedDB read in lead() makes it likely. The Stop button can be pressed again once B leads, so the impact is low.

Fix choice. The simplest change, pushing the tab's own command into lateCmds with
   vfix: In /home/user/fanfic_fix/index.html, the leader acknowledges each command and every tab removes acknowledged ones from lateCmds. The sending tab also keeps its own command, so whichever tab takes over replays only commands that no leader handled.

1) jobCmd, line 2555, replace the follower branch with:
  if (!Q.leader) { const m = { t: 'cmd', op, id, arg, cid: rid() }; bcPost(m); if (op !== 'up' && op !== 'down') lateCmds.push({ m, at: Date.now() }); scheduleJobsUi(true); return; }

2) bc.onmessage, line 2620, replace `if (Q.leader) jobCmd(m.op, m.id, m.arg);` with:
  if (Q.leader) { jobCmd(m.op, m.id, m.arg); if (m.cid) bcPost({ t: 'ack', cid: m.cid }); }

3) bc.onmessage, add a branch before the 'project' branch:
  else if (m.t === 'ack') { const i = lateCmds.findIndex(c => c.m.cid === m.cid); if (i >= 0) lateCmds.splice(i, 1); }

lateCmds is a top-level const declared after jobCmd. jobCmd only runs after the script has finished loading, so it is never used before it is declared. Optional: when lead() replays an entry, it can also post an ack with that cid, so a third tab does not replay it again.

Do not just push the tab's own command into lateCmds without the ack. That makes a Retry the user then stopped in the leader tab run again, and makes a Pause come back after a later Resume, in the plain two-tab case.

### P13 [low] (queue) A fanfic analysed again while its new compare job waits for the original's job is blocked behind it, and the stale compare still runs (an extra model call)
@ index.html:2533
SCEN: conc 2, slow original re-analysis running. The fanfic's analysis j1 finishes, and the fix queues compare Fc behind the original's job. The user analyses the fanfic again (j2). blockedBy makes j2 wait for Fc, which waits for the original: 1 s after queuing, j2 is 'queued' in AFTER and 'running' in BEFORE. When the original finishes, Fc compares j1's soon-replaced beats, then j2 analyses and compares again. Requests in AFTER: analyse-O@0, analyse-F@0, compare@14.1s, analyse-F@16.4s, compare@21.3s. BEFORE: analyse-O@0, analyse-F@0, analyse-F@4.9s, compare@15.9s (one compare, j2 done about 10 s earlier). Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/queue/c16c.js.
FIX: Skip a comparison when a later analysis of the same fanfic is queued, because that analysis replaces the beats and compares them: `const jobCompare = (j, ctx) => { if (Q.jobs.some(k => k.kind === 'analyse' && k.status === 'queued' && k.pid === j.pid && k.sid === j.sid && jobCmp(j, k) < 0)) { j.note = 'skipped: the fanfic is analysed again next, and that compares it'; return; } return alignJob(j, ctx); };`. Patched run (PATCH16=1): one compare (analyse-F@14.1s, compare@19.0s), and the success and cancel paths of c16d.js are unchanged. Trade-off: if j2 then fails while reading the text, the fanfic is left uncompared. Sources still shows 'needs comparing' with Compare again.

 - vote real=True: The problem is real, and the C16 fix causes it. I traced it in /home/user/fanfic_fix/index.html and reproduced it on ports 9246-9248. Scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf2/c16x/ (c16x.js has modes re, midrun, fail and c1; lib.js has the patch modes PATCH16, PATCHX and PATCHY).

How it happens: the original O is being analysed again and the fanfic F's first analysis j1 finishes first. jobAnalyse (lines 2526-2531) then queues the comparison Fc right after O's job. When the user queues a new analysis j2 of F, it gets a later ord. blockedBy (line 2338) makes j2 wait for Fc, because Fc is a live job on the same text ordered earlier. Fc in turn waits for O. So j2 cannot start, even with a free slot. When O finishes, its loop skips F because F has live jobs. Fc then compares j1's beats. j2's analysis sets al = null and compares again, so Fc's model calls are always wasted.

Measured, conc 2:
- AFTER: j2 is still 'queued' 1 s after queuing. Requests: analyse-O@0, analyse-F@0, compare@14.1, analyse-F@16.4, compare@21.2.
- BEFORE: j2 is 'running'. Requests: analyse-F@4.9, compare@15.9 (one compare).
- conc 1 (default; c1 mode): the same extra compare. AFTER compares @19.0 and @26.1; BEFORE compares once @23.8.

The final data is correct either way: j2's comparison lands last and is not marked stale. So the cost is an extra (possibly multi-window) model call, plus j2 waiting for the original's whole job. That fits severity low.

Problems with the report's proposed f
   vfix: Two one-line edits in /home/user/fanfic_fix/index.html. Rule: an analysis of a text goes before any comparison of it that has not started, and that comparison then compares the new beats. This is sound because a finished analysis sets f.al = null, so a comparison of the old beats run first is always thrown away.

1) Line 2338, blockedBy. A comparison waits for any live analysis of its fanfic, whatever the order. An analysis no longer waits for a comparison of the same text that has not started.
```js
const blockedBy = j => Q.jobs.find(k => k !== j && jobLive(k) && (k.status === 'running' || jobCmp(k, j) < 0 || (j.kind === 'compare' && k.kind === 'analyse')) && k.pid === j.pid && (k.sid === j.sid || (j.kind === 'compare' && k.sid === j.oid)) && !(j.kind === 'analyse' && k.kind === 'compare' && k.status !== 'running')) || null;
```

2) In jobAnalyse, right after line 2525 (`if (j.role === 'original' || j.sid === j.oid) return;`), leave the comparison to a comparison of this fanfic that is already queued:
```js
  if (Q.jobs.some(k => k.kind === 'compare' && jobLive(k) && k.pid === j.pid && k.sid === j.sid)) { j.note = 'its queued comparison compares it'; return; }
```

Results (PATCHY=1 in lib.js):
- re: analyse-F@4.9, compare@15.8
- midrun: analyse-F@5.0, compare@23.8
- c1: analyse-F@19.0, compare@23.8
- fail: j2 fails, compare@14.1 against the current beats, al kept

Side effect: the comparison then runs with the queued compare job's engine and model, not j2's. BEFORE also use

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops it.

How it happens: jobAnalyse (index.html 2526-2531) queues the compare job Fc with ord = oj.ord, right after the original's job. A later analysis j2 of the same fanfic gets a newer ord. blockedBy (2338) makes j2 wait for any live job on the same sid ordered before it, so j2 waits for Fc, and Fc waits for the original. addJob's duplicate check only matches jobs of the same kind, so queuing an analysis never removes the compare. jobCompare (2535) runs alignJob without checking for a later analysis of the fanfic. The original's loop then skips the fanfic because it has live jobs. So Fc compares the old beats, and j2 runs afterwards, replaces them (t.al = null) and compares again.

One part of the report does not hold: the trigger it describes ("analyse again with another model") is hard to reach in AFTER. While Fc is queued, the fanfic's Sources card hides Re-analyse, Options and Compare again and shows only "Show in queue". In BEFORE all of these were shown. But "Edit text" then "Save and re-analyse" (submitStory -> enqueue) is still available and reproduces the problem through the real UI. My script is /tmp/claude-0/s/774633803909/scratchpad/wf2/c16-stale/c16ui.js, run on ports 9346-9348.
- AFTER: the card buttons are [Edit text, Show in queue, Remove]. 1 s after the click, the jobs are compare:queued and analyse:queued. Requests: analyse-O@0, analyse-F@0, compare@14.1s (on the beats from before the edit, thrown away), 
   vfix: In index.html, line 2535, skip a comparison when a later analysis of the same fanfic is already queued, because that analysis replaces the beats and compares them itself:

const jobCompare = (j, ctx) => {
  if (Q.jobs.some(k => k.kind === 'analyse' && k.status === 'queued' && k.pid === j.pid && k.sid === j.sid && jobCmp(j, k) < 0)) { j.note = 'skipped: the fanfic is analysed again next, and that compares it'; return; }
  return alignJob(j, ctx);
};

Why this is safe: blockedBy makes any later analysis of that fanfic wait for Fc, so when Fc runs, that analysis is still 'queued'. If the user moves j2 above Fc, then jobCmp(j, k) < 0 is false and Fc compares j2's beats as before.

Trade-off: if j2 is then cancelled or fails, the fanfic is left uncompared. The Sources tab then shows 'needs comparing' with a Compare again button, so the user can recover.

Cosmetic: runJob's toast will read "Compared “…”; skipped: …".

Not fixed by this patch: j2 still waits for the original's job behind Fc.

### P14 [low] (queue) 'Analyse all' still silently drops the remaining texts once another project is opened
@ index.html:3221
SCEN: A save is slow (here 1.5 s), so enqueue waits in flushSave. The user clicks Analyse all on project Alpha (4 texts) and then opens another project. The loop now stops at `P === p0`. c21.js AFTER S2 queues only spAo and spAf0; S3 queues only spAo. The toast reports '1 analysis queued' and the other texts are never queued. BEFORE also skipped them, because enqueue found no such story in the new project, so the fix left this in place.
FIX: Let the loop queue for the project it started on rather than stopping: give enqueue an optional project (`const p0 = o.p || P`, and in the compare check use `p0.stories[p0.originalId]` instead of orig()). In the loop, pass `{ quiet: true, p: p0 }` and drop the `P === p0 &&` test. withProject and getProject already handle a project that is not open.

 - vote real=True: The report is right. In the AFTER copy (/home/user/fanfic_fix/index.html:3221), the queueall/realignall loop stops at the first item where `P !== p0`. Each `enqueue` waits in `flushSave()`, so if the user opens another project during a slow save, the texts not yet queued are never queued. The only message is the count toast, for example '1 analysis queued'. The fix added this stop on purpose, to avoid the C21 mis-filing; it is not a regression, because BEFORE also skipped or mis-filed these texts.

I reproduced it with Playwright against the AFTER server on port 9249, with mock Ollama and Anthropic on 9250 and 9251. Saves were slowed to 1.5 s and Alpha had 4 unanalysed texts. Scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf2/c21-loop/ (t.js and t2.js).
- Example picked while the loop was waiting: only spAo and spAf0 were queued. The toast said '2 analysises queued'.
- Example picked during a pending save, then Analyse all clicked: only spAo was queued.
- It also happens with an ordinary project, not just the Example. In a follower tab (not the queue leader), clicking Analyse all on Alpha and then opening Beta queued only 2 of 4. Each enqueue there also waits on a database write, so the new project's load lands mid-loop.
- In the leader tab, opening a regular project usually loses the race (loading is asynchronous), so all 4 were queued. Reopening the same project mid-loop also queued all 4 in my runs.

The report's fix, taken literally, is unsafe. Its first `enqueue`
   vfix: In /home/user/fanfic_fix/index.html:

1) In enqueue, about lines 2357-2358, replace
  if (P.sample) { materialize(); queueSave(); render(); }
  const p0 = P, s = p0.stories[sid]; if (!s) return null;
with
  if (P.sample && (!o.p || o.p === P)) { materialize(); queueSave(); render(); }
  const p0 = o.p || P, s = p0.stories[sid]; if (!s || p0.sample) return null;
This never turns a project that is not the caller's into a saved project, and never queues for an Example that is no longer open.

2) In enqueue's compare check, about line 2362, change `const og = orig();` to `const og = p0.stories[p0.originalId];`.

3) At line 3221, replace the loop with
  let n = 0; const p0 = P; for (const x of list) { if (P !== p0 && !projList.some(y => y.id === p0.id)) break; if (await enqueue(act === 'realignall' ? 'compare' : 'analyse', x.id, { quiet: true, p: p0 })) n++; }
The loop now keeps queueing for the project it started on after another project is opened. It stops only if that project has left the project list (deleted).

Optional: in the toast on the next line, build the plural as 'analyses', not 'analysis' + 'es'.

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops it from happening. At index.html:3221 the loop is `const p0 = P; for (const x of list) if (P === p0 && await enqueue(...)) n++;`. Each enqueue awaits Q.loaded and flushSave(), and as a follower it also awaits saveJob. While those awaits run, nothing stops a project switch: the #projSel change handler calls openProject directly. Once P is replaced, the remaining texts are skipped. The only notice is the count toast, which shows on the other project and does not name it. P is only replaced on a switch, delete, import, new project, or a project deleted in another tab, so the loop stops only in those cases.

I reproduced it on the AFTER copy (ports 9349-9351; scripts at /tmp/claude-0/s/774633803909/scratchpad/wf2/queueall-switch/t.js and t2.js; servers stopped afterwards). Each run used a 1.5 s save and project Alpha with 4 texts:
- S2: Analyse all, then an edit, then open the Example. 2 of 4 queued; toast '2 analysises queued'.
- S3: Example picked, then Analyse all while the save runs. 1 of 4 queued; toast '1 analysis queued'.
- t2.js: a follower tab opens the regular project Beta mid-loop. 2 of 4 queued.
With a regular project in the leader tab (S2B, S4) all 4 were queued. There loadProject is async and the loop wins the race, so the drop depends on timing.

BEFORE did the same thing (enqueue found no such story in the new project). So this is a gap the C21 fix left in place, not a regression. Severity is low: Alpha's butt
   vfix: In index.html, enqueue (around lines 2357-2358, and the compare check at 2363): only materialize when the target is the open project, and read everything from the target project.
  if (P.sample && (!o.p || o.p === P)) { materialize(); queueSave(); render(); }
  const p0 = o.p || P, s = p0.stories[sid]; if (!s || p0.sample) return null;
  ...
  if (kind === 'compare') { const og = p0.stories[p0.originalId]; if (!og || !og.an) { ... } ... }
The rest of enqueue already uses p0.id, p0.name and p0.originalId.

In the click handler loop (line 3221): pass the starting project instead of stopping. Also stop if that project was deleted meanwhile, as a best-effort check.
  let n = 0; const p0 = P; for (const x of list) { if (P !== p0 && !projList.some(y => y.id === p0.id)) break; if (await enqueue(act === 'realignall' ? 'compare' : 'analyse', x.id, { quiet: true, p: p0 })) n++; }

Optional, pre-existing toast wording fix: use `${n} ${act === 'realignall' ? (n === 1 ? 'comparison' : 'comparisons') : (n === 1 ? 'analysis' : 'analyses')} queued with ...`.

### P15 [medium] (llm) context_full is a dead end for long CJK texts on Ollama, and the error's advice (raise num_ctx) can make it worse
@ index.html:1312
SCEN: A 150,000-character Chinese story analysed with Ollama. engLimits (line 1234) still sizes parts at 3.2 characters per token and scales them with num_ctx. I used a stub Ollama that counts about 1.5 CJK characters per token and cuts prompts longer than num_ctx (wf2/llm/stub-cjk.mjs + cjk.js). At num_ctx 16384 the parts reach about 16.0k tokens and the analysis passes narrowly. At 32768 each part is about 43k tokens, so AFTER fails with context_full. At 65536 the 110,000-character parts are about 64.2k tokens (98% or more), and it fails again. The message tells the user to raise num_ctx, which here turns a working setup into a failing one. 'Use a shorter text' does not help either, because part size does not depend on the length of the text. BEFORE saved results built from cut prompts without notice. AFTER now fails at every common setting above 16k. This is a modelled tokenizer; real Llama or Qwen tokenizers are at least this dense for Chinese.
FIX: Base characters-per-token on the text. Add `const cpt = t => { const s = String(t || '').slice(0, 20000); const n = (s.match(/[぀-ヿ㐀-鿿가-힯豈-﫿]/g) || []).length; return n > s.length * .3 ? 1.1 : 3.2; };`. Change engLimits to `function engLimits(eng, text)` and use `* cpt(text)` in place of `* 3.2` in both formulas. In llmExtract call `engLimits(ctx.eng, story.text)`. In llmAlign compute `full` first, then call `engLimits(ctx.eng, full)`. I validated this with the page patched in memory (cjkfix.js): the analysis then succeeds at 16384, 32768 and 65536, and no part prompt is cut. At 16384 only the 680-event consolidation prompt overflowed, and the existing catch already ignores that.

 - vote real=True: The problem is real, and it starts at a lower setting than the report says.

**Code path in the AFTER copy (/home/user/fanfic_fix/index.html):**
- `engLimits` (lines 1234-1239) sizes Ollama requests at a fixed 3.2 characters per token, and part size grows with num_ctx.
- `serverLLM` (line 1312) now throws `context_full` whenever server.mjs adds `warning`. Server.mjs (lines 732 and 739) does that when `prompt_eval_count` is 98% or more of num_ctx.
- Nothing retries with smaller parts.
- The error text (line 2292) tells the user to raise num_ctx or use a shorter text.
- The text length never changes the part size, so for a long text "shorter" helps only if it fits in one request.

**Measured with real tokenizers** (Python `tokenizers`, tokenizer.json from Hugging Face), characters per token:

| Model | Chinese | Japanese | Korean | English |
|---|---|---|---|---|
| Qwen2.5 | 1.47 | 1.42 | 1.32 | 4.53 |
| Llama 3.2 | 1.18 | 1.36 | 1.62 | 4.53 |
| Gemma 3 | 1.36 | 1.55 | 1.62 | 4.47 |
| Mistral Nemo | 1.09 | 1.37 | 2.08 | 4.53 |

So 3.2 suits English but underestimates CJK token counts by a factor of 2 to 3.

**Reproduction.** Unchanged AFTER server.mjs on port 9260, with a stub Ollama on port 9261. The stub counts prompt tokens with the real tokenizer and caps `prompt_eval_count` at num_ctx, as Ollama does when it cuts a prompt. Playwright ran the page's `llmExtract` on a 150,000-character text. Percentages are the first prompt's share of num_ctx:

| num_ctx | Qwen2.5 (Chinese) 
   vfix: Make characters-per-token depend on the text. I recommend a blended estimate over the whole text rather than the report's 30% threshold on the first 20,000 characters. The threshold version leaves a cliff: a text just under 30% CJK, such as a bilingual Chinese/English text, still gets 3.2 and overflows at 32k. It also misses full-width punctuation (，。“”).

In /home/user/fanfic_fix/index.html, put this above `engLimits` (around line 1233):

```js
// characters per token: about 3.2 for Latin-script text, about 1.1 for Chinese, Japanese and Korean (and their full-width punctuation)
const cpt = t => { const s = String(t || ''); const n = (s.match(/[　-ヿ㐀-鿿가-힯豈-﫿＀-￯]/g) || []).length; return s.length ? s.length / (n / 1.1 + (s.length - n) / 3.2) : 3.2; };
```

Then make these changes:
- Change `function engLimits(eng) {` to `function engLimits(eng, text) {`.
- In both formulas inside `engLimits`, replace `* 3.2` with `* cpt(text)`: `(room - 1500) * cpt(text)` and `(room - 500) * cpt(text)`.
- In `llmExtract` (line 1398), change it to `const text = story.text.trim(); const lim = engLimits(ctx.eng, text);`.
- In `llmAlign` (line 1526), size from the full prompt: `const oa = o.an, fa = f.an, nF = fa.events.length;` then `const full = alignPrompt(o, f, null), lim = engLimits(ctx.eng, full);`.

Optional follow-ups:
- The `context_full` text at line 2292 should stop promising that raising num_ctx helps, because parts grow with it.
- The 4,000-character part floor and 6,000-character alig

 - vote real=True: I couldn't refute it. Nothing in the AFTER copy stops it, and with realistic Chinese text it is a little worse than reported.

Why nothing stops it:
- engLimits (index.html:1234) still sizes every Ollama request at 3.2 characters per token, whatever the language.
- It scales part size with num_ctx: about 26.7k characters at 16384, 73.8k at 32768, and 110k (the cap) at 65536.
- Its only callers are llmExtract (line 1398) and llmAlign (line 1526), and neither passes it the text.
- The server (server.mjs:739) sets `warning` when the prompt uses 98% or more of num_ctx. serverLLM now turns that into context_full (line 1312).
- context_full is not in TRANSIENT, and nothing retries with smaller parts. The only handling is the catch around the consolidation request, which ignores the failure.
- The message (line 2292) tells the user to raise num_ctx, which makes the parts bigger. In the multi-part path, part size does not depend on how long the text is.

What I ran (my own copies of the scripts, ports 9360 and 9361, in /tmp/claude-0/s/774633803909/scratchpad/wf2/cjkctx/):
- **Reporter's text, reporter's stub:** at 16384 the analysis passes narrowly; the largest prompt is 16015 tokens, just under the 98% line. At 32768 it fails with context_full (75,665-character prompt, about 43k tokens). At 65536 it fails with context_full (111,890 characters, about 64.2k tokens).
- **Realistic Chinese prose** (85% ideographs, 14% full-width punctuation): it fails with context_full at the default 16
   vfix: In index.html, base characters per token on the text itself. I blend by the CJK share rather than using a 30% cut-off: just under the cut-off, Llama-3-like density can still overflow at 32768. The blend also counts CJK punctuation and full-width forms, and gives exactly 3.2 for text with no CJK, so English limits and checkpoint keys do not change.

1. Above engLimits (line ~1233), add:
```js
// characters per token: about 3.2 for English-like text and 1.1 for Chinese, Japanese or Korean, blended by their share of the text
function charsPerToken(t) {
  const s = String(t || ''); if (!s) return 3.2;
  const k = (s.match(/[　-ヿ㐀-鿿가-힯豈-﫿＀-￯]/g) || []).length / s.length;
  return 1 / (k / 1.1 + (1 - k) / 3.2);
}
```

2. Change the signature to `function engLimits(eng, text) {`. Replace the `room` line with:
`const room = n - Math.min(8192, Math.floor(n * .4)), cpt = charsPerToken(text);     // tokens left after the reply`
Then use `* cpt` in place of `* 3.2` in both the `chars` line and the `align:` line.

3. llmExtract (line 1398): change to `const text = story.text.trim(), lim = engLimits(ctx.eng, text);`

4. llmAlign (lines 1526-1527): build `full` first, then take the limits from it:
```js
const oa = o.an, fa = f.an, nF = fa.events.length;
const full = alignPrompt(o, f, null), lim = engLimits(ctx.eng, full);
```

Optional:
- For very small contexts, scale the 4000-character floor in `max` and `part` with the estimate: `clamp(chars, Math.floor(1250 * cpt), AI_MAX)`, and the same

### P16 [low] (llm) The new socket 'close' listener raises MaxListenersExceededWarning with 9 or more pipelined /api/llm requests on one connection
@ server.mjs:408
SCEN: openStream now adds one req.socket 'close' listener per in-flight stream. Sequential keep-alive is fine: 40 requests on one socket gave no warning, because end() removes the listener. 15 pipelined requests on one socket (wf2/llm/ka.mjs pipe 15, mock Ollama with a 20 ms delay) print '(node) MaxListenersExceededWarning: Possible EventEmitter memory leak detected. 11 close listeners added to [Socket] ... at openStream (server.mjs:408:14)'. The threshold is 9 pipelined requests. BEFORE prints nothing. It is only a warning (the listeners are removed), and browsers do not pipeline, so only scripted clients trigger it.
FIX: Use one listener per socket. Add `const socketStreams = new WeakMap();` above openStream. Replace `req.socket.on('close', gone);` with `let open = socketStreams.get(req.socket); if (!open) { const set = open = new Set(); socketStreams.set(req.socket, set); req.socket.once('close', () => set.forEach(f => f())); } open.add(gone);`. In end(), replace `req.socket.off('close', gone)` with `open.delete(gone)`. I validated this on a scratch copy (wf2/llm/srvfix/server.mjs): no warning with 15 pipelined or 30 sequential requests, the C18 reproduction still aborts pipe-2 before it reaches Ollama, and node --test passes 19/19.

 - vote real=True: The report is right, and the warning is harmless. In /home/user/fanfic_fix/server.mjs, openStream (line 391) runs for every /api/llm request before the semaphore wait. handleLlm calls it at line 836. Each call now adds a req.socket 'close' listener (line 408), and that listener is removed only in end() (line 436). Node's HTTP server emits 'request' for every pipelined request on a connection right away. So N pipelined jobs that are queued or running put N listeners on one socket. Node already puts 2 'close' listeners of its own on that socket. With N >= 9 the count passes 10, and the server prints MaxListenersExceededWarning.

I reproduced it on Node 22.23.5 with mock Ollama on port 9264 (20 ms delay), the app server on port 9263, OLLAMA_CONCURRENCY=1, and a copy of the earlier ka.mjs:
- AFTER, 15 pipelined requests: the warning is printed ("11 close listeners added to [Socket]").
- AFTER, 9 pipelined: the warning is printed. 8 pipelined: no warning.
- AFTER, 40 sequential keep-alive requests: no warning.
- BEFORE, 15 pipelined: no warning.
All responses completed in every run.

The effect is only noise on stderr. There is no real leak: the listeners are removed in end(), and on socket close every gone() runs. Browsers do not pipeline HTTP/1.1, so only scripted clients trigger it. Node prints the warning at most once per socket.

I applied the proposed fix to a scratch copy (/tmp/claude-0/s/774633803909/scratchpad/wf2/maxlist/patched/server.mjs). With it:
- 15 and 40 pipeline
   vfix: In /home/user/fanfic_fix/server.mjs, keep one 'close' listener per socket and track the open streams in a Set:

1. Above `function openStream(req, res) {` add:
   const socketStreams = new WeakMap(); // socket -> abort callbacks of the streams still open on it

2. Replace `req.socket.on('close', gone);` with:
   let open = socketStreams.get(req.socket); // one 'close' listener per socket, however many requests it carries
   if (!open) { const set = open = new Set(); socketStreams.set(req.socket, set); req.socket.once('close', () => set.forEach(f => f())); }
   open.add(gone);

3. In end(), replace `req.socket.off('close', gone);` with:
   open.delete(gone);

Keep the existing `if (req.socket.destroyed || res.destroyed) ac.abort();` line. It covers a socket that closed before openStream ran.

A smaller alternative is to raise the limit by one per open stream: `req.socket.setMaxListeners(req.socket.getMaxListeners() + 1)` before `on`, and `- 1` after `off` in end(). It needs a guard so the count is not lowered twice if end() runs twice, so the Set version is cleaner.

 - vote real=True: I could not refute it. Nothing in the AFTER server.mjs prevents it: there is no setMaxListeners, no maxRequestsPerSocket, and nothing that serialises pipelined requests. Node 22.23.5's http server starts handling every pipelined request on a socket at once, so each handleLlm call reaches openStream and adds its own req.socket 'close' listener (server.mjs:408). The semaphore only holds them back later, and end() removes the listener only when the stream finishes. Node's http server already has its own 'close' listeners on the socket, so 9 pipelined requests pass the default limit of 10.

I reproduced it on my ports 9363-9365 with a copy of ka.mjs and mock Ollama at a 20 ms delay:
- AFTER, 8 pipelined: no warning.
- AFTER, 9 and 15 pipelined: "MaxListenersExceededWarning ... 11 close listeners added to [Socket]".
- AFTER, 40 sequential keep-alive requests: no warning.
- BEFORE, 15 pipelined: no warning.

All runs returned every response with no errors. So the effect is one stderr warning per connection that pipelines 9 or more requests. The listeners are removed afterwards, so nothing leaks. Browsers do not pipeline, so only scripted clients trigger it. That makes it low severity, but it is a real regression from the C18 fix.

I checked the proposed fix on my own scratch copy (/tmp/claude-0/s/774633803909/scratchpad/wf2/maxlist2/patched/server.mjs):
- No warning with 15 or 40 pipelined requests, or with 40 sequential ones. All responses completed.
- The C18 reproduction (/tmp/c
   vfix: Use one 'close' listener per socket instead of one per stream. In /home/user/fanfic_fix/server.mjs:

1. Above openStream add:
   const socketStreams = new WeakMap(); // socket -> abort callbacks of the streams still open on it

2. Replace `req.socket.on('close', gone);` (line 408) with:
   let open = socketStreams.get(req.socket);
   if (!open) {
     const set = open = new Set();
     socketStreams.set(req.socket, set);
     req.socket.once('close', () => set.forEach(f => f()));
   }
   open.add(gone);

3. In end(), replace `req.socket.off('close', gone);` with `open.delete(gone);`.

Keep the `if (req.socket.destroyed || res.destroyed) ac.abort();` check as it is. Raising the socket's limit with setMaxListeners(0) would also silence the warning, but it would hide real leaks too, so the per-socket Set is the better fix.

### P17 [low] (llm) A compare window answered for only one of its events is still accepted; the rest are saved as 'new' with sim 0
@ index.html:1534
SCEN: ask() only rejects a reply with no in-window beats. A model that answers window F14..F25 with only F14 (a common way small models cut lists short) passes the check without a retry. cleanAl then fills F15..F25 with rel 'new', sim 0. In c23b.js (60 events, 5 windows, each later window answers one beat) AFTER returns 43 of 60 events as 'new' without a retry or a note, the same as BEFORE. This is the silent gap C23 describes, with one beat in place of zero. The single-request path behaves the same way.
FIX: In ask(), count the distinct fic ids covered, retry when fewer than half are covered, and keep the better answer: `let best = null; for (let t = 0; t < 2; t++) { ...; const got = new Set(beats.map(b => +/\d+/.exec(b.fic)[0])).size; if (!best || got > best.got) best = { got, r: { ...obj, beats } }; if (!nF || got * 2 >= e0 - s0) return best.r; } if (best.got) return best.r; throw { code: 'empty_completion', ... };`

 - vote real=True: The report is right. In /home/user/fanfic_fix/index.html, ask() inside llmAlign (lines 1529-1538) returns as soon as `beats.length` is at least 1 after the in-window filter. A reply that covers only one event of a window is therefore accepted on the first try, with no retry and no message. cleanAl (lines 1564-1578) then fills every event the reply skipped with { o: null, rel: 'new', sim: 0, note: '' }. Those events show as "New in fic" in the chart, the report table and the exports, and the canon beats they should match count as omitted. The single-request path (`ask(full, SCH.align, 0, nF, '')`) works the same way.

The scenario is plausible. The beats-only prompt's JSON example holds exactly one entry, `{"beats":[{"fic":"F${from + 1}",...}]}`, and a small model that copies the example answers exactly the way the report describes. Truncated replies are not the cause, because server.mjs already throws 'truncated' on done_reason 'length' or stop_reason 'max_tokens'.

I reproduced it in /tmp/claude-0/s/774633803909/scratchpad/wf2/partial-win/ (c23b.js and c23p.js, with the server on port 9266 and mock Ollama on 9267, both stopped afterwards). Setup: 60 fic events split into 5 windows, numCtx 4096, and every window after the first answers one beat.
- AFTER: 43 of 60 events come back as 'new', the requests go to window starts 1,14,26,38,50 with no retry, and subs is [].
- BEFORE: the same 43, the same requests, no message.
- AFTER with 60% coverage per window: 16 'new', no retry.
   vfix: In /home/user/fanfic_fix/index.html, inside ask() in llmAlign (lines 1531-1537), replace the retry loop with this, which retries when fewer than half of the window's events came back and keeps the better of the two answers:

    let best = null;
    for (let t = 0; t < 2; t++) {
      if (t) ctx.sub(best.got ? 'Beat matches came back for only some events; asking again…' : 'No usable beat matches came back; asking again…');
      const r = await llmJSON(prompt, ctx, schema), obj = r && typeof r === 'object' && !Array.isArray(r) ? r : {};
      const beats = A(obj.beats).filter(inWin);     // ids outside the window would override the window that lists them
      const got = new Set(beats.map(b => +/\d+/.exec(b.fic)[0])).size;   // distinct fic events this reply covers
      if (!best || got > best.got) best = { got, r: { ...obj, beats } };
      if (!nF || got * 2 >= e0 - s0) return best.r;
    }
    if (best.got) return best.r;
    throw { code: 'empty_completion', message: `No beat matches came back${what}.` };

What it does:
- The regex always matches, because inWin has already checked the id format.
- Empty replies still end in empty_completion after one retry, as before.
- A partial reply that is still partial after the retry is kept rather than failing the whole compare.

Optional: show one beat in the example in alignPrompt's beats-only reply format, but say "...one entry per event..." next to it, so small models stop copying the one-item example.

 - vote real=True: I could not refute it. In /home/user/fanfic_fix/index.html, ask() in llmAlign (lines 1528-1537) accepts any reply that has at least one beat inside the window (`if (beats.length || !nF) return ...`). Nothing else checks how many of the window's events the reply covers:
- The SCH.alignBeats and SCH.align schemas use arr(beat) with no minItems, so neither Ollama nor the Claude API enforces the list length.
- parseLoose rejects truncated JSON, so the gap only happens when a model closes its beats array early with valid JSON. Small models do this.
- cleanAl (line 1577) then fills every missing fic event with { o: null, rel: 'new', sim: 0, note: '' }.
- The UI shows those events as "New in fic" with the note "No canon counterpart." (line 2154). They are also counted in the "New beats in fic" table row and the CSV export, so missing answers look like real findings.

Reproduced in my folder /tmp/claude-0/s/774633803909/scratchpad/wf2/partial-refute/ (c23c.js and single.js, against the AFTER copy on ports 9366/9367):
- Windowed path (60 fic events, 5 windows, each later window answers only its first beat): 43 of 60 events come back as 'new'. There is no retry and no sub message, and the first answer is accepted after only 5 requests.
- Same setup where the model would give a full answer if asked again: still 43 'new', because ask() never asks again.
- Single-request path (8 events, reply holds only F1): 7 of 8 are 'new' after 1 request.

BEFORE behaves the same, so this is not a regr
   vfix: In ask() in llmAlign (index.html around line 1530), make two changes:
- Ask once more when a reply covers fewer than half of the events it was asked about.
- Keep the better of the two answers, and throw only when neither has any in-window beat.

Replace the loop and throw with:
```js
let best = null;
for (let t = 0; t < 2; t++) {
  if (t) ctx.sub(best.got ? 'Beat matches came back for only some events; asking again…' : 'No usable beat matches came back; asking again…');
  const r = await llmJSON(prompt, ctx, schema), obj = r && typeof r === 'object' && !Array.isArray(r) ? r : {};
  const beats = A(obj.beats).filter(inWin);     // ids outside the window would override the window that lists them
  const got = new Set(beats.map(b => +/\d+/.exec(b.fic)[0])).size;   // inWin guarantees /^F\d+$/
  if (!best || got > best.got) best = { got, r: { ...obj, beats } };
  if (!nF || got * 2 >= e0 - s0) return best.r;
}
if (best.got) return best.r;
throw { code: 'empty_completion', message: `No beat matches came back${what}.` };
```

I tested this by rewriting the page in the browser (patch.js with PATCH=1):
- One-beat replies get exactly one retry per window. If the retry answers in full, the result has 0 'new' beats instead of 43.
- Replies that stay at one beat are still accepted after the retry, with the best answer kept.
- Full replies and replies covering half the window add no extra request.
- An empty window still throws empty_completion after one retry.
- On the single-request pa

### P18 [low] (llm) A final part of 1500 or more characters with no story events (end notes, glossary) now fails the whole analysis, and Retry cannot get past it
@ index.html:1415
SCEN: splitText makes every part except the last at least 0.6 × lim.part (2,400 characters or more), so the 1500-character exemption only ever helps the last part. Take a long fic whose last part is mostly a 2,000-character author's note or glossary. If the model follows 'Use only what the text states' and returns no events twice, llmExtract throws 'empty' ('No beats came back for part 3 of 3.'). Retry resumes at that part and fails the same way, so the story cannot be analysed until the user edits the text. BEFORE accepted the empty part. I checked the mechanism with the route mock (c23x.js always-empty) but have not seen a real model do this, so it is a trade-off of the fix rather than a confirmed bug.
FIX: After the second empty reply, store the empty part but make it visible instead of failing. For example, record `cp.gaps = [...(cp.gaps || []), i + 1]`, then in jobAnalyse set `j.note = 'no beats came back for part ' + gaps.join(', ') + '; check the map'`. Alternatively, fail only when the empty part is not the last one.

 - vote real=True: The mechanism is real, and I reproduced it end to end in the AFTER copy through the normal job queue. I have not tested whether a real model returns no events for end notes.

Code path in /home/user/fanfic_fix/index.html:
- splitText (line 1386) only cuts at a newline or '. ' that lies beyond i + 0.6 × size. So every part except the last is longer than 0.6 × lim.part: over 2,400 characters with Ollama's 4,000 minimum, about 16,000 at the default num_ctx, and 66,000 with Claude. The `real = trim().length >= 1500` exemption (line 1415) can therefore only ever spare the last part.
- If a last part of 1,500 characters or more gets two empty replies, line 1421 throws 'empty'. That code is not in TRANSIENT, so runJob marks the job failed.
- Retry (jobCmd 'retry', line 2560) keeps j.cp. The job resumes at that same part and fails again.

Reproduction (scripts in /tmp/claude-0/s/774633803909/scratchpad/wf2/tail-notes/: t.js, and t2.js with a patch switch):
- Setup: AFTER app on port 9269, BEFORE app on 9270, mock Ollama on 9271. Each /api/llm call was answered by fake-llm, except that a part made only of a 2,000-character 'End Notes' block got `events: []`, which is what a model gives if it follows 'Use only what the text states'.
- The text split into parts of 26,521 / 26,633 / 24,662 / 2,001 characters.
- AFTER: parts 1 to 3 returned 40 events each, part 4 returned 0 twice, and the job failed with "No beats were found in that text. No beats came back for part 4 of 4." Retry re-aske
   vfix: index.html line 1421 in llmExtract: keep the failure for every part except the last.

```js
if (!an.events.length && real && i < n - 1) throw { code: 'empty', message: `No beats came back for part ${i + 1} of ${n}.` };
```

Why this is enough: every earlier part is cut from the body of the text and is over 0.6 × lim.part long, so an empty reply there is a bad reply. Only the last part can be nothing but end notes, an afterword or a glossary. It is still asked twice, because the loop on line 1418 only breaks early for an empty reply when `!real`.

Tested by patching the page through a Playwright route:
- Empty end-notes tail: the job now finishes with 120 events after part 4 is asked twice.
- Part 2 always empty: the job still fails with "No beats came back for part 2 of 4", and Retry resumes at part 2. The C23 protection for middle parts is kept.

Optional, if a gap at the end should be visible: in that branch set `cp.tailEmpty = true`, read it in jobAnalyse right after `an = await llmExtract(src, ctx)`, and add a note such as 'no beats came back for the last part of the text'. The later `j.note =` assignments (lines 2520, 2523 and 2531) would then need to append to that note instead of replacing it.

 - vote real=True: I could not refute it. Nothing in the AFTER copy prevents this. The only part I could not show is a real model returning an empty list, because no model is available here: no Ollama and no API key.

How the code behaves (index.html in /home/user/fanfic_fix):
1. Only the last part can be short. In splitText (line 1386), every part except the last breaks at a newline or ". " past i + 0.6*size, or at the full size. lim.part is at least 4000, so those parts are always longer than 2400 characters. The 1500-character exemption at line 1415 can therefore only cover the last part.
2. An empty last part always fails. If that part has 1500 or more characters and both replies have no events, line 1421 throws {code:'empty'}. There is no fallback, and the check does not look at the summary or anything else in the reply.
3. Retry repeats the failure. Each finished part is saved to j.cp through ctx.save. Retry (jobCmd, line 2560) keeps j.cp, so llmExtract skips the saved parts and asks about the same last part twice again. Only editing the text gets past it, because the cache key is the text hash plus lim.part. Changing the model does not help, since the model is not in the key.
4. The prompt allows an empty answer. extractPrompt (line 1331) says "List at most N events", "skip pure description" and "Use only what the text states or clearly implies". The schema has no minimum count for events. The comment in the C23 proposal itself says "a non-story part may really have no events". It uses l
   vfix: Keep the C23 re-ask, but do not fail. Record the empty part and show it in the job note. In llmExtract, replace line 1421 with:

    // a non-story stretch (end notes, a glossary) can really have no beats: keep it, but report it instead of failing the whole story
    if (!an.events.length && real) cp.gaps = [...(cp.gaps || []), i + 1];

Then the next line, `cp.parts[i] = an; await ctx.save();`, stores the part as before. The stored part is a truthy object, so a resume skips it and does not add the gap twice. The existing check `if (!events.length) throw { code: 'empty' }` after merging still fails a story where every part is empty.

In jobAnalyse, right after `else an = await llmExtract(src, ctx);` and before `ctx.cp = null`, add:

    const gaps = (ctx.cp && ctx.cp.gaps) || [];
    const gapNote = gaps.length ? `no beats came back for part ${gaps.join(', ')} of the text; check the map` : '';

After `j.phase = 'align'; ...` set `j.note = gapNote;`. Change each later assignment of j.note in jobAnalyse (lines 2520, 2523 and 2531) to `j.note = [gapNote, '<existing text>'].filter(Boolean).join('; ')`, so the gap note still appears in the toast and the job row.

A smaller alternative that loses some of C23's protection for the last part: keep the throw for every part except the last. Change line 1421 to `if (!an.events.length && real && i < n - 1) throw {...}`. The last part then gets its second request and is kept even if it is still empty.

### P19 [low] (ui) Map still dims with nothing highlighted when the selected fic beat's lane is hidden
@ index.html:1919
SCEN: Click a fic beat that is new in the fic (e.g. f|fa|e14 'Flight from Verona'), then click that fic's lane chip to hide the lane. The selection stays and the detail strip still shows the beat. selTier(sel) >= thr is true, so dimOK is true and every canon station goes to .55 and every fic station to .3, but no station has a ring because the beat's lane is not drawn. This is the same symptom as C30. Editing that beat from the detail strip to 'detail' also makes saveBeat's revealSel raise the zoom for a beat that cannot be shown. Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/ui/hidden.js: BEFORE and AFTER both give ops ['0.55','0.3'] and ringed 0. The patched copy gives ops ['1'].
FIX: In mapSVG, dim only if the selected beat's lane is drawn: const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr && (sel.t === 'c' || lanes.some(f => f.id === sel.fid)));

 - vote real=True: The problem is real, and I reproduced it in the AFTER copy. The C30 change made `dimOK` in mapSVG (index.html line 1919) check `selTier(sel) >= thr`. It never checks whether the selected fic beat's lane is drawn. Lanes come from `visFics()`, which leaves out `P.hidden`. `validSel` (line 2120) only checks that the story and event exist, so hiding a lane in the lane-toggle handler (line 3203) keeps the selection, and render keeps it too.

Steps: select f|fa|e14 ('Flight from Verona', new in fic) at zoom 1, then hide lane fa. Result: `selTier` = 3 and `thr` = 2, so `dimOK` is true. Station opacities are ['0.55','0.3'] and no station has a ring, while the detail strip still shows the beat.

Second part, also reproduced: with the lane hidden, use 'Edit or rematch' to change the beat's weight to detail and save. `saveBeat` calls `revealSel`, which raises `ui.zoom` from 1 to 2 (map width 1174 to 2144) for a station it cannot find, and the map stays dimmed.

With a matched beat (f|fa|e1) and its lane hidden, the canon counterpart c|e1 still gets a ring, so the problem is limited to unmatched ('new') beats. The same state can also come from undo, because lane toggles are not on the undo stack but undo snapshots include `hidden`.

The BEFORE copy behaves the same: it always dimmed when `sel && !sel.auto`. So this is left over from the C30 fix, not a new regression. It is cosmetic; no data is affected.

I tested the report's one-line mapSVG fix: the map stops dimming (ops ['1']), but th
   vfix: Smallest fix that handles both symptoms is one line in `validSel` (index.html line 2122). Treat a fic selection in a hidden lane as invalid, so `render()` replaces it with `pickDefault()` (an auto canon selection, which never dims):
  const f = P.stories[s.fid]; return !!(f && f.an && !(P.hidden || []).includes(s.fid) && f.an.events.some(e => e.id === s.id));
Tested: after hiding the lane, the selection becomes {t:'c',id:'e7',auto:true}, opacities are ['1'], rings are drawn normally, and there are no errors. It also covers the undo route. The detail strip can no longer show a hidden-lane beat, so the edit route that raised the zoom can't be reached.

If the selection should stay when the lane is hidden, use the report's mapSVG change instead:
  const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr && (sel.t === 'c' || lanes.some(f => f.id === sel.fid)));
Then also add a guard at the top of `revealSel` so the zoom isn't raised for a beat that can't be shown:
  if (sel.t === 'f' && (P.hidden || []).includes(sel.fid)) return;

 - vote real=True: I could not refute it. Nothing stops it in the AFTER copy (/home/user/fanfic_fix/index.html). The C30 fix at line 1919 treats selTier(sel) >= thr as meaning the selected beat is drawn. selTier only looks at the beat's weight and its canon match. It never checks whether the beat's lane is visible. mapSVG draws lanes from visFics(), which leaves out P.hidden. Nothing clears or redirects the selection when a lane is hidden: the laneToggle handler (line 3203) only changes p.hidden, and validSel (line 2120) only checks that the story and event exist. So ui.sel stays on the hidden beat, and the detail strip keeps showing it.

Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/lanehide/t.js. The test page /tmp/claude-0/s/774633803909/scratchpad/wf2/lanehide/after.html is the current AFTER index.html plus the T test hook only. Steps and results on AFTER:
- Select the new-in-fic beat f|fa|e14 'Flight from Verona' with its lane visible: one station has a ring, the rest are dimmed (correct).
- Hide lane fa: opacities ['0.55','0.3'], 0 stations ringed, and the detail strip still shows 'Flight from Verona'. This is the C30 symptom.
- Choose 'Edit beat' in the detail strip, set the weight to detail and save: saveBeat calls revealSel. selTier is 1, below thr 2, so ui.zoom goes from 1 to 2 and cbm:zoom is saved as 2. The beat is still not drawn and the map is still dimmed with no ring.
- Controls: a canon beat selected while lane fa is hidden still dims correctly with 2 rings, and s
   vfix: index.html line 1919 (mapSVG): dim only if the selected beat's lane is drawn:
  const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr && (sel.t === 'c' || lanes.some(f => f.id === sel.fid)));
Optional (stops saveBeat or a click from raising and saving the zoom for a beat whose lane is hidden), line 2097 (revealSel):
  const sel = ui.sel; if (!sel || sel.auto || !mapReady() || (sel.t === 'f' && !visFics().some(f => f.id === sel.fid))) return;
Tested both in /tmp/claude-0/s/774633803909/scratchpad/wf2/lanehide/fix1.html (dimOK only) and /tmp/claude-0/s/774633803909/scratchpad/wf2/lanehide/fix2.html (both changes). Hidden lane: no dimming. Visible-lane fic selection and canon selection: still dimmed with a ring. No page errors.

### P20 [low] (ui) Key zoom anchors on the edge of the view when the focused beat is scrolled out of sight
@ index.html:3329
SCEN: Pressing the mouse on a station focuses it, including when the user grabs the map there to drag-pan. Grab c|e10 at 300% and drag 900 px so it leaves the view, or Tab to a beat and then scroll away with the trackpad, then press '='. ax is the off-screen beat's centre. zoomTo clamps it to the wrap's left edge, which is under the pinned lane names, and zooms around that point. What the user was looking at slides away, and the focused beat stays off-screen. Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/ui/dragzoom.js: the story position at the view centre moves from 79.4% to 74.3% (-5.1 points). BEFORE it stays at 79.4. With the fix below it stays at 79.4 (dragzoom_fx.js).
FIX: Use the focused beat as the anchor only while it is inside the map view: const fr = fb && fb.getBoundingClientRect(), wr = mapWrap.getBoundingClientRect(); const ax = fr && fr.right > wr.left && fr.left < wr.right ? fr.left + fr.width / 2 : undefined;

 - vote real=True: The report is real, and I reproduced it. Code path in /home/user/fanfic_fix/index.html:
- The keydown handler (lines 3327-3331) uses the focused beat as the zoom anchor whenever any `#mapWrap [data-k]` element has focus, with `ax = fb.getBoundingClientRect()` centre. It never checks whether the beat is inside the view.
- A beat keeps focus while the map scrolls away from it. Pressing the mouse on a station focuses the SVG `<g tabindex=0>`, and the drag-pan in pointerdown/pointermove does not prevent that. Tab, then a trackpad scroll, also does it.
- zoomStep(dir, ax) passes ax to zoomTo (line 2072). There, `vx = clamp(clientX - r.left, 0, wrap.clientWidth)` pins an off-screen centre to the wrap's left or right edge. That edge becomes the fixed point of the zoom. On the left it sits under the pinned lane-name panel.

The result: the story position at the view centre moves, and the focused beat stays off-screen. An edge anchor can never bring a beat that lies beyond that edge into view. So this anchor does no better than the centre anchor used before the fix, and it moves the user's view.

Reproduction (my folder /tmp/claude-0/s/774633803909/scratchpad/wf2/keyzoom-edge/, file:// pages with the T test hook, no servers or ports used):
- dragzoom.js: grab c|e10 at 300%, drag 900 px, press '='. The view centre goes from 79.4% to 79.4% BEFORE, 79.4% to 74.3% AFTER, and 79.4% to 79.4% with the proposed fix.
- t.js: focus c|e10, scroll the map 1500 px away, press '='. AFTER shifts the
   vfix: In the document keydown handler (/home/user/fanfic_fix/index.html line 3329), use the focused beat as the anchor only while it is horizontally inside the map view. Otherwise pass undefined, so zoomTo zooms around the middle of the view as it did before the fix. Replace
  const ax = fb ? (r => r.left + r.width / 2)(fb.getBoundingClientRect()) : undefined;
with
  const fr = fb && fb.getBoundingClientRect(), wr = mapWrap.getBoundingClientRect();
  const ax = fr && fr.right > wr.left && fr.left < wr.right ? fr.left + fr.width / 2 : undefined;
mapWrap is a const declared at line 3234, before this handler runs. I tested this change in afterfix.html: the off-screen cases keep the centre with a shift of 0.0, and the in-view cases behave the same as AFTER.

Optional refinement: count a beat under the pinned lane-name panel as out of view too. To do that, use `wr.left + (mapWrap.scrollLeft > 4 && ui.mapGeo ? ui.mapGeo.L : 0)` in place of `wr.left`. This is not needed for the reported problem.

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops it. The keydown handler (/home/user/fanfic_fix/index.html:3328-3329) takes the focused station's centre as the zoom anchor without checking that the station is in view. zoomTo (line 2072) then clamps that point to 0..clientWidth, so an off-screen beat becomes an anchor at the wrap's left or right edge. Pressing the mouse on a station focuses it. The pan code (pointerdown/pointermove, 3240-3268) never blurs it, and the AFTER drawMap (2054-2057) focuses the beat again with preventScroll, so it keeps focus while off-screen. In BEFORE, key zoom always anchored on the view centre.

I tested in Chromium with hooked copies of both versions, reaching 300% with the toolbar button (/tmp/claude-0/s/774633803909/scratchpad/wf2/zoomedge/t.js and t2.js):
- Grab c|e10 and drag 900 px left, then press '='. The story position at the view centre moves 79.4 -> 74.3. The beat stays off-screen (x -120 -> -161). BEFORE keeps 79.4.
- Focus the beat, then scroll it off to the left. '=' moves the centre 80.7 -> 75.6.
- Scroll it off to the right instead. '=' moves the centre 24.5 -> 29.6, anchored on the right edge.
- With the beat in view, AFTER anchors on it as intended: its x stays 738 -> 737.

The proposed fix ('afterfix' in the same folder) stops the shift in all three off-screen cases. It misses one case: a beat scrolled under the pinned lane-name panel. That panel covers about the first L (178) px of the view once scrollLeft > 4. The beat 
   vfix: In the document keydown handler in /home/user/fanfic_fix/index.html (line 3329), replace
  const ax = fb ? (r => r.left + r.width / 2)(fb.getBoundingClientRect()) : undefined;
with
  const fr = fb && fb.getBoundingClientRect(), wr = mapWrap.getBoundingClientRect(), fx = fr && fr.left + fr.width / 2;
  const ax = fr && fx > wr.left + (ui.mapGeo ? ui.mapGeo.L : 0) && fx < wr.left + mapWrap.clientWidth ? fx : undefined;   // anchor on the beat only while it is in sight, not under the pinned lane names
When the beat is out of sight, ax is undefined and zoomTo anchors on the view centre, as BEFORE did. This is the reported fix plus the lane-name panel check. Tested as /tmp/claude-0/s/774633803909/scratchpad/wf2/zoomedge/afterfix2.html (built by mk.js there).

### P21 [low] (ui) After zooming out, keyboard focus sits on a hidden-beat notch with no visible focus indicator
@ index.html:80
SCEN: Focus a detail beat (c|d5) at 200% and press '-'. drawMap now puts focus back on the same data-k, which at 150% is the .st.tick notch (tabindex -1). #map .st has outline:none, and the only focus style is '.st:focus-visible .ring', which ticks do not have. The focused element matches :focus-visible but draws nothing: its circles have stroke none (r=7 transparent, r=2.3 white). A keyboard user can no longer see where focus is. Pressing '0' on a narrow map gives the same result. Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/ui/tick.js. With the CSS fix the r=7 circle gets a 3 px stroke rgb(31,111,209) (tick_fx.js).
FIX: Change line 80 to: #map .st:focus-visible .ring,#map .st.tick:focus-visible circle:first-child{stroke:var(--same);stroke-width:3}

 - vote real=True: The report is right. I reproduced it in the AFTER copy using the real keyboard rather than script focus.

How it happens: in /home/user/fanfic_fix/index.html, drawMap (line 2054-2057) saves the focused data-k before the redraw and afterwards calls wrap.querySelector('[data-k=...]').focus(). That selector also matches the hidden-beat notch `<g class="st tick" tabindex="-1">` that mapSVG draws for beats below the zoom threshold (lines 1953 and 1987). Zooming from 200% to 150% raises thrOf from 1 to 2, so a detail beat (c|d1..d5, f|fa|e17 and others) is redrawn as a notch, and focus lands on it. The notch has class st, so `#map .st{outline:none}` (line 79) removes the outline. The only focus style, `#map .st:focus-visible .ring` (line 80), does nothing here because notches have no .ring. Their circles have no stroke: r=7 with a transparent fill and r=2.3 or r=2 with a white fill.

Test: /tmp/claude-0/s/774633803909/scratchpad/wf2/tickfocus/t.js runs on a hooked copy of the AFTER index.html. It zooms to 200% and presses Tab until c|d1 has focus; the ring shows with stroke rgb(31,111,209) 3px. Pressing '-' takes the zoom to 150%. activeElement is then `g.st.tick` with data-k c|d1 and tabindex -1, and it matches :focus-visible. Its outline is none and both circles have stroke none, so nothing shows: after-minus.png shows only the small white dot. The same run with the proposed CSS change gives the r=7 circle a 3px rgb(31,111,209) stroke, shown as a blue ring in afterfix-minus.png. 
   vfix: In /home/user/fanfic_fix/index.html, replace line 80
  #map .st:focus-visible .ring{stroke:var(--same);stroke-width:3}
with
  #map .st:focus-visible .ring,#map .st.tick:focus-visible circle:first-child{stroke:var(--same);stroke-width:3}
The first child of both canon and fic notches is the r=7 transparent hit circle, which has no stroke attribute, so this rule applies and draws a 3px ring around the notch, only on keyboard focus. Tested in /tmp/claude-0/s/774633803909/scratchpad/wf2/tickfocus/afterfix.html.

 - vote real=True: I couldn't refute it. Nothing in the AFTER copy gives a focused notch a visible indicator, and I reproduced the problem using only the keyboard, with no programmatic focus. drawMap (index.html:2054-2057) saves the focused data-k and calls focus() on whatever element has that key after the redraw. When the beat falls below thrOf(zoom), that element is the `<g class="st tick" tabindex="-1">` notch (canon at line 1953, fic at line 1987). The notch has class st, so `#map .st{outline:none}` (line 79) removes the outline. The only focus rule is `#map .st:focus-visible .ring` (line 80), and notches have no .ring child. Nothing else styles focus: there are no focusin, focusout or :focus rules for the map.

Test: /tmp/claude-0/s/774633803909/scratchpad/wf2/tickring/t.js, run on a hooked copy of /home/user/fanfic_fix/index.html.
- Steps: press '+' twice to reach 200%, Tab to detail beat c|d1, then press '-'.
- At 150%, activeElement is the c|d1 notch with tick=true and :focus-visible=true. Outline is none and both circles have stroke none (r=7 and r=2.3).
- The screenshot (/tmp/claude-0/s/774633803909/scratchpad/wf2/tickring/after-150.png) shows only a 2 px white dot between stations 4 and 6, the same as every unfocused notch.
- Pressing '0' (t0.js, zoom 2 to 1) gives the same result.
- A fic-lane detail beat (f|fa|e17, tf.js) gives the same result.
- No page errors.

Before the fix, focus went to `<body>` (C28). The AFTER copy keeps focus on the right element, so it is an improvement,
   vfix: In index.html, change line 80 from
#map .st:focus-visible .ring{stroke:var(--same);stroke-width:3}
to
#map .st:focus-visible .ring,#map .st.tick:focus-visible circle:first-child{stroke:var(--same);stroke-width:3}
This works because the first circle of every notch, canon (line 1953) and fic (line 1987), is the transparent r=7 hit circle. Once it has a stroke, it shows as a focus ring around the notch dot. No JS changes are needed.

### P22 [low] (ui) '0' with a beat focused moves the view away from that beat on a map that still scrolls at 100%
@ index.html:3332
SCEN: At a window width of 420 px the map still scrolls at 100% (scrollWidth 750, clientWidth 384). Focus a late beat (c|d5) at 200% and press '0'. zoomTo(1) keeps focus on c|d5, now a tick, and mapWrap.scrollLeft = 0 then scrolls it out of view (vis=false), so focus is kept but cannot be seen. '+' and '-' were made to anchor on the focused beat, but '0' was not. Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/ui/zero.js. At 1280 px the map fits at 100%, so nothing goes wrong. With the fix the beat stays in view (sl 366, vis=true).
FIX: else if (e.key === '0') { e.preventDefault(); zoomTo(1, ax); if (ax == null) mapWrap.scrollLeft = 0; }  (also uses the in-view ax from the previous fix)

 - vote real=True: The problem is real, and I reproduced it in the AFTER copy. In /home/user/fanfic_fix/index.html, line 3332 handles '0' with `zoomTo(1); mapWrap.scrollLeft = 0;`. It ignores the `ax` that lines 3328-3329 work out from the focused beat. The C28 fix made drawMap put focus back on the same `[data-k]` node with `focus({ preventScroll: true })` (line 2057). So focus stays on the beat, but nothing scrolls the beat back into view, and `scrollLeft = 0` then moves it off-screen. '+' and '-' pass `ax` to zoomStep (lines 3330-3331), but '0' does not.

I tested a hooked copy of the current index.html with Playwright, loaded from file:// (/tmp/claude-0/s/774633803909/scratchpad/wf2/zero0/zero.js and edge.js). I set the zoom to 200%, focused a beat, and pressed '0':
- 420 px: c|d5 ended up at scrollLeft 0 with vis=false (it becomes a tick). The mid beat c|e10 was also out of view, and so was the late fic beat f|fc|e14.
- 800 px: also fails. At 100% the map is still wider than the view (scrollWidth 824, clientWidth 734), and c|d5 goes out of view.
- 1280 px: no problem, because the map fits at 100%.

So any window narrow enough that the 100% map still scrolls is affected, not only phone widths. It is a bounded keyboard-only problem: focus is not lost (BEFORE sent it to `<body>`), and Tab or a mouse scroll brings things back. That is why the severity is low.

The proposed fix works on a patched copy (fix.html):
- c|d5 stays visible: 420 px scrollLeft 366, 800 px scrollLeft 90.
- c|e10 and the
   vfix: In /home/user/fanfic_fix/index.html, change line 3332 from
  else if (e.key === '0') { e.preventDefault(); zoomTo(1); mapWrap.scrollLeft = 0; }
to
  else if (e.key === '0') { e.preventDefault(); zoomTo(1, ax); if (ax == null) mapWrap.scrollLeft = 0; }
This works without any other change. If the separate fix lands that sets `ax` only while the focused beat is in view, this line uses that `ax` as it is. A focused beat that is off-screen then gives the old reset to scrollLeft 0.

 - vote real=True: I could not refute it. Nothing in the AFTER copy stops it. The '0' branch of the document keydown handler (index.html:3332) is still `zoomTo(1); mapWrap.scrollLeft = 0;`, so it ignores the `ax` that '+' and '-' now use. drawMap restores focus with `focus({ preventScroll: true })` (line 2057), so the browser never scrolls the restored beat back into view. The hard `scrollLeft = 0` then moves it off-screen. The map only scrolls at 100% when #mapWrap is narrower than the map's minimum width (about 750 px). That happens with a narrow window, or with high browser zoom on a normal window, which is a likely setup for a keyboard user.

I tested in my own folder (/tmp/claude-0/s/774633803909/scratchpad/wf2/zero0/, with after.html rebuilt from /home/user/fanfic_fix/index.html plus the test hook). At a 420 px viewport: zoom 200%, focus c|d5 (visible, sl=484), press '0'. Result: z=1, c|d5 still has focus but is now a tick (tabindex -1) at x=693 inside a 384 px-wide view with sl=0, so it is off-screen. Pressing '0' again changes nothing. At 1280 px the map fits (sw==cw), so the beat stays visible. No page errors.

With the proposed change, the same steps give sl=366, and c|d5 sits at x=327 to 341. That is inside the view and to the right of the pinned lane-name panel (L=104). The change keeps the current behaviour in two cases. With no beat focused, '0' still scrolls to 0. With a focused beat that was already scrolled out of view, '0' still scrolls to 0 and the beat stays off-screen as it
   vfix: In the document keydown handler in index.html (around lines 3328-3332), only use the focused beat as the anchor while it is inside the view, and let '0' use that anchor:

  const fr = fb && fb.getBoundingClientRect(), wr = mapWrap.getBoundingClientRect();
  const ax = fr && fr.right > wr.left && fr.left < wr.right ? fr.left + fr.width / 2 : undefined;
  ...
  else if (e.key === '0') { e.preventDefault(); zoomTo(1, ax); if (ax == null) mapWrap.scrollLeft = 0; }

The in-view check on `ax` matters. Without it, a focused beat that is off-screen gives an anchor outside the view, which zoomTo clamps to the view's edge. '0' would then neither go back to the start nor show the beat. With the check, '0' acts exactly as before when no beat is focused or the beat is already out of view.

### P23 [low] (ui) Printed HTML report of a zoomed map is still an unreadable strip
@ index.html:3180
SCEN: The export dialog says the Full report 'prints to PDF'. With zoom at 1200%, export the report and print it. The print rule makes the 13116x662 map shrink to the page width. Reproduced with /tmp/claude-0/s/774633803909/scratchpad/wf2/ui/print.js (print media, 740 px page): the map prints as 700x35 px at scale 0.053, so 13 px labels print at 0.7 px. At zoom 1 it prints at scale 0.547. The on-screen report is fixed; print is unchanged from BEFORE. The verifier pointed this out but nothing was done about it.
FIX: Give mapSVG a zoom parameter (function mapSVG(exp, availW, z = ui.zoom) { const thr = thrOf(z); ...). In buildHtml, when W > 1280, add a print-only copy drawn at zoom 1: const pm = W > 1280 ? mapSVG(true, 1280, 1).svg : ''; and emit `<figure${pm ? ' class="scr"' : ''}>${svg}</figure>${pm ? `<figure class="prt">${pm}</figure>` : ''}`. Add the CSS .prt{display:none} and, inside @media print, .scr{display:none}.prt{display:block}.

 - vote real=True: I reproduced this in the AFTER copy. exportSvg() still calls mapSVG(true, 1280), and mapSVG uses ui.zoom, so plotW = (1280-178-26)*zoom. At zoom 12 that gives W = 13116. The fix changed the screen CSS so the figure scrolls (max-width:none when W > 1280). It also added `figure svg{max-width:100%}` inside @media print (index.html:3180), which shrinks the whole map to the page width on paper. The export dialog (line 416) says the Full report "prints to PDF", so printing is an advertised use.

I measured it with my own copy of the AFTER page plus a test hook, at a 740 px print viewport with print media:
- zoom 0.5 and zoom 1: W 1280, print scale 0.547 (13 px labels print at 7.1 px).
- zoom 2: W 2356, scale 0.297 (labels 3.9 px).
- zoom 12: W 13116, printed 700 px wide, scale 0.053 (labels 0.69 px).

In the A4 PDF from page.pdf, page 1 shows the map as a thin unreadable strip. The problem came in with the reviewed zoom commit. The fix only changed the screen view, so print is as bad as in BEFORE, and any zoom above 1 prints at reduced legibility.

I tested the proposed fix on a patched copy. With it, the report has two figures: the scrolling zoomed map on screen and a zoom-1 copy for print. Print then measures W 1280 at scale 0.547 for zoom 2 and zoom 12, the same as an unzoomed report, and the PDF map is readable. The screen view is unchanged: one visible figure, scale 1, scrolling. Zoom 0.5 and 1 produce a single figure as before, and there were no page errors.

The exported SVG
   vfix: In /home/user/fanfic_fix/index.html:

1. Line 1897-1898: let mapSVG take the zoom as an argument.
   function mapSVG(exp, availW, z = ui.zoom) {
     const thr = thrOf(z);
   (This replaces `const z = ui.zoom, thr = thrOf(z);`. All other callers keep using ui.zoom.)

2. buildHtml, the `## Scores` line (~3174): add a zoom-1 copy for print only.
   if (/^## Scores/.test(ln)) { const pm = W > 1280 && ui.zoom > 1 ? mapSVG(true, 1280, 1).svg : ''; out.push(`<figure${pm ? ' class="scr"' : ''}>${svg}</figure>${pm ? `<figure class="prt">${pm}</figure>` : ''}<h2>Scores</h2>`); continue; }
   (The extra `ui.zoom > 1` stops a duplicate figure when the map is wider than 1280 at zoom 1 or lower only because it has many beats.)

3. The style string in buildHtml (~3180): change
   th{color:#5a606a}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}
   to
   th{color:#5a606a}.prt{display:none}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}.scr{display:none}.prt{display:block}}

Verified: zoomed reports print at scale 0.547, the same as an unzoomed report; the screen view still scrolls at full size; zoom 1 and lower output is unchanged.

 - vote real=True: I couldn't refute it. In the AFTER copy (/home/user/fanfic_fix/index.html), exportSvg() still draws the map at the current zoom: line 1898 uses z = ui.zoom and plotW grows with z. Line 3180 then adds `figure svg{max-width:100%}` inside @media print. No guard, special case or print-only drawing stops a wide map from shrinking to the page width, so the C27 fix only covers the screen.

Measured with Playwright on reports built from the current AFTER file (print media, 740 px page; script at /tmp/claude-0/s/774633803909/scratchpad/wf2/printz/run.js):
- zoom 1: W=1280, prints at scale 0.547 (same as before).
- zoom 1.5: W=1818, scale 0.385.
- zoom 2: W=2356, scale 0.297.
- zoom 4: W=4508, scale 0.155.
- zoom 12: W=13116, scale 0.053, so 13 px labels print at about 0.7 px.

Page 1 of the A4 PDF at zoom 12 shows the map as a thin unreadable strip: /tmp/claude-0/s/774633803909/scratchpad/wf2/printz/after-z12.pdf, rendered to /tmp/claude-0/s/774633803909/scratchpad/wf2/printz/a-1.png.

Where it came from: the original commit 0b84710 had no zoom and always exported about 1280 px wide. The reviewed commit added the zoom-dependent export. Print output in AFTER is the same as in BEFORE. The C27 verifier named this leftover problem and the second option, but only the screen part was applied.

It stays low severity because:
- only print or PDF of the HTML report is affected;
- the on-screen report, the PNG and SVG exports, and the tables are fine;
- a printed map can't keep all of a 13116 p
   vfix: I tested the proposed fix on a patched copy (/tmp/claude-0/s/774633803909/scratchpad/wf2/printz/patched.html) and it works. Edits in index.html:

1. Line 1897-1898: `function mapSVG(exp, availW, z = ui.zoom) {` then `const thr = thrOf(z);`. ui.zoom is used nowhere else in mapSVG.

2. buildHtml, first line (3163):
`const md = buildMd(); const { svg, W } = exportSvg(); const pm = W > 1280 ? mapSVG(true, 1280, 1).svg : '';`

3. The '## Scores' line in buildHtml:
`out.push(`<figure${pm ? ' class="scr"' : ''}>${svg}</figure>${pm ? `<figure class="prt">${pm}</figure>` : ''}<h2>Scores</h2>`);`

4. Template CSS (line 3180):
- add `.prt{display:none}` after `th{color:#5a606a}`;
- extend the print block to `@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}.scr{display:none}.prt{display:block}}`.

Results with the fix:
- At zooms 1.5, 2, 4 and 12, print shows the 1280-wide zoom-1 map at scale 0.547, the same as an unzoomed print.
- The screen view is unchanged: full width with a horizontal scrollbar.
- At zoom 1 or below, nothing changes and no second copy is emitted.
- PNG and SVG exports keep the current zoom.
- No page errors. The SVG has no id or url(#) references, so the second copy can't cause duplicate-id problems.

One trade-off: the printed copy uses the zoom-1 detail level ("Major and minor beats"). The map's own legend says how many smaller beats are not shown, and those beats are still listed in the report's tables.

I didn't edit either 
