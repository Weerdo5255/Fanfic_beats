# Runs the real index.html (read-only; a patched COPY is written to a temp dir) in headless Chrome with the Overpass
# web font loaded, and records for every scenario in scenarios.js: mapSVG(...) output and every tw() call
# (font string, text, width) that call made. Writes golden-chrome.json next to this script.
# Usage: python3 chrome-golden.py   (needs google-chrome and network access to fonts.googleapis.com)
import base64, json, os, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.environ.get('CBM_INDEX') or os.path.join(here, '..', 'freeze', 'src', 'index.html'), encoding='utf-8').read().split('\n')   # fix3 3e0c07b
assert src[3397].startswith('if (document.fonts && document.fonts.ready)'), src[3397]
hook = ("window.__cbm = { mapSVG, computeAll, finding, makeSample, ui, mctx, pickDefault, "
        "getP: () => P, setP: v => { P = v; }, getSC: () => SC };")
patched = src[:3398] + [hook] + src[3398:]
scen = open(os.path.join(here, 'scenarios.js'), encoding='utf-8').read()
driver = r'''
<script>
''' + scen + r'''
(async () => {
  const res = { scenarios: [], ua: navigator.userAgent };
  try {
    await Promise.all(['400', '600', '800'].map(w => document.fonts.load(w + ' 13px Overpass', 'AaZz09')));
    await new Promise(r => setTimeout(r, 3000));          // let the page's own boot finish
    res.fontsOk = ['400', '600', '800'].map(w => document.fonts.check(w + ' 13px Overpass'));
    const C = window.__cbm; const m = C.mctx; const real = m.measureText.bind(m);
    let log = null; m.measureText = s => { const r = real(s); if (log) log.push([m.font, s, r.width]); return r; };
    for (const sc of MAP_SCENARIOS) {
      const p = C.makeSample(); if (sc.mutate) new Function('p', sc.mutate)(p);
      C.setP(p); C.computeAll();
      C.ui.zoom = sc.zoom; C.ui.fic = sc.fic; C.ui.sel = null;
      if (sc.display) C.ui.sel = sc.sel === 'auto' ? C.pickDefault() : sc.sel;
      log = [];
      const r = sc.display ? C.mapSVG(false, sc.availW) : C.mapSVG(true, 1280);
      res.scenarios.push({ name: sc.name, zoom: sc.zoom, fic: sc.fic, display: !!sc.display, availW: sc.availW || 1280, sel: C.ui.sel, mutate: sc.mutate || '', finding: C.finding(), svg: r.svg, heads: r.heads, W: r.W, H: r.H, hidden: r.hidden, thr: r.thr, geo: r.geo, tw: log });
      log = null;
    }
  } catch (e) { res.error = String(e && e.stack || e); }
  const json = JSON.stringify(res);
  const pre = document.createElement('pre'); pre.id = '__golden'; pre.textContent = btoa(unescape(encodeURIComponent(json)));
  document.body.appendChild(pre);
})();
</script>
'''
doc = '\n'.join(patched); k = doc.rindex('</body>')   # the script itself contains '</body>' (buildHtml), so only the last one
html = doc[:k] + driver + doc[k:]
d = tempfile.mkdtemp(prefix='cbm-golden-')
path = os.path.join(d, 'cbm.html'); open(path, 'w', encoding='utf-8').write(html)
out = subprocess.run(['google-chrome', '--headless=new', '--no-sandbox', '--disable-gpu', '--user-data-dir=' + os.path.join(d, 'prof'),
                      '--virtual-time-budget=30000', '--dump-dom', 'file://' + path], capture_output=True, text=True, timeout=180).stdout
a = out.find('<pre id="__golden">'); b = out.find('</pre>', a)
if a < 0: sys.exit('no output from chrome:\n' + out[-2000:])
res = json.loads(base64.b64decode(out[a + len('<pre id="__golden">'):b]).decode('utf-8'))
if res.get('error'): sys.exit('page error: ' + res['error'])
import re
def norm(font):   # Chrome reads ctx.font back normalised ('13px ...' for weight 400); store [size, weight, text, width]
    m = re.match(r'^(?:(\d+) )?(\d+(?:\.\d+)?)px ', font); return float(m.group(2)), int(m.group(1) or 400)
for sc in res['scenarios']:
    sc['tw'] = [[*norm(f), s, w] for f, s, w in sc['tw']]
    sc['tw'] = [[int(a) if a == int(a) else a, b, c, d] for a, b, c, d in sc['tw']]
json.dump(res, open(os.path.join(here, 'golden-chrome.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('fontsOk', res['fontsOk'], 'scenarios', len(res['scenarios']), res['ua'])
