"""Football by voice. 'Play' on its own opens a video game, and a score can belong to a quiz or to chess."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

from .personality import normalize
from .scoreboard import Match, Team


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    return normalize("".join(c for c in text if not unicodedata.combining(c)))


_NAMES = {
    "real madrid": ("real", "ريال", "ريال مدريد", "الريال"),
    "atletico madrid": ("atletico", "atleti", "atletico de madrid", "اتلتيكو مدريد", "اتليتكو مدريد"),
    "madrid": ("مدريد",),
    "barcelona": ("barca", "barsa", "برشلونة", "برشلونه", "البارسا"),
    "manchester united": ("man united", "man utd", "man u", "manchester utd", "مانشستر يونايتد"),
    "manchester city": ("man city", "مانشستر سيتي"),
    "tottenham hotspur": ("spurs", "tottenham", "توتنهام"),
    "paris saint germain": ("psg", "p s g", "paris sg", "باريس سان جيرمان"),
    "liverpool": ("ليفربول",), "arsenal": ("ارسنال",), "chelsea": ("تشيلسي",),
    "bayern munich": ("bayern", "بايرن ميونخ"), "inter milan": ("internazionale",),
    "juventus": ("juve",), "borussia dortmund": ("dortmund",),
}
_ALIAS = {s: club for club, names in _NAMES.items() for s in (club, *names)}
_OTHER = re.compile(r"\b(?:quiz|test|exam|chess|revision|study|points?|high score|video|steam|epic|xbox|playstation|gaming|game mode|"
                    r"minecraft|fortnite|fifa|rocket league|elden ring|gta|valorant|roblox|call of duty|paper|news|page|price|my|our|this|your|up|and|then)\b")
_GAME = r"(?:football |soccer )?(?:game|match)"
_SCORE = r"(?:the )?(?:football |soccer |live )?score"
_POLITE = re.compile(r"^(?:(?:can you|could you|would you|will you|please|jarvis) )+|(?: (?:please|for me|thanks|jarvis))+$")


@dataclass(frozen=True)
class Request:
    kind: str
    team: str = ""
    pick: str = ""  # a fixture chosen from the ones he just offered


def club(text: str) -> str:
    t = _plain(text).removeprefix("the ")
    t = re.sub(r" (?:today|tonight|now|again)$", "", t)
    t = re.sub(rf"(?:'s)? {_GAME}$", "", t).removesuffix("'s")
    if not t or _OTHER.search(t) or re.fullmatch(rf"{_GAME}|football|soccer|it|that|the|me|we|i|you|they|he|she|us|them|anyone|games", t) or len(t.split()) > 6:
        return ""
    return _ALIAS.get(t, t)


def named(text: str) -> str:
    name = club(text)
    return name if name in _NAMES else ""


def fits(team: Team, said: str) -> bool:
    for name in (team.name, team.short, team.abbreviation):
        n = _plain(name)
        if n and (said == _ALIAS.get(n, n) or f" {said} " in f" {n} "):
            return True
    return False


def matches(game: Match, said: str) -> bool:
    return any(fits(team, said) for team in game.teams)


def asked(text: str) -> Request | None:
    t = _POLITE.sub("", _plain(text))
    if len(t) > 120 or _OTHER.search(t):
        return None
    if re.fullmatch(rf"stop following (?:the |that )?{_GAME}|stop following (?:football|soccer)", t):
        return Request("stop")
    if re.fullmatch(rf"(?:hide|dismiss|close|take down) {_SCORE}(?:board| panel)?", t):
        return Request("hide")
    if re.fullmatch(rf"(?:show(?: me)?|bring back|put up) {_SCORE}(?:board| panel)?(?: again| now)?", t):
        return Request("show")
    if re.fullmatch(r"(?:(?:don't|do not) (?:call out|announce|read out)|stop (?:calling out|announcing)) (?:the )?goals|(?:mute|turn off) goal (?:alerts|updates)", t):
        return Request("quiet")
    if re.fullmatch(r"(?:call out|announce|read out) (?:the )?goals(?: again)?|(?:unmute|turn on) goal (?:alerts|updates)", t):
        return Request("calls")
    m = re.fullmatch(rf"(?:stop following|(?:don't|do not) (?:tell|show|give) me {_SCORE} (?:of|in|for)|no spoilers (?:for|about)) (.+)", t)
    if m and (name := club(m[1])):
        return Request("stop" if t.startswith("stop") else "protect", name)
    if re.fullmatch(rf"(?:don't|do not) (?:tell|show|give) me {_SCORE}|no (?:football |match )?spoilers", t):
        return Request("protect")
    m = re.fullmatch(r"(?:follow|keep track of) (.+)|تابع (?:مباراة |مباراه )?(.+)", t)
    if m and (name := club(m[1] or m[2])) and (name in _NAMES or re.search(rf" (?:{_GAME}|tonight|today)\b", t)):
        return Request("follow", name)
    m = re.fullmatch(r"when (?:do|does|will|are|is) (.+?) (?:play|playing|kick off)(?: next| again)?|when(?:'s| is) (.+?)(?:'s)? (?:next )?(?:game|match)", t)
    if m and (name := club(m[1] or m[2])):
        return Request("when", name)
    m = re.fullmatch(rf"(?:what(?:'s|s| is| was)|tell me|show me|give me) {_SCORE}(?: now)?|who(?:'s| has)? scored", t)
    if m:
        return Request("scorers" if t.startswith("who") else "score")
    m = re.fullmatch(rf"(?:what(?:'s|s| is| was)|tell me|show me|give me) {_SCORE} (?:of|for|in|with) (.+)|"
                     rf"(?:what(?:'s|s| is| was)|tell me|show me) (.+?) score|who(?:'s| has)? scored (?:for|in) (.+)", t)
    if m:
        what = m[1] or m[2] or m[3]
        name = club(what)
        if name or re.fullmatch(rf"(?:the )?{_GAME}", what):
            return Request("scorers" if m[3] else "score", name)


def choice(text: str, games: list[Match]) -> Match | None:
    t = _POLITE.sub("", _plain(text)).removeprefix("the ").removesuffix(" one")
    for n, word in enumerate(("first", "second", "third", "fourth", "fifth")):
        if n < len(games) and t in (str(n + 1), word, ("one", "two", "three", "four", "five")[n]):
            return games[n]
    said = club(t.removeprefix("against "))
    picked = [m for m in games if said and matches(m, said)]
    if len(picked) == 1:
        return picked[0]


def versus(game: Match) -> str:
    return " against ".join(t.name for t in game.teams)


def kickoff(game: Match, today: date) -> str:
    if game.start is None:
        return "I can't get the kick-off time."
    at = datetime.fromtimestamp(game.start)
    day = {0: "today", 1: "tomorrow"}.get((at.date() - today).days, "on " + at.strftime("%A"))
    return f"{versus(game)}, {day} at {at.strftime('%I:%M %p').lstrip('0')}."


def which(games: list[Match]) -> str:
    def named(m):
        at = datetime.fromtimestamp(m.start).strftime("%I:%M %p").lstrip("0") if m.start else ""
        return versus(m) + (f" at {at}" if at else "")
    options = [named(m) for m in games[:5]]
    return "Which match do you mean, " + ", ".join(options[:-1]) + " or " + options[-1] + "?"


def minute(at: str) -> str:
    if not at:
        return ""
    n, _, extra = at.rstrip("′").partition("+")
    if extra:
        return f" at {n} plus {extra}"
    suffix = "th" if n[-2:] in ("11", "12", "13") else {"1": "st", "2": "nd", "3": "rd"}.get(n[-1], "th")
    return f" in the {n}{suffix} minute"


def result(game: Match) -> str:
    return ", ".join(f"{t.short} {t.score or 'nil'}" for t in game.teams)


def score(game: Match, today: date) -> str:
    if game.phase == "before":
        return kickoff(game, today)
    if game.phase in ("off", "delay"):
        return f"{versus(game)} is {'delayed' if game.phase == 'delay' else 'off'}."
    if None in game.score:
        return "I can't get the score just now."
    lead = {"half": "Half time. ", "final": "Full time. "}.get(game.phase, "")
    return lead + result(game) + ("" if lead else minute(game.minute)) + "."


def scorers(game: Match, today: date) -> str:
    if game.phase in ("before", "off") or None in game.score:
        return score(game, today)
    if not any(game.score):
        return "Nobody scored." if game.phase == "final" else "Nobody yet."
    goals = [p for p in game.plays if p.kind == "goal" and p.player]
    if not goals or len(goals) > sum(game.score):
        return "I can't get the scorers just now."
    names = [p.player + (" with an own goal" if p.own else " from the spot" if p.penalty else "") + minute(p.minute) for p in goals]
    return ", ".join(names) + ("." if len(names) == sum(game.score) else ". I haven't got the other names yet.")
