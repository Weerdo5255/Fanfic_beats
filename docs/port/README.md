# Python port: working documents

Work in progress on this branch: Canon Beat Mapper is being moved from the browser and Node version to a Python
program that keeps the web page as its display.

- `DECISIONS.md`: the design decisions, settled before the design was written.
- `DESIGN.md`: the full design (modules, data files, job queue, HTTP API, event stream, page changes, tests and the
  eight work packages in section 12).
- `spec/`: specs of the JavaScript version, function by function, that the port follows.

Paths in these documents that start with `/tmp/` or `/home/user/` point at the working folders the port was planned
in; the JavaScript source they refer to is `index.html` and `server.mjs` at commit 3e0c07b.

State: all eight work packages are written (WP1-WP8, with the frozen goldens of WP1b); integration is under way
(cross-package requests settled in `DESIGN.md`, the whole test suite green, the HTTP API exercised end to end).
The JavaScript files at the repository root are removed at the end of the integration.
