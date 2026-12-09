"""jscompat against JavaScript: the expected values below were printed by Node 22 (V8)."""
import math
import re

import pytest

from canon_beat_mapper.jscompat import (
    JS_WS, UNDEF, base36, clamp, esc, from_js, hash_str, iso_from_ms, js_json, js_key_order, js_log, js_lower, js_max,
    js_min, js_num, js_round, js_split_ws, js_str, js_trim, js_trim_end, js_trim_start, js_truthy, lone_to_fffd,
    ms_from_iso, now_iso, now_ms, parse_json, slug, to_js, trunc, u16len, u16slice, word_count)

# name: (JavaScript expression, Python value, JSON.stringify(v), JSON.stringify(v, null, 1))
STRINGIFY_CASES = {
    'int': ('1', 1, '1', '1'),
    'negative int': ('-42', -42, '-42', '-42'),
    'float': ('0.1', 0.1, '0.1', '0.1'),
    'integral float': ('3', 3.0, '3', '3'),
    '1e21': ('1e21', 1e21, '1e+21', '1e+21'),
    '-1e21': ('-1e21', -1e21, '-1e+21', '-1e+21'),
    '1.5e300': ('1.5e300', 1.5e300, '1.5e+300', '1.5e+300'),
    '5e-7': ('5e-7', 5e-7, '5e-7', '5e-7'),
    '-0': ('-0', -0.0, '0', '0'),
    'NaN': ('NaN', math.nan, 'null', 'null'),
    'Infinity': ('Infinity', math.inf, 'null', 'null'),
    '-Infinity': ('-Infinity', -math.inf, 'null', 'null'),
    'true': ('true', True, 'true', 'true'),
    'false': ('false', False, 'false', 'false'),
    'null': ('null', None, 'null', 'null'),
    'string': ('"plain"', 'plain', '"plain"', '"plain"'),
    'escapes': (r'"q\"b\\s/\b\f\n\r\t\x00\x01\x1f\x7f"', 'q"b\\s/\b\f\n\r\t\x00\x01\x1f\x7f',
                r'"q\"b\\s/\b\f\n\r\t\u0000\u0001\u001f' + '\x7f"', r'"q\"b\\s/\b\f\n\r\t\u0000\u0001\u001f' + '\x7f"'),
    'U+2028 U+2029': (r'"a\u2028b\u2029c"', 'a\u2028b\u2029c', '"a\u2028b\u2029c"', '"a\u2028b\u2029c"'),
    'non-ASCII': ('"é€😀"', 'é€😀', '"é€😀"', '"é€😀"'),
    'lone surrogates': (r'"a\ud800b\udfffc\udc00"', 'a\ud800b\udfffc\udc00',
                        r'"a\ud800b\udfffc\udc00"', r'"a\ud800b\udfffc\udc00"'),
    'pair halves': (r'"\ud83d" + "\ude00"', '\ud83d\ude00', '"😀"', '"😀"'),
    'empty array': ('[]', [], '[]', '[]'),
    'empty object': ('({})', {}, '{}', '{}'),
    'nested empty': ('({a: [], b: {}, c: [[], {}], d: [{}]})', {'a': [], 'b': {}, 'c': [[], {}], 'd': [{}]},
                     '{"a":[],"b":{},"c":[[],{}],"d":[{}]}',
                     '{\n "a": [],\n "b": {},\n "c": [\n  [],\n  {}\n ],\n "d": [\n  {}\n ]\n}'),
    'undefined': ('({a: undefined, b: [undefined, null, NaN], c: 1})',
                  {'a': UNDEF, 'b': [UNDEF, None, math.nan], 'c': 1},
                  '{"b":[null,null,null],"c":1}', '{\n "b": [\n  null,\n  null,\n  null\n ],\n "c": 1\n}'),
    'only undefined': ('({a: undefined})', {'a': UNDEF}, '{}', '{}'),
    'nested': ('({id: "p1", n: [1, 2.5, {x: "y"}], t: true, z: null, s: {k: ["é"]}})',
               {'id': 'p1', 'n': [1, 2.5, {'x': 'y'}], 't': True, 'z': None, 's': {'k': ['é']}},
               '{"id":"p1","n":[1,2.5,{"x":"y"}],"t":true,"z":null,"s":{"k":["é"]}}',
               '{\n "id": "p1",\n "n": [\n  1,\n  2.5,\n  {\n   "x": "y"\n  }\n ],\n "t": true,\n "z": null,\n'
               ' "s": {\n  "k": [\n   "é"\n  ]\n }\n}'),
}

