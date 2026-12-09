"""Builds the patched copies of fix3 index.html that the freeze gate (design 11.3, choice b) needs, and their diffs.

fix3 at 3e0c07b has P17 but not P15, P18 or P23. Each fix below is applied as the design specifies it:
  P15  design 2.6 (chars_per_token, eng_limits(eng, text), llmExtract and llmAlign size from the text)
  P18  design 2.6 (llmExtract records cp.gaps instead of throwing) and 4.9 (the job note in jobAnalyse)
  P23  design 9.2 (the print figure of the HTML report)
Outputs (next to this script):
  patched/index.p15-p18.html   fix3 + P15 + P18   (llm-harness: llm/golden.json, llm/listing.json)
  patched/index.p23.html       fix3 + P23         (exports-harness: exports/golden-exports.json)
  patches/p15.diff             fix3 -> fix3 + P15
  patches/p18.diff             fix3 + P15 -> fix3 + P15 + P18
  patches/p23.diff             fix3 -> fix3 + P23
Every replacement must match exactly once, so a moved or changed fix3 makes this script fail instead of guessing.
Usage: python3 make_patched.py
"""
import difflib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'src', 'index.html')

P15 = [
    ("""const AI_MAX = 140000, AI_PART = 110000;
function engLimits(eng) {
  if (eng === 'ollama') {
    const n = Number(SRV.cfg && SRV.cfg.ollama && SRV.cfg.ollama.numCtx) || 16384;
    const room = n - Math.min(8192, Math.floor(n * .4));     // tokens left after the reply
    const chars = Math.floor((room - 1500) * 3.2);            // ~3.2 characters per token, minus the instructions
    return { max: clamp(chars, 4000, AI_MAX), part: clamp(chars, 4000, AI_PART), align: clamp(Math.floor((room - 500) * 3.2), 6000, 600000) };
  }""",
     """const AI_MAX = 140000, AI_PART = 110000;
// characters per token: 3.2 for other scripts, 1.1 for Chinese, Japanese and Korean (and their full-width forms), blended by their share
function charsPerToken(t) {
  const s = String(t || ''), n = (s.match(/[\\u3000-\\u30ff\\u3400-\\u9fff\\uac00-\\ud7af\\uf900-\\ufaff\\uff00-\\uffef]/g) || []).length;
  return n ? s.length / (n / 1.1 + (s.length - n) / 3.2) : 3.2;
}
function engLimits(eng, text) {
  if (eng === 'ollama') {
    const n = Number(SRV.cfg && SRV.cfg.ollama && SRV.cfg.ollama.numCtx) || 16384;
    const room = n - Math.min(8192, Math.floor(n * .4)), cpt = charsPerToken(text);     // tokens left after the reply
    const chars = Math.floor((room - 1500) * cpt);            // characters per token, minus the instructions
    return { max: clamp(chars, 4000, AI_MAX), part: clamp(chars, 4000, AI_PART), align: clamp(Math.floor((room - 500) * cpt), 6000, 600000) };
  }"""),
    ("  const lim = engLimits(ctx.eng); const text = story.text.trim();\n",
     "  const lim = engLimits(ctx.eng, story.text); const text = story.text.trim();\n"),
    ("""  const oa = o.an, fa = f.an, nF = fa.events.length, lim = engLimits(ctx.eng);
  const full = alignPrompt(o, f, null);
""",
     """  const oa = o.an, fa = f.an, nF = fa.events.length;
  const full = alignPrompt(o, f, null), lim = engLimits(ctx.eng, full);
"""),
]

