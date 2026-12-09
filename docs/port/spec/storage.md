# Spec: storage and cross-tab merge (index.html lines 802-1153, plus storage-related callers)

Source: `/home/user/fanfic_fix2/index.html`. All line numbers below refer to that file.
Area: project storage (claude.ai account docs, IndexedDB, in-memory), the record format, the three-way merge that lets
several tabs edit one project, save scheduling, the status line, and the project-file (export/import) format.

Classification key: **python** (moves to Python), **page** (stays in page JS), **both** (needed on both sides; the side named
is the source of truth), **drop** (not needed; what it did and what replaces it is stated).

---------------------------------------------------------------------------------------------------------------------

## 0. Summary of the recommended Python design for this area

* Python owns storage: one JSON file per project on disk, holding exactly the record the page stores in IndexedDB today
  (section 2.1): `serialize(project)` plus an integer `rev`.
* Every write to a project (a page save, a job result, an import) goes through one per-project lock and bumps `rev` by 1.
  Files are written atomically (temp file in the same folder, flush+fsync, `os.replace`).
* **Page saves are revision-checked (compare-and-swap).** The page sends `ifRev` (the `rev` of the copy it last read or
  wrote) with the whole serialized project. If the stored `rev` differs, the server answers 409 with the stored record; the
  page merges it into its open project with the existing `rebaseLive` rules (section 4) and sends again. This is exactly
  what `idbSaveLive` does inside one IndexedDB transaction today (read, merge if `rev` moved, write `rev+1`). The page never
  sends hashes; the merge stays where the unsaved edits and the undo stack live (the page), and the server needs no merge
  code. (Option B in section 4.6 gives the server-side merge if the architect prefers it; it still needs the page-side
  merge for edits made while a save is in flight, so it duplicates logic.)
* Job results are written by Python with `update_project(pid, fn)` (the port of `idbUpdate`): read the latest stored copy,
  apply `fn`, set `updated`, write `rev+1`, under the lock. No merge is needed for these (they modify the latest copy).
* Every write and delete is announced to all open pages through a server event stream (replaces BroadcastChannel
  message `{t:'project', pid}`); a page with that project open fetches it and merges it in (`syncLive`), keeping its
  unsaved edits; every page refreshes its project list.
* A save whose base copy was deleted meanwhile is refused with `gone` (HTTP 410) and must never re-create the project.

---------------------------------------------------------------------------------------------------------------------

## 1. Inventory and classification (every top-level name in lines 802-1153, plus the storage names just outside it)

