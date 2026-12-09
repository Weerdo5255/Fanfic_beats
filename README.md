# Python port: working files

This branch is not part of the program. It keeps the working files of the
Python port (branch `claude/python-port`) so that the work can continue in a
new session. In the original session they lived in a scratch folder, and the
prompts and notes refer to them there:

| Here | Original location |
|---|---|
| `py/spec/` | `<scratchpad>/py/spec/`: harnesses, reference ports, freeze patches |
| `py/impl-notes/` | `<scratchpad>/py/impl-notes/`: one notes file per work package (requests, deviations) |
| `e2e/` | `<scratchpad>/e2e/`: browser tests that drove the JavaScript version |
| `review/` | `<scratchpad>/review/`: review problems P1-P23 (`check_problems.md`) |
| `workflow/` | the workflow script that builds the port stage by stage |

Files of 1 MB or more (generated goldens and screenshots) are left out: the
frozen goldens the tests use are in `tests/golden/` on `claude/python-port`,
and the freeze scripts under `py/spec/freeze/` can make the others again.

## State

On `claude/python-port`:

- Done and tested: the foundation, storage and edits with undo, the quick
  engine, scoring, exports, settings, the Claude API and Ollama providers, the
  analysis pipeline, the job queue, and the frozen goldens (WP1a, WP1b, WP2,
  WP3, WP4, WP5).
- Unfinished: the HTTP server and event hub (WP6; `server.py` and `events.py`
  are partial). WP7 and WP8 (the page) and the two integration steps have not
  started.

To continue, copy `py/`, `e2e/` and `review/` back into a scratch folder, fix
the paths at the top of `workflow/implement-python-port.js`, remove the
finished stages from it, and run it.
