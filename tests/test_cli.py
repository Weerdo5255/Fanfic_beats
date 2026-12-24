"""The command line (design 9.4, 11.2): help texts, list, export, import, start refusals and exit codes."""
from __future__ import annotations

import errno
import io
import json
import os
import socket
import subprocess
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from canon_beat_mapper import cli
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.exports import build_export, local_date_text
from canon_beat_mapper.normalize import hydrate
from tests.api.conftest import REPO, STORY, Server

MAIN_HELP = '''Canon Beat Mapper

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


def run(capsys: pytest.CaptureFixture, *args: str) -> tuple[int, str, str]:
    code = cli.main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def project_file(p: dict) -> str:
    return json.dumps({'format': 'canon-beat-mapper', 'version': 1, 'exported': '2026-12-09T00:00:00.000Z',
                       'project': p})


def serve(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    """`serve` as a subprocess without the caller's engine settings, for starts that must be refused."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ANTHROPIC_', 'OLLAMA_', 'CBM_'))}
    env.update(HOME=str(tmp_path), ANTHROPIC_CONFIG_DIR=str(tmp_path))
    return subprocess.run([sys.executable, '-m', 'canon_beat_mapper', 'serve', '--env', str(tmp_path / '.env'),
                           *args], cwd=REPO, env=env, capture_output=True, text=True, timeout=60, check=False)


@pytest.fixture(scope='module')
def served(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    """A running server on its own data folder, with the example imported as project pcli1 (named "Shared"), a
    second project named "shared" and an unanalysed one."""
    workdir = tmp_path_factory.mktemp('cli')
    srv = Server(workdir, workdir / '.env', workdir / 'data').start()
    client = 'clientcli1'
    for pid, name in (('pcli1', 'Shared'), ('pcli2', 'shared'), ('pcli3', 'Twice'), ('pcli4', 'Twice')):
        p = make_sample()
        p.update(id=pid, name=name)
        assert srv.request('POST', f'/api/import?client={client}', project_file(p)).status == 200
    srv.ok('POST', '/api/projects', {'client': client, 'title': 'Bare', 'name': 'Bare', 'text': STORY})
    yield srv
    srv.stop()
    srv.check_locks()


def test_help_texts(capsys):
    for args in (('-h',), ('--help',), ('--port', '9', '--help')):
        assert run(capsys, *args) == (0, MAIN_HELP, '')
    for command in cli.COMMANDS:
        code, out, err = run(capsys, command, '--help')
        assert code == 0 and err == ''
        assert f'Usage: python -m canon_beat_mapper {"[serve]" if command == "serve" else command}' in out
        assert '--env <path>' in out and '--data <dir>' in out


def test_python_m_runs_the_cli():
    r = subprocess.run([sys.executable, '-m', 'canon_beat_mapper', '--help'], cwd=REPO, capture_output=True,
                       text=True, timeout=60, check=False)
    assert (r.returncode, r.stdout) == (0, MAIN_HELP)


@pytest.mark.parametrize('args, message, command', [
    (('--bogus',), 'Unknown option: --bogus', 'serve'),
    (('list', '--bogus=1'), 'Unknown option: --bogus', 'list'),
    (('list', 'extra'), 'Unknown option: extra', 'list'),
    (('serve', '--open=yes'), 'Unknown option: --open=yes', 'serve'),
    (('--port',), '--port needs a value.', 'serve'),
    (('list', '--data'), '--data needs a value.', 'list'),
    (('--port', '70000'), '--port must be a number from 0 to 65535, not "70000".', 'serve'),
    (('--port=8a',), '--port must be a number from 0 to 65535, not "8a".', 'serve'),
    (('export', 'example'), '--format is required: svg, html, md, csv, json, report or reportzip.', 'export'),
    (('export', 'example', '--format', 'pdf'), '--format is required: svg, html, md, csv, json, report or reportzip.',
     'export'),
    (('export', 'a', 'b', '--format', 'md'), 'Unknown option: b', 'export'),
])
def test_usage_errors_exit_2(capsys, args, message, command):
    assert run(capsys, *args) == (2, '', f'{message}\nRun: python -m canon_beat_mapper {command} --help\n')


def test_an_unknown_command_exits_2(capsys):
    assert run(capsys, 'frob') == (2, '', 'Unknown command: frob\nRun: python -m canon_beat_mapper --help\n')


def test_list(capsys, tmp_path, served):
    empty = tmp_path / 'nothing'
    assert run(capsys, 'list', '--data', str(empty)) == (0, f'No projects in {empty}.\n', '')
    code, out, err = run(capsys, 'list', '--data', str(served.data))
    assert code == 0 and err == ''
    lines = out.splitlines()
    listed = served.ok('GET', '/api/projects')['projects']
    assert lines == [f'{p["id"]}  {p["updated"]}  {p["nf"]} fanfic{"" if p["nf"] == 1 else "s"}  {p["name"]}'
                     for p in listed]
    assert any(line.endswith('  0 fanfics  Bare') for line in lines)


def test_list_reads_the_data_folder_from_the_env_file(capsys, tmp_path):
    (tmp_path / '.env').write_text('CBM_DATA_DIR=elsewhere\n', 'utf-8')
    code, out, _ = run(capsys, 'list', '--env', str(tmp_path / '.env'))
    assert (code, out) == (0, f'No projects in {tmp_path / "elsewhere"}.\n')


@pytest.mark.parametrize('kind', ['svg', 'html', 'md', 'csv', 'json', 'report', 'reportzip'])
def test_export_writes_the_routes_bytes(capsys, tmp_path, served, kind):
    out_file = tmp_path / f'out.{kind}'
    code, out, err = run(capsys, 'export', 'pcli1', '--format', kind, '--zoom', '2', '-o', str(out_file),
                         '--data', str(served.data))
    assert (code, out, err) == (0, '', f'Wrote {out_file}.\n')
    r = served.get(f'/api/projects/pcli1/export/{kind}?zoom=2')
    assert r.status == 200
    if kind == 'json':
        got, want = json.loads(out_file.read_bytes()), json.loads(r.body)
        assert got.pop('exported') and want.pop('exported') and got == want
    else:
        assert out_file.read_bytes() == r.body


def test_export_by_name_to_stdout_and_to_the_default_file(capsysbinary, tmp_path, served, monkeypatch):
    code = cli.main(['export', 'Bare', '--format', 'json', '-o', '-', '--data', str(served.data)])
    out, err = capsysbinary.readouterr()
    assert code == 0 and err == b'' and json.loads(out)['project']['name'] == 'Bare'
    monkeypatch.chdir(tmp_path)
    code = cli.main(['export', 'example', '--format=md', '--data', str(served.data)])
    out, err = capsysbinary.readouterr()
    name = served.get('/api/projects/example/export/md').headers['content-disposition'].split('"')[1]
    assert (code, out, err) == (0, b'', f'Wrote {name}.\n'.encode())
    assert (tmp_path / name).read_bytes() == served.get('/api/projects/example/export/md').body


EXAMPLE_REPORT = 'romeo-and-juliet-three-fics-compared-comparison-report'


def test_export_help_names_the_report_kinds(capsys):
    code, out, _ = run(capsys, 'export', '--help')
    assert code == 0
    usage = 'Usage: python -m canon_beat_mapper export PROJECT --format svg|html|md|csv|json|report|reportzip [options]'
    assert usage + '\n' in out
    assert ('  --format <kind>  svg, html, md, csv or json; report (the comparison report, HTML) or reportzip (the '
            'report\n                   bundle, ZIP) (required)\n') in out
    assert '  --zoom <z>       Zoom of the map in svg and html exports, 0.5 to 12 (default 1)\n' in out


@pytest.mark.parametrize('kind, ext', [('report', 'html'), ('reportzip', 'zip')])
def test_export_of_the_example_report(capsysbinary, tmp_path, monkeypatch, kind, ext):
    """The example's comparison report to a file, to the default file name and to standard output: the bytes of
    build_export with the CLI's date text."""
    p = hydrate(make_sample())
    out_file = tmp_path / f'out.{ext}'
    assert cli.main(['export', 'example', '--format', kind, '-o', str(out_file)]) == 0
    assert capsysbinary.readouterr() == (b'', f'Wrote {out_file}.\n'.encode())
    want, _, name = build_export(p, kind, date_text=local_date_text(), now_iso='x')
    if out_file.read_bytes() != want:       # midnight passed between the two: the date text changed
        want = build_export(p, kind, date_text=local_date_text(), now_iso='x')[0]
    assert out_file.read_bytes() == want and name == f'{EXAMPLE_REPORT}.{ext}'
    monkeypatch.chdir(tmp_path)
    assert cli.main(['export', 'example', f'--format={kind}', '--zoom', '3']) == 0      # --zoom is ignored
    assert capsysbinary.readouterr() == (b'', f'Wrote {name}.\n'.encode())
    assert (tmp_path / name).read_bytes() == out_file.read_bytes()
    assert cli.main(['export', 'example', '--format', kind, '-o', '-']) == 0
    out, err = capsysbinary.readouterr()
    assert (out, err) == (out_file.read_bytes(), b'')
    if kind == 'reportzip':                  # the ZIP bytes go to standard output untouched
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            assert z.testzip() is None
            assert z.namelist()[:3] == [f'{EXAMPLE_REPORT}/{n}' for n in ('README.txt', 'report.html', 'summary.md')]
    else:
        assert out.startswith(b'<!DOCTYPE html>')


def test_export_of_a_stored_report_by_name(capsysbinary, tmp_path, served, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for kind, name in (('report', 'shared-comparison-report.html'), ('reportzip', 'shared-comparison-report.zip')):
        assert cli.main(['export', 'Shared', '--format', kind, '--data', str(served.data)]) == 0
        assert capsysbinary.readouterr() == (b'', f'Wrote {name}.\n'.encode())
        r = served.get(f'/api/projects/pcli1/export/{kind}')
        assert r.headers['content-disposition'] == f'attachment; filename="{name}"'
        assert (tmp_path / name).read_bytes() == r.body
    assert cli.main(['export', 'Bare', '--format', 'reportzip', '-o', '-', '--data', str(served.data)]) == 1
    assert capsysbinary.readouterr() == (b'', b'Analyse the original first.\n')


def test_export_name_rules_and_failures(capsys, served):
    data = str(served.data)
    listed = [p['id'] for p in served.ok('GET', '/api/projects')['projects']]     # the ids come in list order
    shared = ', '.join(x for x in listed if x in ('pcli1', 'pcli2'))
    code, _, err = run(capsys, 'export', 'SHARED', '--format', 'csv', '-o', '-', '--data', data)
    assert (code, err) == (1, f'More than one project is called "SHARED": {shared}. Use the id.\n')
    code, out, _ = run(capsys, 'export', 'Shared', '--format', 'json', '-o', '-', '--data', data)
    assert code == 0 and json.loads(out)['project']['id'] == 'pcli1'     # an exact name wins over case
    twice = ', '.join(x for x in listed if x in ('pcli3', 'pcli4'))
    code, _, err = run(capsys, 'export', 'Twice', '--format', 'csv', '--data', data)
    assert (code, err) == (1, f'More than one project is called "Twice": {twice}. Use the id.\n')
    code, _, err = run(capsys, 'export', 'Nope', '--format', 'csv', '--data', data)
    assert (code, err) == (1, f'No project "Nope" in {served.data}.\n')
    code, _, err = run(capsys, 'export', 'Bare', '--format', 'svg', '--data', data)
    assert (code, err) == (1, 'Analyse the original first.\n')


def test_import_is_refused_while_a_server_uses_the_folder(capsys, tmp_path, served):
    f = tmp_path / 'p.json'
    f.write_text(project_file(make_sample()), 'utf-8')
    code, out, err = run(capsys, 'import', str(f), '--data', str(served.data))
    assert (code, out) == (1, '')
    assert err == f'The server is running on {served.data}. Stop the server first, or import from the page.\n'


def test_import(capsys, tmp_path):
    data = tmp_path / 'data'
    good = tmp_path / 'good.json'
    p = make_sample()
    p.update(id='pgood1', name='Good one')
    good.write_text(project_file(p), 'utf-8')
    bad = tmp_path / 'bad.json'
    bad.write_bytes(b'\xff\xfe')
    code, out, err = run(capsys, 'import', str(good), '--data', str(data))
    assert (code, out, err) == (0, 'Imported “Good one” as pgood1.\n', '')
    code, out, err = run(capsys, 'import', str(good), str(bad), str(tmp_path / 'missing.json'), '--data', str(data))
    assert code == 1
    assert out.startswith('Imported “Good one (imported)” as p') and out.count('\n') == 1
    assert err == (f'{bad}: That file is not a project file.\n'
                   f'{tmp_path / "missing.json"}: No such file or directory\n')
    assert len(os.listdir(data / 'projects')) == 2
    code, out, _ = run(capsys, 'list', '--data', str(data))
    assert code == 0 and len(out.splitlines()) == 2
    assert run(capsys, 'import', '--data', str(data))[0] == 2


def test_list_and_import_write_lone_surrogates_in_names_as_fffd(tmp_path):
    """A name with a lone surrogate (JSON allows one) is printed with U+FFFD in its place. A subprocess, because
    capsys would accept the surrogate that the real standard output cannot encode."""
    data = tmp_path / 'data'
    files = []
    for pid, name in (('plone1', 'Name \ud83c end'), ('pgood1', 'Good one')):
        p = make_sample()
        p.update(id=pid, name=name)
        files.append(tmp_path / f'{pid}.json')
        files[-1].write_text(project_file(p), 'utf-8')
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}

    def cli_run(*args: str) -> tuple[int, str, str]:
        r = subprocess.run([sys.executable, '-m', 'canon_beat_mapper', *args, '--env', str(tmp_path / '.env'),
                            '--data', str(data)], cwd=REPO, env=env, capture_output=True, timeout=60, check=False)
        return r.returncode, r.stdout.decode('utf-8'), r.stderr.decode('utf-8')

    assert cli_run('import', *map(str, files)) == \
        (0, 'Imported “Name � end” as plone1.\nImported “Good one” as pgood1.\n', '')
    code, out, err = cli_run('list')
    assert (code, err) == (0, '') and 'Name � end' in out and len(out.splitlines()) == 2


def test_serve_refuses_a_folder_in_use_and_a_port_in_use(served, tmp_path):
    r = serve(tmp_path, '--port', '0', '--data', str(served.data))
    assert r.returncode == 1 and r.stdout == ''
    assert r.stderr.startswith(f'Another Canon Beat Mapper server is using {served.data} (pid=')
    assert r.stderr.endswith('). Stop it first, or use --data to pick another folder.\n')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        s.listen()
        port = s.getsockname()[1]
        r = serve(tmp_path, '--port', str(port), '--data', str(tmp_path / 'data'))
    assert r.returncode == 1
    assert r.stderr == (f'Port {port} is already in use on 127.0.0.1. Stop the other program, or pick another port, '
                        f'e.g.: python -m canon_beat_mapper --port {port + 1} (or set PORT in .env)\n')
    assert Path(tmp_path / 'data' / '.lock').exists()
    r = serve(tmp_path, '--port', '0', '--host', 'no-such-host.invalid', '--data', str(tmp_path / 'data'))
    assert (r.returncode, r.stderr) == (1, ("Can't listen on HOST=no-such-host.invalid: this machine has no such "
                                            'address. Use 127.0.0.1.\n'))


def test_a_data_folder_that_cannot_be_made_is_one_line_and_exit_1(capsys, tmp_path):
    """A file where the data folder should be: serve and import name the folder and the system's reason (no
    traceback); list and export find no projects there."""
    file = tmp_path / 'a-file'
    file.write_text('', 'utf-8')
    line = f"Can't use the data folder {file}: {os.strerror(errno.ENOTDIR)}.\n"
    r = serve(tmp_path, '--port', '0', '--data', str(file))
    assert (r.returncode, r.stdout, r.stderr) == (1, '', line)
    f = tmp_path / 'p.json'
    f.write_text(project_file(make_sample()), 'utf-8')
    assert run(capsys, 'import', str(f), '--data', str(file)) == (1, '', line)
    assert run(capsys, 'list', '--data', str(file)) == (0, f'No projects in {file}.\n', '')
    assert run(capsys, 'export', 'Romeo', '--format', 'md', '--data', str(file)) == \
        (1, '', f'No project "Romeo" in {file}.\n')


@pytest.mark.skipif(not os.path.isdir('/proc/self'), reason='needs /proc')
def test_a_data_folder_that_cannot_be_written_is_one_line_and_exit_1(capsys, tmp_path):
    """A folder that exists but where projects/ cannot be made (/proc refuses every mkdir), and one that does not
    exist and cannot be made."""
    for data in ('/proc/self', '/proc/cbm-data'):
        line = f"Can't use the data folder {data}: {os.strerror(errno.ENOENT)}.\n"
        r = serve(tmp_path, '--port', '0', '--data', data)
        assert (r.returncode, r.stdout, r.stderr) == (1, '', line)
        assert run(capsys, 'import', str(tmp_path / 'p.json'), '--data', data) == (1, '', line)
    line = f"Can't use the data folder /proc/self: {os.strerror(errno.ENOENT)}.\n"
    assert run(capsys, 'list', '--data', '/proc/self') == (1, '', line)
    assert run(capsys, 'export', 'Romeo', '--format', 'md', '--data', '/proc/self') == (1, '', line)


def test_export_of_the_example_leaves_the_data_folder_alone(capsysbinary, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = tmp_path / 'a-file'
    file.write_text('', 'utf-8')
    for data in ((), ('--data', str(tmp_path / 'new')), ('--data', str(file))):
        code = cli.main(['export', 'example', '--format', 'md', '-o', '-', *data])
        out, err = capsysbinary.readouterr()
        assert (code, err) == (0, b'') and out.startswith(b'# ')
    assert sorted(os.listdir(tmp_path)) == ['a-file']


def test_export_of_a_project_file_of_the_wrong_shape_is_one_line(capsys, tmp_path):
    data = tmp_path / 'data'
    (data / 'projects').mkdir(parents=True)
    path = data / 'projects' / 'pshape2.json'
    path.write_text(project_file({'id': 'pshape2', 'originalId': 's1', 'ficIds': ['s1'],
                                  'stories': {'s1': {'role': 'original', 'text': 5, 'an': 'yes'}}}), 'utf-8')
    code, out, err = run(capsys, 'export', 'pshape2', '--format', 'md', '-o', '-', '--data', str(data))
    assert (code, out, err.count('\n')) == (1, '', 1) and err.startswith(f'Could not read {path}: ')
    assert run(capsys, 'list', '--data', str(data)) == (0, f'No projects in {data}.\n', '')
