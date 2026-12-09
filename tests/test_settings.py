"""settings: the .env parser and writer, JS Number(), host normalisation, precedence, validation (server.md 4-5, 11.1,
6.8.4; server tests 1, 2, 15, 16 and 19 at the Settings level).

The tables were run through fix3 server.mjs's own parseEnv, formatEnvValue, updateEnvText and intIn, and through
Node's Number(), on Node 22.
"""
from __future__ import annotations

import math
import os
import stat
from pathlib import Path

import pytest

from canon_beat_mapper import settings as S
from canon_beat_mapper.errors import ApiError
from canon_beat_mapper.providers.anthropic import bump_effort, fit_effort

INF, NAN = math.inf, 'NaN'
REPO = Path(__file__).resolve().parent.parent

# (text, the object Node's parseEnv returned)
PARSE_CASES = [
    ('A="abc\nB=\'abc\nC=#x\nD= #x\nE=a #b #c\nF="a\\qb"\nH="x"  # c\nI=\'x\' # c\nJ = spaced value \nexport   K=1\n  M=3\nN="a\\\\nb"\nO=a\tb\nP=x\xa0#y\nR==x\nS=a\rb',
     {'A': '"abc', 'B': "'abc", 'C': '#x', 'D': '', 'E': 'a', 'F': 'aqb', 'H': 'x', 'I': 'x', 'J': 'spaced value', 'K': '1', 'M': '3', 'N': 'a\\nb', 'O': 'a\tb', 'P': 'x', 'R': '=x'}),
    ('exportL=2\nexport =1\n1Q=bad\n\ufeffBOM=1\n\u2028LS=2\nT="x" trailing\nU="a\\"b" # c\nV=\'\'\nW=""\nX="unterminated \\" # c\nY=a#b\nZ=a\t#b',
     {'exportL': '2', 'export': '1', 'BOM': '1', 'LS': '2', 'T': 'x', 'U': 'a"b', 'V': '', 'W': '', 'X': '"unterminated \\"', 'Y': 'a#b', 'Z': 'a'}),
    ('A=1\r\nB=2\r\nC="x\\ty"\r\n# c\r\n',
     {'A': '1', 'B': '2', 'C': 'x\ty'}),
    ('K=éè 😀 # c\nL="😀\\😀"\nM=x\u2028y\nN=\x0bv\x0b\nO=\x1cv\x1c\nP=\x85v',
     {'K': 'éè 😀', 'L': '😀😀', 'N': 'v', 'O': '\x1cv\x1c', 'P': '\x85v'}),
]
# (value, what Node's formatEnvValue wrote, what parseEnv read back from `K=<written>`; None: no K)
FORMAT_CASES = [
    ('', '', ''),
    ('plain', 'plain', 'plain'),
    ('x=y', 'x=y', 'x=y'),
    ('$HOME', '$HOME', '$HOME'),
    ('`cmd`', '`cmd`', '`cmd`'),
    ('é', 'é', 'é'),
    ('a b', '"a b"', 'a b'),
    ('a#b', '"a#b"', 'a#b'),
    ('a"b', '"a\\"b"', 'a"b'),
    ("a'b", '"a\'b"', "a'b"),
    ('a\\b', '"a\\\\b"', 'a\\b'),
    ('a\nb', '"a\\nb"', 'a\nb'),
    ('a\rb', '"a\\rb"', 'a\rb'),
    ('a\tb', '"a\\tb"', 'a\tb'),
    (' lead', '" lead"', ' lead'),
    ('trail ', '"trail "', 'trail '),
    ('\xa0nb', '"\xa0nb"', '\xa0nb'),
    ('#', '"#"', '#'),
    ('"', '"\\""', '"'),
    ("'", '"\'"', "'"),
    ('\\', '"\\\\"', '\\'),
    ('x\u2028y', '"x\u2028y"', None),
    ('\ufeffbom', '"\ufeffbom"', '\ufeffbom'),
    ('a\x0bb', '"a\x0bb"', 'a\x0bb'),
    ('😀 x', '"😀 x"', '😀 x'),
    ('\x1cfs', '\x1cfs', '\x1cfs'),
]
UPDATE_CASES = [
    ('A=1\nA=2 # c\nB = 3\n  export  C="q" # cc\n', {'A': 'x', 'B': 'y y', 'C': '', 'D': 'new'},
     'A=x\nA=x # c\nB="y y"\n  export  C= # cc\nD=new\n'),
    ('A=1\r\nB=2\r\n', {'B': '3', 'Z': '4'},
     'A=1\r\nB=3\r\nZ=4\r\n'),
    ('', {'A': '1'},
     'A=1\n'),
    ('A=1', {'A': '2'},
     'A=2\n'),
    ('A=1\n\n\n', {'A': '2'},
     'A=2\n\n\n'),
    ('# header\nexport K0=old # note\nOTHER=1\n', {'K0': 'plain', 'K1': 'a b', 'K2': '#x'},
     '# header\nexport K0=plain # note\nOTHER=1\nK1="a b"\nK2="#x"\n'),
    ('A=1\nB=2\r\nC=3\n', {'C': 'q"q'},
     'A=1\r\nB=2\r\nC="q\\"q"\r\n'),
    ('X= # note\nY=1', {'X': 'v', 'Y': ''},
     'X=v # note\nY=\n'),
]
INT_CASES = [
    ('', 1, 64, 4, 4),
    (' ', 1, 64, 4, 4),
    ('8', 1, 64, 4, 8),
    (' 8 ', 1, 64, 4, 8),
    ('0x10', 1, 64, 4, 16),
    ('0X10', 1, 64, 4, 16),
    ('0b11', 1, 64, 4, 3),
    ('0o7', 1, 64, 4, 7),
    ('0O7', 1, 64, 4, 7),
    ('1e1', 1, 64, 4, 10),
    ('1E1', 1, 64, 4, 10),
    ('+5', 1, 64, 4, 5),
    ('-5', 1, 64, 4, 4),
    ('5.0', 1, 64, 4, 5),
    ('.5e1', 1, 64, 4, 5),
    ('5.', 1, 64, 4, 5),
    ('1_000', 1, 64, 4, 4),
    ('12abc', 1, 64, 4, 4),
    ('Infinity', 1, 64, 4, 4),
    ('-0', 1, 64, 4, 4),
    ('0', 1, 64, 4, 4),
    ('64', 1, 64, 4, 64),
    ('65', 1, 64, 4, 4),
    ('6.5', 1, 64, 4, 4),
    ('0x', 1, 64, 4, 4),
    ('0b2', 1, 64, 4, 4),
    ('00012', 1, 64, 4, 12),
    ('1e-1', 1, 64, 4, 4),
    ('\xa08\xa0', 1, 64, 4, 8),
    ('\ufeff8', 1, 64, 4, 8),
    ('\u20288', 1, 64, 4, 8),
    ('\x1c8', 1, 64, 4, 4),
    ('٣', 1, 64, 4, 4),
    ('８', 1, 64, 4, 4),
    ('-0', 0, 65535, 8787, 0),
    ('0', 0, 65535, 8787, 0),
    ('65535', 0, 65535, 8787, 65535),
    ('65536', 0, 65535, 8787, 8787),
    ('0xffff', 0, 65535, 8787, 65535),
]
NUMBER_CASES = [
    ('', 0),
    (' ', 0),
    ('0x10', 16),
    ('-0x10', NAN),
    ('+0x10', NAN),
    ('1e3', 1000),
    ('.5', 0.5),
    ('5.', 5),
    ('.', NAN),
    ('+.5', 0.5),
    ('1e', NAN),
    ('e1', NAN),
    ('1_0', NAN),
    ('Infinity', INF),
    ('-Infinity', -INF),
    ('+Infinity', INF),
    ('infinity', NAN),
    ('inf', NAN),
    ('nan', NAN),
    ('NaN', NAN),
    ('0b101', 5),
    ('0o17', 15),
    ('0xG', NAN),
    ('  12  ', 12),
    ('1e400', INF),
    ('-1e400', -INF),
    ('0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff', INF),
]


