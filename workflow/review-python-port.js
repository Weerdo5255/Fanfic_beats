export const meta = {
  name: 'review-python-port',
  description: 'Adversarial review of the Python port: find bugs and missing functions, verify each by reproduction, fix confirmed ones, retest and push',
  phases: [
    { title: 'Find', detail: '8 finders, one per area' },
    { title: 'Dedup', detail: 'merge duplicate findings' },
    { title: 'Verify', detail: 'reproduce each finding; a second skeptic for medium/high' },
    { title: 'Fix', detail: 'fix confirmed findings by area, with regression tests' },
    { title: 'Retest', detail: 'whole suite and browser walkthrough after the fixes' },
    { title: 'Checkpoint', detail: 'commit and push' },
  ],
}
const REPO = '/home/user/cbm_py'
const PY = '/tmp/claude-0/s/774633803909/scratchpad/py'
const VENV = '/home/user/.venvs/cbm/bin/python'
const PWVENV = PY + '/work/WP7/pwvenv/bin/python'
const JS = '/home/user/fanfic_fix3'
const CTX = `
Context: "Canon Beat Mapper" was a JavaScript app (single index.html + Node server.mjs; final JS source at ${JS}, commit 3e0c07b,
read-only, never edit it). It has been ported to Python in the git worktree ${REPO} (branch claude/python-port): the Python package
canon_beat_mapper/ does the analysis (quick engine, Claude API, Ollama), scoring, the job queue, project storage on disk, undo,
exports and the HTTP server; the page (canon_beat_mapper/web/index.html + web/app/*.js) is now a display client that shows results
and sends edit operations. The user's requirement: "Turn this into a python program, retaining all the functions including the web display."
- Design and settled decisions: ${REPO}/docs/port/DESIGN.md and DECISIONS.md (intended changes, e.g. the no-server/claude.ai mode
  and the 'claude' engine are dropped on purpose; a migration banner replaces IndexedDB storage). Specs of the JS version with line
  ranges: ${REPO}/docs/port/spec/*.md. Per-package notes with deviations and known open issues: ${PY}/impl-notes/*.md
  (INTEGRATION.md lists what the integrators changed and the issues still known to be open; do not re-report those unless you show
  they are worse than described).
- Review problems P1-P23 of the JS version: /tmp/claude-0/s/774633803909/scratchpad/review/check_problems.md. P15, P18, P19-P23 were
  not fixed in the JS; the port was required to fix them.
- Python: ${VENV} (Python 3.13, anthropic SDK, pytest; no Playwright). Python Playwright venv: ${PWVENV}
  (set PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers). Node 22 with require('playwright') working anywhere (chromium.launch() needs no options).
- Tests: ${VENV} -m pytest -q in ${REPO} (browser tests skip there; run them with the Playwright venv). Mocks: tests/mocks/
  (mock_anthropic.py, mock_ollama.py). ${PY}/e2e/lab.py shows how the integrator started the program with the mocks
  (python -m canon_beat_mapper serve --port P --env <.env> --data <dir>, CBM_TEST=1 CBM_LOCKCHECK=1) and ${PY}/e2e/s0*.js are its
  browser walkthrough scripts (they use fixed ports 9590-9593: copy and change the ports, never run them on those ports).
  The JS version can be run for comparison with: node ${JS}/server.mjs --port <your port> (it needs its own .env; see
  ${PY}/impl-notes/INTEGRATION.md).
Rules: do not commit or change git state. Use only the ports in your range; stop every process you start before you finish.
Put scratch files under ${PY}/work/review/<your label>/. Never print or store real secrets.`

const FINDINGS = { type: 'object', properties: { findings: { type: 'array', items: { type: 'object', properties: {
  title: { type: 'string' },
  severity: { type: 'string', enum: ['high', 'medium', 'low'] },
  files: { type: 'array', items: { type: 'string' }, description: 'repo-relative paths with line numbers' },
  evidence: { type: 'string', description: 'what the code does, quoting the lines, and what the JS version or the design does instead' },
  repro: { type: 'string', description: 'exact steps or a command/script that shows the problem, and its output if you ran it' },
  expected: { type: 'string' }, actual: { type: 'string' },
}, required: ['title', 'severity', 'files', 'evidence', 'repro', 'expected', 'actual'] } } }, required: ['findings'] }

