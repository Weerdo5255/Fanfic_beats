# Python port: working documents

Canon Beat Mapper has moved from the browser and Node version to a Python program that keeps the web page as its
display. These are the documents the port was planned and built from.

- `DECISIONS.md`: the design decisions, settled before the design was written.
- `DESIGN.md`: the full design (modules, data files, job queue, HTTP API, event stream, page changes, tests and the
  eight work packages in section 12).
- `spec/`: specs of the JavaScript version, function by function, that the port follows.
- `REPORT.md`: the comparison report (the `report` and `reportzip` exports), new in the port.

Paths in these documents that start with `/tmp/` or `/home/user/` point at the working folders the port was planned
in; the JavaScript source they refer to is `index.html` and `server.mjs` at commit 3e0c07b.

State: all eight work packages are written (WP1-WP8, with the frozen goldens of WP1b) and integrated: the whole test
suite is green, the HTTP API was exercised end to end, and the page was walked through in Chromium and compared with
the JavaScript version screen by screen. The JavaScript version (`index.html`, `server.mjs`, `package.json`,
`package-lock.json`, `test/*.mjs`) is removed from the repository (D26); it stays in the history at commit 3e0c07b.
