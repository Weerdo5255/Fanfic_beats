export const meta = {
  name: 'implement-python-port',
  description: 'Build the Python port package by package per the design, checkpointing to git after each stage, then integrate and test it end to end',
  phases: [
    { title: 'Foundation', detail: 'WP1a: finish jscompat, model, errors, example, project files, test fixtures' },
    { title: 'Core', detail: 'WP4 storage/ops/undo/payload and WP2 quick engine, scoring, export SVG, exports' },
    { title: 'Engines', detail: 'WP3 settings, providers, LLM pipeline, mocks and WP5 job queue' },
    { title: 'Server', detail: 'WP6 HTTP server, events, app, CLI, README and WP1b frozen goldens' },
    { title: 'Page', detail: 'WP7 page shell/network/wiring and WP8 views/dialogs' },
    { title: 'Integrate', detail: 'full test suite and API, then browser walkthrough, then remove the Node version' },
    { title: 'Checkpoint', detail: 'commit and push after each stage' },
  ],
}
const REPO = '/home/user/cbm_py'
const PY = '/tmp/claude-0/s/774633803909/scratchpad/py'
const VENV = '/home/user/.venvs/cbm/bin/python'
const JS = '/home/user/fanfic_fix3'
const COMMON = `
You are implementing one work package of the Python port of "Canon Beat Mapper".
- Repository (git worktree, branch claude/python-port, pushed to origin): ${REPO}. It still holds the JavaScript version
  (index.html, server.mjs, package.json, test/*.mjs) beside the Python package; the old files are removed only at the very
  end by the integrator. Keep "node_modules/" in .gitignore until then.
- The design you must follow: ${REPO}/docs/port/DESIGN.md (read section 12 for your package, then every section it names,
  plus sections 1-2 for the shared interfaces). Settled decisions: ${REPO}/docs/port/DECISIONS.md. Specs of the JavaScript
  version with line ranges: ${REPO}/docs/port/spec/*.md. Reference ports and harnesses made while writing the specs are in
  ${PY}/spec/ (quickscore_ref.py, quickscore_harness/, map-harness/, exports-harness/, tabs-harness/, llm-harness/, fixtures/).
- The JavaScript source to port is ${JS}/index.html and ${JS}/server.mjs at commit 3e0c07b (final; nobody edits it now;
  read it, never edit it). Review problems P1-P23 are in /tmp/claude-0/s/774633803909/scratchpad/review/check_problems.md.
  3e0c07b fixes P1-P14, P16 and P17. P15, P18 (analysis pipeline), P19-P22 (display) and P23 (printed report) are NOT
  fixed in the JavaScript: the design specifies their fixes, and the Python port and new page must include them.
- Python: use ${VENV} (Python 3.13 with anthropic 2.18 on httpx2, and pytest). Node 22 and Node Playwright are installed
  (require('playwright') works anywhere; chromium.launch() needs no options) for harness scripts and browser checks.
Rules:
- Create or edit only the files your package owns (design 1.2 / 12). You may read anything. If you need a change in a
  file another package owns, do not make it: write it in ${PY}/impl-notes/<your package>.md under "Requests".
- Do not commit or change git state (a checkpoint step commits after each stage). Do not edit /home/user/fanfic_*, or
  anything outside ${REPO} except your notes file ${PY}/impl-notes/<your package>.md and scratch files under ${PY}/work/<your package>/.
- Tests must run offline. Servers and mocks in tests bind port 0 (ephemeral ports) so parallel runs never clash; if you
  start a long-running process yourself, use a port in your range and stop it before you finish.
- Code quality: clear, idiomatic Python 3.10+ with type hints on public functions, short docstrings, comments only where
  the reason is not obvious, no dead code, no model names in comments. Match the design's names and signatures exactly;
  if the design is wrong or unclear, choose the behaviour the JavaScript has, implement it, and record the deviation
  in your notes file under "Deviations".
- Run your package's tests (${VENV} -m pytest <your tests> -q) and the whole suite before you finish
  (${VENV} -m pytest -q from ${REPO}); report failures in other packages' tests without fixing them.
`
const REPORT = { type: 'object', properties: {
  package: { type: 'string' },
  files: { type: 'array', items: { type: 'string' } },
  tests: { type: 'string', description: 'command and result counts for your tests and for the whole suite' },
  deviations: { type: 'array', items: { type: 'string' } },
  requests: { type: 'array', items: { type: 'string' }, description: 'changes needed in files other packages own' },
  openIssues: { type: 'array', items: { type: 'string' } },
}, required: ['package', 'files', 'tests', 'deviations', 'requests', 'openIssues'] }