const AREAS = [
  ['edits', 'Storage, edit operations, undo and the project payload (canon_beat_mapper/normalize.py, store.py, undo.py, ops.py, payload.py, example.py, model.py). Compare every edit with the JS functions (saveBeat, deleteBeat, fixOmitted, submitStory, copyFromOther, remove fanfic, rename, lane toggle, new project, import, delete, undo) and the staleness rules (P9/P10). Look for data loss, wrong undo results, files left half-written, lost updates between two clients, wrong ids/timestamps, import of hostile or odd files.'],
  ['llm', 'The analysis pipeline and providers (canon_beat_mapper/llm.py, providers/*.py, settings.py, engines.py). Compare with server.mjs and the page pipeline in the JS index.html (llmExtract, llmAlign, prompts, cleaning, chunking, effort fitting, refusal fallback, stop reasons, truncation, Ollama slots, retries, Retry-After) and with the P15, P17 and P18 fixes the design specifies. Check every anthropic SDK call against the installed SDK source (/home/user/.venvs/cbm/lib/python3.13/site-packages/anthropic). Check .env reading and writing (precedence, quoting, secrets never sent to the page).'],
  ['queue', 'The job queue, job runner and app wiring (canon_beat_mapper/queue.py, jobrun.py, app.py, events.py). Look for thread-safety bugs, deadlocks, lock-order violations, lost or duplicated jobs, wrong state after cancel/retry/pause/reorder/concurrency changes, jobs.json corruption, restart with queued and running jobs, P13/P14 behaviour, event stream snapshots that disagree with the queue, jobs on deleted projects or stories.'],
  ['http', 'The HTTP server and API (canon_beat_mapper/server.py, api.py, events.py, cli.py). Security and robustness: Host/Origin checks and DNS rebinding, the x-cbm header guard, CORS, path traversal in project ids and static files, request size limits, malformed JSON, slow or dropped clients on the event stream, error envelope consistency with the design, status codes, what happens when the data folder is not writable or a file is corrupt, secrets in responses or logs, binding to non-local hosts. Also the CLI (serve, list, export, import) and its exit codes.'],
  ['page-functions', 'Every user-visible function of the old page must still exist and work. Make an inventory of the functions of the old page from ' + JS + '/index.html (every button, menu, dialog, tab, key binding, drag, tooltip, export kind, toast, setting) and check each one in the new page by driving it in Chromium against the running Python program with the mocks (copy and adapt ' + PY + '/e2e/lib.js and the s0*.js scripts, on your own ports). Also run the JS version on one of your ports and compare behaviour side by side where unsure. Report each function that is missing, broken or behaves differently from the old page (unless DECISIONS/DESIGN changes it on purpose).'],
  ['page-code', 'The page code (canon_beat_mapper/web/index.html, web/app/base.js, net.js, main.js, view.js, dialogs.js). Look for bugs: races between op answers and the event stream, stale state after reconnect, wrong handling of error answers, memory or listener leaks, XSS (any user text such as story titles, beat text, project names, model names inserted as HTML), broken keyboard and focus handling (P20-P22), the P19 map dimming fix, the migration banner, file:// opening, behaviour when the server goes away and comes back. Prove each finding in Chromium or with a precise code trace.'],
  ['outputs', 'The deterministic outputs (canon_beat_mapper/quick.py, scoring.py, mapsvg.py, exports.py, textmeasure.py, jscompat.py) against the JS version. The tests compare against frozen goldens: look for inputs the goldens do not cover where Python and JS differ (empty projects, a single beat, unicode and emoji, CJK, very long texts, zero-length stories, NaN/Infinity paths, rounding at .5, huge zoom), by running the JS functions in Node (extract them from ' + JS + '/index.html as the harnesses in ' + PY + '/spec/ do) and the Python ones on the same inputs. Also check the export files open correctly (SVG valid XML, CSV quoting, HTML report escaping, PNG from the page) and the P23 print figure.'],
  ['packaging', 'Installation, packaging and docs. In a fresh venv (python3 -m venv under your scratch folder; use --system-site-packages only if pip cannot reach the index), pip install the repo (and with the [api] extra if possible), then run canon-beat-mapper serve and python -m canon_beat_mapper from outside the repo: does the page load with all its web/app/*.js files, data files and the example? Try Python 3.10 if available (uv python list / uv run --python 3.10). Check pyproject.toml, requirements.txt, .gitignore, .env.example, README.md (are its instructions complete and correct for a new user: install, set the Claude key or Ollama host, start, open the page, CLI commands), docs/port/README.md, and that no Node files or stale references to server.mjs/npm remain. Check the program on a machine without the anthropic package and without Ollama.'],
]