# ---------------------------------------------------------------- parser and writer (server test 1)

@pytest.mark.parametrize('text,want', PARSE_CASES)
def test_parse_env(text, want):
    assert S.parse_env(text) == want


@pytest.mark.parametrize('value,written,read_back', FORMAT_CASES)
def test_format_env_value(value, written, read_back):
    assert S.format_env_value(value) == written
    assert S.parse_env('K=' + written).get('K') == read_back


@pytest.mark.parametrize('text,updates,want', UPDATE_CASES)
def test_update_env_text(text, updates, want):
    assert S.update_env_text(text, updates) == want


def test_parser_reads_back_what_the_writer_writes():
    values = ['plain', 'with space', 'hash#inside', 'say "hi"', "it's", 'back\\slash', 'mix "a" #b \\c \'d\'', '',
              'a=b', '!#$%&()*+,-./:;<=>?@[]^_`{|}~']
    updates = {f'K{i}': v for i, v in enumerate(values)}
    text = S.update_env_text('# header\nexport K0=old # note\nOTHER=1\n', updates)
    assert text.startswith('# header\nexport K0=plain # note\nOTHER=1\n')
    assert S.parse_env(text) == {'K0': 'plain', 'OTHER': '1', **{k: v for k, v in updates.items() if k != 'K0'}}
    assert S.parse_env('A=\'single # quoted\'\nB=x # comment\n  export C = "q\\"" # c\nD=\nE= # only a comment\n') \
        == {'A': 'single # quoted', 'B': 'x', 'C': 'q"', 'D': '', 'E': ''}
    assert S.format_env_value('simple-value') == 'simple-value'


