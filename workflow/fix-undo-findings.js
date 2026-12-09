export const meta = {
  name: 'fix-undo-findings',
  description: 'Fix the two undo findings the review set aside, adversarially verify the fix, refix, run suites and walkthrough',
  phases: [
    { title: 'Fix', detail: 'one fixer: undo.py/ops.py/page toast/docs/tests' },
    { title: 'Verify', detail: 'two adversarial checkers: semantics vs JS, regressions' },
    { title: 'Refix', detail: 'fix confirmed problems the checkers found' },
    { title: 'Final', detail: 'full suites in both venvs and walkthrough s01-s08' },
  ],
}

const CTX = `
Project: the Python port of Canon Beat Mapper, worktree /home/user/cbm_py (branch claude/python-port, HEAD 2c4dfb0 plus one uncommitted test fix in tests/test_engines.py that you must keep). Do NOT commit or push; the coordinator commits.
Python venv: /home/user/.venvs/cbm/bin/python (pytest, anthropic). Browser tests: PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers /tmp/claude-0/s/774633803909/scratchpad/py/work/WP7/pwvenv/bin/python -m pytest -q (that venv has no anthropic, so Claude tests skip there).
Design docs: /home/user/cbm_py/docs/port/DESIGN.md (5.5 undo, section 13 known issues), DECISIONS.md (D11: job results are not undo steps; E4: per-field entries). Spec: /tmp/claude-0/s/774633803909/scratchpad/py/spec/core.md (undo around lines 430-460, 570).
The JS reference version (fix3, commit 3e0c07b) is at /home/user/fanfic_fix3 (node server.mjs, PORT env var; index.html withProject ~line 2489 makes a job result its own undo step in the tab that runs the queue; rebaseUndo merges per field in other tabs).
Starting the Python program: cd /home/user/cbm_py && CBM_TEST=1 CBM_LOCKCHECK=1 /home/user/.venvs/cbm/bin/python -m canon_beat_mapper serve --port P --env <a .env file> --data <a scratch dir>. Mocks: tests/mocks/mock_anthropic.py and mock_ollama.py. The quick engine needs no mock.
Earlier reviewer scripts that reproduce the problems (copy them and change only ports): /tmp/claude-0/s/774633803909/scratchpad/py/work/review/edits/ (undo_copy2.js browser, t1_undo_copy.py, h1_http.py, t5_undo_edit_text.py, t6_undo_remove_stale.py) and /tmp/claude-0/s/774633803909/scratchpad/py/work/review/undo_stale/ (c2.py) and undo_stale_refute/ (fix3_twotabs.js).
Write all scratch files under /tmp/claude-0/s/774633803909/scratchpad/py/work/undofix/<your role>/. Stop every process you start and free your ports before returning.
Never put any model identifier in code, comments, docs or tests.
`

const FINDINGS = `
FINDING A (medium). Undo cannot remove a fanfic that was added or copied once its analysis or comparison lands. For an added story, undo.step_from_diff records the whole record ({'kind':'story','before':None,'after':record}); apply_undo deletes the story only when stories[sid] == after. copy_fanfic always queues a comparison, add_fanfic with 'Analyse now' queues an analysis; when the job writes an/al/engine/model/analyzedAt into the new story the record no longer equals 'after', the outcome is 'none', the step is used up, the toast says 'Nothing was undone: it was all changed in another tab.' (there is no other tab) and the NEXT Undo silently reverts an older unrelated edit (e.g. the project rename). In fix3 Undo 1 takes back the comparison and Undo 2 removes the copy.
Wanted: undo of an add/copy removes the added story when only job-written fields (an, al, engine, model, analyzedAt, and anything else only jobs write; check jobrun.py) changed since; it is still kept when a user-editable field (role, title, author, text, textEdited, ...) changed since. Removing it must behave like remove_fanfic for its live jobs (cancel queued/running jobs of that story, see ops._remove_fanfic and queue.cancel_where), so no job writes into a story that undo removed and no job is left waiting forever. Keep D11 (job results are still not undo steps).
Also the toasts: 'Undone in part: some of it was changed in another tab.' and 'Nothing was undone: it was all changed in another tab.' now wrongly blame another tab when a job made the change. Reword both so they are true for both causes, in plain words (e.g. '... was changed since, in another tab or by an analysis.'). Update everywhere the text lives: canon_beat_mapper/web/app/net.js, tests/test_strings.py, DESIGN.md (5.5 and the strings table near 'undo toasts (new, D11)'), DECISIONS.md D11 text, then regenerate tests/golden/strings/fates.json with its fates.py generator and record the new sha256 in tests/golden/SOURCE.md (see how the previous review did it: grep SOURCE.md for fates).

FINDING B (medium). Undo puts back story data that a newer analysis has superseded, still marked as current. (1) remove_fanfic, then re-analyse the original (jobrun._store_analysis sets al.stale only on fanfics still present), then Undo the removal: the fanfic comes back with an al that is not stale but points at beat ids of the old analysis (some no longer exist), its score is shown as current. (2) Single tab, the common path: edit_story with new text and a quick re-analysis; when the jobs are done press Undo once: outcome 'all', the old text is back, but the analysis (an) is of the edited text, textEdited goes back to None so the page's hint (s.textEdited > s.analyzedAt, view.js ~452) does not show, and the fanfics' comparisons against that analysis are shown as current.
Wanted invariant: after any undo, no story presents an analysis or a comparison as current when it no longer matches what it was made from. Both checkers proposed the same small fix that keeps D11:
 (a) When an undo restores a story's text and the story was re-analysed since the step was made (its analyzedAt now differs from the one recorded at step time), set textEdited to now (now_iso()) instead of the old value, so the 'edited after the last analysis' hint stays.
 (b) When an undo restores a fanfic record or its al with a non-null al, and the original's analysis changed since the step was made (record the original's analyzedAt, or a fingerprint if al/an already carry one; look for an_fp or similar), set al['stale'] = True so the 'compare again' hint shows and the scores leave it out exactly as they do for any stale comparison.
 Choose the precise rule after reading jobrun.py (how stale and textEdited are set elsewhere), so undo follows the same rules. Also check a job still running or queued at undo time for the restored story (e.g. the re-analysis of the edited text): make sure its result, landing after the undo, is not stored as a current analysis of the restored text (check how jobrun detects a text change during a job, and that an undo-restored text triggers it).
`