# name: (JavaScript expression, Python value, String(v))
NUMBER_CASES = {
    '0': ('0', 0, '0'),
    '7': ('7', 7, '7'),
    '-3': ('-3', -3, '-3'),
    '100': ('100', 100.0, '100'),
    '0.1': ('0.1', 0.1, '0.1'),
    '-1.5': ('-1.5', -1.5, '-1.5'),
    '1/3': ('1/3', 1 / 3, '0.3333333333333333'),
    '123.456': ('123.456', 123.456, '123.456'),
    '3*.8': ('3*.8', 3 * .8, '2.4000000000000004'),
    '920.4399999999999': ('920.4399999999999', 920.4399999999999, '920.4399999999999'),
    '1e20': ('1e20', 1e20, '100000000000000000000'),
    '123456789012345680000': ('123456789012345680000', 123456789012345680000.0, '123456789012345680000'),
    '1e21': ('1e21', 1e21, '1e+21'),
    '-1e21': ('-1e21', -1e21, '-1e+21'),
    '1.7976931348623157e308': ('1.7976931348623157e308', 1.7976931348623157e308, '1.7976931348623157e+308'),
    '1e-6': ('1e-6', 1e-6, '0.000001'),
    '0.000001234': ('0.000001234', 0.000001234, '0.000001234'),
    '1.5e-6': ('1.5e-6', 1.5e-6, '0.0000015'),
    '1e-7': ('1e-7', 1e-7, '1e-7'),
    '5e-324': ('5e-324', 5e-324, '5e-324'),
    '2**53': ('2**53', 2 ** 53, '9007199254740992'),
    '-0': ('-0', -0.0, '0'),
    'NaN': ('NaN', math.nan, 'NaN'),
    'Infinity': ('Infinity', math.inf, 'Infinity'),
    '-Infinity': ('-Infinity', -math.inf, '-Infinity'),
}


@pytest.mark.parametrize('name', STRINGIFY_CASES)
def test_js_json(name):
    _, value, compact, indent1 = STRINGIFY_CASES[name]
    assert js_json(value) == compact
    assert js_json(value, 1) == indent1


@pytest.mark.parametrize('name', NUMBER_CASES)
def test_js_num(name):
    _, value, text = NUMBER_CASES[name]
    assert js_num(value) == text


def test_golden_stringify(golden):
    g = golden('jscompat/stringify.json')
    for name, (_, value, _, _) in STRINGIFY_CASES.items():
        assert js_json(value) == g['stringify'][name]['compact'], name
        assert js_json(value, 1) == g['stringify'][name]['indent1'], name
    for name, (_, value, _) in NUMBER_CASES.items():
        assert js_num(value) == g['toString'][name], name


def test_js_json_python_types():
    assert js_json(True) == 'true' and js_json(1) == '1'
    assert js_json(10 ** 21) == '1e+21'
    assert js_json([10 ** 400, -10 ** 400]) == '[null,null]'      # JSON.parse would have made them infinite
    assert js_num(10 ** 400) == 'Infinity' and js_str(-10 ** 400) == '-Infinity'
    assert js_json(('a', 1)) == '["a",1]'
    assert js_json({1: 'x'}) == '{"1":"x"}'
    assert js_json({'a': [1]}, 2) == '{\n  "a": [\n    1\n  ]\n}'
    assert js_json({'a': 1}, 0) == '{"a":1}'
    assert js_json(UNDEF) == 'null'
    with pytest.raises(TypeError):
        js_json({'a': {1, 2}})


def test_js_json_keeps_key_order():
    assert js_json({'b': 1, 'a': 2, '1': 3}) == '{"b":1,"a":2,"1":3}'


def test_js_json_joins_pairs_from_js_strings():
    assert js_json(to_js('x😀')) == js_json('x😀') == '"x😀"'


def test_js_round():
    assert js_round(2.5) == 3 and js_round(-2.5) == -2 and js_round(0.49999999999999994) == 0
    assert js_round(0.5) == 1 and js_round(-0.5) == 0 and js_round(1.5) == 2 and js_round(-1.5) == -1
    assert js_round(12.345 * 10) == 123 and js_round(0.125 * 100) == 13
    assert js_round(4503599627370495.5) == 4503599627370496
    assert isinstance(js_round(2.4), int)
    assert math.isnan(js_round(math.nan)) and js_round(math.inf) == math.inf


def test_big_integers_are_written_as_the_doubles_they_stand_for():
    # String(Math.round(x)) in Node; an int of 2**53 or more is written as the double JavaScript would hold
    cases = {5.327337733681531e18: '5327337733681531000', 2.0 ** 53 + 2: '9007199254740994',
             -(2.0 ** 53 + 2): '-9007199254740994', 2.0 ** 63: '9223372036854776000',
             -(2.0 ** 60) + 128: '-1152921504606846800', 9.999999999999999e20: '999999999999999900000',
             123456789012345680.0: '123456789012345680', 4500000000000000.5: '4500000000000001'}
    for x, text in cases.items():
        assert js_num(js_round(x)) == text and js_json([js_round(x)]) == f'[{text}]', x
    assert js_num(12345678901234567890) == js_json(12345678901234567890) == '12345678901234567000'