phase('Find')
const found = await parallel(AREAS.map(([key, task], i) => () => agent(
  `${CTX}\nYou are a skeptical reviewer looking for real defects in one area of the port. Your ports: ${9600 + i * 10}-${9609 + i * 10}.\nAREA "${key}": ${task}\n` +
  `Report only real, user-affecting or correctness defects with concrete evidence (run code where you can; quote lines). No style nits, no speculative "could" issues, ` +
  `no intended changes from DECISIONS/DESIGN. For each, say what the JS version or the design does and what the port does. Severity: high = data loss, crash, ` +
  `security hole, a function of the old app missing or broken; medium = wrong result or behaviour a user would notice; low = minor. Return an empty list if you find nothing real.`,
  { label: `find:${key}`, phase: 'Find', schema: FINDINGS })))
const all = []
found.forEach((r, i) => {
  if (r) { r.findings.forEach(f => all.push({ ...f, area: AREAS[i][0] })) } else { log(`finder ${AREAS[i][0]} failed`) }
})
log(`${all.length} findings from ${found.filter(Boolean).length} finders`)
if (!all.length) return { confirmed: [], fixed: [] }

phase('Dedup')
const dd = await agent(`Merge duplicate findings in this list (the same defect reported twice, possibly from different areas). Keep every distinct defect. ` +
  `Return the indices of the findings to keep; for each merged group keep the most complete one and list the indices it absorbs.\n` +
  JSON.stringify(all.map((f, i) => ({ i, area: f.area, title: f.title, files: f.files, actual: f.actual }))),
  { label: 'dedup', phase: 'Dedup', effort: 'low', schema: { type: 'object', properties: { keep: { type: 'array', items: { type: 'object', properties: {
    i: { type: 'integer' }, absorbs: { type: 'array', items: { type: 'integer' } } }, required: ['i', 'absorbs'] } } }, required: ['keep'] } })
const uniq = dd ? dd.keep.filter(k => all[k.i]).map(k => ({ ...all[k.i], also: k.absorbs.filter(j => all[j] && j !== k.i).map(j => all[j].title) })) : all.map(f => ({ ...f, also: [] }))
log(`${uniq.length} distinct findings after dedup (${all.length - uniq.length} merged)`)

