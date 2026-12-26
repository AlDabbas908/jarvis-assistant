""""Tell me when my match is found": the phrases for waiting on a game queue, a download or a long export, and what is said of each.

The watching itself is on_watch.py's. It only looks at the window and tells, aloud and on the phone. It never presses anything in a game and
never reads a game's memory or files, so that no anti-cheat has a reason to object.
"""
from __future__ import annotations

import re

MATCH, DOWNLOAD, EXPORT = "match", "download", "export"
LASTS = {MATCH: 2, DOWNLOAD: 12, EXPORT: 12}     # hours he goes on if nothing comes of it
FRESH = {MATCH: 300, DOWNLOAD: 6 * 3600, EXPORT: 6 * 3600}  # seconds the word is worth having, if the phone can't be reached
# Said aloud and shown on the phone's locked screen: his own words only, never what the window says.
DONE = {MATCH: "Your match is ready", DOWNLOAD: "Your download is done", EXPORT: "Your export is done"}
FAILED = {MATCH: "You're not in the queue any more", DOWNLOAD: "Your download has stopped", EXPORT: "Your export has stopped"}
ABOUT = {MATCH: "queue match game lobby", DOWNLOAD: "download update install installation", EXPORT: "export render upload compile build encode conversion video"}  # "stop watching the queue"
LOOK = {  # for the model that sees the window
    MATCH: "They are waiting in a game's queue. happened: a match has been found, an accept or ready button is up, or the game is loading into a match or lobby they were waiting for. "
           "Still searching, a timer counting and a menu are nothing. over: the queue was plainly cancelled or has failed.",
    DOWNLOAD: "They are waiting for a download, update or install. happened: it has finished (all complete, up to date, a Play button where there was progress). "
              "Any progress bar, percentage, queued or unpacking step still going is nothing. over: it was paused, cancelled or has failed.",
    EXPORT: "They are waiting for an export, render, upload or build. happened: it has finished (a done message, or the progress window gone and its result shown). "
            "Any progress still going is nothing. over: it was cancelled or has failed.",
}
# Where a game, or its queue, is waited in, when the game itself isn't told apart.
CLIENTS = {MATCH: ("leagueclientux", "riotclientux", "riot client", "valorant-win64-shipping", "cs2", "dota2", "overwatch", "r5apex", "fortniteclient-win64-shipping", "rocketleague"),
           DOWNLOAD: ("steam", "steamwebhelper", "epicgameslauncher", "battle.net", "eadesktop", "upc", "riotclientux", "xboxpcapp"),
           EXPORT: ()}

_LEAD = r"(?:(?:hey |ok |okay )?(?:jarvis[, ]+)?(?:(?:can|could|would|will) you |please |i want you to |i need you to )*)"
_TELL = (r"(?:(?:tell|ping|buzz|notify|warn|call|alert|message|text|shout at) (?:me|my (?:i?phone|ipad))(?: on (?:my )?(?:i?phone|ipad))?|let me know|buzz|send (?:it |a (?:message |notification |alert )?)?to my (?:i?phone|ipad))"
         r"(?: straight away| right away)?")
_ONCE = r"(?:when(?:ever)?|once|as soon as|the (?:moment|second|minute)|if)"
_MY = r"(?:my|the|this|that|a|an)"
_GAMES = (r"ranked|competitive|comp|casual|unrated|online|valorant|val|league(?: of legends)?|lol|fortnite|cs2|cs|counter[- ]?strike(?: 2)?|overwatch|apex(?: legends)?|rocket league|dota(?: 2)?|"
          r"rainbow six(?: siege)?|siege|call of duty|cod|warzone|marvel rivals|chess|tft|roblox|minecraft|fifa|fc ?\d\d|steam|game")
