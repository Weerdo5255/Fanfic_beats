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

The port is built, integrated and pushed on `claude/python-port`; the Node
version is removed there. `py/e2e/` holds the browser walkthrough scripts the
integrator used (start the program with `py/e2e/lab.py`), and
`py/impl-notes/INTEGRATION.md` records every integration change.