phase('Verify')
const VERDICT = { type: 'object', properties: {
  real: { type: 'boolean' }, reproduced: { type: 'boolean', description: 'true only if you ran code that showed the defect' },
  intended: { type: 'boolean', description: 'true if DESIGN/DECISIONS/notes make this behaviour intended' },
  severity: { type: 'string', enum: ['high', 'medium', 'low'] }, reason: { type: 'string' }, fixHint: { type: 'string' },
}, required: ['real', 'reproduced', 'intended', 'severity', 'reason', 'fixHint'] }
const fmt = f => `TITLE: ${f.title}\nSEVERITY (claimed): ${f.severity}\nFILES: ${f.files.join(', ')}\nEVIDENCE: ${f.evidence}\nREPRO: ${f.repro}\nEXPECTED: ${f.expected}\nACTUAL: ${f.actual}` + (f.also && f.also.length ? `\nALSO REPORTED AS: ${f.also.join(' | ')}` : '')
const verified = await parallel(uniq.map((f, i) => async () => {
  const base = 10000 + i * 6
  const a = await agent(`${CTX}\nYour ports: ${base}-${base + 2}.\nA reviewer claims this defect in the port. Try to REPRODUCE it by running code ` +
    `(a pytest-style script, a curl session against a running server with the mocks, or a Chromium script). If you cannot make it happen, it is not real. ` +
    `Then judge it against the JS version and DESIGN/DECISIONS (an intended change is not a defect). Default to real=false if uncertain.\n\n${fmt(f)}`,
    { label: `verify:${i}:${f.area}`, phase: 'Verify', schema: VERDICT })
  let b = null
  if (f.severity !== 'low' || (a && a.real && a.severity !== 'low')) {
    b = await agent(`${CTX}\nYour ports: ${base + 3}-${base + 5}.\nA reviewer claims this defect in the port. Your job is to REFUTE it: read the code paths ` +
      `involved end to end, the JS version's behaviour, and DESIGN/DECISIONS/impl-notes. Is it already handled elsewhere, intended, impossible in practice, or ` +
      `misread? Run code if that settles it. Only if you cannot refute it, say real=true.\n\n${fmt(f)}`,
      { label: `refute:${i}:${f.area}`, phase: 'Verify', schema: VERDICT })
  }
  const keep = !!(a && a.real && !a.intended && (a.reproduced ? !(b && b.intended) : (b && b.real && !b.intended)))
  return { ...f, idx: i, keep, a, b }
}))
const confirmed = verified.filter(Boolean).filter(v => v.keep)
log(`${confirmed.length} of ${uniq.length} confirmed`)
if (!confirmed.length) return { confirmed: [], rejected: verified.filter(Boolean).map(v => ({ title: v.title, why: v.a && v.a.reason })) }

phase('Fix')
const GROUPS = [
  ['python-core', ['edits', 'outputs'], 'canon_beat_mapper/normalize.py, store.py, undo.py, ops.py, payload.py, example.py, model.py, quick.py, scoring.py, mapsvg.py, exports.py, textmeasure.py, jscompat.py and their tests'],
  ['python-engines', ['llm', 'queue'], 'canon_beat_mapper/llm.py, providers/*, settings.py, engines.py, queue.py, jobrun.py, app.py and their tests, tests/mocks/*'],
  ['server-packaging', ['http', 'packaging'], 'canon_beat_mapper/server.py, api.py, events.py, cli.py, __main__.py, pyproject.toml, requirements.txt, .gitignore, .env.example, README.md, docs/port/*, tests/api/*, tests/test_cli.py'],
  ['page', ['page-functions', 'page-code'], 'canon_beat_mapper/web/** and tests/browser/*, tests/test_strings.py, tests/test_shared_constants.py'],
]
const sev = { high: 0, medium: 1, low: 2 }
const groupOf = f => GROUPS.find(g => g[1].includes(f.area)) || GROUPS[2]
const fixes = await parallel(GROUPS.map((g, gi) => async () => {
  const items = confirmed.filter(f => groupOf(f) === g).sort((x, y) => sev[(x.a && x.a.severity) || x.severity] - sev[(y.a && y.a.severity) || y.severity])
  if (!items.length) return null
  return agent(`${CTX}\nYour ports: ${9700 + gi * 10}-${9709 + gi * 10}.\nYou fix CONFIRMED defects in the port, group "${g[0]}". You own these files: ${g[2]}. ` +
    `Another fixer edits other files at the same time: if a fix needs a change in a file you do not own, make the smallest change in your own files that works, ` +
    `and report what else is needed under "requests". For each defect: write a regression test that fails before the fix (run it to see it fail), fix it the way ` +
    `the JS version behaves or the design says, run the test again, then run the whole suite (${VENV} -m pytest -q) and, for page fixes, the browser tests with ` +
    `the Playwright venv. Match the existing style: type hints, short docstrings, no dead code, no model names in comments. If the verifiers' reasoning shows ` +
    `a defect is not worth fixing or the fix would break an intended behaviour, skip it and say why. Update docs/port/DESIGN.md only if a fix changes a documented rule ` +
    `(the server-packaging group owns docs/port; others put the needed doc change in "requests").\n\nDEFECTS:\n` +
    items.map((f, k) => `#${k + 1} (finding ${f.idx}) ${fmt(f)}\nVERIFIER: ${f.a ? f.a.reason + ' FIX HINT: ' + f.a.fixHint : ''}\nSECOND: ${f.b ? f.b.reason : '-'}`).join('\n\n'),
    { label: `fix:${g[0]}`, phase: 'Fix', schema: { type: 'object', properties: {
      fixed: { type: 'array', items: { type: 'object', properties: { finding: { type: 'integer' }, title: { type: 'string' }, change: { type: 'string' }, test: { type: 'string' } }, required: ['finding', 'title', 'change', 'test'] } },
      skipped: { type: 'array', items: { type: 'object', properties: { finding: { type: 'integer' }, why: { type: 'string' } }, required: ['finding', 'why'] } },
      requests: { type: 'array', items: { type: 'string' } }, tests: { type: 'string' } }, required: ['fixed', 'skipped', 'requests', 'tests'] } })
}))

