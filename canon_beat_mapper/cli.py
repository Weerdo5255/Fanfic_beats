"""The command line (design 9.4): serve (the default), list, export and import."""
from __future__ import annotations

import logging
import os
import re
import sys

from .api import export_file, zoom_arg
from .app import App, StartError, cant_use_data, wait_for_signal
from .errors import ApiError
from .example import EXAMPLE_ID, make_sample
from .jscompat import js_lower, lone_to_fffd
from .normalize import NOT_A_FILE, hydrate
from .ops import Ops
from .settings import Settings
from .store import DataDir, DataDirBusy, ProjectStore
from .undo import UndoStore

CMD = 'python -m canon_beat_mapper'
KINDS = ('svg', 'html', 'md', 'csv', 'json', 'report', 'reportzip')

HELP = '''Canon Beat Mapper

Usage: python -m canon_beat_mapper [command] [options]

Commands:
  serve                 Start the program and serve the page (the default)
  list                  List the projects in the data folder
  export PROJECT        Write one export of a project to a file
  import FILE...        Add project files to the data folder (with the server stopped)

Options for every command:
  --env <path>   Settings file (default: .env in the current folder)
  --data <dir>   Data folder (default: CBM_DATA_DIR in .env, else a "data" folder next to the settings file)
  -h, --help     Show help for a command

Settings (shell environment > .env > defaults): see .env.example.
'''

COMMON = '''  --env <path>   Settings file (default: .env in the current folder)
  --data <dir>   Data folder (default: CBM_DATA_DIR in .env, else a "data" folder next to the settings file)
  -h, --help     Show this help
'''

COMMAND_HELP = {
    'serve': '''Start Canon Beat Mapper and serve the page.

Usage: python -m canon_beat_mapper [serve] [options]

  --port <n>     Port to listen on (default: PORT in .env, else 8787)
  --host <addr>  Address to listen on (default: HOST in .env, else 127.0.0.1)
  --open         Open the page in your web browser once it is running
''' + COMMON + '''
Settings (shell environment > .env > defaults): see .env.example.
''',
    'list': '''List the projects in the data folder, newest first.

Usage: python -m canon_beat_mapper list [options]

''' + COMMON,
    'export': '''Write one export of a project to a file.

Usage: python -m canon_beat_mapper export PROJECT --format svg|html|md|csv|json|report|reportzip [options]

PROJECT is a project id, "example", or a project name.

  --format <kind>  svg, html, md, csv or json; report (the comparison report, HTML) or reportzip (the report
                   bundle, ZIP) (required)
  --zoom <z>       Zoom of the map in svg and html exports, 0.5 to 12 (default 1)
  -o <file>        Where to write it; "-" writes to standard output (default: the export's file name in the
                   current folder)
''' + COMMON,
    'import': '''Add project files to the data folder. Stop the server first, or import from the page while it runs.

Usage: python -m canon_beat_mapper import FILE... [options]

''' + COMMON,
}

# The options of each command: name -> whether it takes a value.
OPTIONS = {
    'serve': {'--port': True, '--host': True, '--open': False},
    'list': {},
    'export': {'--format': True, '--zoom': True, '-o': True},
    'import': {},
}
POSITIONAL = {'serve': 0, 'list': 0, 'export': 1, 'import': None}   # None: any number


class Usage(Exception):
    """A command-line mistake: the message, then the Run line, on stderr; exit 2."""


class Failed(Exception):
    """A command that cannot go on: the message alone on stderr; exit 1."""


def _parse(command: str, args: list[str]) -> tuple[dict, list[str]] | None:
    """The options (later ones win) and the positional arguments; None when help was asked for."""
    known = {'--env': True, '--data': True, **OPTIONS[command]}
    opts: dict = {}
    pos: list[str] = []
    i = 0
    while i < len(args):
        arg, val = args[i], None
        i += 1
        if arg in ('-h', '--help'):
            return None
        eq = arg.find('=')
        if arg.startswith('--') and eq > 0:
            arg, val = arg[:eq], arg[eq + 1:]
        if arg not in known:
            limit = POSITIONAL[command]
            if val is None and not arg.startswith('-') and (limit is None or len(pos) < limit):
                pos.append(arg)
                continue
            raise Usage(f'Unknown option: {args[i - 1] if val is None else arg}')
        if not known[arg]:
            if val is not None:
                raise Usage(f'Unknown option: {args[i - 1]}')
            opts[arg] = True
            continue
        if val is None:
            if i >= len(args):
                raise Usage(f'{arg} needs a value.')
            val = args[i]
            i += 1
        if arg == '--port' and not (re.fullmatch('[0-9]+', val, re.ASCII) and int(val) <= 65535):
            raise Usage(f'--port must be a number from 0 to 65535, not "{val}".')
        opts[arg] = val
    return opts, pos


def _settings(opts: dict) -> Settings:
    return Settings(os.path.abspath(opts.get('--env') or '.env'))


def _data_path(opts: dict) -> str:
    return _settings(opts).data_dir(opts.get('--data') or None)


def _cant_use(path: str, e: OSError) -> Failed:
    """The one-line error of a data folder that cannot be created, read or written."""
    return Failed(cant_use_data(path, e))


