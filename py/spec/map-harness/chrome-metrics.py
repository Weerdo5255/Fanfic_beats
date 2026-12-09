# Measures Overpass text metrics in headless Chrome for the six (size, weight) pairs mapSVG uses:
# per-character widths for Latin text and pair adjustments (kerning: width(ab) - width(a) - width(b)) for the
# characters that occur in titles. Writes overpass-metrics.json. Needs google-chrome and fonts.googleapis.com.
import base64, json, os, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
COMBOS = [[15, 800], [15, 600], [13, 600], [13, 400], [12, 600], [12, 400]]
RANGES = [(0x20, 0x7e), (0xa0, 0x24f), (0x2b0, 0x2ff), (0x300, 0x36f), (0x370, 0x3ff), (0x400, 0x52f), (0x1e00, 0x1eff), (0x2000, 0x206f), (0x20a0, 0x20c0), (0x2100, 0x215f), (0x2190, 0x21ff)]
singles = [chr(c) for a, b in RANGES for c in range(a, b + 1) if not (0x2028 <= c <= 0x202e) and not (0x2060 <= c <= 0x206f)]
probe = ['東', '京', '한', 'あ', '中', '🌹', '😀', '👍', '❤', '✓', '★', '♥', '\ufffd', '\ud83c']   # fallback-font calibration (machine dependent)
pairset = [chr(c) for c in range(0x20, 0x7f)] + list('‘’“”–—…éèáàóöüñçÉ')
page = r'''<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Overpass:wght@400;600;800&display=swap" rel="stylesheet"></head><body><script>
(async () => {
  const COMBOS = %s, S = %s, PS = %s, PR = %s; const res = { combos: {} };
  // load every unicode-range slice the measured characters need
  await Promise.all(['400', '600', '800'].map(w => document.fonts.load(w + ' 13px Overpass', S.join('') + PS.join(''))));
  res.fontsOk = ['400', '600', '800'].map(w => document.fonts.check(w + ' 13px Overpass'));
  const c = document.createElement('canvas').getContext('2d');
  for (const [size, wt] of COMBOS) {
    c.font = `${wt} ${size}px Overpass, Arial, sans-serif`;
    const adv = {}; for (const ch of S) adv[ch] = c.measureText(ch).width;
    const kern = {}; for (const a of PS) for (const b of PS) { const d = c.measureText(a + b).width - adv[a] - adv[b]; if (Math.abs(d) > 1e-9) kern[a + b] = d; }
    const probe = {}; for (const ch of PR) probe[ch] = c.measureText(ch).width;
    res.combos[size + '|' + wt] = { adv, kern, probe };
  }
  const pre = document.createElement('pre'); pre.id = '__m'; pre.textContent = btoa(unescape(encodeURIComponent(JSON.stringify(res)))); document.body.appendChild(pre);
})();
</script></body></html>''' % (json.dumps(COMBOS), json.dumps(singles, ensure_ascii=False), json.dumps(pairset, ensure_ascii=False), json.dumps(probe))
d = tempfile.mkdtemp(prefix='cbm-metrics-'); path = os.path.join(d, 'm.html'); open(path, 'w', encoding='utf-8').write(page)
out = subprocess.run(['google-chrome', '--headless=new', '--no-sandbox', '--disable-gpu', '--user-data-dir=' + os.path.join(d, 'prof'),
                      '--virtual-time-budget=30000', '--dump-dom', 'file://' + path], capture_output=True, text=True, timeout=300).stdout
a = out.find('<pre id="__m">'); b = out.find('</pre>', a)
if a < 0: sys.exit('no output:\n' + out[-1500:])
res = json.loads(base64.b64decode(out[a + len('<pre id="__m">'):b]).decode('utf-8'))
res['ranges'] = RANGES
res['note'] = 'Chrome canvas measureText widths in px for font "<weight> <size>px Overpass, Arial, sans-serif"; kern[ab] = width(ab) - adv[a] - adv[b]; probe = characters Overpass lacks (system fallback fonts of the measuring machine, for calibration only).'
json.dump(res, open(os.path.join(here, 'overpass-metrics.json'), 'w', encoding='utf-8'))   # ASCII-escaped: one probe key is a lone surrogate
print('fontsOk', res['fontsOk'], {k: (len(v['adv']), len(v['kern'])) for k, v in res['combos'].items()})