phase('Retest')
const retest = await agent(`${CTX}\nYour ports: 9760-9769 (and 9770-9779 if you need a second program).\nFixers have just changed the port to fix confirmed review findings. ` +
  `Their reports (with requests for changes in files they did not own): ${JSON.stringify(fixes.filter(Boolean))}\n` +
  `1) Carry out every request in those reports (you may edit any file in ${REPO}). 2) Run the whole suite with ${VENV} and with the Playwright venv; fix every failure. ` +
  `3) Run the integrator's browser walkthrough scripts ${PY}/e2e/s01-s08 against the program on your ports (copy them and lab.py to ${PY}/work/review/retest/ and change ` +
  `only the ports) and fix any regression. 4) Record what you changed in ${PY}/impl-notes/REVIEW.md together with the list of fixed and skipped findings.`,
  { label: 'retest', phase: 'Retest', schema: { type: 'object', properties: { changes: { type: 'array', items: { type: 'string' } }, tests: { type: 'string' }, walkthrough: { type: 'string' }, open: { type: 'array', items: { type: 'string' } } }, required: ['changes', 'tests', 'walkthrough', 'open'] } })

phase('Checkpoint')
const cp = await agent(`In the git worktree ${REPO} (branch claude/python-port), commit and push the review fixes.\n` +
  `1) Run ${VENV} -m pytest -q in ${REPO} and note the counts (do not fix anything).\n` +
  `2) git status; make sure no scratch, cache, .env, data folder or secret is staged; then git add -A and commit.\n` +
  `   Commit message: summary line "Python port: fix review findings", a blank line, a few plain lines listing the main fixes and the test counts, then a blank line and exactly these two lines:\n` +
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\nClaude-Session: https://claude.ai/code/session_01TzcT1YJyYgWJUNxeEWEMMo\n` +
  `   Do not put any model name or id in the message other than those two lines. If nothing changed, do not commit.\n` +
  `3) git push origin claude/python-port (retry up to 4 times on network errors, waiting 2, 4, 8, 16 s). Never force-push.\nReturn the commit id and the test counts.`,
  { label: 'checkpoint:review', phase: 'Checkpoint', effort: 'low', schema: { type: 'object', properties: { commit: { type: 'string' }, tests: { type: 'string' }, pushed: { type: 'boolean' } }, required: ['commit', 'tests', 'pushed'] } })

return {
  confirmed: confirmed.map(f => ({ idx: f.idx, area: f.area, title: f.title, severity: (f.a && f.a.severity) || f.severity })),
  rejected: verified.filter(Boolean).filter(v => !v.keep).map(v => ({ idx: v.idx, title: v.title, why: v.a ? v.a.reason : 'verifier failed' })),
  fixes: fixes.filter(Boolean), retest, checkpoint: cp,
}