def test_min_max_clamp_nan():
    assert math.isnan(js_min(1, math.nan)) and math.isnan(js_max(math.nan, 1))
    assert js_min() == math.inf and js_max() == -math.inf
    assert js_min(3, 1, 2) == 1 and js_max(3, 1, 2) == 3
    assert clamp(5, 0, 3) == 3 and clamp(-1, 0, 3) == 0 and clamp(2, 0, 3) == 2
    assert math.isnan(clamp(math.nan, 0, 1))


# Math.log in V8; math.log differs in the last bit for 3, 10 and 0.1.
LOG_CASES = [(3, 1.0986122886681096), (2, 0.6931471805599453), (10, 2.302585092994046), (0.5, -0.6931471805599453),
             (1e-310, -713.8013788281542), (1e300, 690.7755278982137), (1.7777777777777777, 0.5753641449035618),
             (2.001669449081803, 0.6939815569120649), (0.00001, -11.512925464970229), (0.1, -2.3025850929940455),
             (1.2345, 0.2106660298030971), (7, 1.9459101490553132)]


def test_js_log():
    for x, expected in LOG_CASES:
        assert js_log(x) == expected, x
    assert js_log(1) == 0.0 and js_log(0) == -math.inf and math.isnan(js_log(-1))
    assert js_log(math.inf) == math.inf


def test_js_str_and_truthy():
    assert [js_str(v) for v in (None, UNDEF, True, False, 3.0, 0.5, 'x', -0.0)] == \
        ['null', 'undefined', 'true', 'false', '3', '0.5', 'x', '0']
    assert js_str([1, None, UNDEF, 'a', [2, 3]]) == '1,,,a,2,3'
    assert js_str({}) == '[object Object]'
    assert [js_truthy(v) for v in (None, UNDEF, False, 0, 0.0, math.nan, '', -0.0)] == [False] * 8
    assert all(js_truthy(v) for v in ([], {}, 'a', 1, -1, math.inf, True, ' '))


def test_to_js_from_js():
    assert to_js('a😀b') == 'a\ud83d\ude00b' and u16len('a😀b') == 4
    assert from_js('a\ud83d\ude00b') == 'a😀b'
    assert from_js('a\ud83dx\ude00') == 'a\ud83dx\ude00'
    assert to_js('plain') == 'plain' and from_js('é') == 'é'


def test_u16_slice_and_trunc():
    s = 'ab😀cd'
    assert u16len(s) == 6
    assert u16slice(s, 0, 3) == 'ab'         # JavaScript: 'ab\ud83d'; the dangling half is dropped
    assert u16slice(s, 3) == 'cd'            # JavaScript: '\ude00cd'
    assert u16slice(s, 0, 4) == 'ab😀' and u16slice(s, -2) == 'cd' and u16slice(s, 4, 2) == ''
    assert u16slice('x\ud800y', 1, 2) == '\ud800'   # lone surrogates of the input stay
    assert trunc('a  b  c', 4) == 'a…' and trunc(None, 3) == '' and trunc(UNDEF, 3) == ''
    assert trunc('short', 5) == 'short' and trunc('longer', 5) == 'long…' and trunc(12345678, 4) == '123…'
    assert trunc('a😀😀', 4) == 'a😀…'      # 5 units: 'a' + one pair + '…'
    assert trunc('ab 😀😀', 5) == 'ab …'     # JavaScript: 'ab \ud83d…'; trimEnd stops at the dangling half
    assert trunc('ab 😀😀', 4) == 'ab…'
    assert trunc('abcdef', 0) == 'abcde…'    # slice(0, -1), as JavaScript does
    assert trunc('a b\x1cc', 3) == 'a…' and trunc('a\x1c  c', 3) == 'a\x1c…'


def test_whitespace():
    assert js_trim('\ufeff\u3000 x \x1c\n') == 'x \x1c'
    assert js_trim_start('\xa0 x ') == 'x ' and js_trim_end(' x\u2028\u2029') == ' x'
    assert js_split_ws(' a\x1cb\u00a0c ') == ['', 'a\x1cb', 'c', '']
    assert js_split_ws('') == ['']
    assert word_count(' a b\xa0c\x1cd\ufeffe\x85f ') == 4
    assert word_count(None) == 0 and word_count(0) == 0 and word_count(12) == 1 and word_count('') == 0
    every_ws = '\t\n\x0b\x0c\r \xa0\u1680\u2000\u2005\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
    assert re.fullmatch('[' + JS_WS + ']+', every_ws)
    assert not re.search('[' + JS_WS + ']', '\x1c\x1d\x1e\x1f\x85\u180e\u200b')