const FIX_SCHEMA = { type: 'object', properties: {
  changes: { type: 'array', items: { type: 'string' } },
  tests: { type: 'string' },
  notes: { type: 'string' },
}, required: ['changes', 'tests', 'notes'] }

phase('Fix')
const fix = await agent(`You fix two confirmed undo defects in the Python port.
${CTX}
${FINDINGS}
Do this:
1. Reproduce both with the existing scripts (or the ops directly) before changing anything.
2. Fix them in canon_beat_mapper/undo.py and canon_beat_mapper/ops.py (and jobrun.py only if a running job could otherwise store a wrong analysis after an undo). Keep functions small and in the style of the module; update the undo.py docstring.
3. Regression tests that fail before and pass after: tests/test_undo.py and/or tests/test_ops.py for: add_fanfic with analyse then the job lands then undo (story removed, outcome 'all', jobs cancelled); copy_fanfic with its comparison landed then undo; an added fanfic whose title the user changed in a later op still blocks the add's undo as today; remove fanfic, re-analyse the original, undo (al stale); edit text with re-analysis, undo (textEdited newer than analyzedAt, comparisons consistent); a job still running at undo time. One HTTP test in tests/api if there is a natural place. One browser test in tests/browser (the copy flow: copy a fanfic, wait for the comparison, Undo removes it and the toast says 'Undone.') if feasible with the existing helpers.
4. Update the docs listed above, and DESIGN section 13 known issue 5 (it describes the old consequence). Add a short note to /tmp/claude-0/s/774633803909/scratchpad/py/impl-notes/REVIEW.md under a new heading 'Undo follow-up'.
5. Run the whole suite in both venvs; both must be green. Use ports 9800-9819 for anything you start.
Return the list of changes (file: what), the test results with counts, and notes (anything you chose, anything left open).`, { label: 'fix:undo', phase: 'Fix', schema: FIX_SCHEMA })

const VERDICT = { type: 'object', properties: {
  problems: { type: 'array', items: { type: 'object', properties: {
    title: { type: 'string' }, severity: { type: 'string', enum: ['high', 'medium', 'low'] },
    repro: { type: 'string' }, expected: { type: 'string' }, actual: { type: 'string' }, files: { type: 'string' },
  }, required: ['title', 'severity', 'repro', 'expected', 'actual'] } },
  checked: { type: 'string' },
}, required: ['problems', 'checked'] }

const fixText = JSON.stringify(fix)

