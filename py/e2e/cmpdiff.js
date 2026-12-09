// Pixel comparison of two PNG files in a page (used by compare.js and compare2.js).
const fs = require('fs');

// differing pixels of two PNGs (compared in a page); writes a diff image when they differ
async function diff(b, a, c, out) {
  const pg = await b.newPage();
  const [da, dc] = [a, c].map(f => 'data:image/png;base64,' + fs.readFileSync(f).toString('base64'));
  const r = await pg.evaluate(async ([da, dc]) => {
    const load = s => new Promise(res => { const i = new Image(); i.onload = () => res(i); i.src = s; });
    const [ia, ic] = await Promise.all([load(da), load(dc)]);
    const W = Math.max(ia.width, ic.width), H = Math.max(ia.height, ic.height);
    const px = img => { const cv = document.createElement('canvas'); cv.width = W; cv.height = H; const g = cv.getContext('2d'); g.drawImage(img, 0, 0); return g.getImageData(0, 0, W, H).data; };
    const A = px(ia), C = px(ic);
    const cv = document.createElement('canvas'); cv.width = W; cv.height = H; const g = cv.getContext('2d');
    g.drawImage(ia, 0, 0); g.fillStyle = 'rgba(255,255,255,.7)'; g.fillRect(0, 0, W, H);
    const D = g.getImageData(0, 0, W, H);
    let n = 0, y0 = H, y1 = -1;
    for (let i = 0; i < A.length; i += 4) if (Math.abs(A[i] - C[i]) + Math.abs(A[i + 1] - C[i + 1]) + Math.abs(A[i + 2] - C[i + 2]) > 30) { n++; D.data[i] = 255; D.data[i + 1] = 0; D.data[i + 2] = 0; D.data[i + 3] = 255; const y = Math.floor(i / 4 / W); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    g.putImageData(D, 0, 0);
    return { n, size: [ia.width, ia.height, ic.width, ic.height], rows: [y0, y1], png: n ? cv.toDataURL('image/png') : null };
  }, [da, dc]);
  if (r.png) fs.writeFileSync(out, Buffer.from(r.png.split(',')[1], 'base64'));
  await pg.close();
  return r;
}

module.exports = { diff };