# ---------------------------------------------------------------- JS Number() and intIn

@pytest.mark.parametrize('value,lo,hi,dflt,want', INT_CASES)
def test_int_in(value, lo, hi, dflt, want):
    assert S.int_in(value, lo, hi, dflt) == want


@pytest.mark.parametrize('value,want', NUMBER_CASES)
def test_js_number(value, want):
    got = S.js_number(value)
    assert math.isnan(got) if want == NAN else got == want


def test_int_in_non_strings():
    assert S.int_in(None, 1, 64, 4) == 4
    assert S.int_in(8, 1, 64, 4) == 8
    assert S.int_in(8.5, 1, 64, 4) == 4


# ---------------------------------------------------------------- helpers (server test 2)

@pytest.mark.parametrize('raw,want', [
    ('', 'http://127.0.0.1:11434'), ('  ', 'http://127.0.0.1:11434'), (None, 'http://127.0.0.1:11434'),
    ('0.0.0.0', 'http://127.0.0.1:11434'), ('0.0.0.0:11500', 'http://127.0.0.1:11500'),
    ('myhost:8080', 'http://myhost:8080'), ('myhost:80', 'http://myhost:11434'), ('http://myhost:80', 'http://myhost'),
    ('https://x:443', 'https://x'), ('localhost', 'http://localhost:11434'), ('[::]', 'http://[::1]:11434'),
    ('[::]:9000', 'http://[::1]:9000'), ('http://[::]:11434/', 'http://[::1]:11434'),
    ('http://user:pw@h:1/p/?q=1#x', 'http://h:1/p'), ('HTTP://Ollama.Example.COM/api/', 'http://ollama.example.com/api'),
    ('127.1', 'http://127.0.0.1:11434'), ('ollama.com/', 'http://ollama.com:11434'),
    ('https://ollama.com/', 'https://ollama.com'), ('bad host name', 'bad host name'), ('http://', 'http:'),
    ('http://127.0.0.1:11434', 'http://127.0.0.1:11434'),
])
def test_normalize_ollama_host(raw, want):
    assert S.normalize_ollama_host(raw) == want


