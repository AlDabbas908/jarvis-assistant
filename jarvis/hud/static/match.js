"use strict";
/* The score belongs to the live display alone. Names from the board are text, never markup. */
function matchColour(colour) {
  if (typeof colour !== "string" || !/^[a-f\d]{6}$/i.test(colour)) return "var(--theme)";
  const [r, g, b] = colour.match(/../g).map((part) => {
    const v = parseInt(part, 16) / 255;
    return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
  });
  return .2126 * r + .7152 * g + .0722 * b >= .21 ? "#" + colour : "var(--theme)";
}

function setMatch(m) {
  const box = $("match"), up = !WALL && m?.teams?.length === 2, change = box.hidden === up;
  box.hidden = !up;
  $("match-time").textContent = up ? m.clock : "";
  box.dataset.phase = up ? m.phase : "";
  ["match-home", "match-away"].forEach((id, i) => {
    const side = $(id), team = up && m.teams[i], number = side.querySelector("strong"), names = side.querySelector("p");
    const next = team ? String(team.score ?? "–") : "";
    side.style.setProperty("--kit", matchColour(team && team.colour));
    side.querySelector("bdi").textContent = team ? team.name : "";
    if (number.textContent !== next) {
      const goal = up && !change && !party.on && !hud.game && !still.matches && m.goal?.includes(i);
      number.textContent = next;
      side.classList.toggle("goal", !!goal);
    }
    names.textContent = names.title = team ? team.scorers.join(" · ") : "";
  });
  if (change && hud.stage.panels.length > 1 && !hud.stage.show) renderStage();
}

for (const event of ["animationend", "animationcancel"]) $("match").addEventListener(event, (ev) => {
  if (ev.animationName === "match-warm") ev.target.classList.remove("goal");
});

function demoMatch(standing) {
  if (standing) demoStand(true);
  SCENES.idle();
  const goal = (scored) => handle({ event: "match", clock: scored ? "68′" : "67′", phase: "live", goal: scored ? [0] : [],
    teams: [{ name: "Northport", score: scored ? 2 : 1, colour: "ffd893", scorers: scored ? ["Pell 24′", "Venn 68′"] : ["Pell 24′"] },
      { name: "Eastmere", score: 1, colour: "80caff", scorers: ["Finch 41′"] }] });
  goal(false);
  setTimeout(() => goal(true), 4200);
}
