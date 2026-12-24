"use strict";
/* A picture of Jarvis from the HUD's own drawing (jarvis/hud/static/holo.js), on black, for his icon: node tools/icon.js out.png
   tools/icon.py runs it. (Needs Playwright with Chromium.) */
const fs = require("fs"), path = require("path");
const { chromium } = require("playwright");

const RADIUS = 440;   // pixels from his middle to his edge
(async () => {
  const browser = await chromium.launch(), page = await browser.newPage();
  await page.setContent("<canvas></canvas>");
  await page.addScriptTag({ content: fs.readFileSync(path.join(__dirname, "../jarvis/hud/static/holo.js"), "utf8") + ";globalThis.Holo = Holo;" });
  const png = await page.evaluate((RADIUS) => {
    Holo.build();
    const canvas = document.querySelector("canvas"), draw = Holo.mount(canvas);
    canvas.width = canvas.height = 2 * Math.round(Holo.REACH * RADIUS);
    draw({ turns: Holo.LAYERS.map(() => 0), flat: true, lean: [0, 0], wave: new Float32Array(32).fill(0.41), scale: 1, time: 11, grown: 9, rim: 0, chill: 0, restless: 0, focus: 0, focused: 0,
      only: -1, solid: true, tones: { low: [255, 96, 14], mid: [255, 164, 44], high: [255, 236, 190], cool: [124, 200, 255] } });
    const cut = document.createElement("canvas"), ink = cut.getContext("2d");
    cut.width = cut.height = 1100; ink.fillRect(0, 0, 1100, 1100); ink.drawImage(canvas, (1100 - canvas.width) / 2, (1100 - canvas.height) / 2);
    return cut.toDataURL("image/png").split(",")[1];
  }, RADIUS);
  fs.writeFileSync(process.argv[2], Buffer.from(png, "base64"));
  await browser.close();
})();