| Name | Lines | Class | What it does / what replaces it |
|---|---|---|---|
| `CHUNK` | 803 | drop | 60000: max characters of story text per account document (claude.ai storage). Files on disk have no per-document limit. |
| `store` | 804-805 | drop | Backend state `{kind:'memory'|'browser'|'account', col, idb, sig:{pid:{docKey:hash}}, local:Set<pid>, wn:{pid:writeCount}}`. Replaced by a Python `ProjectStore` (data dir, per-project locks). The page only needs a storage label for the status line (section 7). |
| `kindOf(pid)` | 806 | drop | Returns `'browser'` for projects kept locally after the account refused them (`store.col && store.idb && store.local.has(pid)`), else `store.kind`. Python has one backend (disk). |
| `setLocal(pid,on)` | 807 | drop | Adds/removes pid in `store.local` and persists it to localStorage `cbm:local` (JSON array). Account-refusal fallback only. |
| `storyBody(s, withText)` | 808-812 | both (Python is source of truth) | Canonical story shape (section 2.2). Python: `story_body()` used by `serialize`. Page: still used by `serialize` to build the save payload and by `canon` for merges. |
| `serialize(p)` | 813-815 | both (Python is source of truth) | Canonical project shape (section 2.1) without `rev`. Python writes records and export files with it; the page sends `serialize(P)` on save and merges with it. |
| `hydrate(raw)` | 816-821 | both (Python is source of truth) | Normalises a stored/imported project (section 2.3). Python applies it to anything read from disk or imported; the page applies it (via `canon`) to records received from the server. |
| `accountDocs(p)` | 822-833 | drop | Splits a project into claude.ai account documents (section 2.5). Replaced by one file per project. |
| `sigOf(p)` | 834 | drop | `{docKey: hashStr(JSON.stringify(doc))}` for every account doc: lets `saveAccount` write only changed docs. Not needed (whole-file atomic write). |
| `saveAccount(p)` | 835-842 | drop | Writes changed account docs in order, deletes stale ones, updates `store.sig`, bumps `store.wn[pid]` (even on failure). Replaced by `ProjectStore.put`. |
| `loadAccount(pid)` | 843-859 | drop | Reads all docs with `pid`, rebuilds the project (texts joined by chunk index), `hydrate`s it; returns null if there is no project doc; refreshes `store.sig` only if no write by this tab overlapped the read. Replaced by `ProjectStore.get`. |
| `idbOpen()` | 860-867 | drop | Opens IndexedDB `canon-beat-mapper` v2, creating object stores `projects` and `jobs` (both keyPath `id`); closes on `versionchange`. Replaced by the data dir (projects) and the queue's own storage (jobs: queue area). |
| `idbReqIn(db,name,mode,fn)` | 868 | drop | Runs one request in a transaction; resolves with its result when the transaction completes. Also used by the job store (`jobStore`, line 2324). |
| `idbReq`, `idbAll`, `idbGet`, `idbPut`, `idbDel` | 869-873 | drop | Thin wrappers on the `projects` store. Replaced by `ProjectStore.list/get/put/delete`. |
| `pbase` | 879 | page | The open project's base: `{pid, rev, h:{'@'+pkey | sid+':'+skey : hash}, sids:Set}` = what this tab last read or wrote. Kept per tab. |
| `pgen` | 880 | drop | Counts merges that changed the open project; read only by `saveAcct` (account mode re-save loop). |
| `PKEYS` | 881 | both (Python is source of truth for the record schema) | `['name','created','originalId','ficIds','hidden']`: the mergeable project fields (`id` and `updated` are not merged field-wise). |
| `SKEYS` | 882 | both (Python is source of truth for the record schema) | `['role','title','author','engine','model','analyzedAt','textEdited','an','al','text']`: the mergeable story fields. |
| `hv(v)` | 883 | page | `hashStr(JSON.stringify(v === undefined ? null : v))`: value fingerprint for merge comparisons. Python needs it only under Option B (4.6). |
| `canon(p)` | 884 | both (Python is source of truth) | `serialize(hydrate(p))`: canonical form. Python canonicalises every record it stores or returns with the same function. |
| `mkBase(rec)` | 885-890 | page | Builds a base from a record: hashes of every PKEY and every story's SKEYs, `rev: rec.rev || 0`, `sids` = story ids. Hashes are taken immediately so later in-place edits cannot leak into the base. |
| `setBase(rec)` | 891 | page | `pbase = mkBase(rec)`. |
| `rebaseUndo(T, b)` | 892-906 | page | Applies another tab's changes (stored copy `T` vs base `b`) to every undo snapshot (section 4.4). |
| `rebaseLive(stored)` | 907-933 | page | The three-way merge of a stored copy into the open project (section 4). Rules here are the source of truth; under Option B Python implements the same rules as `merge3`. |
| `idbSaveLive(p)` | 934-953 | both (Python is source of truth for the write rules) | One-transaction save: read stored, refuse if deleted (`gone`), merge if `rev` moved, write `serialize(p)` with `rev = stored.rev + 1`, set `pbase` to what was written. Python: `ProjectStore.put(pid, project, if_rev)` (CAS + gone). Page: the conflict loop (merge then resend). |
| `idbUpdate(pid, fn)` | 954-970 | python | Changes a stored project in one step (used for job results on projects not open in the running tab). Python: `ProjectStore.update(pid, fn)` used for every job result (section 5.3). |
| `readLive(pid, k)` | 971-980 | drop | Reads the stored copy; for account storage (no revisions) retries up to 4 times while `pbase` changed during the read, returns `undefined` if no copy could be trusted, `null` if gone. Python: a plain `GET` (reads are consistent). |
| `syncLive()` | 981-993 | page | Fetches the open project and merges it in (section 6.2). Triggered by server events instead of BroadcastChannel. |
| `projectGone(pid)` | 994-1004 | page | Closes the open project when it was deleted elsewhere, without saving it back (section 6.3). Triggered by 410 or a `deleted` event. |
| `initStore()` | 1006-1028 | drop | Chooses claude.ai account storage (probe with timeouts 15 s / 8 s / 10 s), else IndexedDB (5 s timeout), else memory. Python: the store is ready when the server starts (create the data dir); the page only waits for the first project list. |
| `listProjects()` | 1029-1042 | both (Python is source of truth) | Builds `projList = [{id,name,updated,nf}]` sorted by `updated` descending, then repaints the project picker. Python computes the list (`GET /api/projects`); the page keeps `projList` and calls `renderProjSel`. |
| `loadProject(id)` | 1043-1048 | both (Python is source of truth) | Returns the hydrated project (with `rev` carried over from the record) or null. Python `GET /api/projects/{pid}`; page wrapper returns null on 404. |
| `removeProject(id)` | 1049-1053 | python | Deletes the project (all its docs / its IDB record) and forgets local/sig state. Python `DELETE /api/projects/{pid}`. |
| `otherFics()` | 1054-1068 | both (Python is source of truth for stored projects) | Lists fanfics of other projects for "Add from another project" (section 6.5). Python lists stored ones; the example project's fanfics are added by whichever side owns `makeSample`. |
| `fetchStory(pid, sid)` | 1069-1072 | both (Python is source of truth) | Returns a full story (with text) from another project, or from the example. Python `GET /api/projects/{pid}/stories/{sid}`. |
| `saveTimer`, `saveChain`, `pendingSave` | 1074 | page | Debounce timer, promise chain that runs saves one at a time, project waiting to be saved. |
| `queueSave()` | 1075-1082 | page | Marks the open project changed: `P.updated = nowIso()`, status "Saving…", (re)starts a 600 ms debounce. |
| `flushSave()` | 1083-1089 | page | Starts the pending save now; returns the save chain (resolves to the last save's boolean). |
| `saveAcct(p)` | 1090-1106 | drop | Account-mode save: read-merge before writing, then write; if a merge happened during the write, write again (max 3 passes, then `queueSave()`). Replaced by the CAS loop. |
| `lastSaveErr` | 1107 | page | Error of the last failed save (read by `withProject`, line 2471). |
| `saveNow(p)` | 1108-1130 | page | Runs one save and maps the outcome to the status line; returns true/false (section 6.1). The account fallback branch (1120-1126) is dropped. |
| `saveErr(e)` | 1131 | both (Python is source of truth for codes/messages) | Error text: quota → "Storage is full. Delete old projects or save a project file."; else `message || code || 'unknown error'`. Python maps disk-full to `quota_exceeded`. |
| `savedList(p)` | 1132-1138 | page | After a save: announce it (BroadcastChannel; replaced by the server's event), add/update the `projList` entry `{id,name,updated,nf}`, repaint the picker. |
| `statusState` | 1139 | page | Last status key; read by `render` (1819) and `start` (3370). |
| `setStatus(st, extra)` | 1140-1152 | page | Writes the status line (texts in section 7). |
| `bc`, `bcPost` | 796-797 | drop | BroadcastChannel `cbm-jobs`; messages carry `from: TAB`. Storage uses `{t:'project', pid}`. Replaced by the server event stream (`project` events). |
| `externalProjectChange(pid)` | 2614-2618 | page | On another writer's save: refresh the list, then (under `lockProject`) `syncLive` if that project is open. Triggered by server events. |
| `openProject(id)` | 3048-3059 | both | Flush saves, load the project under its lock, `P = r`, `setBase({...canon(r), rev: r.rev||0})`, remember `cbm:last`. Python: `GET`. Page: the rest. |
| `deleteProject()` | 3060-3071 | both | Confirm; cancel the project's jobs; drop the pending save; wait for the save chain; delete; `pbase = null`; announce; open the next project or the example. Python: `DELETE` (which should also cancel that project's jobs). |
| `importProject(file)` | 3072-3081 | both (Python is source of truth for validation and ids) | Reads a project file (section 3.2). |
| JSON branch of `doExport` | 3199 | python | Writes the project file (section 3.1). Owned by the exports area; format given here. |

Helpers used here but defined elsewhere (line 460-475; classify in the helpers area): `rid` (464), `nowIso` (468), `hashStr`
(471), `slug` (472), `lsGet`/`lsSet` (473-474), `withTimeout` (475). Their exact behaviour matters to this area, see section 8.

---------------------------------------------------------------------------------------------------------------------

## 2. Data formats

### 2.1 Project record (IndexedDB `projects` store today; one file per project in Python)

The record written by `idbSaveLive`/`idbUpdate` is `serialize(p)` plus `rev`. Key order (JS insertion order, kept by
`JSON.stringify`; Python dicts keep it too):

```
{
  "id":         string,                 // 'p' + rid() for created projects; imports may carry any string (see 3.2); never 'example'
  "name":       string,
  "created":    ISO string,             // nowIso() at creation/materialize; may be missing in imported files
  "updated":    ISO string,             // nowIso() at every edit (queueSave) and every job write (idbUpdate)
  "originalId": string,                 // id of the story with role 'original'
  "ficIds":     [sid, ...],             // fanfic order (lanes, tiles, exports)
  "hidden":     [sid, ...],             // fanfics hidden from the map (lane toggles); [] by default
  "stories":    { sid: Story, ... },    // every story, keyed by story.id, in the project's insertion order
  "rev":        integer                 // 1 on first write; +1 on every write; missing => treated as 0
}
```

Not stored: `sample` (in-memory flag of the example project), any other key the in-memory project carries (for example a
stale `rev` copied in by `hydrate`, line 1046) - `serialize` drops everything not listed.

### 2.2 Story (`storyBody`, 808-812)

```
{
  "id":         string,                 // 's' + rid(); sample ids 'o1','fa'...; key in stories == this id
  "role":       'original' | 'fanfic',  // as-is (not defaulted)
  "title":      string,                 // as-is (not defaulted)
  "author":     string,                 // s.author || ''
  "engine":     'claude'|'api'|'ollama'|'quick'|'sample'|null,   // s.engine || null
  "model":      string|null,            // s.model || null  (server engines only)
  "analyzedAt": ISO string|null,        // s.analyzedAt || null (time the analysed text was read)
  "textEdited": ISO string|null,        // s.textEdited || null (set when the edit dialog changed the text, line 2833)
  "an":         Analysis|null,          // s.an || null  (opaque to storage; analysis area defines it)
  "al":         Alignment|null,         // s.al || null  (opaque to storage; compare area defines it)
  "text":       string                  // s.text || ''   (only when withText; records and files always include it)
}
```

Exact defaulting rules (`||`, so `''`, `0`, `false`, `null`, `undefined` all become the default): `author -> ''`,
`engine/model/analyzedAt/textEdited/an/al -> null`, `text -> ''`. `role` and `title` are copied as-is: if they are
`undefined`, `JSON.stringify` omits the key entirely (Python: treat a missing key and `null` alike when reading; write
`null` or omit - either is read back the same by the page, whose `hv(undefined) === hv(null)`).

`serialize` keys `stories` by `s.id`, not by the incoming key (`Object.values(p.stories).map(s => [s.id, ...])`), so a
malformed story whose `id` differs from its key is re-keyed, and one without `id` is keyed `"undefined"`. Python should
keep `story['id']` as the key; when importing, it may set a missing `id` from the key (a safe improvement).

For reference only (owned by the analysis/compare areas): `an = {summary, logline, themes[], chars[{id,name,role,traits[],
motives[],arc,aliases[]}], events[{id,pos,weight:'major'|'minor'|'detail',fn,title,summary,chars[],drivers[{c,why}],outcome}]}`;
`al = {beats:{ficEventId:{o:canonEventId|null, rel, sim, note}}, omitted:{canonEventId: note}, chars[...], charMap:{ficCharId:
canonCharId}, themes:{shared[],dropped[],added[]}, divergence, verdict, engine, stale?: true}` (see `AL`, lines 500-506).
Storage and merge treat `an` and `al` as single opaque values.

### 2.3 `hydrate(raw)` (816-821) - normalisation on read and import

1. Deep copy (`JSON.parse(JSON.stringify(raw))`: drops `undefined`, turns `NaN`/`Infinity` into `null`).
2. `hidden = hidden || []`.
3. `ficIds = (ficIds || []).filter(id => stories && stories[id])` - drops ids with no story. Does **not** dedupe and does
   **not** add fanfics missing from `ficIds` (`rebaseLive` does that, step 4.2.4).
4. For each story: `text = text || ''`, `author = author || ''`.
5. Every other key is kept as-is (unknown keys survive in memory until the next `serialize`).
6. It does not check that `originalId` names a story (the page then shows "Add the original story to start.").
7. If `stories` is missing it stays missing (and `serialize` would throw); `importProject` rejects such files first.

`canon(p) = serialize(hydrate(p))` is the canonical form; it is idempotent. Python must store exactly `canon(project)` and
return exactly what it stored (see invariant I6).

### 2.4 Project list entry (`listProjects`, 1029-1042; `savedList`, 1133-1138)

`{id, name, updated, nf}` where `nf = (record.ficIds || []).length` (unfiltered). Sorted by
`String(b.updated).localeCompare(String(a.updated))` (newest first). A missing `updated` becomes the string `"undefined"`,
which sorts *before* every ISO date in this descending order; Python may put such entries last (harmless difference, note it
in parity tests). Errors while listing are swallowed (the old list stays), then the picker is repainted anyway.

### 2.5 claude.ai account documents (drop; documented so nothing is lost)

Collection `data/users/<uid>`; documents (`accountDocs`, 822-833), written in this order so a save that stops part-way can
only leave comparisons marked out of date against old beats, never current-looking ones against new beats: every
non-original story first, the original story, then the project doc last.

* `s_<sid>`: `{kind:'story', pid, sid, parts:n, ...storyBody(s,false)}` (note: includes `id`, no `text`).
* `x_<sid>_<i>` for `i` in `0..n-1`, `n = max(1, ceil(len(text)/60000))`: `{kind:'text', pid, sid, i, t: text.slice(i*60000, (i+1)*60000)}`.
* `p_<pid>`: `{kind:'project', pid, name, created, updated, originalId, ficIds, hidden}`.

Only documents whose `hashStr(JSON.stringify(doc))` changed are written; keys present last time but not now are deleted
after the writes. Loading joins text parts by index. Known pre-existing flaw (do not copy): doc keys use only `sid`, so two
projects with the same story ids (an imported copy of an existing project keeps its story ids) overwrite each other's
story docs. Python stores one file per project, so story ids only need to be unique within a project.

### 2.6 IndexedDB schema (drop)

Database `canon-beat-mapper`, version 2; object stores `projects` (keyPath `id`, records as 2.1) and `jobs` (keyPath `id`,
job objects as created by `addJob`, line 2350; owned by the queue area). localStorage keys of this area: `cbm:local`
(drop), `cbm:last` (last opened project id; page, see 6.6).

---------------------------------------------------------------------------------------------------------------------

## 3. Project file (Save file / Export -> Project file / Open file)

### 3.1 Export (line 3199; `bSave` button line 3294 calls `doExport('json')`)

```
JSON.stringify({ format: 'canon-beat-mapper', version: 1, exported: nowIso(), project: serialize(P) }, null, 1)
```

* Indent of **1 space**: JS writes one item per line, `"key": value` (colon + space), a comma at the end of each item
  line, empty arrays/objects as `[]`/`{}`, no trailing newline. Python: `json.dumps(obj, indent=1, ensure_ascii=False,
  allow_nan=False)` produces the same layout (its separators with indent are `(',', ': ')`). Non-ASCII is written raw (UTF-8).
* `project` has no `rev`. It is the page's current state (including unsaved edits); in Python export the stored copy after
  the page has flushed its pending save (page: `await flushSave()` before requesting the export).
* Filename: `slug(P.name) + '.json'`; `slug` = lowercase, runs of `[^a-z0-9]` -> `-`, trim one leading/trailing `-`, cut to
  40 chars (after trimming, so it may end in `-`), empty -> `'story'`. MIME `application/json;charset=utf-8`.
* The JSON export is allowed even when nothing is analysed (other exports require an analysed original, line 3192), and for
  the example project (`id: 'example'`), whose data lives in `makeSample` (lines 508-786).

### 3.2 Import (`importProject`, 3072-3081)

1. Parse the file as JSON; failure -> toast "That file is not a project file." (error).
2. `raw = data.project`; reject unless `raw` is truthy, `data.format === 'canon-beat-mapper'`, `raw.stories` truthy and
   `raw.originalId` truthy -> toast "That file is not a Canon Beat Mapper project." (error). `version` and `exported` are
   not checked; extra keys are ignored.
3. `await flushSave()` (the current project's pending edits are stored first).
4. `p = hydrate(raw)`.
5. If `!p.id || p.id === 'example' || projList.some(x => x.id === p.id)`: `p.id = 'p' + rid()` and
   `p.name = p.name + ' (imported)'` (a missing name gives `"undefined (imported)"`).
6. `p.sample = false; p.updated = nowIso()`; open it (`P = p`, clear undo/selection/lane, `cbm:last = p.id`), `queueSave()`
   (which stores it as a new project: no base, so no merge), render, toast `Opened “<name>”.`
7. A `rev` inside the file is carried by `hydrate` but ignored.

Python rules (keep the observable behaviour, close the gaps):

* Validation and messages as above.
* Assign a new id when the id is missing, `'example'`, **already stored** (check storage, not just the page's list), or not
  a safe file name (see risk R3). When the id is replaced, append `' (imported)'` to the name, as today.
* Store with `rev = 1` and `updated = now`; return the stored record so the page opens it with a proper base
  (`setBase({...canon(r), rev})`), then push the usual `project` event.

---------------------------------------------------------------------------------------------------------------------

## 4. The three-way merge (several tabs, one project)

Principle (comment lines 875-878): every tab may change a project (the tab running the queue writes results, another tab
may be editing). Each save is merged field by field with what other writers stored since this tab last read or wrote it:
**a field this tab changed is written; every other field keeps the stored value.**

Three versions take part:

* **B (base)** = `pbase`: the stored copy as this tab last read or wrote it (hashes only, plus `rev` and story ids).
* **O (ours)** = `serialize(P)`: the open project with this tab's unsaved changes.
* **T (theirs)** = `canon(stored)`: what is stored now.

"Changed here" for a field = `hv(O.field) !== B.hash(field)`; "changed there" = `hv(T.field) !== B.hash(field)`.

### 4.1 The base (`mkBase`, 886-890)

```
h['@' + k]         = hv(rec[k])        for k in PKEYS  (name, created, originalId, ficIds, hidden)
h[sid + ':' + k]   = hv(story[k])      for every story in rec.stories, for k in SKEYS
rev  = rec.rev || 0
sids = set of story ids in rec.stories
pid  = rec.id
```
`updated` and `id` are not in the base. Hashes are computed immediately (a later in-place edit of the record cannot change
the base).

When the base is set:
* `openProject` (3054): `setBase({...canon(r), rev: r.rev || 0})` - the copy just loaded.
* After a successful save (`idbSaveLive` 946/950): `pbase = mkBase(out)` where `out` is exactly what was written
  (merged state, new `rev`), but only if the saved project is still the open one (`p === P`).
* After any merge (`rebaseLive` 925): `setBase({...T, rev: stored.rev})` - **the stored copy, not the merged result**,
  so this tab's unsaved changes (the fields where P differs from T) stay "changed here" for the next save.
* Reset to `null`: `projectGone` (998), `deleteProject` (3067), account fallback (1123, dropped).
* A new, materialized or imported project has no matching base (`pbase.pid !== p.id`), so its first save is a plain
  create without merge.

### 4.2 `rebaseLive(stored)` (908-933): merge T into the open project P in place

Guard: return `null` unless `P` and `pbase` exist and `pbase.pid === P.id`.
`T = canon(stored)`, `O = serialize(P)`, `b = pbase`, `changed = false`, `touched = Set()`.

1. **Project fields** `name, created, originalId, hidden` (all PKEYS except `ficIds`): if unchanged here and changed there,
   `P[k] = T[k]`, `changed = true`. Each is one value: `hidden` is merged as a whole list, not item by item (two tabs
   toggling different lanes at the same time: the later save's whole list wins, see 4.5).
2. **Stories**, for every sid in `keys(O.stories)` then the new ones of `keys(T.stories)`; `known = b.sids.has(sid)`:
   * in O, not in T: if `known` -> it was **removed there**: `delete P.stories[sid]` (even if this tab edited it - removal
     wins), `changed`, `touched.add(sid)`; if not known -> it is new here: keep it.
   * in T, not in O: if not known -> **added there**: `P.stories[sid] = T.stories[sid]`, `changed`, `touched.add(sid)`;
     if known -> it was **removed here**: keep it removed (even if the other tab edited it - removal wins).
   * in both: for each SKEY `k` with `bh = b.h[sid+':'+k]`: if `hv(o[k]) === bh && hv(t[k]) !== bh` ->
     `P.stories[sid][k] = t[k]`, `changed`, `touched.add(sid)`. (If the story was not in the base, `bh` is undefined, so
     nothing is taken from T: ours wins.) Note `an`, `al` and `text` are each one value.
3. (no step for `id`; it never changes.)
4. **Fanfic order `ficIds`** (920-923): `mine = hv(O.ficIds) !== b.h['@ficIds']`.
   `first = mine ? P.ficIds : T.ficIds`, `second = mine ? T.ficIds : P.ficIds`.
   `ids = first.filter(id => P.stories[id])` followed by `second.filter(id => P.stories[id] && !first.includes(id))`;
   then every story in `P.stories` (insertion order) with `role === 'fanfic'` that is not yet in `ids` is appended.
   (`P.stories` here is already merged by step 2.) If `ids.join() !== P.ficIds.join()`: `P.ficIds = ids`, `changed`.
   So: the order of whichever side changed it (ours if both), plus any fanfics only the other side has, minus removed ones,
   plus any orphan fanfic.
5. **`updated`**: `if (String(T.updated) > String(P.updated)) P.updated = T.updated` (plain string compare of ISO times; does
   not set `changed`).
6. `stored.rev = stored.rev || 0` (mutates the argument); `setBase({...T, rev: stored.rev})`.
7. If `changed`: `pgen++` (drop); clear `ui.sel` if its story is in `touched` (`sel.t === 'c'` means the original:
   `P.originalId`; otherwise `sel.fid`); clear `ui.fic` if that story no longer exists; `rebaseUndo(T, b)` (4.4).
8. Return `{changed, touched}`. Callers re-render when `changed`.

Invariants the page must keep (and Python must not break by replacing objects):
* P is changed **in place**: the same `P` object, and every unchanged story object and every unchanged `an`/`al` object
  keeps its identity. `p === P` checks in saves in flight, and `beatDlgStale()` (2876-2882, which compares `s.an === d.an`
  identities to detect that a text was re-analysed while the beat dialog was open) depend on this. A page that replaced P
  with a fresh object on every server update would break both.
* Values taken from T are T's objects (T is a fresh copy, so no aliasing with the stored record).

### 4.3 Conflict resolution table

| Situation | Result |
|---|---|
| Field changed only here | ours (written on the next save) |
| Field changed only there | theirs (taken into P) |
| Field changed on both sides | **ours** (this tab's unsaved value is written on its next save: per-field last writer wins) |
| Story edited here, removed there | removed (removal wins) |
| Story removed here, edited there | removed (removal wins) |
| Story added here | kept; added there: taken |
| `ficIds` changed here (whether or not there too) | our order + fanfics only they have |
| `ficIds` changed only there | their order + fanfics only we have |
| `hidden` | whole-list value: one side's list wins as for any field |
| `updated` | max of the two ISO strings |
| Project deleted there | save refused with `gone`; the tab closes the project (6.3); never re-created |

### 4.4 `rebaseUndo(T, b)` (893-906): undo snapshots get the other side's changes

So that an undo takes back only this tab's own step. For every snapshot `s` in `ui.undo` (snapshots are full project copies
from `snapshot()`, 1155-1157):
1. For each PKEY except `ficIds`: if changed there (`hv(T[k]) !== b.h['@'+k]`), `s[k] = deepcopy(T[k])` (regardless of
   whether this tab also changed it).
2. Every sid in `b.sids` missing from `T.stories` (removed there): delete from `s.stories`.
3. For every story `t` in `T.stories`: if not in `b.sids` (added there) -> `s.stories[sid] = deepcopy(t)`; else if the
   snapshot has it -> for each SKEY changed there (`hv(t[k]) !== b.h[sid+':'+k]`) copy `t[k]` into it.
4. `s.ficIds = [...s.ficIds.filter(id in s.stories), ...T.ficIds.filter(id in s.stories && not already in s.ficIds)]`, then
   append every fanfic of `s.stories` still missing.
It is only called when `rebaseLive` changed something. Page only.

### 4.5 Known limits of the rules (keep, or improve deliberately)

* `hidden`, `ficIds`, `an`, `al`, `text` are whole values: two concurrent edits to different beats of the same story's `an`
  (or two lane toggles) resolve to the later save's whole value. Beat edits are protected by `beatDlgStale`.
* A key-order-only difference in `an`/`al` counts as a change (JSON text differs). Harmless.
* `rebaseUndo` copies a field changed there into snapshots even when this tab also changed it.

### 4.6 Where the merge runs in Python: options and what the page sends

**Option A (recommended): revision-checked writes; the page merges.**
The page sends no hashes, only the revision it is based on:

```
PUT /api/projects/{pid}
{ "ifRev": <pbase.rev if pbase && pbase.pid === pid, else null>, "project": serialize(P) }
```
Server, under the project's lock:
1. `cur = load(pid)`.
2. `ifRev` is not null and `cur` is missing -> **410 `gone`** (deleted elsewhere: do not bring it back).
3. `ifRev` is null and `cur` exists -> **409 `conflict`** with `current: cur` (a create collided; the page sets its base to
   `current`, which makes its whole project "ours", and resends - the same result as `idbSaveLive` writing without a merge
   when the project was not known).
4. `ifRev` is not null and `cur.rev != ifRev` -> **409 `conflict`** with `current: cur`.
5. Otherwise write `out = canon(project)` with `rev = (cur.rev if cur else 0) + 1`; reply `{rev, updated}` (and the
   stored record if canonicalisation changed anything, see I6); publish a `project` event.

Page loop (replaces `idbSaveLive`): send; on 409 run `rebaseLive(current)` (it sets `pbase` to `current`, re-render if
changed), then resend with `ifRev = current.rev`; stop after a few rounds (e.g. 5) with a save error; on 410 throw
`{code:'gone'}`; on 2xx set `pbase = mkBase({...sentProject, rev})` only if `p === P`. Equivalent to today's single
transaction (read, merge if `rev` moved, write `rev+1`, base = what was written).

**Option B: the server merges.** Page sends `{baseRev, project}`. The server must know the base of `baseRev`: keep
`mkBase`-style field fingerprints per project for recent revisions (for example the last 64, persisted, keyed by rev), and
compute fingerprints itself (never trust page hashes: JS `JSON.stringify` and Python `json.dumps` differ on numbers like
`1.0`/`1e-7` and on lone surrogates). Then `merged = merge3(base, mine=canon(project), theirs=canon(cur))` with exactly the
steps of 4.2 (1, 2, 4, 5; "P" = mine), write `merged` with `rev+1`, reply with `merged`. If the base revision is unknown
(server restarted, pruned) reply 409 with `current` so the page falls back to Option A. The page still needs `rebaseLive`
for edits made while the save was in flight and for incoming events, so Option B duplicates the merge in two languages.

Python `merge3` (Option B only) in Python terms:
```python
PK = ['name', 'created', 'originalId', 'hidden']          # PKEYS without ficIds
SK = ['role','title','author','engine','model','analyzedAt','textEdited','an','al','text']
def fp(v): return hashlib.sha1(json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode('utf-8','surrogatepass')).hexdigest()
def merge3(base, mine, theirs):       # base: {'p': {k: fp}, 's': {sid: {k: fp}}, 'sids': set}
    out = copy.deepcopy(mine)
    for k in PK:
        if fp(mine.get(k)) == base['p'][k] and fp(theirs.get(k)) != base['p'][k]: out[k] = theirs.get(k)
    for sid in list(mine['stories']) + [s for s in theirs['stories'] if s not in mine['stories']]:
        o, t, known = mine['stories'].get(sid), theirs['stories'].get(sid), sid in base['sids']
        if o and not t:
            if known: del out['stories'][sid]
            continue
        if t and not o:
            if not known: out['stories'][sid] = t
            continue
        bh = base['s'].get(sid, {})
        for k in SK:
            if k in bh and fp(o.get(k)) == bh[k] and fp(t.get(k)) != bh[k]: out['stories'][sid][k] = t.get(k)
    mine_order = fp(mine['ficIds']) != base['p']['ficIds']
    first, second = (mine['ficIds'], theirs['ficIds']) if mine_order else (theirs['ficIds'], mine['ficIds'])
    ids = [i for i in first if i in out['stories']] + [i for i in second if i in out['stories'] and i not in first]
    ids += [s['id'] for s in out['stories'].values() if s.get('role') == 'fanfic' and s['id'] not in ids]
    out['ficIds'] = ids
    if str(theirs.get('updated')) > str(mine.get('updated')): out['updated'] = theirs.get('updated')
    return out
```
(Uses `sort_keys` fingerprints, so key-order-only differences are not changes - strictly fewer false conflicts than JS.)

---------------------------------------------------------------------------------------------------------------------

## 5. Writes by Python (job results and other server-side changes)

### 5.1 `idbUpdate(pid, fn)` (955-970) -> `ProjectStore.update(pid, fn)`

In one step (Python: under the project's lock): read the record; missing -> raise `{code:'gone'}`; `p = hydrate(record)`;
`r = fn(p)` (synchronous; if it raises, nothing is written and the error propagates); `p.updated = nowIso()`;
`out = serialize(p)`; `out.rev = (record.rev || 0) + 1`; write; return `{r, out}`. The caller then announces the change
(`savedList(out)` today; Python: `project` event with the new `rev`).

### 5.2 How JS applies job results today (`withProject`, 2452-2487; queue area, storage-relevant facts)

* Project open in the tab running the queue: `syncLive()` first, then `fn(P)` on the open project, `pushUndo(was)` (so the
  job result becomes an undo step in that tab), `queueSave()` + `flushSave()`; if the save fails, the fields `fn` changed
  are put back (only those not changed again since) and the undo step is removed; the job fails with `{code:'gone'}` or
  `{code:'save_failed', message: <status text without "Save failed: ">}`.
* Project not open there: `flushSave()`, then `idbUpdate` (browser) / `loadAccount`+`fn`+`saveAccount` (account), then
  `savedList`; if the project was opened meanwhile, `syncLive()`. Errors other than `gone`/`cancelled` become
  `{code:'save_failed', message: saveErr(e)}`.

### 5.3 Python equivalent

All job results go through `ProjectStore.update(pid, fn)`; failures map to `gone` / `save_failed` with `saveErr` text. Pages
that have the project open receive the `project` event, fetch it and merge it (`syncLive` -> `rebaseLive`), which keeps their
unsaved edits, clears a selection on a changed story and updates their undo snapshots (`rebaseUndo`), so undo does not
revert the result. Behaviour change: a job result is no longer an undo step in any tab (today it is one only in the tab that
runs the queue, and only if the project is open there). See open questions.

Before a job reads a project the page must have stored its edits: `enqueue` awaits `flushSave()` (line 2367) before it adds
the job; keep that order (PUT acknowledged, then POST the job).

---------------------------------------------------------------------------------------------------------------------

## 6. Page-side behaviour to keep (save scheduling, sync, gone, list, other fics)

### 6.1 Save scheduling (1074-1138)

* `queueSave()` (1075-1082): return if no `P` or `P.sample`. `P.updated = nowIso()`; `setStatus('saving')`; restart a
  **600 ms** timer; `pendingSave = P`. Called by `mutate` (every edit, including the lane toggle, which makes no undo step),
  `undo`, new project, import, materialize-on-enqueue (2358), job results applied in-page.
* `flushSave()` (1084-1089): cancel the timer; if a project is pending, append `saveNow(p)` to `saveChain`; return
  `saveChain`. Saves therefore run **one at a time, in order**; the returned promise resolves to the last save's
  `true/false` (or `undefined` if no save ever ran).
* Flushes happen: on `visibilitychange` to hidden (3321); before opening another project (3049), creating one (2824),
  importing (3076), enqueueing a job (2367), and inside `getProject`/`withProject` (2441, 2461, 2477).
* `saveNow(p)` (1109-1130): `lastSaveErr = null`; save (browser: `idbSaveLive`, re-render if the merge changed the open
  project; memory: `setStatus('memory')`, return true); then `savedList(p)`, `setStatus('saved')`, return true. On error:
  `lastSaveErr = e`; `code === 'gone'` -> if `p === P` `projectGone(p.id)`, return false (no error status); otherwise
  `setStatus('error', saveErr(e))`, return false. A failed save is not retried by itself; the edits stay in `P` and the next
  edit or flush tries again (Python page: also retry when the event stream reconnects).
* `savedList(p)` (1133-1138): announce, then ensure `projList` has `{id, name, updated, nf: ficIds.length}` for `p` (unshift
  if missing, else update name/updated/nf), `renderProjSel()`.
* `deleteProject` drops the pending save and waits for `saveChain` before deleting (3066), so an in-flight save cannot
  re-create the project afterwards.

### 6.2 `syncLive()` (982-993)

Return if no `P` or `P.sample`. Remember `p0 = P`, `pid`. Read the stored copy (errors: return silently). Return if the read
gave no trusted copy, or the open project changed meanwhile (`P !== p0`), or `pbase` is missing or for another project.
Stored copy gone -> `projectGone(pid)`. Same `rev` as `pbase.rev` -> nothing to do. Otherwise `rebaseLive(cur)`; re-render
if changed. Callers: `externalProjectChange` (under `lockProject(pid)`, after `listProjects()`), `getProject` and
`withProject` (queue area). Python page: `GET /api/projects/{pid}`; 404/410 -> gone; compare `rev` with `pbase.rev`.

### 6.3 `projectGone(pid)` (995-1004)

Only if `P.id === pid` and not the example: cancel the save timer; drop `pendingSave` if it is this project; `pbase = null`;
forget sig/local (drop); remove from `projList`; clear `cbm:last` if it named this project; error toast
"This project was deleted in another tab."; `P = makeSample()`; clear undo, selection, lane, open beat edit; repaint picker
and page; then, if any project remains, open the first one (newest) on the next tick.

### 6.4 Opening and deleting (3048-3071)

* `openProject(id)`: `await flushSave()`; `'example'` -> `P = makeSample()`; else status `connecting` with text
  "Loading project…", load under `lockProject(id)` (so a job result cannot land between reading and opening), `P = r`,
  `setBase({...canon(r), rev: r.rev || 0})`; failure -> toast "Could not load that project.", repaint picker,
  `setStatus('saved')`, stop. Success -> `cbm:last = id`, `setStatus('saved')`. Then clear undo/selection/lane, repaint.
* `deleteProject()`: for the example, open the newest project or toast "This is the example. Create a project with New
  project."; else confirm ("Delete this project?" / "“<name>” and every text in it will be removed from <your account|this
  browser>. Save a project file first if you may want it back." / "Delete project"); cancel the project's jobs
  (`jobCmd('cancelwhere', null, {pid})`); drop the pending save, await the chain, delete (failure -> toast "Could not delete
  it."); `pbase = null`; announce `{t:'project', pid}` so other tabs close it; drop from list; toast "Project deleted.";
  open the newest remaining project or the example.

### 6.5 `otherFics()` (1054-1068) and `fetchStory` (1069-1072)

Entries `{pid, pname, sid, title, author, analysed: !!story.an}` for every story with `role === 'fanfic'` in every stored
project other than the open one (browser mode: all records, in `Object.values(stories)` order - not `ficIds` order, so
orphan fanfics are included; account mode: only projects present in `projList`). Then, if the open project is not the
example, the example's fanfics with `pid: 'example'`, `pname: 'Example project'`, `analysed: true`. Errors are swallowed.
`fetchStory(pid, sid)` returns the full story (with text, `an`, `al`) or `undefined`; for `'example'` from `makeSample()`.
`copyFromOther` (2837-2847) copies it with a new `'s'+rid()` id, `role: 'fanfic'`, `al: null` (keeping `an`, `engine`,
`model`, `analyzedAt`, `textEdited`, `title`, `author`, `text`) via `mutate`, then queues a comparison if both are analysed.

### 6.6 Start-up (3356-3376) and `cbm:last`

`start`: show the example, `initStore()`, `listProjects()`, `setStatus(P.sample ? 'sample' : 'saved')` if still
`connecting`, then open `hot.pid || cbm:last` if it is in the list, else the newest project. `cbm:last` is set on open,
create, import and materialize; cleared by `projectGone`. Keep it in the page's localStorage (it is per browser today).

---------------------------------------------------------------------------------------------------------------------

## 7. Status line (`setStatus`, 1140-1152)

`where = (P && !P.sample ? kindOf(P.id) : store.kind) === 'account' ? 'your Claude account' : 'this browser'`.

| key | text |
|---|---|
| `connecting` | "Connecting to storage…" |
| `saving` | "Saving…" |
| `saved` | "Saved to ${where}" |
| `memory` | "Not saved between visits here: use Save file to keep your work" |
| `error` | "Save failed: " + extra |
| `sample` | memory: "Example project. Saving is unavailable here; use Save file to keep work." else "Example project. Your edits become a new project saved to ${where}." |

If `extra` is given and the key is not `error`, `extra` replaces the text. `render()` (1819) shows `sample` for the example
and switches back from `sample` to `saved` (or `memory`) when a real project opens. Python version: there is no account
and no memory mode; `where` becomes a label from the server (for example "this computer"; see open questions). A new
condition exists: the Python server is not reachable -> show `error` with a message such as "the program is not running",
keep the edits in the page and retry.

`saveErr(e)` (1131): `e.code === 'quota_exceeded' || e.name === 'QuotaExceededError'` -> "Storage is full. Delete old
projects or save a project file."; else `e.message || e.code || 'unknown error'`. Python must map `OSError` ENOSPC/EDQUOT
to code `quota_exceeded`, and other I/O errors to a message.

---------------------------------------------------------------------------------------------------------------------

## 8. Helper behaviour this area depends on

* `nowIso()` (468) = `new Date().toISOString()`: `YYYY-MM-DDTHH:MM:SS.sssZ` (UTC, milliseconds, `Z`). `updated`,
  `created`, `analyzedAt`, `textEdited` are compared as **strings** (list sort, `rebaseLive` step 5, job `finished`
  comparisons elsewhere). Python must produce exactly this format:
  `dt.strftime('%Y-%m-%dT%H:%M:%S.') + f'{dt.microsecond // 1000:03d}Z'` with `dt = datetime.now(timezone.utc)`.
  (`isoformat()` gives `+00:00` and microseconds and breaks string ordering against page-made times.)
* `rid()` (464) = `Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-4)`: up to 7 random base-36
  chars + the last 4 base-36 chars of the ms clock; lowercase `[0-9a-z]`. Ids: project `'p'+rid()`, story `'s'+rid()`,
  job `'j'+rid()`, beat `'e'+rid().slice(0,6)`.
* `hashStr(s)` (471): 32-bit FNV-1a over UTF-16 code units: `h = 2166136261; for each unit: h ^= unit; h = imul(h,
  16777619)`; result `(h >>> 0).toString(36) + ':' + s.length` (length in UTF-16 units). Only the page needs it for merges
  under Option A. Python port if ever needed: iterate `s.encode('utf-16-le','surrogatepass')` as 16-bit units, multiply
  mod 2**32, base-36 lowercase.
* `JSON.stringify` vs Python `json.dumps`: only matters if a hash crosses the language boundary (avoid it). Differences:
  floats (`1.0` -> JS `1`, Python `1.0`; `1e-7` -> JS `1e-7`, Python `1e-07`), `NaN`/`Infinity` (JS `null`, Python
  invalid `NaN` unless `allow_nan=False`), lone surrogates (JS escapes `\udXXX`; Python with `ensure_ascii=False` emits a raw
  surrogate that cannot be encoded as UTF-8).
* `withTimeout(p, ms)` (475): resolves `null` on rejection or timeout (used by `initStore`; drop).

---------------------------------------------------------------------------------------------------------------------

## 9. Browser-only mechanisms and their Python equivalents

| Browser mechanism | Behaviour it provides | Python equivalent |
|---|---|---|
| IndexedDB `readwrite` transaction in `idbSaveLive`/`idbUpdate` | read-merge-write of one project is atomic against other tabs | per-project lock in the server; `PUT` with `ifRev` (CAS) |
| `rev` counter in the record | tells a tab that someone else wrote since its base | same `rev` in the file; +1 per write, including job writes |
| BroadcastChannel `{t:'project', pid}` (`savedList`, `deleteProject`) | other tabs refresh the project list and merge the open project; a deleted project closes elsewhere | server event stream (SSE or WebSocket) event `project {pid, rev, name, updated, nf}` or `{pid, deleted: true}`, sent after the write is durable, to every page (including the writer's other tabs) |
| `readLive` retries, `store.wn`, `store.sig`, `saveAcct` re-save loop | account storage has no transactions or revisions | not needed: reads of an atomically replaced file are consistent |
| `store.local` / `cbm:local` fallback | keep a project the account refused in the browser | not needed |
| `projectGone` on `gone` | a deleted project is never saved back | 410 from `PUT`; `deleted` event; page runs `projectGone` |
| `lockProject` (2444-2451, page) | one change to a project at a time within a tab | keep in page; the server lock covers cross-tab and job writes |
| IndexedDB `jobs` store, `navigator.locks` leadership | jobs survive reloads; one tab runs the queue | server runs and persists the queue (queue area) |
| `visibilitychange` flush | edits are not lost when a tab is hidden/closed | keep (page); optionally also `navigator.sendBeacon`/`fetch(..., {keepalive:true})` on `pagehide` |

---------------------------------------------------------------------------------------------------------------------

## 10. Python store: suggested shape

```
ProjectStore(root)                       # root = data dir, e.g. <app dir>/data or $CBM_DATA_DIR; projects/ inside
  list() -> [ {id, name, updated, nf} ]  # newest first; read metadata cheaply (cache by mtime: texts can be MBs)
  get(pid) -> record | None              # canon(record) + rev
  put(pid, project, if_rev) -> record    # CAS (4.6 Option A); raises Conflict(current), Gone
  update(pid, fn) -> (r, record)         # 5.1
  delete(pid) -> bool                    # also tell the queue to cancel the project's jobs
  other_fics(exclude_pid) -> [ {pid, pname, sid, title, author, analysed} ]
  get_story(pid, sid) -> story | None
  import_file(data) -> record            # 3.2
  export_file(pid) -> (filename, text)   # 3.1
```
Every mutating call: take the per-project lock, write `<root>/projects/<safe(pid)>.json` via temp file + fsync +
`os.replace` (+ fsync of the directory on POSIX), then publish the event. Never let a reader see a half-written file.
`pid` `'example'` is reserved and never stored.

---------------------------------------------------------------------------------------------------------------------

## 11. Page needs (data and API calls the display code in this area needs from Python)

1. `GET /api/projects` -> `[{id, name, updated, nf}]` newest first (project picker, start-up choice, "open the next one"
   after a delete).
2. `GET /api/projects/{pid}` -> the stored record **with `rev`** (open, `syncLive`, conflict merge); 404 when it does not
   exist (page treats as gone).
3. `PUT /api/projects/{pid}` with `{ifRev, project: serialize(P)}` -> `{rev, updated}` (plus the stored record if the
   server changed anything); 409 `{error:{code:'conflict'}, current: record}`; 410 `{error:{code:'gone'}}`;
   413 `too_large`; 507 `quota_exceeded`; 400 invalid. The request body limit must fit whole projects (the current Node
   server caps bodies at 8 MB, `BODY_LIMIT` line 29 of server.mjs; projects with several novel-length texts exceed that).
4. `DELETE /api/projects/{pid}` (also cancels that project's jobs server-side).
5. Event stream (e.g. `GET /api/events`, SSE) with `project` events `{pid, rev, name, updated, nf}` / `{pid, deleted:true}`
   for every write (page saves, job results, imports, deletes). The page runs `externalProjectChange(pid)`: refresh list,
   then `syncLive` if open. The page should skip a sync when `rev === pbase.rev`.
6. `GET /api/fanfics?exclude={pid}` -> `otherFics` entries for stored projects (the example's fanfics are appended by the
   side that owns the example data).
7. `GET /api/projects/{pid}/stories/{sid}` -> the full story (for "Add from another project").
8. `POST /api/import` with the file's JSON -> the stored record (new id if needed, name suffix " (imported)") or 400 with
   the two messages of 3.2.
9. `GET /api/projects/{pid}/export` -> the project file (3.1) with `Content-Disposition` filename `slug(name).json`; the
   page flushes its save first. Exporting the example needs either the example data in Python or a `POST` of the page's
   project.
10. A storage label for the status line (e.g. in `/api/config`: `{storage: {label: 'this computer', path}}`).
11. Error objects in the existing shape `{error: {code, message}}` so `saveErr` and `withProject` keep working.

---------------------------------------------------------------------------------------------------------------------

## 12. Invariants (must hold in the port)

* I1. `rev` is an integer; missing means 0; the first write gives 1; every write (page save, job result, import) adds
  exactly 1. Comparisons use `(rev || 0)`.
* I2. A save based on a revision is never applied over a newer revision without a merge (no lost update).
* I3. A save based on a project that was deleted never re-creates it (`gone`).
* I4. Writes to one project are serialised; each is atomic and durable before its event is sent.
* I5. After a successful save the tab's base is exactly what was written (merged state, new `rev`); after a merge without a
  write, the base is the stored copy (not the merged result).
* I6. The server stores exactly `canon(project)` and returns exactly what it stored; if its canonical form would differ from
  the page's `serialize(P)`, it must return the stored record so the page bases on it (otherwise the page believes it is in
  sync at that `rev` while the stored copy differs).
* I7. `updated` is always a `toISOString()`-format string; job writes set it to now; merges keep the later one.
* I8. The open project object, its unchanged stories and unchanged `an`/`al` objects keep their identity across merges.
* I9. Saves within a tab run one at a time, in order; at most one pending (debounced) save.
* I10. `'example'` is never stored; the example becomes a real project only through `materialize` (new id `'p'+rid()`,
  `created = now`) on its first edit or first queued job.

---------------------------------------------------------------------------------------------------------------------

## 13. Port risks

* R1. Timestamp format: Python `isoformat()` instead of `toISOString()` format breaks string comparisons and sorting.
* R2. Replacing `P` (or `an` objects) wholesale on each server update breaks `beatDlgStale` and `p === P` save logic.
* R3. Project ids are file names: imported files may carry any `id` (`../x`, `CON`, mixed case on case-insensitive disks,
  very long). Validate (e.g. `^[A-Za-z0-9_-]{1,64}$`) and reassign otherwise, or map ids to safe names; never build a path
  from an unchecked id.
* R4. Non-atomic writes corrupt projects on crash; partial reads during writes.
* R5. Last-writer-wins `PUT` without `ifRev` silently loses another tab's (or a job's) changes.
* R6. Re-creating a deleted project from a late save or a late job result.
* R7. Request body limit too small for big projects (8 MB in the Node server).
* R8. JSON output: `NaN`/`Infinity` must become `null`; lone surrogates in pasted text must be escaped, not crash the write;
  keep `ensure_ascii=False` and indent 1 for exports.
* R9. Import checks must test storage, not only the page's list, before keeping an imported id.
* R10. `hydrate` semantics: filter `ficIds` to existing stories, default `hidden`, `text`, `author`; keep orphan fanfics
  (they are re-added to `ficIds` by the merge); do not reorder stories (insertion order is display order for `otherFics`
  and for appended orphans).
* R11. `storyBody` `||` defaults (e.g. `engine: ''` becomes `null`) - easy to port as "missing only".
* R12. Job results lose their undo step (behaviour change, see open questions).
* R13. `enqueue` must store the page's edits before the job reads the project (flush, then POST the job).
* R14. Project list sorting and `nf` (unfiltered `ficIds` length).
* R15. The event must be sent after the write; a page that syncs on an event must not race its own in-flight save (keep
  `lockProject` + the `rev` check, and let the 409 path handle overlaps).

---------------------------------------------------------------------------------------------------------------------

## 13a. Tests the port should have (storage)

* `nowIso()` output matches `^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$`.
* `canon` parity: a set of records (missing `hidden`, `ficIds` with unknown ids, stories without `text`/`author`, `engine: ''`,
  extra keys, a `rev`) gives the same JSON from JS `serialize(hydrate(x))` and Python `canon(x)`.
* Export byte layout equals JS `JSON.stringify(obj, null, 1)` for a record with non-ASCII text and nested `an`/`al`.
* `put`: first write gives `rev` 1; matching `ifRev` writes `rev+1`; stale `ifRev` -> 409 with the current record; `ifRev`
  for a missing project -> 410 and no file created; `ifRev: null` for an existing id -> 409.
* `update(pid, fn)`: `fn` raising leaves the file unchanged; success sets `updated` and `rev+1`; missing -> `gone`.
* Two simulated tabs (page JS or a Python harness of section 4.2): every row of table 4.3.
* Import: bad JSON, wrong `format`, missing `stories`/`originalId`; id `example`, existing id, unsafe id -> new id and
  " (imported)"; fresh safe id kept.
* Delete during an in-flight save: the project stays deleted.
* Kill the process mid-write (or inject an exception between temp write and replace): the old file stays intact.

## 14. Open questions for the architect

1. Merge location: Option A (CAS, page merges; recommended) or Option B (server merges with stored base fingerprints)?
2. Should job results stay undoable in a tab (today only in the queue-running tab with the project open)? If yes, the server
   event could carry `{jobId, fields}` and the page could push an undo step built from its pre-merge snapshot.
3. Data directory location and name (next to `.env`, a user data dir, or `$CBM_DATA_DIR`); file layout (one JSON per project,
   plus a metadata cache for fast listing?).
4. Migration: the new page is served from the same origin (`http://localhost:8787`), so it can read the old IndexedDB
   `canon-beat-mapper` (`projects`, `jobs`) once and offer to copy those projects into Python. Wanted? (Projects kept in a
   claude.ai account can only come across as project files.)
5. Status line wording without "this browser"/"your Claude account" (e.g. "Saved to this computer").
6. Keep `cbm:last` per browser (localStorage) or store the last opened project on the server?
7. Who owns the example project data (`makeSample`): the page (display only) or Python (needed for exporting the example
   and for `otherFics`/`fetchStory` of example fanfics)?
8. Tombstones for deleted project ids (refuse any later create with that id), or rely on `ifRev` as today?
9. Should saves be retried automatically when the server comes back (today a failed save waits for the next edit/flush)?
