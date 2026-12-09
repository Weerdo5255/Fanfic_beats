// Lists the user-visible string literals of fix3 index.html and server.mjs (design 10.3), for
// tests/golden/strings/fix3-literals.json. Files: spec/freeze/src (fix3 at the freeze commit 3e0c07b); CBM_INDEX and
// CBM_SERVER override them. Needs acorn and acorn-walk (found in /opt/node-tools/node_modules, or NODE_TOOLS).
// Usage: node extract.mjs > fix3-literals.json
//
// What is listed (each entry: {text, raw?, kind, lines, fn}):
//   page, from the script of index.html: the text arguments of toast(msg), confirmBox(title, msg, yes), say(t),
//     setStatus(st, extra) (extra only: st is a state key) and ctx.sub(t) (a job's sub-status line); the values of the
//     tables of setStatus, errMsg and engNoteText; values assigned to .textContent, .innerHTML, .title, .placeholder,
//     or set with setAttribute('aria-label' | 'title' | 'placeholder', v). An innerHTML value is markup: its text nodes
//     and title/placeholder/aria-label attributes are listed (kinds innerHTML and innerHTML-<attr>), not its tags.
//   page, from the static markup before <script> (<style> excluded): text nodes (kind markup) and title, placeholder and
//     aria-label attributes (kind markup-<attr>).
//   server, from server.mjs: the text arguments of console.log/error/warn, sendError(res, status, code, message),
//     bad(message), die(message), new LlmError(code, message), new ApiError(status, code, message) and
//     new HttpError(status, code, message), and the HELP text.
// A value is resolved as follows: a string; a template literal, each ${…} written <…>; both branches of a ?: and of
// ||, &&, ??; a + concatenation, every combination of its operands' values (at most 64), an operand that resolves to
// nothing written <…>, as long as one operand resolves; a name bound to a const of such a value, declared in the
// enclosing function or at the top level. Anything else (a call, a property) gives nothing. An entry needs at least 3
// characters and a letter once the <…> placeholders are removed. Markup texts are trimmed; script strings are kept as
// they are. `raw` is the source spelling (escapes as written, placeholders as <…>) when it differs from `text`. Entries
// are unique by text; `lines` lists every 1-based line of the file where the same text was found, `kind` and `fn` (the
// enclosing function or top-level name) are those of the first.
import fs from 'node:fs';
import { createRequire } from 'node:module';
import crypto from 'node:crypto';
const require = createRequire(import.meta.url);
const tools = process.env.NODE_TOOLS || '/opt/node-tools/node_modules';
const acorn = require(`${tools}/acorn`), walk = require(`${tools}/acorn-walk`);
const here = new URL('.', import.meta.url).pathname;
const indexPath = process.env.CBM_INDEX || here + '../freeze/src/index.html';
const serverPath = process.env.CBM_SERVER || here + '../freeze/src/server.mjs';
const PH = '\u0000';                        // stands for <…> while markup is tokenized

const qualifies = t => { const s = t.split(PH).join(''); return [...s].length >= 3 && /\p{L}/u.test(s); };
const show = t => t.split(PH).join('<…>');

// ---------------------------------------------------------------- markup
const ENT_ATTRS = ['title', 'placeholder', 'aria-label'];
function markupTexts(html, lineOf, kindPrefix) {
  // yields [text, kind, offset] for the text nodes and the listed attributes of an HTML fragment
  const out = [];
  const re = /<!--[\s\S]*?-->|<(style|script)\b[^>]*>[\s\S]*?<\/\1\s*>|<![^>]*>|<\/?[A-Za-z][^>]*>|[^<]+/g;
  let m;
  while ((m = re.exec(html))) {
    const tok = m[0];
    if (tok.startsWith('<!') || m[1]) continue;
    if (tok.startsWith('<')) {
      for (const a of tok.matchAll(/\s([a-zA-Z-]+)=("([^"]*)"|'([^']*)')/g)) {
        const name = a[1].toLowerCase();
        if (ENT_ATTRS.includes(name)) out.push([a[3] ?? a[4], kindPrefix + '-' + name, m.index + a.index]);
      }
      continue;
    }
    const t = tok.trim();
    if (t) out.push([t, kindPrefix, m.index + tok.indexOf(t)]);
  }
  return out.filter(([t]) => qualifies(t)).map(([t, k, off]) => [t, k, lineOf(off)]);
}