def test_effort_helpers():
    assert [bump_effort(e) for e in ('low', 'medium', 'high', 'xhigh', 'max')] == ['medium', 'high', 'xhigh', 'max',
                                                                                    'max']
    assert bump_effort('') == 'high'
    assert bump_effort('odd') == 'odd'
    no_x = {'supported': True, 'low': {'supported': True}, 'medium': {'supported': True},
            'high': {'supported': True}, 'xhigh': None, 'max': {'supported': True}}
    assert fit_effort('xhigh', no_x) == 'high'
    assert fit_effort('max', no_x) == 'max'
    assert fit_effort('high', {'supported': False}) == ''
    assert fit_effort('xhigh', None) == 'xhigh'
    assert fit_effort('', no_x) == ''
    assert fit_effort('odd', no_x) == ''


# ---------------------------------------------------------------- build_config

def test_build_config_defaults():
    cfg = S.build_config({}, {}, {})
    assert cfg == {
        'port': 8787, 'host': '127.0.0.1', 'allowedHosts': [],
        'anthropic': {'apiKey': '', 'model': 'claude-opus-5-5', 'effort': 'high', 'maxTokens': 64000, 'baseUrl': '',
                      'concurrency': 4},
        'ollama': {'host': 'http://127.0.0.1:11434', 'model': '', 'apiKey': '', 'numCtx': 16384, 'concurrency': 1,
                   'keepAlive': '10m', 'idleTimeoutMs': 900_000},
        'dataDir': ''}


def test_build_config_values():
    cfg = S.build_config({'ANTHROPIC_EFFORT': ' XHIGH ', 'ANTHROPIC_MODEL': '  ', 'OLLAMA_KEEP_ALIVE': '-1',
                          'OLLAMA_IDLE_TIMEOUT_SEC': '1.5', 'ALLOWED_HOSTS': ' Foo.Example , ,[::1]:80,bar ',
                          'HOST': '[::1]', 'PORT': '0x50'}, {}, {})
    assert cfg['anthropic']['effort'] == 'xhigh'
    assert cfg['anthropic']['model'] == 'claude-opus-5-5'
    assert cfg['ollama']['keepAlive'] == -1
    assert cfg['ollama']['idleTimeoutMs'] == 1500
    assert cfg['host'] == '::1' and cfg['port'] == 80
    assert cfg['allowedHosts'][0] == 'foo.example' and 'bar' in cfg['allowedHosts']
    assert S.build_config({'ANTHROPIC_EFFORT': 'extreme'}, {}, {})['anthropic']['effort'] == 'high'
    assert S.build_config({'ANTHROPIC_EFFORT': ''}, {}, {})['anthropic']['effort'] == ''
    assert S.build_config({'OLLAMA_IDLE_TIMEOUT_SEC': '-1'}, {}, {})['ollama']['idleTimeoutMs'] == 900_000
    assert S.build_config({'OLLAMA_KEEP_ALIVE': '1h'}, {}, {})['ollama']['keepAlive'] == '1h'


def test_template_files():
    example = (REPO / '.env.example').read_bytes()
    assert (REPO / 'canon_beat_mapper' / 'data' / 'env.example').read_bytes() == example
    assert list(S.parse_env(example.decode('utf-8'))) == list(S.DEFAULTS)
    assert S.parse_env(example.decode('utf-8')) == S.DEFAULTS
    assert list(S.DEFAULTS)[-1] == 'CBM_DATA_DIR'


# ---------------------------------------------------------------- Settings

def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding='utf-8', newline='')


def test_precedence(tmp_path):
    env = tmp_path / '.env'
    _write(env, 'PORT=9000\nHOST=0.0.0.0\nOLLAMA_MODEL=from-file\nOLLAMA_NUM_CTX=8192\nANTHROPIC_MODEL=file-model\n')
    shell = {'PORT': '1234', 'HOST': '10.0.0.1', 'OLLAMA_NUM_CTX': '4096', 'ANTHROPIC_MODEL': '', 'UNRELATED': 'x',
             'OLLAMA_IDLE_TIMEOUT_SEC': '1'}
    st = S.Settings(str(env), {}, shell)
    cfg = st.config()
    assert (cfg['port'], cfg['host']) == (9000, '0.0.0.0')           # HOST and PORT come only from the file
    assert cfg['ollama']['numCtx'] == 4096                             # the shell wins
    assert cfg['ollama']['model'] == 'from-file'
    assert cfg['anthropic']['model'] == 'file-model'                   # an empty shell value does not count
    assert cfg['ollama']['idleTimeoutMs'] == 1000
    assert st.overridden() == ['OLLAMA_NUM_CTX', 'OLLAMA_IDLE_TIMEOUT_SEC']
    cli = S.Settings(str(env), {'port': 5555, 'host': '127.0.0.2'}, shell).config()
    assert (cli['port'], cli['host']) == (5555, '127.0.0.2')
    assert 'OLLAMA_MODEL' not in os.environ or os.environ['OLLAMA_MODEL'] != 'from-file'


