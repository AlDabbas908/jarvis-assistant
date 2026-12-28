// Run by fill.sh, never by a visitor. Play only these scenes into the real panel renderer.
// The page gets their finished cards, without the app, its other scenes or a connection to Jarvis.
const fs = require("node:fs");
const vm = require("node:vm");
const read = name => fs.readFileSync("jarvis/hud/static/" + name, "utf8");

async function build() {
  const screens = {};
  const events = [];
  const hud = { stage: {} };
  const context = vm.createContext({ hud, setMic() {}, handle(event) { events.push(event); } });
  for (const file of ["markdown.js", "board.js", "panels.js", "demo.js"]) {
    vm.runInContext(read(file), context, { filename: file });
  }
  const { SCENES, PANEL } = vm.runInContext("({ SCENES, PANEL })", context);
  for (const name of ["confirm", "table", "chart", "board", "ticks"]) {
    events.length = 0;
    await SCENES[name](0); // finish the whiteboard without waiting for the spoken explanation
    const { card } = events.filter(e => e.event === "stage").pop();
    const { title, html } = PANEL.card({ card });
    const request = events.find(e => e.event === "heard").text;
    const answer = events.find(e => e.event === "reply")?.text || {
      board: "The tax shifts supply up. Buyers pay more, sellers keep less and fewer drinks are sold.",
      ticks: "Your boots and passport are packed. Four things left, including a head torch for the night walk.",
    }[name];
    if (!answer || !html) throw new Error("Incomplete example " + name);
    screens[name] = { request, answer, title, html, steps: card.steps };
  }
  // Scope the HUD to the example. Leave out alternate characters and use the page's own font.
  const css = read("hud.css").replace(/\/\*[^]*?\*\//g, "").replace(/@font-face\s*\{[^}]*\}/g, "")
    .replace(/body\[data-character[^}]*\}/g, "").replace(":root", ":host") +
    fs.readFileSync("site/card.css", "utf8");
  fs.writeFileSync("site/screens.js", "export const screens = " + JSON.stringify(screens) +
    ";\nexport const css = " + JSON.stringify(css) + ";\n");
}
build().catch(error => { console.error(error); process.exitCode = 1; });