// ---------------------------------------------------------------- script values
function makeResolver(ast, src) {
  const consts = new Map();                 // top-level const name -> init node
  for (const st of ast.body) if (st.type === 'VariableDeclaration' && st.kind === 'const')
    for (const d of st.declarations) if (d.id.type === 'Identifier' && d.init) consts.set(d.id.name, d.init);
  const local = new WeakMap();              // function node -> Map of the consts declared in it (not in nested functions)
  const constsOf = fn => {
    if (!local.has(fn)) {
      const m = new Map();
      if (fn.body.type === 'BlockStatement') walk.recursive(fn.body, null, {
        Function() {},
        VariableDeclaration(d) { if (d.kind === 'const') for (const x of d.declarations) if (x.id.type === 'Identifier' && x.init) m.set(x.id.name, x.init); },
      });
      local.set(fn, m);
    }
    return local.get(fn);
  };
  const raw = n => src.slice(n.start + 1, n.end - 1);
  const isText = o => (o.type === 'Literal' && typeof o.value === 'string') || o.type === 'TemplateLiteral';
  // the values of a ?: or ||/&&/?? operand inside a concatenation: an unresolved branch stands for <…>
  const leaves = (n, anc, seen) => {
    if (n.type === 'ConditionalExpression') return [...leaves(n.consequent, anc, seen), ...leaves(n.alternate, anc, seen)];
    if (n.type === 'LogicalExpression') return [...leaves(n.left, anc, seen), ...leaves(n.right, anc, seen)];
    const v = values(n, anc, seen);
    return v.length ? v : [[PH, PH]];
  };
  // returns a list of [text, raw] pairs; anc are the ancestors of the sink, for local consts
  const values = (n, anc, seen = new Set()) => {
    if (!n) return [];
    switch (n.type) {
      case 'Literal': return typeof n.value === 'string' ? [[n.value, raw(n)]] : [];
      case 'TemplateLiteral': return [[n.quasis.map(q => q.value.cooked).join(PH), n.quasis.map(q => q.value.raw).join(PH)]];
      case 'ConditionalExpression': return [...values(n.consequent, anc, seen), ...values(n.alternate, anc, seen)];
      case 'LogicalExpression': return [...values(n.left, anc, seen), ...values(n.right, anc, seen)];
      case 'BinaryExpression': {
        if (n.operator !== '+') return [];
        const ops = []; const flat = x => { if (x.type === 'BinaryExpression' && x.operator === '+') { flat(x.left); flat(x.right); } else ops.push(x); };
        flat(n);
        const parts = ops.map(o => isText(o) ? values(o, anc, seen) : leaves(o, anc, seen));
        if (parts.every(p => p.every(([t]) => t === PH))) return [];
        let acc = [['', '']];
        for (const p of parts) acc = acc.flatMap(([t, r]) => p.map(([t2, r2]) => [t + t2, r + r2])).slice(0, 64);
        return acc;
      }
      case 'Identifier': {
        if (seen.has(n.name)) return [];
        const fn = [...anc].reverse().find(a => /Function/.test(a.type));
        const init = (fn && constsOf(fn).get(n.name)) || consts.get(n.name);
        if (!init) return [];
        return values(init, anc, new Set([...seen, n.name]));
      }
      default: return [];
    }
  };
  return values;
}

function parse(code) {
  return acorn.parse(code, { ecmaVersion: 'latest', sourceType: 'module', locations: true, allowAwaitOutsideFunction: true, allowReturnOutsideFunction: true, allowHashBang: true });
}

// the name of the innermost function (or top-level declaration) around a node
function fnName(ancestors) {
  for (let i = ancestors.length - 2; i >= 0; i--) {
    const a = ancestors[i];
    if (a.type === 'FunctionDeclaration' && a.id) return a.id.name;
    if ((a.type === 'FunctionExpression' || a.type === 'ArrowFunctionExpression')) {
      const p = ancestors[i - 1];
      if (p && p.type === 'VariableDeclarator' && p.id.type === 'Identifier') return p.id.name;
      if (p && p.type === 'Property' && p.key) return p.key.name || p.key.value;
      if (p && p.type === 'MethodDefinition' && p.key) return p.key.name;
      if (p && p.type === 'AssignmentExpression' && p.left.type === 'MemberExpression') return src2(p.left);
      if (p && p.type === 'CallExpression' && memberName(p.callee) === 'addEventListener' && p.arguments[0]) return `${src2(p.callee.object)} on ${p.arguments[0].value}`;
    }
  }
  for (const a of ancestors) if (a.type === 'VariableDeclaration') return a.declarations.map(d => d.id.name).join(',');
  return '';
}
let src2 = () => '';

class List {
  constructor() { this.map = new Map(); }
  add(text, rawText, kind, line, fn) {
    if (!qualifies(text)) return;
    const key = show(text);
    const e = this.map.get(key);
    if (e) { if (!e.lines.includes(line)) e.lines.push(line); return; }
    const entry = { text: key };
    if (rawText !== undefined && show(rawText) !== key) entry.raw = show(rawText);
    Object.assign(entry, { kind, lines: [line], fn });
    this.map.set(key, entry);
  }
  get list() { return [...this.map.values()]; }
}