def test_hand_edit_is_picked_up(tmp_path):
    env = tmp_path / '.env'
    _write(env, 'OLLAMA_MODEL=mock-llm:1b\n')
    st = S.Settings(str(env), {}, {})
    seen: list = []
    st.on_change = seen.append
    assert st.config()['ollama']['model'] == 'mock-llm:1b'
    assert seen == []                                                  # the first read is no change
    _write(env, 'OLLAMA_MODEL=mock-llm:8b\n')                          # same size
    os.utime(env, ns=(1, 1))
    assert st.config()['ollama']['model'] == 'mock-llm:8b'
    assert seen == [['ollama']]
    assert st.config() is st.config()                                  # cached while the file is unchanged
    _write(env, 'OLLAMA_MODEL=mock-llm:8b\nPORT=1\n')
    st.config()
    assert seen == [['ollama'], []]                                    # a change outside both providers
    env.unlink()
    assert st.config()['ollama']['model'] == '' and not st.env_exists()
    assert seen[-1] == ['ollama']


def test_write_keeps_lines_and_mode(tmp_path):
    env = tmp_path / '.env'
    original = '# my settings\nUNRELATED="keep me"\nexport OLLAMA_HOST=http://old:1\n\n'
    _write(env, original)
    st = S.Settings(str(env), {}, {})
    st.config()
    seen: list = []
    st.on_change = seen.append
    key = 'sk-secret_"#key"'
    st.write(S.validate_settings({'anthropic': {'model': 'claude-x', 'effort': 'max', 'apiKey': key},
                                  'ollama': {'host': 'http://new:2/', 'model': 'mock-llm:8b', 'numCtx': 8192,
                                             'concurrency': 2}}))
    text = env.read_text(encoding='utf-8')
    assert text.startswith('# my settings\nUNRELATED="keep me"\nexport OLLAMA_HOST=http://new:2\n\n')
    assert '\nOLLAMA_MODEL=mock-llm:8b\n' in text
    assert S.parse_env(text)['ANTHROPIC_API_KEY'] == key
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ['.env']
    cfg = st.config()
    assert cfg['anthropic']['apiKey'] == key and cfg['ollama']['concurrency'] == 2
    assert seen == [['anthropic', 'ollama']]
    st.write(S.validate_settings({'anthropic': {'clearKey': True}}))
    assert '\nANTHROPIC_API_KEY=\n' in env.read_text(encoding='utf-8')
    assert st.config()['anthropic']['apiKey'] == ''


def test_write_without_env_file_starts_from_template(tmp_path):
    env = tmp_path / '.env'
    shell = {'OLLAMA_NUM_CTX': '4096'}
    st = S.Settings(str(env), {}, shell)
    assert not st.env_exists() and st.env_writable()
    assert st.config()['ollama']['model'] == ''
    st.write({'OLLAMA_MODEL': 'mock-llm:1b', 'OLLAMA_NUM_CTX': '8192'})
    text = env.read_text(encoding='utf-8')
    assert '# Claude model ID.\nANTHROPIC_MODEL=claude-opus-5-5\n' in text
    assert '\nOLLAMA_NUM_CTX=8192\n' in text
    assert st.env_exists()
    assert st.config()['ollama']['numCtx'] == 4096                     # the shell still wins
    assert st.config()['ollama']['model'] == 'mock-llm:1b'
    assert stat.S_IMODE(env.stat().st_mode) == 0o600