def _open_data(path: str) -> DataDir:
    """The data folder (projects/ is created if missing); Failed when it cannot be created or read."""
    try:
        return DataDir(path)
    except OSError as e:
        raise _cant_use(path, e) from None


# ---------------------------------------------------------------- commands

def _serve(opts: dict, pos: list[str]) -> int:
    logging.basicConfig(level=logging.WARNING, format='%(message)s')
    port = int(opts['--port']) if '--port' in opts else None
    app = App(os.path.abspath(opts.get('--env') or '.env'),
              {'port': port, 'host': opts.get('--host'), 'open': bool(opts.get('--open'))}, opts.get('--data') or None)
    try:
        app.start()
    except StartError as e:             # also a data folder that cannot be created or written
        print(e, file=sys.stderr)
        return 1
    sig = wait_for_signal(app)
    print(f'\n{sig}: shutting down.', flush=True)
    ended = app.stop()
    sys.stdout.flush()
    sys.stderr.flush()
    if not ended:
        os._exit(0)     # a job or a stream did not end in time: leave without waiting for its thread
    return 0


def _list(opts: dict, pos: list[str]) -> int:
    path = _data_path(opts)
    items = ProjectStore(_open_data(path), lambda ev: None).list() if os.path.isdir(path) else []
    if not items:
        print(f'No projects in {path}.')
    for it in items:
        name = lone_to_fffd(str(it['name']))       # a lone surrogate cannot be encoded for the terminal
        print(f'{it["id"]}  {it["updated"] or ""}  {it["nf"]} fanfic{"" if it["nf"] == 1 else "s"}  {name}')
    return 0


def _find(path: str, name: str) -> dict:
    """A stored project by id or name (exact, then ignoring case). A data folder that does not exist has none."""
    store = ProjectStore(_open_data(path), lambda ev: None) if os.path.isdir(path) else None
    if store and store.exists(name):
        return store.get(name)
    items = store.list() if store else []
    for match in (lambda it: it['name'] == name, lambda it: js_lower(str(it['name'])) == js_lower(name)):
        found = [it['id'] for it in items if match(it)]
        if len(found) > 1:
            raise ApiError(400, 'invalid', f'More than one project is called "{name}": {", ".join(found)}. Use the id.')
        if found:
            return store.get(found[0])
    raise ApiError(404, 'not_found', f'No project "{name}" in {path}.')


def _export(opts: dict, pos: list[str]) -> int:
    if not pos:
        raise Usage('Name the project to export: its id, "example" or its name.')
    kind = opts.get('--format')
    if kind not in KINDS:
        raise Usage('--format is required: svg, html, md, csv, json, report or reportzip.')
    try:
        p = hydrate(make_sample()) if pos[0] == EXAMPLE_ID else _find(_data_path(opts), pos[0])
        data, _, name, _ = export_file(p, kind, zoom=zoom_arg(opts.get('--zoom')))
    except ApiError as e:
        print(e.message, file=sys.stderr)
        return 1
    out = opts.get('-o') or name
    if out == '-':
        sys.stdout.buffer.write(data)
        sys.stdout.flush()
        return 0
    try:
        with open(out, 'wb') as f:
            f.write(data)
    except OSError as e:
        print(f'Could not write {out}: {e.strerror or e}', file=sys.stderr)
        return 1
    print(f'Wrote {out}.', file=sys.stderr)
    return 0


def _import(opts: dict, pos: list[str]) -> int:
    if not pos:
        raise Usage('Name at least one project file to import.')
    data = _open_data(_data_path(opts))
    try:
        data.lock(f'pid={os.getpid()} import')
    except DataDirBusy:
        print(f'The server is running on {data.path}. Stop the server first, or import from the page.',
              file=sys.stderr)
        return 1
    except OSError as e:
        raise _cant_use(data.path, e) from None
    ops = Ops(ProjectStore(data, lambda ev: None), UndoStore(), None, None)
    failed = False
    try:
        for file in pos:
            try:
                with open(file, 'rb') as f:
                    raw = f.read()
                try:
                    text = raw.decode('utf-8')
                except UnicodeDecodeError:
                    raise ApiError(400, 'invalid', NOT_A_FILE) from None
                r = ops.import_file(None, text)
                print(f'Imported “{lone_to_fffd(r["result"]["name"])}” as {r["pid"]}.')
            except ApiError as e:
                failed = True
                print(f'{file}: {e.message}', file=sys.stderr)
            except OSError as e:
                failed = True
                print(f'{file}: {e.strerror or e}', file=sys.stderr)
    finally:
        data.unlock()
    return 1 if failed else 0


COMMANDS = {'serve': _serve, 'list': _list, 'export': _export, 'import': _import}


def main(argv: list[str] | None = None) -> int:
    """Runs one command; returns the exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    named = bool(args) and not args[0].startswith('-')
    command = args.pop(0) if named else 'serve'
    if command not in COMMANDS:
        print(f'Unknown command: {command}\nRun: {CMD} --help', file=sys.stderr)
        return 2
    try:
        parsed = _parse(command, args)
        if parsed is None:
            sys.stdout.write(COMMAND_HELP[command] if named else HELP)
            return 0
        return COMMANDS[command](*parsed)
    except Usage as e:
        print(f'{e}\nRun: {CMD} {command} --help', file=sys.stderr)
        return 2
    except Failed as e:
        print(e, file=sys.stderr)
        return 1