const memberName = n => n.type === 'MemberExpression' ? (n.computed ? (n.property.type === 'Literal' ? n.property.value : null) : n.property.name) : null;
const calleeName = c => c.type === 'Identifier' ? c.name : c.type === 'MemberExpression' && !c.computed ? `${c.object.type === 'Identifier' ? c.object.name : '?'}.${c.property.name}` : null;

// ---------------------------------------------------------------- index.html
function pageLiterals(file) {
  const text = fs.readFileSync(file, 'utf8');
  const lines = text.split('\n');
  const open = lines.findIndex(l => l === '<script>'), close = lines.findIndex((l, i) => i > open && l === '</script>');
  if (open < 0 || close < 0) throw new Error('script block not found');
  const list = new List();
  // static markup
  const markup = lines.slice(0, open).join('\n');
  const lineAt = s => off => s.slice(0, off).split('\n').length;
  for (const [t, k, ln] of markupTexts(markup, lineAt(markup), 'markup')) list.add(t, undefined, k, ln, '');
  // script
  const code = lines.slice(open + 1, close).join('\n'), base = open + 1;
  const ast = parse(code); const values = makeResolver(ast, code);
  src2 = n => code.slice(n.start, n.end);
  const emit = (node, kind, ancestors) => {
    const fn = fnName(ancestors);
    for (const [t, r] of values(node, ancestors)) {
      if (kind === 'innerHTML') {
        for (const [tt, kk, ln] of markupTexts(t, off => node.loc.start.line + t.slice(0, off).split('\n').length - 1 + base, 'innerHTML')) list.add(tt, undefined, kk, ln, fn);
      } else list.add(t, r, kind, node.loc.start.line + base, fn);
    }
  };
  const ARGS = { toast: [0], confirmBox: [0, 1, 2], say: [0], setStatus: [1], 'ctx.sub': [0] };
  walk.ancestor(ast, {
    CallExpression(n, _, anc) {
      const name = calleeName(n.callee);
      if (name in ARGS) for (const i of ARGS[name]) emit(n.arguments[i], name, anc);
      if (memberName(n.callee) === 'setAttribute' && n.arguments[0] && ['aria-label', 'title', 'placeholder'].includes(n.arguments[0].value)) emit(n.arguments[1], n.arguments[0].value, anc);
    },
    AssignmentExpression(n, _, anc) {
      const prop = memberName(n.left);
      if (['textContent', 'innerHTML', 'title', 'placeholder'].includes(prop) && (n.operator === '=' || n.operator === '+=')) emit(n.right, prop, anc);
    },
    FunctionDeclaration(n, _, anc) {
      // the tables: setStatus's `{...}[st]`, errMsg's `{...}[c]` and engNoteText's `{...}[eng]`
      if (!n.id || !['setStatus', 'errMsg', 'engNoteText'].includes(n.id.name)) return;
      walk.ancestor(n.body, { MemberExpression(m, _2, anc2) {
        if (!m.computed || m.object.type !== 'ObjectExpression') return;
        for (const p of m.object.properties) emit(p.value, `${n.id.name}-table`, [...anc, n, ...anc2, p]);
      } });
    },
  });
  return list.list;
}

// ---------------------------------------------------------------- server.mjs
function serverLiterals(file) {
  const code = fs.readFileSync(file, 'utf8');
  const ast = parse(code); const values = makeResolver(ast, code);
  src2 = n => code.slice(n.start, n.end);
  const list = new List();
  const emit = (node, kind, anc) => { for (const [t, r] of values(node, anc)) list.add(t, r, kind, node.loc.start.line, fnName(anc)); };
  const CALLS = { 'console.log': [0], 'console.error': [0], 'console.warn': [0], sendError: [3], bad: [0], die: [0] };
  walk.ancestor(ast, {
    CallExpression(n, _, anc) { const name = calleeName(n.callee); if (name in CALLS) for (const i of CALLS[name]) emit(n.arguments[i], name, anc); },
    NewExpression(n, _, anc) {
      const name = calleeName(n.callee);
      if (name === 'LlmError') emit(n.arguments[1], name, anc);
      if (name === 'ApiError' || name === 'HttpError') emit(n.arguments[2], name, anc);
    },
    VariableDeclarator(n, _, anc) { if (n.id.name === 'HELP') emit(n.init, 'help', [...anc]); },
  });
  return list.list;
}

const sha = f => crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
const page = pageLiterals(indexPath), server = serverLiterals(serverPath);
console.log(JSON.stringify({
  commit: '3e0c07b', sha256: { 'index.html': sha(indexPath), 'server.mjs': sha(serverPath) }, placeholder: '<…>',
  rules: 'design 10.3, as listed at the top of spec/strings-harness/extract.mjs',
  page, server }, null, 1));