def test_js_lower():
    assert js_lower('ÀB𐐀') == 'àb𐐨'
    assert js_lower(to_js('ÀB𐐀')) == to_js('àb𐐨')
    assert js_lower('İ') == 'i\u0307'
    assert js_lower('A\ud800😀B') == 'a\ud800😀b'    # a normal string with a lone surrogate stays normal


def test_lone_to_fffd():
    assert lone_to_fffd('a\ud800b😀') == 'a\ufffdb😀'
    assert lone_to_fffd(to_js('x😀') + '\udc00') == 'x😀\ufffd'
    assert lone_to_fffd('plain') == 'plain'


def test_time():
    assert re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z', now_iso())
    assert iso_from_ms(0) == '1970-01-01T00:00:00.000Z' and iso_from_ms(1796119200123) == '2026-12-01T10:00:00.123Z'
    assert iso_from_ms(-1) == '1969-12-31T23:59:59.999Z'
    assert ms_from_iso('2026-12-01T10:00:00.123Z') == 1796119200123
    assert ms_from_iso(iso_from_ms(1709251199999)) == 1709251199999
    t = now_ms()
    assert abs(ms_from_iso(now_iso()) - t) < 5000
    # Date.parse in V8 accepts any day 1-31 and 24:00:00.000
    assert ms_from_iso('2026-02-30T00:00:00.000Z') == 1772409600000
    assert ms_from_iso('2026-01-01T24:00:00.000Z') == 1767312000000
    for bad in ('2026-13-01T00:00:00.000Z', '2026-01-01T23:60:00.000Z', '2026-01-01T24:00:00.001Z',
                '2026-12-01T10:00:00Z', '2026-12-01T10:00:00.000+00:00', '', None, 5, '2026-12-01T10:00:00.000Z\n'):
        assert ms_from_iso(bad) is None, bad


def test_hash_str():
    assert hash_str('') == 'ztntfp:0' and hash_str('a') == '1r9wi7g:1'
    assert hash_str('Romeo and Juliet') == 'piscvr:16' and hash_str('héllo wörld') == '1mqk69y:11'
    assert hash_str('😀 emoji') == 'vhhzna:8' and hash_str('x' * 100) == '1brhbdh:100'
    assert hash_str(to_js('😀 emoji')) == 'vhhzna:8'


def test_base36():
    assert [base36(n) for n in (0, 35, 36, 2166136261, -36)] == ['0', 'z', '10', 'ztntfp', '-10']


def test_slug():
    assert slug('Romeo and Juliet: three fics compared') == 'romeo-and-juliet-three-fics-compared'
    assert slug('  Café -- Ünïcode!! ') == 'caf-n-code'
    assert slug('a' * 39 + ' b') == 'a' * 39 + '-'
    assert slug('---') == 'story' and slug(None) == 'story' and slug('') == 'story' and slug(0) == 'story'
    assert slug('İstanbul') == 'i-stanbul' and slug(42) == '42'


def test_esc():
    assert esc('<a href="x">\'&') == '&lt;a href=&quot;x&quot;&gt;&#39;&amp;'
    assert esc(None) == '' and esc(UNDEF) == '' and esc(1.0) == '1' and esc(True) == 'true' and esc(0) == '0'


def test_parse_json():
    assert parse_json('{"b":1,"a":[1.5,"\\ud800","\\ud83d\\ude00"]}') == {'b': 1, 'a': [1.5, '\ud800', '😀']}
    for bad in ('NaN', '[Infinity]', '{"a":-Infinity}', '{', '\ufeff{}', "{'a':1}"):
        with pytest.raises(ValueError):
            parse_json(bad)


def test_parse_json_reads_integers_as_doubles():
    v = parse_json('[0, -7, 9007199254740991, 9007199254740993, -9007199254740993, 12345678901234567890, 1'
                   + '0' * 400 + ', -1' + '1' * 5000 + ']')
    assert v[:3] == [0, -7, 2 ** 53 - 1] and all(type(x) is int for x in v[:3])
    assert v[3:] == [2.0 ** 53, -2.0 ** 53, 12345678901234567890.0, math.inf, -math.inf]     # as JSON.parse gives
    assert js_json(v) == '[0,-7,9007199254740991,9007199254740992,-9007199254740992,12345678901234567000,null,null]'


def test_js_key_order():
    d = {'b': 1, '10': 2, '2': 3, '01': 4, 'a': 5, '4294967295': 6, '4294967294': 7, '0': 8}
    assert list(js_key_order(d)) == ['0', '2', '10', '4294967294', 'b', '01', 'a', '4294967295']
    assert js_key_order(d) == d and list(js_key_order({'x': 1, 'y': 2})) == ['x', 'y']
