"""Only a change of score makes a goal. The names can arrive later, disappear, or be corrected."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime

from .match_words import minute, result, score
from .scoreboard import Match, Play


def _by_side(game: Match):
    """An own goal may be listed against the defender's side. Reconcile with the totals when possible."""
    goals = [p for p in game.plays if p.kind == "goal"]
    sides = [p.side for p in goals]
    if None not in game.score:
        left = [n - sides.count(i) for i, n in enumerate(game.score)]
        for i, p in enumerate(goals):
            side = sides[i]
            if p.own and side is not None and left[side] < 0 < left[1 - side]:
                sides[i] = 1 - side
                left[side] += 1
                left[1 - side] -= 1
        missing = [i for i, n in enumerate(left) if n > 0]
        if len(missing) == 1:
            sides = [missing[0] if s is None else s for s in sides]
    return [[p for p, side in zip(goals, sides) if side == i] for i in range(2)]


def _goal(game: Match, side: int, play: Play | None) -> str:
    who = play.player if play else ""
    when = minute(play.minute if play and play.minute else game.minute)
    team = game.teams[side].short
    if play and play.own:
        line = "Own goal" + (f" by {who}" if who else "") + f" for {team}"
    elif who:
        line = f"{who} scores" + (" from the spot" if play.penalty else "") + f" for {team}"
    else:
        line = f"Goal for {team}"
    return f"{line}{when}."


def changes(game: Match, previous: dict, today: date, gap=False) -> tuple[dict, str, list[int]]:
    """Return the new checkpoint, one line to say, and the numbers to light. No commentary on joining."""
    seen = set(previous.get("seen", []))
    old = previous.get("score")
    current = [0, 0] if game.phase == "before" else game.score if None not in game.score else None
    now, last = set(seen), list(previous.get("last", ["", ""]))
    lines, lit = [], []
    if current and game.phase not in ("before", "off"):
        for i, goals in enumerate(_by_side(game)):
            n = current[i]
            delta = n - old[i] if old else 0
            # A detail can arrive before the score changes. Don't mark that goal until it counts.
            counted = goals[:n]
            now.update(p.key for p in counted)
            if delta < 0:
                key = f"back:{i}:{old[i]}:{n}:{last[i]}"
                if key not in seen:
                    lines.append(f"{game.teams[i].short}'s goal has been ruled out.")
                now.add(key)
            if n and len(counted) == n:
                last[i] = counted[-1].key
            if delta > 0:
                fresh = [p for p in counted if p.key not in seen][-delta:]
                key = fresh[-1].key if fresh else last[i] if len(counted) == n else f"goal:{i}:{n}:{game.minute}"
                if key not in seen:
                    lines.extend(_goal(game, i, p) for p in (fresh or [None]))
                    lit.append(i)
                last[i] = key
                now.add(key)
    if lines:
        lines.append(result(game) + ".")
    red = Counter()
    for p in game.plays:
        if p.kind == "red":
            # A missing player may be filled in on the next reading of that same card.
            at = (p.side, p.minute)
            red[at] += 1
            moment = f"red:{p.side}:{p.minute}:{red[at]}" if p.minute else p.key
            if p.key in now or moment in seen:
                now.add(p.key)
                continue
            now.update((p.key, moment))
            who = p.player or (game.teams[p.side].short if p.side is not None else "")
            lines.append("Red card" + (f" for {who}" if who else "") + minute(p.minute or game.minute) + ".")
    if game.phase in ("half", "final", "off") and game.phase not in seen:
        now.add(game.phase)
        lines.append(score(game, today) if not lit or game.phase == "off" else ("Half time." if game.phase == "half" else "Full time."))
    checkpoint = {"score": current or old, "seen": sorted(now), "last": last}
    if not previous:
        return checkpoint, "", []
    if gap and lines:
        return checkpoint, score(game, today), []
    return checkpoint, " ".join(lines), lit


def panel(game: Match, trouble=False) -> dict:
    before = game.phase == "before"
    clock = {"half": "Half time", "final": "Full time", "off": "Match off", "delay": "Delayed",
             "before": datetime.fromtimestamp(game.start).strftime("%I:%M %p").lstrip("0") if game.start else "Later today",
             "unknown": "Score"}.get(game.phase, game.minute or "Live")
    trouble = trouble or game.missing_score
    goals = _by_side(game)
    teams = []
    for t, plays in zip(game.teams, goals):
        names = [p.player + (" (OG)" if p.own else " (pen)" if p.penalty else "") + (f" {p.minute}" if p.minute else "")
                 for p in plays[:t.score] if p.player] if not before and not trouble else []
        teams.append({"name": t.short, "score": None if before or trouble else t.score, "colour": t.colour, "scorers": names})
    return {"teams": teams, "clock": "Score unavailable" if trouble else clock, "phase": "unknown" if trouble else game.phase}