phase('Verify')
const checks = await parallel([
  () => agent(`You are an adversarial checker. A fixer just changed undo in the Python port (uncommitted in /home/user/cbm_py; see git diff). Your job is to BREAK the new undo behaviour with concrete, reproduced sequences. Report only problems you reproduced against the real code (ops directly, the HTTP server, or the browser), with exact steps.
${CTX}
The findings that were fixed:
${FINDINGS}
The fixer's report: ${fixText}
Try at least: add/copy then the job lands then undo, then redo nothing / undo again (does the next undo do the right thing?); add, user edits the new fanfic's title in a later op, then two undos; add with analyse while the job is still RUNNING (slow it with the mock Ollama or by holding the queue) then undo, then the job's end; undo while a comparison of that fanfic is queued; remove fanfic, re-analyse original, undo; remove fanfic, nothing re-analysed, undo (al must NOT become stale needlessly); edit text + re-analysis then undo, then analyse again (textEdited/analyzedAt hint goes away properly); edit text with no re-analysis then undo (hint must go away as before: textEdited back to the old value); two tabs (two client ids) where tab B's job lands and tab A undoes; undo of edits to the original that change which beats exist while fanfic comparisons landed meanwhile; 'part' outcomes and their new toast text; the example project ('example' pid materialising). Compare with fix3 (/home/user/fanfic_fix3) where the JS behaviour is the reference, but remember D11 (job results are not undo steps) is settled and is not a defect.
Use ports 9820-9839. Return problems (empty if none survived your own re-check) and what you checked.`, { label: 'verify:semantics', phase: 'Verify', schema: VERDICT }),
  () => agent(`You are an adversarial checker looking for regressions and loose ends from an uncommitted undo fix in the Python port (/home/user/cbm_py; see git diff against HEAD).
${CTX}
The findings that were fixed:
${FINDINGS}
The fixer's report: ${fixText}
Check: (1) read the diff line by line for bugs (mutation of shared records, deepcopy where needed, ordering of ficIds, the 'none' path leaving the project unchanged, lock use around queue.cancel_where vs the store lock: ops runs follow-ups after the store lock is released; cancelling a job inside store.update would break the lock rules that CBM_LOCKCHECK=1 checks). (2) Whole suite in both venvs, three times for the cbm venv to catch flakiness. (3) The browser walkthrough: copy /tmp/claude-0/s/774633803909/scratchpad/py/e2e/{lab.py,lib.js,s01*.js..s08*.js} to your scratch dir, change only ports (9590-9593 -> 9840-9843, s05's unreachable 9599 -> 9849; s07 also needs the fix3 .env from /tmp/claude-0/s/774633803909/scratchpad/py/work/review/retest/fix3env/.env with its ports changed, see how /tmp/claude-0/s/774633803909/scratchpad/py/work/review/retest/ did it), run the lab with the cbm venv and each script with node; all 287 checks must pass with no console errors and no lock-rule messages in the program log. (4) Docs, strings, goldens consistent: the toast text identical in net.js, test_strings.py, DESIGN, DECISIONS and fates.json; fates.py regenerates identical bytes; SOURCE.md sha matches. (5) ruff check on changed files shows nothing new compared with HEAD.
Use ports 9840-9859. Return problems you reproduced (empty if none) and what you checked with counts.`, { label: 'verify:regressions', phase: 'Verify', schema: VERDICT }),
])

const problems = checks.filter(Boolean).flatMap(c => c.problems)
log(`${problems.length} problems reported by the checkers`)

let refix = null
if (problems.length) {
  phase('Refix')
  refix = await agent(`You finish an undo fix in the Python port. Checkers reported these problems with the uncommitted fix in /home/user/cbm_py (see git diff). First re-check each one yourself; fix those that are real and not settled by D11, each with a regression test that fails before and passes after; for any you judge not real, say why.
${CTX}
The original findings: ${FINDINGS}
The first fixer's report: ${fixText}
Problems: ${JSON.stringify(problems)}
Update docs and REVIEW.md 'Undo follow-up' as needed. Run the whole suite in both venvs. Use ports 9860-9879.
Return changes, test results and, in notes, a per-problem verdict (fixed / not real and why).`, { label: 'refix:undo', phase: 'Refix', schema: FIX_SCHEMA })
}

phase('Final')
const final = await agent(`Final check of an uncommitted undo fix in the Python port (/home/user/cbm_py). Do not change product code unless a check fails; if one does, fix it minimally and say so.
${CTX}
1. Whole suite in the cbm venv twice and in the Playwright venv once; report counts.
2. The browser walkthrough s01-s08 (copy lab.py, lib.js and the scripts from /tmp/claude-0/s/774633803909/scratchpad/py/e2e/ to your scratch dir, ports 9880-9883, s05's unreachable port 9889, s07's fix3 .env as /tmp/claude-0/s/774633803909/scratchpad/py/work/review/retest/ did); all 287 checks, no console errors, no lock-rule messages or tracebacks in the program log.
3. Re-run the reviewers' original repro scripts (h1_http.py, c2.py, t1_undo_copy.py, undo_copy2.js) with changed ports and report what they print now.
4. git status and git diff --stat for the coordinator.
Return a short report.`, { label: 'final:check', phase: 'Final' })

return { fix, checks, problems, refix, final }