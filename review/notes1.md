
## fix:merge (6)
Verdict: in browser storage (IndexedDB) the fix holds except for deletions (finding 4). In account mode (window.claude) it does not hold: findings 1 to 3 show the original data loss still happens there, and finding 3 is a new problem added by the fix.

Why it holds in browser storage:
- idbSaveLive does the get, rebaseLive, serialize and put inside one readwrite transaction, and rev is incremented atomically (idbUpdate does the same).
- syncLive's readonly get is queued behind any readwrite transaction already running. Either it runs before the save, its continuation sees the same rev and returns, or it runs after setBase(out). So a save in progress cannot race a merge.
- serialize(P) and canon(stored) produce matching hashes. storyBody normalises author, model, analyzedAt, textEdited, an, al and text. hydrate's JSON round trip and hv's JSON.stringify treat undefined and NaN the same way on both sides. Key order survives structured clone. The sample project's engine 'sample' and missing model are handled.
- Added and removed stories are handled correctly on both sides through pbase.sids, including after an undo.
- ficIds: there is no duplicate path, deleted ids are filtered out, and orphan fanfics are put back.
- ui.fic and ui.sel are cleared when their story changes.
- undo editing P in place keeps the object identity a save in progress depends on.
- openProject loads under the project's lock. A materialised example or an imported project gets a fresh id, so pbase.pid does not match and there is no false merge.
- No role or originalId change exists anywhere in the UI.

Small windows I did not report:
- setBase(out) in tx.oncomplete hashes an/al objects shared with P. A beat edit made during the IndexedDB commit, followed by another tab's write before the next save, would revert that edit (milliseconds of exposure).
- A user edit during openProject's load leaves a pending save of the old P. That save fails the p === P check, skips the merge and overwrites the old project wholesale.
- Conflicts are decided per field. A beat edit in tab B inside the 600 ms debounce wins over the leader's an/al result for the same story, while analyzedAt, engine and model come from the leader.
- A tab still running a cached older build (no rev) writes without bumping rev, and newer tabs do not notice.
- In account mode, saves never merge at save time, so a second device (which gets no broadcast) still overwrites at document level; for example p_ drops a fanfic added elsewhere.

Cost: setBase hashes every field, all texts included, on every save. In node that is about 40 ms per 11 MB of text. A rebase adds a JSON round trip and two more hashing passes, about 120 ms. Acceptable; not a bug.

Tests: everything was run against my own server on port 9200, which I stopped afterwards; nothing in the repository was changed. The test scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf/fix1-merge/ : t_del.js, t_beat.js, t_acct.js, t_acct_del.js, t_acct_stale.js, t_undo.js (shared helpers in common.js). The account-mode tests use a window.claude db mock of my own, shared through exposeBinding, with configurable write and read delays. How likely findings 1 to 3 are in real use depends on real network timing. No memory notes were used.

