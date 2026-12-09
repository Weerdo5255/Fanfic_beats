# Python port: working documents

Work in progress on this branch: Canon Beat Mapper is being moved from the browser and Node version to a Python
program that keeps the web page as its display.

- `DECISIONS.md`: the design decisions, settled before the design was written.
- `DESIGN.md`: the full design (modules, data files, job queue, HTTP API, event stream, page changes, tests and the
  eight work packages in section 12).
- `spec/`: specs of the JavaScript version, function by function, that the port follows.

Paths in these documents that start with `/tmp/` or `/home/user/` point at the working folders the port was planned
in; the JavaScript source they refer to is `index.html` and `server.mjs` at commit 3e0c07b.

Done so far: work package WP1a in part (`canon_beat_mapper/jscompat.py`, `model.py`, `errors.py`, `example.py`, and
their tests, with provisional golden outputs from the JavaScript in `tests/golden/`). Next: finish WP1a, then WP2-WP8.