def test_write_prefers_the_example_next_to_the_env_file(tmp_path):
    _write(tmp_path / '.env.example', '# local template\nOLLAMA_MODEL=\n')
    st = S.Settings(str(tmp_path / '.env'), {}, {})
    st.write({'OLLAMA_MODEL': 'x'})
    assert (tmp_path / '.env').read_text(encoding='utf-8') == '# local template\nOLLAMA_MODEL=x\n'


def test_write_failure(tmp_path):
    st = S.Settings(str(tmp_path / 'missing' / '.env'), {}, {})
    assert not st.env_writable()
    with pytest.raises(ApiError) as e:
        st.write({'OLLAMA_MODEL': 'x'})
    assert (e.value.status, e.value.code) == (500, 'write_failed')
    assert e.value.message.startswith(f'Could not write {tmp_path / "missing" / ".env"}: ')


def test_write_stores_lone_surrogates_as_replacement(tmp_path):
    st = S.Settings(str(tmp_path / '.env'), {}, {})
    st.write({'OLLAMA_MODEL': 'a\ud800b'})
    assert st.config()['ollama']['model'] == 'a�b'


def test_data_dir(tmp_path):
    env = tmp_path / 'conf' / '.env'
    env.parent.mkdir()
    st = S.Settings(str(env), {}, {})
    assert st.data_dir(None) == str(tmp_path / 'conf' / 'data')
    assert st.data_dir('rel') == os.path.abspath('rel')
    _write(env, 'CBM_DATA_DIR=../store\n')
    st.config()
    assert st.data_dir(None) == os.path.abspath(tmp_path / 'store')
    shell = S.Settings(str(env), {}, {'CBM_DATA_DIR': str(tmp_path / 'abs')})
    assert shell.data_dir(None) == str(tmp_path / 'abs')
    assert shell.overridden() == ['CBM_DATA_DIR']


# ---------------------------------------------------------------- validate_settings (server test 15)

def test_validate_settings_good():
    u = S.validate_settings({'anthropic': {'model': ' claude-x ', 'effort': '', 'baseUrl': 'https://gw.example/v1/',
                                           'maxTokens': 100, 'concurrency': '3'},
                             'ollama': {'host': 'http://h:1', 'model': '', 'numCtx': 2048, 'apiKey': 'abcdefgh',
                                        'keepAlive': '1h', 'idleTimeoutSec': 0}})
    assert u['ANTHROPIC_MODEL'] == 'claude-x'
    assert u['ANTHROPIC_EFFORT'] == ''
    assert u['ANTHROPIC_BASE_URL'] == 'https://gw.example/v1'
    assert u['OLLAMA_NUM_CTX'] == '2048'
    assert u['OLLAMA_API_KEY'] == 'abcdefgh'
    assert S.validate_settings({}) == {}
    assert S.validate_settings({'anthropic': {'apiKey': ''}}) == {}


@pytest.mark.parametrize('body', [
    {'anthropic': {'model': 'a\nb'}}, {'ollama': {'model': 'x\r'}}, {'anthropic': {'apiKey': 'abc\u0000defghij'}},
    {'anthropic': {'apiKey': 'short'}}, {'anthropic': {'apiKey': 'has a space'}}, {'anthropic': {'effort': 'extreme'}},
    {'anthropic': {'baseUrl': 'ftp://x'}}, {'ollama': {'host': 'not a url'}}, {'ollama': {'numCtx': 10}},
    {'ollama': {'numCtx': 2048.5}}, {'ollama': {'concurrency': 9}}, {'anthropic': {'model': 'bad model'}},
    {'ollama': 'x'}, {'anthropic': {'apiKey': 'abcdefghij', 'clearKey': True}}, {'anthropic': {'clearKey': 'yes'}},
    {'ollama': {'host': 'http://user:pw@h:1'}}, {'anthropic': {'model': None}}, {'ollama': {'numCtx': True}},
])
def test_validate_settings_bad(body):
    with pytest.raises(ApiError) as e:
        S.validate_settings(body)
    assert (e.value.status, e.value.code) == (400, 'invalid')
    assert e.value.message
