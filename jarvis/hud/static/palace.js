"use strict";
/* A memory palace (jarvis/palace.py) is a place (place_move.js) one walks about in. What is here is only that he is told which of its things the user has walked
   up to by themselves, so that "what does this stand for?" is about that one. */
(() => {
  const near = Place.near;
  Place.near = (spot) => {
    const c = hud.stage.card;
    if (!c || !c.palace) return near(spot);
    if (!spot.veiled && !DEMO) post("/api/place", { key: c.key, spot: spot.name }).catch(() => {});
  };
})();