const wp = (key, extra, ports, ph) => agent(`${COMMON}\nYOUR PACKAGE: ${key} (design section 12). Your port range: ${ports}. Notes file: ${PY}/impl-notes/${key}.md.\n${extra}\n` +
  `Read the notes of packages finished before you (${PY}/impl-notes/*.md) for requests addressed to you and deviations that affect you.`,
  { label: key, phase: ph, schema: REPORT })
const done = []
const checkpoint = (stage, what) => agent(`In the git worktree ${REPO} (branch claude/python-port), commit and push the work of stage "${stage}" (${what}).\n` +
  `1) Run ${VENV} -m pytest -q in ${REPO} and note the counts (do not fix anything).\n` +
  `2) git status; make sure no scratch, cache, .env, data folder or secret is staged (.gitignore covers __pycache__, .pytest_cache, /data/); then git add -A and commit.\n` +
  `   Commit message: a short summary line ("Python port: <what this stage added>"), a blank line, a few plain lines on what was added and the test counts, then a blank line and exactly these two lines:\n` +
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\nClaude-Session: https://claude.ai/code/session_01TzcT1YJyYgWJUNxeEWEMMo\n` +
  `   Do not put any model name or id in the message other than those two lines. If nothing changed, do not commit.\n` +
  `3) git push origin claude/python-port (retry up to 4 times on network errors, waiting 2, 4, 8, 16 s). Never force-push.\n` +
  `Return the commit id and the test counts.`,
  { label: `checkpoint:${stage}`, phase: 'Checkpoint', effort: 'low', schema: { type: 'object', properties: { commit: { type: 'string' }, tests: { type: 'string' }, pushed: { type: 'boolean' } }, required: ['commit', 'tests', 'pushed'] } })
const run = async (ph, list) => {
  const r = await parallel(list.map(x => () => wp(x[0], x[1], x[2], ph)))
  for (const x of r) if (x) done.push(x)
  log(`${ph}: ${r.map((x, i) => list[i][0] + (x ? ' done' : ' FAILED')).join(', ')}`)
  const c = await checkpoint(ph, list.map(x => x[0]).join(' + '))
  log(`checkpoint ${ph}: ${c ? c.commit + ' pushed=' + c.pushed + ' tests ' + c.tests : 'FAILED'}`)
  return r
}

phase('Foundation')
await run('Foundation', [['WP1a', 'Build stage WP1a only (WP1b, freezing the goldens, runs later). An earlier run was interrupted part-way and its work is committed in the repository: canon_beat_mapper/__init__.py, jscompat.py, model.py, errors.py, example.py, data/example.json, pyproject.toml, requirements.txt, .gitignore, tests/__init__.py, tests/conftest.py, tests/test_jscompat.py and provisional goldens in tests/golden/ with SOURCE.md. Review that work against the design, fix what is wrong, and finish what is missing (for example tests/test_model.py, test_errors.py, test_example.py and anything else WP1a owns).', '9500-9509']])

phase('Core')
await run('Core', [
  ['WP4', 'Storage, operations, undo and the project payload. The edit rules must match the JavaScript exactly (saveBeat, deleteBeat, fixOmitted, submitStory, copyFromOther, removefic, rename, lane toggle, new project, import, delete), with the staleness rules of design 5.5 (P9/P10).', '9510-9519'],
  ['WP2', 'Deterministic engines and exports. Byte-for-byte parity with the goldens; implement the P23 print figure as design 9.2 specifies.', '9520-9529'],
])

phase('Engines')
await run('Engines', [
  ['WP3', 'Settings, engines, providers, the LLM pipeline and the Python mock servers. Port server.mjs behaviour exactly (precedence, .env writing, probes, effort fitting, refusal fallback, stop reasons, Ollama slots and retries) and the page-side pipeline (llmExtract, llmAlign, prompts, cleaning) including the P17 change that 3e0c07b made and the P15 and P18 fixes the design specifies. Check every anthropic SDK call you use against the installed SDK source in /home/user/.venvs/cbm/lib/python3.13/site-packages/anthropic and test against the mock.', '9530-9539'],
  ['WP5', 'The job queue and job bodies, per design section 4 and queue.md, including the queue behaviour 3e0c07b fixed (P13: an analysis goes before a waiting comparison of the same text; P14: bulk enqueue is per project).', '9540-9549'],
])