_FOUND = r"(?:(?:is|has been|have been|'s|gets)(?: been)? (?:found|ready)|(?:has )?pop(?:s|ped)?|(?:is|'s) found|is ready)"
_STARTS = r"(?:(?:is |has |'s )?(?:about to )?(?:start(?:s|ed|ing)?|beg(?:ins?|un))|comes? up)"
_MATCHES = [
    rf"(?:my|the|a) (?:(?P<name>{_GAMES}) )?(?:match|game|queue|lobby) {_FOUND}",
    rf"my (?:(?P<name>{_GAMES}) )?(?:match|game|lobby) {_STARTS}",
    rf"(?:my|the) (?:(?P<name>{_GAMES}) )?queue (?:pops?|popped|(?:is|'s) (?:done|over|finished)|ends|finishes)",
    r"(?:it )?(?:find(?:s)?|found) (?:me )?a (?:match|game|lobby)",
    rf"(?:a )(?:(?P<name>{_GAMES}) )?(?:match|game|lobby) (?:is found|starts)",
    r"i(?:'m| am| get| have got|'ve got)(?: in(?:to)?)? (?:a|the) (?:match|game|lobby)",
    r"it(?:'s| is) my turn in the queue|i(?:'m| am) (?:at the front of|through) the queue",
]
_NOT_NAMED = r"(?!(?:my|the|a|an|it|that|this|he|she|they|i|you|my file|the file|a file|file|everything|something)\b)"
_NAME = rf"(?:{_MY} )?{_NOT_NAMED}(?P<name>[\w.'+:-]+(?: [\w.'+:-]+){{0,3}}?)"
_ENDS = r"(?:(?:is|are|has|have|'s)(?: all)? )?(?:finish(?:es|ed)?|done|complete[sd]?|ready|over|through)"
_DOWNLOADS = [
    rf"{_NAME} (?:download|update|install|installation) {_ENDS}(?: (?:downloading|updating|installing))?",  # one of them must be named: "my download finishes" is the Downloads folder (reactions.py)
    rf"{_NAME} (?:{_ENDS} (?:downloading|updating|installing)|(?:is|has|'s|have)(?: been)? (?:downloaded|updated|installed))",
]
_EXPORTS = [
    rf"(?:(?:{_MY} )?{_NOT_NAMED}(?:(?P<name>[\w.'+-]+(?: [\w.'+-]+){{0,2}}?) )?)?(?:export|render(?:ing)?|upload|compile|build|encode|encoding|conversion) {_ENDS}",
    rf"(?:{_NAME} (?:{_ENDS})|it(?:'s| is| has)? (?:finish(?:es|ed)?|done)) (?:exporting|rendering|uploading|compiling|encoding|converting)",
    rf"{_NAME} (?:is |has |'s )?(?:exported|rendered|uploaded|compiled)",
]
_ASKS = [(kind, re.compile(rf"{_LEAD}(?:{_TELL} {_ONCE} )(?:{x})(?: (?:please|for me|so i can \w+(?: \w+){{0,3}}|on (?:my )?(?:i?phone|ipad)))*", re.I))
         for kind, some in ((MATCH, _MATCHES), (DOWNLOAD, _DOWNLOADS), (EXPORT, _EXPORTS)) for x in some]
_ASKS += [(kind, re.compile(rf"{_LEAD}{_ONCE} (?:{x}),? (?:then )?{_TELL}(?: please)*", re.I))  # "when my match starts, tell me"
          for kind, some in ((MATCH, _MATCHES), (DOWNLOAD, _DOWNLOADS), (EXPORT, _EXPORTS)) for x in some]
_WATCH = re.compile(rf"{_LEAD}(?:watch|keep an eye on|monitor) (?:my |the |this )(?:(?P<name>{_GAMES}) )?(?:(?P<match>queue|matchmaking)|(?P<download>(?:download|update))|(?P<export>export|render))(?: for me| please)*", re.I)
# What says nothing of which window.
_ANY = {"", "game", "ranked", "competitive", "comp", "casual", "unrated", "online", "new", "current", "video", "big", "file", "project", "download", "update"}


def asked(text: str) -> tuple[str, str] | None:
    """(what is waited for, which program or game if they named one), or None if this asks for no such thing."""
    said = re.sub(r"\s+", " ", text.replace("’", "'")).strip(" .!?,")
    if not said or len(said) > 160:
        return None
    if m := _WATCH.fullmatch(said):
        kind = MATCH if m["match"] else DOWNLOAD if m["download"] else EXPORT
        return kind, _named(m["name"])
    for kind, rx in _ASKS:
        if m := rx.fullmatch(said):
            return kind, _named(m.groupdict().get("name"))
    return None


def _named(name: str | None) -> str:
    name = re.sub(r"^(?:my|the|this|that|a|an) ", "", (name or "").strip(), flags=re.I)
    return "" if name.lower() in _ANY else name