P18 = [
    ("""    // a part with real text and no beats is a bad reply, not a quiet stretch: ask once more, then stop (finished parts are kept)
""",
     """    // a part with real text and no beats is a bad reply, not a quiet stretch: ask once more; a part still empty is kept and
    // listed in cp.gaps (a non-story stretch such as end notes can really have no beats)
"""),
    ("""    if (!an.events.length && real) throw { code: 'empty', message: `No beats came back for part ${i + 1} of ${n}.` };
""",
     """    if (!an.events.length && real) cp.gaps = [...(cp.gaps || []), i + 1];
"""),
    ("""async function jobAnalyse(j, ctx) {
  if (j.phase !== 'align') {
""",
     """async function jobAnalyse(j, ctx) {
  let gapNote = '';
  const withGap = t => [gapNote, t].filter(Boolean).join('; ');
  if (j.phase !== 'align') {
"""),
    ("""    else an = await llmExtract(src, ctx);
    if (!an.events.length) throw { code: 'empty' };
""",
     """    else an = await llmExtract(src, ctx);
    if (!an.events.length) throw { code: 'empty' };
    const gaps = (ctx.cp && ctx.cp.gaps) || [];
    gapNote = gaps.length ? `no beats came back for part ${gaps.join(', ')} of the text; check the map` : '';
"""),
    ("    j.phase = 'align'; j.cp = null; ctx.cp = null; j.pname = info.pname || j.pname; await saveJob(j);\n",
     "    j.phase = 'align'; j.cp = null; ctx.cp = null; j.pname = info.pname || j.pname; j.note = gapNote; await saveJob(j);\n"),
    ("      if (n) j.note = `comparing ${n} fanfic${n === 1 ? '' : 's'} with it next`;\n",
     "      if (n) j.note = withGap(`comparing ${n} fanfic${n === 1 ? '' : 's'} with it next`);\n"),
    ("    if (!info.origReady) { j.note = 'analyse the original to compare it'; return; }\n",
     "    if (!info.origReady) { j.note = withGap('analyse the original to compare it'); return; }\n"),
    ("{ j.note = 'the comparison queued for it uses the new beats'; return; }\n",
     "{ j.note = withGap('the comparison queued for it uses the new beats'); return; }\n"),
    ("    j.note = 'it will be compared when the original is done'; return;\n",
     "    j.note = withGap('it will be compared when the original is done'); return;\n"),
]

P23 = [
    ("""function mapSVG(exp, availW) {
  const z = ui.zoom, thr = thrOf(z);
""",
     """function mapSVG(exp, availW, z = ui.zoom) {
  const thr = thrOf(z);
"""),
    ("  const md = buildMd(); const { svg, W } = exportSvg();\n",
     "  const md = buildMd(); const { svg, W } = exportSvg(); const pm = W > 1280 && ui.zoom > 1 ? mapSVG(true, 1280, 1).svg : '';   // print copy at zoom 1\n"),
    ("    if (/^## Scores/.test(ln)) { out.push(`<figure>${svg}</figure><h2>Scores</h2>`); continue; }\n",
     "    if (/^## Scores/.test(ln)) { out.push(pm ? `<figure class=\"scr\">${svg}</figure><figure class=\"prt\">${pm}</figure><h2>Scores</h2>` : `<figure>${svg}</figure><h2>Scores</h2>`); continue; }\n"),
    ("th{color:#5a606a}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}</style>",
     "th{color:#5a606a}${pm ? '.prt{display:none}' : ''}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}${pm ? '.scr{display:none}.prt{display:block}' : ''}}</style>"),
]


def apply(text: str, fix: str, edits: list) -> str:
    for old, new in edits:
        n = text.count(old)
        if n != 1:
            raise SystemExit(f'{fix}: expected one match, found {n}: {old[:80]!r}')
        text = text.replace(old, new)
    return text


def diff(a: str, b: str, name_a: str, name_b: str) -> str:
    return ''.join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), name_a, name_b, n=3))


def write(rel: str, text: str) -> None:
    path = os.path.join(HERE, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def main() -> None:
    with open(SRC, encoding='utf-8', newline='') as f:
        fix3 = f.read()
    p15 = apply(fix3, 'P15', P15)
    p15_18 = apply(p15, 'P18', P18)
    p23 = apply(fix3, 'P23', P23)
    write('patched/index.p15-p18.html', p15_18)
    write('patched/index.p23.html', p23)
    write('patches/p15.diff', diff(fix3, p15, 'a/index.html', 'b/index.html'))
    write('patches/p18.diff', diff(p15, p15_18, 'a/index.html', 'b/index.html'))
    write('patches/p23.diff', diff(fix3, p23, 'a/index.html', 'b/index.html'))
    print('lines: fix3', fix3.count('\n'), 'p15-p18', p15_18.count('\n'), 'p23', p23.count('\n'))


if __name__ == '__main__':
    main()