phase('Server')
await run('Server', [
  ['WP6', 'HTTP server, event hub, app wiring, CLI and README. After your API tests pass, also start the real server against the Python mocks and check a few routes by hand with curl (send the x-cbm: 1 header).', '9550-9559'],
  ['WP1b', 'Freeze the goldens (design 11.3 and 13.3) from the JavaScript at 3e0c07b, using the harness scripts in ' + PY + '/spec/ (keep any new extraction scripts under ' + PY + '/spec/, outside the repository). For outputs that depend on P15, P18 or P23 (not fixed in 3e0c07b), follow the freeze gate: build the golden from a recorded patched copy of the JavaScript (store the patch under ' + PY + '/spec/ and describe it in SOURCE.md). Report every golden that changed from its provisional copy to the owning package in your notes.', '9560-9564'],
])

phase('Page')
await run('Page', [
  ['WP7', 'Page shell, network layer, state and wiring. Start from ' + JS + '/index.html. The page must keep every user-visible function of today\'s page. Coordinate with WP8 only through the interface in design 12 (WP8 is written at the same time). You can test against the real Python server now (python -m canon_beat_mapper serve with the Python mocks).', '9565-9569'],
  ['WP8', 'Page views and dialogs. Port the display and dialog code from ' + JS + '/index.html with the changes of design 8, including the P19 fix. Coordinate with WP7 only through the interface in design 12 (WP7 is written at the same time).', '9570-9579'],
])

phase('Integrate')
const integ1 = await agent(`${COMMON}\nYOU ARE THE INTEGRATOR, part 1 (all packages are written; you may now edit ANY file in ${REPO} and you record every change in ${PY}/impl-notes/INTEGRATION.md). Your ports: 9580-9589.\n` +
  `1) Read all notes files (${PY}/impl-notes/*.md) and handle every request and deviation between packages.\n` +
  `2) Run the whole pytest suite and fix every failure.\n` +
  `3) Start the program (${VENV} -m canon_beat_mapper serve --port 9580 --env <a .env in a temp dir pointing ANTHROPIC_BASE_URL and OLLAMA_HOST at the Python mocks you start on 9581/9582, with a dummy key> --data <temp dir>) and exercise the HTTP API end to end with a script: every route of design 5.2, the event stream, analyse with quick, the Claude API mock and the Ollama mock, compare, queue commands, ops and undo, exports, import, delete, a server restart with a queued job. Fix what fails.`,
  { label: 'integrate:api', phase: 'Integrate', schema: REPORT })
if (integ1) done.push(integ1)
await checkpoint('Integrate-API', 'integration fixes after the test suite and API walkthrough')

const integ2 = await agent(`${COMMON}\nYOU ARE THE INTEGRATOR, part 2 (you may edit ANY file in ${REPO} and record every change in ${PY}/impl-notes/INTEGRATION.md). Your ports: 9590-9599.\n` +
  `Start the program as in part 1 (see ${PY}/impl-notes/INTEGRATION.md) and walk through the app in Chromium with Node Playwright scripts kept in ${PY}/e2e/. Cover at least: example project loads with scores and map; new project; add fanfics; analyse with quick, the Claude API (mock) and Ollama (mock); queue panel (pause, cancel, retry, reorder, concurrency, clear); compare; edit a beat, delete a beat, undo; rename; hide a lane; zoom in/out with buttons, keys and Ctrl+wheel (and the P20-P22 keyboard cases); tabs (scores, matrix, characters, analysis, sources); engine settings save and test; copy a fanfic from another project; delete a project; import and export (json, svg, png, html, md, csv); two tabs on one project seeing each other's changes; reload during a running job (the job continues); server restart during a queued job; the migration banner with projects in the old IndexedDB; opening the page from file://. Old browser tests to adapt are in /tmp/claude-0/s/774633803909/scratchpad/e2e/t*.js (they drove the JavaScript version). Compare the look of the new page with the JavaScript version (serve ${JS} with node ${JS}/server.mjs on 9595 and screenshot both): the display must look the same. Fix every bug you find and rerun.\n` +
  `When everything passes, remove the Node version as design D26 says (server.mjs, package.json, package-lock.json, test/*.mjs, the root index.html; drop node_modules/ from .gitignore), make sure README.md describes only the Python program, and run the whole suite once more.`,
  { label: 'integrate:browser', phase: 'Integrate', schema: REPORT })
if (integ2) done.push(integ2)
await checkpoint('Integrate-browser', 'browser walkthrough fixes and removal of the Node version')
return { packages: done }
