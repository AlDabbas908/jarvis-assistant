"""Taking what is private out of something that anyone will be able to read (reports.py).

Three ways, because there are three kinds of text:
- asked(): something the user said to Jarvis for another reason. They weren't thinking of a public page, so only everyday words
  he knows (plain_words.py) are left in, and a request that is about people, messages or themselves is left out whole.
- told(): something they said to be published. It stays as they put it, without names he knows, addresses, numbers and paths.
- conversation(): what was said around a problem. Everyday words only, from both of them, and nothing at all of an exchange that may be
  personal except what kind of thing he did. His answers stay in only where they are about something harmless.
Errors are never quoted, as Windows and Outlook put file names and people in them: failed_in() gives the kind and the place in the code.
"""
from __future__ import annotations

import getpass
import re
import socket

from .conversation import hidden
from .plain_words import PROGRAMS, WORDS
from .secrets_out import without_secrets

GONE = "[...]"
# What he did with tools like these says nothing about anyone. After any other, the user's words are left out.
_HARMLESS = {"open", "close_app", "close_window", "switch_to", "volume", "media", "display", "sound_output", "lights", "own_sound", "pc_health", "own_version", "power",
             "arrange_windows", "play_music", "press_keys", "game", "clip", "show_card"}
# "Open", "turn up", "set a timer": an order to a computer. Anything else might be a question about themselves.
_ORDER = re.compile(r"(?:(?:hey|ok|okay|please|now|jarvis|friday|ultron|just|go ahead and|no|and|then|can you|could you|will you|would you|i want you to|try to) )*"
                    r"(?:open|close|play|pause|resume|stop|start|skip|turn|set|switch|change|make|move|mute|unmute|minimi[sz]e|maximi[sz]e|restart|shut|lock|update|"
                    r"show|hide|clear|snooze|zoom|scroll|click|press|put|go|cancel|undo|repeat|connect|disconnect)\b")
_PERSONAL = re.compile(r"\b(?:messag\w*|text(?:s|ed|ing)?|e ?mail\w*|mail|inbox|whatsapp|discord|gmail|outlook|send\w*|sent|repl(?:y|ies|ied)|tell|told|say|says|said|call(?:s|ed)?|write|wrote|writing|dictat\w*|type|"
                       r"remember|notes?|diary|calendar|appointment|meeting|meet|remind\w*|contacts?|he|she|him|her|his|hers|they|them|their|who|someone|friends?|family|mum|mom|dad|brother|sister|"
                       r"teacher|doctor|dentist|sick|ill|feel\w*|money|spend\w*|spent|purchases?|receipts?|expenses?|refunds?|bank|pay\w*|paid|password|passcode|pin|code|account|address|birthday|love|hate|private|secret|search|google|look up)\b")

_LINK = re.compile(r"\b(?:https?|file|ftp)://\S+|\bwww\.\S+", re.I)
_MAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+|\b[\w.+-]+ at [\w-]+ dot (?:com|net|org|edu|\w{2})\b", re.I)
_PATH = re.compile(r"(?:\b[A-Za-z]:[\\/]|\\\\|~[\\/]|(?<![\w/])/(?:Users|home|Volumes|mnt|tmp|var|private|Applications|Library)/)[^\n\"'“”<>|?*]*")
_FILE = re.compile(r"[\w-]+(?:[ ][A-Z\d][\w-]*)*\.(?i:(?:docx?|xlsx?|pptx?|pdf|txt|md|csv|jpe?g|png|heic|mp[34]|mov|zip|py|json|ya?ml|exe|lnk|msg|eml|pages|key|numbers)\b)")
_NUMBER = re.compile(r"(?<![\w.])\+?\d(?:[\s().-]?\d){5,}(?!\w)")
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_AT_NAME = re.compile(r"(?<!\w)@\w[\w.-]*")
_FRAME = re.compile(r'File "[^"]*?[\\/]jarvis[\\/]((?:\w+[\\/])*\w+\.py)", line (\d+), in (<?\w+>?)')


def straight(text: str) -> str:
    return " ".join(str(text).replace("’", "'").split())


def without_names(text: str, names) -> str:
    """Each of `names`, and each part of one. A name that is also a word ("Will") only goes when it has its capital."""
    parts = {p for n in names for p in [str(n), *re.split(r"[\s.]+", str(n))] if len(p) > 1 and not p.isdigit()}
    for p in sorted(parts, key=len, reverse=True):
        if p.lower() in PROGRAMS or p.lower() in {"ms", "mr", "mrs", "miss", "dr", "sir", "madam", "the", "of", "and", "al", "el"}:
            continue
        text = re.sub(rf"(?<!\w){re.escape(p)}(?:'s)?(?!\w)", GONE, text, flags=0 if p.lower() in WORDS else re.I)
    return text


def this_computer() -> list[str]:
    """What this computer and its user are called, as either is often someone's name."""
    found = []
    for ask in (getpass.getuser, lambda: socket.gethostname().split(".")[0]):
        try:
            found.append(ask())
        except (OSError, KeyError, ImportError):
            pass
    return found


def told(text: str, names=()) -> str:
    """What the user wants to have published, without the private things that can be recognised."""
    text = without_secrets(straight(hidden(text, GONE))).replace("(secret, left out)", GONE)
    for private in (_LINK, _MAIL, _PATH, _FILE, _IP, _NUMBER, _AT_NAME):
        text = private.sub(GONE, text)
    text = without_names(text, [*names, *this_computer()])
    return re.sub(rf"{re.escape(GONE)}(?:[\s,]*{re.escape(GONE)})+", GONE, text).strip()


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z' ]+", " ", straight(text).lower()).split())