## fix:leader (5)
Verdict: where Web Locks is available (http://localhost and file://; I checked that both have locks in Chromium), Fix 2 holds for the bug it targets. A tab taking over no longer writes its stale job list back. Three ways around it remain: an origin without locks (finding 3), the short hand-off window where commands are dropped (finding 4), and resuming before the server config has loaded (finding 2). The fix also adds a new follower re-render regression (finding 1).

Checked and sound:
- lead() reads all jobs from IndexedDB before it sets Q.leader. Followers only ever write brand-new jobs (enqueue) and touch() returns early in followers, so after a hand-off no follower overwrites an existing job.
- Q.unsaved timing: the put is created right after Q.unsaved.add, and IndexedDB orders it before any later getAll. A getAll issued earlier misses the job, but the filter that builds `mine` catches it. reloadJobs in a follower keeps unsaved jobs, and reloads that land during lead() only replace the list with one that is no staler. No duplicates.
- saveTimers: the final touch(j,true) clears any pending timer. No progress callback fires after serverLLM settles, a running job cannot be removed or cleared, and a tab never stops leading, so no timer can bring a deleted job back.
- Checkpoints: ctx.save is awaited before each next model call and broadcast; I saw the character count advance in the follower. A resumed job restarts at the right part when SRV.cfg is loaded (t2.js with no delay passed). For a job that is 'done' in the old leader but whose final write was lost, the new leader re-runs it from the last saved checkpoint or phase: wasted work, no data loss. Compare jobs stay blocked behind the re-run original. The window is a few ms after the result is stored.
- Jobs removed or cleared just before a hand-off can only come back as finished jobs, which is harmless.
- Minor and not reported: an in-flight getAll in the leader's reloadJobs can put a just-removed finished job back into the leader's memory, display only. A pause sent during the hand-off gap shows as paused in followers while the new leader keeps running jobs.

Test scripts and logs are in /tmp/claude-0/s/774633803909/scratchpad/wf/fix2-handoff/ (t1.js follower re-render, t2.js resume with probe delay as an argument, t3.js/t3d.js insecure origin, t4.js/t4b.js hand-off gap). The servers I started on 9210/9211/9212 are stopped.

Heads-up: while I was reviewing, the working tree became clean, and git log now shows commit c5f2bbf on claude/ollama-queue-zoom, up to date with origin. I did not make that commit or edit any project file. The line numbers above match the committed index.html. No memory notes existed for this account.

## fix:savefirst (5)
Bottom line: fix 3 holds in browser mode. I could not get a job marked done (or moved to phase 'align') with its result unsaved through the open path or the closed path. It does not fully hold in account mode (claude.ai): another tab's save can still wipe a result after it is stored (finding 1).

What I checked and found sound:
- **flushSave's return value.** In withProject, queueSave() always runs right before it with P open and not a sample, so a save is always pending. flushSave then returns that exact saveNow(P) result, so an empty chain or an earlier failed save cannot leak in. saveNow never rejects, so the chain cannot break.
- **saveNow(P) writes the object fn changed.** P is only replaced after openProject, newproject, import or delete, and each of those awaits the chain first. undo() patches P in place.
- **rebaseLive keeps the result.** The result fields differ from pbase, so they are kept. A result is dropped only when another tab deleted the story, which is correct.
- **fn throwing inside idbUpdate.** The transaction aborts, rev does not change, and 'gone' reaches the job (tested: T2). A failing put gives save_failed with stored rev unchanged (T3). An open-path save failure gives save_failed and the stored record is unchanged (T1).
- **getProject's unlocked syncLive in browser mode** cannot revert another job's result, because the rev check runs before the other save's oncomplete.
- **Retry after save_failed** reuses ctx.cp for multi-part extracts and windowed compares, so it makes no duplicate calls there. Single-request texts call the model again, by design.
- **No deadlock** between lockProject and saveChain.

Main problem found: in account mode, saveNow and saveAccount write whole documents with no read-merge. I tested this with a fake window.claude, so real claude.ai storage may behave differently, but the code path is clear.

Other, smaller results:
- The existing account-to-browser fallback now makes jobs for closed account projects fail as 'removed'.
- An account-mode save_failed can leave part of the result stored.
- An open-path save_failed leaves the result in memory, to be saved later by an unrelated save.
- pushUndo before fn leaves an undo step that does nothing.

Pre-existing, not reported as findings:
- Deleting a project in the moment between a job's model reply and its save can bring the project back. It did the same before the fix, through openProject's flushSave.
- If a save to account storage hangs, the job hangs with it. Fix 3 adds the save to what the job waits on, but other paths already waited on it.

Tests and fakes are in /tmp/claude-0/s/774633803909/scratchpad/wf/fix3-save/ (t1.js–t4.js, fakeclaude.js). I used ports 9220-9222 only, and the servers are stopped.

## fix:order (2)
Verdict: fix 4 holds. I found no way for the original bug to come back and no new bug caused by the fix. Neither finding above comes from fix 4. They are the nearest real problems on paths the task asked me to probe, and both are labelled as such.

What I checked:
- I copied UNFIN through setOrder, addJob and jobCmd from index.html verbatim into a Node module (/tmp/claude-0/s/774633803909/scratchpad/wf/fix4-order/q.js, built by sim.js). /tmp/claude-0/s/774633803909/scratchpad/wf/fix4-order/fuzz.js then ran 20,000 random cases. They used equal keys, keys 1 apart, fractional 0.25-step keys like those left by the old code, old small keys, and every status, with up/down, retry, status changes and the compare insertion from line 2377. Invariants checked: up/down exchanges exactly the two jobs and leaves every other live job, running ones included, in place; every job whose key changed was touched; inserted compare jobs sit right after the original's job; Q.jobs stays sorted; and there is never a deadlock (some queued job is unblocked whenever nothing is running). No violations.
- Keys colliding with jobs created later: keys are whole numbers near 1.8e15, below 2^53, so +1 is exact and jobCmp's subtraction is exact. setOrder only moves a key up by about the number of jobs inserted ahead of it. A job created t ms later gets a key about t*1000 higher, so a collision needs over 1000 bumps per millisecond of age. That cannot happen in practice, and even then ties fall back to id order.
- No deadlock in blockedBy: jobCmp is a strict total order for numeric keys (ties broken by unique id), and pump never checks whether a running job is blocked, so blocking can never form a loop. I found no path that makes ord NaN or undefined, which is the only thing that would break that order.
- Failed and cancelled jobs are not live, so they never block. A waiting job blocks only until it gives up after 3 attempts.
- A retried job keeps its old key, so it goes back to its original place, usually ahead of everything queued. The panel shows it there. If it ties another key, id breaks the tie. The running rule stops it overlapping a running job on the same text. I see this as a design choice, not a bug.
- Up/down with running jobs between the two: covered by the fuzz. The running rule handles a job moved above a running job on the same text.
- Followers sort the same way (same jobCmp, same keys from IndexedDB). A stale follower view can only change, briefly, which neighbour a forwarded up/down click swaps with, because the leader uses its own list. The only other place that compares ord directly is the 'after N other jobs' count in the toast (line 2250), which is display only.

Smaller things not reported as findings:
- There is a window of a few milliseconds, between `await saveJob(j)` setting phase 'align' (line 2367) and the inserted compare jobs' saves committing. If the leader tab closes inside it, those compare jobs are lost, and the resumed original job returns without adding them again. The fanfics then show the stale warning. This predates fix 4.
- With conc ≥ 2, a compare job queued before an analysis of the original can run at the same time as it. That ends with a stale comparison and a note rather than an automatic re-compare. By design, and not changed by the fix.

I started no servers. Scratch files are in /tmp/claude-0/s/774633803909/scratchpad/wf/fix4-order/. Nothing from memory was used, and I have nothing new to save.

## fix:stream (1)
Verdict: Fix 5 holds for every case the page can produce, and it adds no new bug. Scratch files are in /tmp/claude-0/s/774633803909/scratchpad/wf/fix5/. I started my own servers on ports 9240-9242 and stopped them all; nothing in the repo was changed.

1. Does res 'close' fire for a socket that closed before the listener was attached? No, the listener is simply never called. Tested on Node 22.23.5, stock 22 and 24.22.3 (exp1.mjs) with FIN, destroy() and RST, inserting a 100 ms macrotask between reading the body and attaching the listener. In every case the late listener never fired, and at check time req.socket.destroyed and res.destroyed were both true (Node sets res.destroyed/_closed in emitCloseNT before emitting). So the added check catches exactly the case the late listener misses. When the socket is destroyed but its 'close' event has not fired yet, both the check and the later listener fire. Calling abort() twice is harmless.

2. Is req.socket ever null? No. Server IncomingMessage.socket is never cleared, even after close. It is still readable in the tests.

3. Can a kept-alive socket be reused? The socket is per connection and only one response is attached at a time, so the check cannot see a socket from another request. writeHead, flushHeaders and setNoDelay on a dead socket do not throw. After the early abort, acquire() rejects with 'cancelled', send() does nothing and end() is safe.

4. Fix working end to end: I ran a copy of server.mjs with a 300 ms delay inserted after readJson and a client that disconnects at 100 ms. Without the fix line the stub Ollama ran the whole generation. With it, no upstream call was made.

5. Was the original window reachable in the unmodified server? In practice, no. Between the body's 'end' and openStream there are only nextTicks and microtasks, and a socket's 'close' always comes from a later uv_close callback. A stress run of 45 early disconnects against the real server (FIN in the same write, destroy() or RST at 0/1/3 ms) gave 37 upstream starts, all ABORTED, and 0 that ran to completion. The fix is still right as a guard in case an await is ever added before openStream.

6. Rest of the /api/llm lifecycle, all fine on disconnect:
- A request waiting in the semaphore is removed from the queue (tested; the next request's 'ahead' count is correct).
- Ollama: the fetch, the error-body read, the 429/503 retry sleep and the body stream are all tied to ctrl, and the stub logged ABORTED.
- runOllama adds its abort listener without checking signal.aborted first, but the signal cannot be aborted between the semaphore granting the slot and that line (microtasks only), so this is not reachable.
- Claude API, SDK 1.18.0: the retry sleep wakes on abort and makeRequest checks the signal. Tested with a 529 plus retry-after 20: when the client left during the wait, no retry call followed and the slot was free at once. Aborting mid-stream also aborted upstream.
- retryNotice does not report a retry after an abort.
- release() and out.end() are always reached through the finally blocks.
- Node's requestTimeout and headersTimeout do not apply once the request has been fully received, so long streams are not cut off.
- Page side: cancel aborts the fetch through Q.running, and reload, tab close and leader hand-off close the connection.

The only gap left is HTTP pipelining on Node 20/22 (the finding above), which browsers never use.

Minor, not reported as a finding: if a client disconnects while still uploading the body, readBody rejects with ECONNRESET 'aborted'. onRequest then prints the full 'Error: aborted' stack with console.error as if it were an internal error. No slot is held and no model call is made.

Memory: nothing was used from memory, and there is nothing new worth saving.

## find:queue (6)
Read all of the queue code in index.html: Q state, jobCmp, blockedBy, setOrder, addJob dedup, enqueue (leader and follower paths, Q.unsaved), pump (concurrency, waking for waiting jobs, the claude 'checking' gate), jobCtx, runJob (retry rules, cancel, finished), getProject, lockProject, withProject (open and not-open, browser and account), jobAnalyse (phases, compare jobs added after the original, stale marks), alignJob (analyzedAt signatures), every jobCmd op, reloadJobs, initQueue and lead(), BroadcastChannel handlers, queue display (jobDyn, jobRow, renderJobsUi, updJobDyn, storyJobText), the callers (submitStory, copyFromOther, runFromDlg, removefic, deleteProject, queueall/realignall), and the checkpoint handling in llmExtract and llmAlign.

These look sound:
- pump marks a job running synchronously, so it cannot double-start one.
- blockedBy orders jobs totally, so it cannot deadlock.
- Moving jobs up or down keeps the order keys increasing.
- Compare jobs added after the original's analysis get distinct keys.
- The 'live job for the original' checks behave right with 2-3 jobs at once.
- Checkpoint keys include the text hash, so an edited text restarts.
- The phase switches to 'align' cleanly.
- The guards on cancel, retry and 'now' cover a follower whose view is out of date.
- lead() keeps jobs a follower is still saving.
- withProject serialises per project with openProject and merges from other tabs.
- withTimeout turns an IndexedDB open failure into an in-memory queue; nothing gets stuck.
- Web Locks and IndexedDB both work on file:// in Chromium (probed), so file:// tabs do not each become a leader.

Confirmed in Chromium against my own mock servers on ports 9300/9301/9302 (all stopped afterwards):
- false 'edited after analysis' warning after Retry
- a beat-dialog save landing on the wrong beat after a re-analysis
- the stale 'Last comparison failed' line

Scripts: /tmp/claude-0/s/774633803909/scratchpad/wf/queue-review/r1.js, /tmp/claude-0/s/774633803909/scratchpad/wf/queue-review/r2.js, /tmp/claude-0/s/774633803909/scratchpad/wf/queue-review/r3.js, /tmp/claude-0/s/774633803909/scratchpad/wf/queue-review/r4.js.

Minor races left out as too narrow:
- A command sent while a new leader is still running lead() is dropped.
- A remove from a follower with an out-of-date view can drop a just-retried queued job.
- A 'quick' job can land inside the deleteProject window and save the deleted project back.

Out of my area, noted only: main's idbOpen sets no onversionchange handler. An old-version tab left open blocks the v2 upgrade, so the new page falls back to memory storage after 5 s.

Note: the working tree is clean; the change is committed as c5f2bbf on claude/ollama-queue-zoom and was reviewed against main. No memory was used.

## find:llm (7)
I read all of the model client code in index.html. That covered engLimits, SCH, parseLoose, serverLLM, llmJSON, extractPrompt, cleanAn, splitText, llmExtract including consolidation, evListLine/listing/alignPrompt, llmAlign windowing and cleanAl. I also read the job context that calls them (jobCtx, runJob, jobAnalyse, alignJob) and the server's NDJSON and Ollama/Anthropic handling for the message shapes.

These parts held up:
- **serverLLM:** abort mapping to 'cancelled' (fetch and reader), the reader buffering and split lines, queued/start/progress/retry/ping/done/error handling, and 'The reply ended early' when no done line arrives. Error JSON from a non-200 response is read correctly.
- **llmJSON:** one retry on invalid_json and a cancel check before each attempt.
- **parseLoose:** handles think tags and fences. Its fence-first order could only break JSON whose own strings contain triple backticks, which is unlikely.
- **SCH:** valid for Claude structured outputs (objects have additionalProperties:false; no numeric or length constraints) and for Ollama's format option.
- **Window construction:** base is an upper bound for the beats-only prompts, each window holds at least one event, and window ids are offset correctly. Omitted beats are recomputed from beats used across all windows.
- **Checkpoint resume:** off is advanced before the skip, and the extract key covers the text, lim.part and deep. ctx.cp and j.cp hand-off is correct.
- **cleanAn and cleanAl:** id remapping, position clamping into the part's range, weightOf for major/minor/detail, rel and sim normalisation, first-wins de-duplication of fic beats, and the claude.ai path are unchanged in behaviour from main.

One test run: with my own ports (9310-9312) I confirmed the page-load race (num_ctx 4096, slow Claude API endpoint; the resumed job used the default 16384 limits and dropped its part checkpoint). With a fast mock Claude API the probe won and the job resumed at part 2 of 4 as intended. The test script is /tmp/claude-0/s/774633803909/scratchpad/wf/model-client/race.js; every process I started has been stopped. The Ollama truncation behaviour in the first finding comes from Ollama's runner, which truncates over-long prompts from the front, and from server.mjs's own warning text; I did not run a real Ollama. Nothing in memory bore on this task.

## find:zoom (6)
The branch is already committed: HEAD c5f2bbf on claude/ollama-queue-zoom and the working tree is clean, so I reviewed git diff main..HEAD. I read every part of the area: mapSVG, tierOf/thrOf/ficShown, selTier/revealSel, pickDefault, drawMap/updHeads/updZoomUi, zoomTo/zoomStep, the wheel/pinch/drag/key handlers, the ResizeObserver, exportSvg/svgToPng/buildHtml, and the CSS. Then I ran Playwright against my own server on port 9320 using the built-in example project. Scripts and screenshots are in /tmp/claude-0/s/774633803909/scratchpad/wf/zoom-review/. I stopped the server afterwards.

Checked and found sound:
- ficShown and selTier agree, including stale alignments and fanfic beats matched to a hidden canon beat.
- revealSel chooses zoom 1 for minor beats and 2 for details, and finds the shown node.
- The hidden counts are right: 8 at 100% is 5 canon details plus 3 fanfic beats.
- The exported SVG parses as XML at 50%, 100% and 300%, with the right tick count and legend text.
- svgToPng sizes work in Chromium at every zoom, up to 16000x808 at 1200%.
- The zoom anchor arithmetic is correct.
- Pinch through real CDP touch events works with touch-action pan-x pan-y, with no pointercancel, symmetric or asymmetric.
- Mouse drag does not select text, and the click after a drag is suppressed.
- Dragging a classic (non-overlay) scrollbar does not leave the drag state set.
- The sticky lane panel, label rows and three-row layout render correctly at 1280 and 390 px.
- Enter/Space on a station keeps focus after the redraw.
- Ticks resolve correctly in tipFor and the click handler.
- The ResizeObserver does not loop.

Pre-existing and not reported: the map SVG has role=img, which hides the station buttons from assistive technology; redraws from render() also drop focus; the 4 px resize threshold.

Nothing in memory bore on this task.

## find:server (7)
I read all of server.mjs, test/server.test.mjs and both mocks, checked the relevant parts of @anthropic-ai/sdk 1.18 (middleware context, retry loop, error classes, SSE error events, stop_details in the beta stream, fallback semantics) and the page code that calls the server. I ran mocks and the server on my ports 9330-9332 only; scratch files are in /tmp/claude-0/s/774633803909/scratchpad/wf/server-review/. I stopped everything I started.

Checked and sound:
- Guards: the Host check (DNS rebinding, *.localhost, IPv6 brackets, ALLOWED_HOSTS parsing), X-CBM plus refusing OPTIONS, the Origin and Sec-Fetch-Site checks, and serving only / and /index.html.
- Requests: URL parsing of odd request targets, and the 8 MB limit both with Content-Length and chunked.
- .env handling: parseEnv/formatEnvValue round trip, keeping comments, export prefixes, duplicate keys and CRLF; atomic writes (temp file + rename, mode 0600) one at a time; starting a new file from .env.example; reload by stat signature; shell overrides.
- Probes: fingerprint-based reprobe with generation counters and since-reuse (no double probes, no lost results except under concurrent probe=1 calls, which only matters cosmetically).
- Semaphores: FIFO order, abort while queued, the 'ahead' counts when the limit changes, release-once.
- NDJSON stream: close leads to abort, pings, retry notices only before output.
- Retry middleware: AsyncLocalStorage context and the SDK retry policy line up.
- Fallback: mid-stream text is a continuation per the API docs, so joining the text blocks is correct.
- Error mapping order and redaction (redaction can miss keys that contain JSON-escaped characters, but KEY_RE makes that unrealistic).
- Ollama: idle and abort handling, think tags, done_reason length and the full-context warning, the keep_alive number/string split, error lines mid-stream.
- Shutdown: sockets are closed synchronously before the aborted handlers write, so pages see a dropped connection (transient) rather than 'cancelled'.

Tests: apart from the /api/test model-list masking reported above, the assertions check what they claim. One caveat: the 'never the key' checks for the plain test key would pass even if a payload included the key, because redact() rewrites every response. The settings test with a key containing a quote is a real check.

Nothing here came from memory (the memory index was empty).

## find:ui (10)
I reviewed index.html at the branch tip, commit c5f2bbf. The working tree is clean, so I compared against main. Areas read: ENG/engState/engUsable/defEng/defModel/srvDefModel/engDesc/modelList, probeServer and the 60 s refresh in start(), fillEngSel/fillModelSel/engNoteText/updEngineUi, openStoryDlg/submitStory/copyFromOther, openRunDlg/updRunUi/runFromDlg, openEngDlg/renderEngBody/updEngLists/updEngStatus/engChanges/saveEngines/testEngine, the Sources tab and click handlers (analyse, runopts, realign, realignall, queueall), plainDownload/saveFile/showOut, and fitName with its ResizeObserver. I also read the server's handleConfig, probe, refreshConfig and handleTest to see what the page receives.

I confirmed findings 1 to 7 in Chromium on my own ports (server 9340, mock Ollama 9341, mock Anthropic 9342). All three processes are stopped and the repository is unchanged. Scripts are in /tmp/claude-0/s/774633803909/scratchpad/wf/engine-dialogs/ (t1.js through t4.js).

Checked and sound:
- Selecting a disabled engine is impossible.
- submitStory and runFromDlg only remember non-quick engines, and they store '' for the default model.
- enqueue guards against claude being unavailable and against a missing server.
- probeServer returns false without fetching on claude.ai and on file://. On those, the Engines dialog shows setup text, and the 'Check again' button appears only outside claude.ai.
- Server engines are shown disabled ('needs the local server'), not hidden. That matches the README table, so I don't count it as a bug.
- saveFile falls back to showOut on claude.ai and downloads directly elsewhere.
- The fitName ResizeObserver only refits when the width changes, so it does not loop.
- The queueall/realignall filters and the sample-project materialization are fine.

Minor items not listed as findings:
- The 60 s refresh interval is only started when the startup probe succeeds. A later success through 'Check again' or Engines starts no interval and does not call updEngineUi. That startup probe failing is unlikely, since the page is served by the same server.
- The PNG object URL in showOut is never revoked. This already exists in main.
- Enter in the add-story dialog's title closing the dialog already exists in main. It is noted inside the Enter-key finding.

Nothing from memory was used. The memory index was empty.
