// JSON.stringify, String(number) and Math.log outputs of Node for jscompat/stringify.json (design 11.1, 11.3).
// The case names and expressions are those of STRINGIFY_CASES and NUMBER_CASES in tests/test_jscompat.py, and the
// Math.log inputs those of LOG_CASES; check_cases.py checks that the two tables still agree.
// Usage: node stringify.mjs > stringify.json
//
// Shape: {"node": version, "stringify": {"<case>": {"expr", "compact", "indent1"}}, "toString": {"<case>": "..."},
//         "log": [[x, Math.log(x)], ...]}
export const STRINGIFY = {
  'int': '1',
  'negative int': '-42',
  'float': '0.1',
  'integral float': '3',
  '1e21': '1e21',
  '-1e21': '-1e21',
  '1.5e300': '1.5e300',
  '5e-7': '5e-7',
  '-0': '-0',
  'NaN': 'NaN',
  'Infinity': 'Infinity',
  '-Infinity': '-Infinity',
  'true': 'true',
  'false': 'false',
  'null': 'null',
  'string': '"plain"',
  'escapes': String.raw`"q\"b\\s/\b\f\n\r\t\x00\x01\x1f\x7f"`,
  'U+2028 U+2029': String.raw`"a\u2028b\u2029c"`,
  'non-ASCII': '"é€😀"',
  'lone surrogates': String.raw`"a\ud800b\udfffc\udc00"`,
  'pair halves': String.raw`"\ud83d" + "\ude00"`,
  'empty array': '[]',
  'empty object': '({})',
  'nested empty': '({a: [], b: {}, c: [[], {}], d: [{}]})',
  'undefined': '({a: undefined, b: [undefined, null, NaN], c: 1})',
  'only undefined': '({a: undefined})',
  'nested': '({id: "p1", n: [1, 2.5, {x: "y"}], t: true, z: null, s: {k: ["é"]}})',
};
export const NUMBERS = ['0', '7', '-3', '100', '0.1', '-1.5', '1/3', '123.456', '3*.8', '920.4399999999999', '1e20',
  '123456789012345680000', '1e21', '-1e21', '1.7976931348623157e308', '1e-6', '0.000001234', '1.5e-6', '1e-7', '5e-324',
  '2**53', '-0', 'NaN', 'Infinity', '-Infinity'];
export const LOGS = [3, 2, 10, 0.5, 1e-310, 1e300, 1.7777777777777777, 2.001669449081803, 1e-5, 0.1, 1.2345, 7];

if (import.meta.url === `file://${process.argv[1]}`) {
  const out = { node: process.version, stringify: {}, toString: {}, log: [] };
  for (const [name, expr] of Object.entries(STRINGIFY)) {
    const v = (0, eval)(expr);
    out.stringify[name] = { expr, compact: JSON.stringify(v), indent1: JSON.stringify(v, null, 1) };
  }
  for (const expr of NUMBERS) out.toString[expr] = String((0, eval)(expr));
  for (const x of LOGS) out.log.push([x, Math.log(x)]);
  console.log(JSON.stringify(out, null, 1));
}