def _everyday(text: str, names=()) -> str:
    """The everyday words of it, with [...] for the others."""
    out = []
    for i, word in enumerate(told(text, names).split()):
        core = word.strip(".,!?;:\"“”()").lower()
        starts = i == 0 or out and out[-1][-1:] in ".!?"
        known = core in PROGRAMS or core in WORDS and (word[:1].islower() or starts or core == "i" or core.startswith("i'"))
        out.append(word if known else GONE)
    return re.sub(rf"{re.escape(GONE)}(?: {re.escape(GONE)})+", GONE, " ".join(out))


def _harmless(steps) -> bool:
    return all(s.get("tool") in _HARMLESS for s in steps if s.get("tool"))


def asked(text: str, steps=(), names=()) -> str:
    """What they asked him for, in the everyday words of it, or "" when it may be personal."""
    words = _plain(text)
    if _PERSONAL.search(words) or not _ORDER.match(words) or not _harmless(steps):
        return ""
    text = _everyday(text, names)
    return text if len(text.replace(GONE, "").split()) > 1 else ""


# ---------- the conversation around a problem ----------
_LONGEST = 240        # of each thing said
_ABOUT_SELF = re.compile(r"\b(?:i|i'\w+|me|my|mine|myself|we|we'\w+|us|our|ours)\b")
# Answered on the computer itself, and about nothing but Jarvis or the computer. After any other of its kinds, what was said is left out.
_OPEN_LOCAL = {None, "", "quick_command", "own_sound", "which_ai", "usage", "style", "gaming", "clip", "guide", "trouble", "language"}
LEFT_OUT = "(left out, as it may be personal)"


def _asked_in_log(entry: dict, steps: list[dict], names, grumble) -> str:
    text = straight(entry.get("text", ""))
    words = _plain(text)
    if not words or _PERSONAL.search(words) or not _harmless(steps) or entry.get("local") not in _OPEN_LOCAL:
        return LEFT_OUT
    if _ABOUT_SELF.search(words) and not _ORDER.match(words) and not grumble(text):
        return LEFT_OUT
    kept = _everyday(text[:_LONGEST], names)
    left = len(kept.replace(GONE, " ").split())
    return kept if left > 1 and left >= len(words.split()) / 2 or grumble(text) and left else LEFT_OUT


def _answered_in_log(entry: dict, steps: list[dict], names, cant) -> str:
    """His answer, only when it can hold nothing he read, remembered or looked up."""
    reply = straight(hidden(str(entry.get("reply", "")), GONE))
    did = [s for s in steps if s.get("tool")]
    if not reply or entry.get("local") not in _OPEN_LOCAL or not _harmless(steps) or not (did or cant(reply)) or _PERSONAL.search(_plain(reply)):
        return LEFT_OUT
    return _everyday(reply[:_LONGEST], names) + ("..." if len(reply) > _LONGEST else "")


def conversation(exchanges, names=(), *, grumble=lambda text: False, cant=lambda text: False, same=lambda a, b: a == b) -> list[str]:
    """What was said and done, one text for each exchange. exchanges: (when, its entry in the log), oldest first.
    grumble(text): the user is complaining about him, not telling him something. cant(reply): he says that he can't do it."""
    out, before, last = [], None, ""
    for n, (at, entry) in enumerate(exchanges, 1):
        steps = [s for s in entry.get("steps") or [] if isinstance(s, dict)]
        gap = f" ({_after(at - before)} later)" if before is not None and at - before >= 1 else ""
        lines = [f"{n}. User{gap}: {_asked_in_log(entry, steps, names, grumble)}"]
        for s in steps:
            if s.get("tool"):
                kind = failed_in(s.get("error", ""), "")[0] if s.get("traceback") else ""
                lines.append(f"   Jarvis did: {re.sub(r'[^a-z0-9 ]', '', str(s['tool']).lower().replace('_', ' '))[:40]}{f' (failed: {kind})' if kind else ' (it did not work)' if s.get('error') else ''}")
        if entry.get("error"):
            lines.append(f"   It failed: {failed_in(entry['error'], '')[0]}")
        reply = str(entry.get("reply", ""))
        if reply:
            lines.append(f"   Jarvis: {'(the same answer again)' if last and same(reply, last) else _answered_in_log(entry, steps, names, cant)}")
        took = entry.get("total_s")
        if isinstance(took, (int, float)) and took >= 10:
            lines.append(f"   That took {round(took)} seconds.")
        out.append("\n".join(lines).replace("`", "'"))
        before, last = at, reply
    return out


def _after(seconds: float) -> str:
    return f"{round(seconds)} s" if seconds < 90 else f"{round(seconds / 60)} min"


def failed_in(error: str, traceback: str) -> tuple[str, str]:
    """(the kind of error, the last places in Jarvis's own code it came through): never the message."""
    kind = re.match(r"\s*([A-Za-z_]\w*)\s*(?::|$)", str(error))
    frames = [(f.replace("\\", "/"), line, name) for f, line, name in _FRAME.findall(str(traceback))]
    return kind[1] if kind else "Error", " < ".join(f"{f}:{line} {name}" for f, line, name in reversed(frames[-3:]))
