// Films a seamless loop of holo.js as frames of brightness, for hud/orb.webp: node tools/orb/film.js . 96, in an empty folder, then pack.py.
const { chromium } = require('playwright'); const fs = require('fs');
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 700, height: 700 } });
  await p.setContent('<body style="background:#000"><canvas id=c width=640 height=640></canvas>');
  await p.addScriptTag({ path: process.argv[2] + '/jarvis/hud/static/holo.js' });
  const [n, only] = [+process.argv[3], process.argv[4]];
  for (let i = 0; i < n + (only ? 0 : 12); i++) {
    if (only && i != +only) continue;
    const url = await p.evaluate(({ i, n }) => {
      window.paint ??= Holo.mount(document.getElementById('c'));
      const T = 8, u = i / n, w = Math.PI * 2, t = i / n * T;
      // the core goes right round once a loop; the rest sways, so the last frame leads into the first
      const turns = Holo.LAYERS.map((l, k) => k * 1.3 + (l.name === 'core' ? w * u : Math.sin(w * u + k) * l.spin * T / w * 1.6));
      const breath = Math.sin(w * u * 2);
      const bump = (u * 80) % 40;
      const wave = Float32Array.from({ length: 32 }, (_, q) => .34 + .08 * breath + .4 * Math.exp(-((q - bump) ** 2) / 14));
      const c = document.getElementById('c');
      paint({ turns, lean: [.05 * Math.sin(w * u), .07 * Math.cos(w * u)], wave, scale: 1, reach: 1.3, time: 40 + t, grown: 1, rim: 0, chill: 0, restless: 0, focus: 0, focused: 0, solid: false, tones: { low: [255, 255, 255], mid: [255, 255, 255], high: [255, 255, 255], cool: [0, 0, 0] } });
      const o = document.createElement('canvas'); o.width = o.height = 640; const g = o.getContext('2d'); g.fillStyle='#000'; g.fillRect(0,0,640,640); g.globalCompositeOperation='lighter'; g.drawImage(c,0,0); return o.toDataURL('image/png');
    }, { i, n });
    fs.writeFileSync(`f${String(i).padStart(3, 0)}.png`, Buffer.from(url.split(',')[1], 'base64'));
  }
  await b.close();
})();
