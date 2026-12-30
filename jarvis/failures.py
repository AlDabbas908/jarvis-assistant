"""What to do next. Never use the words of an exception as a line to say.

Only fixed keys survive a failure. Requests, files, recipients and error text stay out.
An explanation never runs a step, even for an apparently harmless failure.
"""
from __future__ import annotations

import re
import subprocess

from . import file_io
from .conversation import hidden

UNKNOWN = "I don't know why. I'll wait. Check what finished before asking again."
NOTHING = "I haven't seen a failure here yet. Tell me which step stopped."
PRIVATE = "I only explain that in private. Ask me at the computer."

# Also used by jobs which have to save a short reason until they can announce it.
CAUSES = {
    "timeout": "it took too long",
    "down": "I got no answer",
    "offline": "there's no internet",
    "portal": "the network needs you to sign in",
    "login": "I've been signed out",
    "missing": "the app isn't installed here",
    "model": "your plan doesn't cover that",
    "limit": "your allowance is used up",
    "odd": "I didn't get a usable answer",
    "permission": "I wasn't allowed to do that",
    "memory": "I ran out of memory",
    "large": "that's more than I can handle at once",
    "expired": "that question has expired",
    "captions": "there are no captions for me to read",
    "muted": "the microphone is muted",
    "unsupported": "that isn't available on this computer",
    "disabled": "that feature is off",
    "protected": "that page needs a sign-in",
    "dates": "I found no dates in the text I could read",
    "shortcut": "I couldn't verify that shortcut",
    "terms": "I couldn't verify any key terms",
    "clean": "I found nothing to clean",
    "launch": "the app isn't open",
    "other": "I don't know why. I'll wait",
}
NEXT = {
    "timeout": "Try one part at a time.",
    "down": "Try again in a minute.",
    "offline": "Check your Wi-Fi.",
    "portal": "Open a browser and sign in.",
    "login": "Sign in again.",
    "missing": "Check which apps are installed.",
    "model": "Choose another option in Apps and models.",
    "limit": "Try again when it resets.",
    "odd": "Ask for one thing at a time.",
    "permission": "Check the app's permissions.",
    "memory": "Close an app you're not using.",
    "large": "Try a smaller part.",
    "expired": "Ask me afresh.",
    "captions": "Choose a captioned video.",
    "muted": "Type your request.",
    "unsupported": "Ask me what I can do here.",
    "disabled": "Check my settings.",
    "protected": "Choose a public page.",
    "dates": "Select a dated passage.",
    "terms": "Choose a clearer passage.",
    "clean": "Check the selected table.",
    "key": "Check the key name.",
    "manual": "Use the app's own controls.",
    "launch": "Open the app first.",
    "address": "Check the address in your contacts.",
    "name": "Choose a different name.",
    "pairing": "Check the link between the two computers.",
    "session": "Ask me to start a new one.",
    "outcome": "Check the result in the app.",
    "download": "Check your connection before downloading.",
    "notes": "Open the vault in Obsidian.",
    "shortcut": "Check the app's Help menu.",
    "other": "Check what finished before asking again.",
    "mailbox": "Check your inbox in the mail app.",
    "mail": "Check Sent and Drafts before sending again.",
    "message": "Check the chat before sending again.",
    "purchase": "Check your orders before buying again.",
    "submit": "Check the submission page before trying again.",
    "remove": "Check what's still there first.",
    "print": "Check the print queue before printing again.",
    "calendar": "Check the calendar before adding anything.",
    "volume": "Check your sound settings.",
    "screen": "Check which window is in front.",
    "copy": "Copy it again before asking.",
    "access": "Check the app's permissions.",
    "record": "Check the recording settings.",
    "camera": "Check the camera permission.",
    "save": "Check the destination folder.",
    "file": "Select the file again.",
    "program": "Open the app and check for a question.",
    "word": "Open the document in Word.",
    "excel": "Check the sheet in Excel before saving.",
    "whatsapp": "Check Linked Devices in WhatsApp.",
    "outlook": "Open Outlook and check your sign-in.",
    "music": "Open the music app and check what's playing.",
    "time": "Give me a time and a date.",
    "place": "Give me the name of the place.",
    "page": "Open the page in your browser.",
    "pair": "Check the connection on your phone.",
    "toddle": "Check your Toddle sign-in.",
    "picture": "Try a clearer picture.",
    "job": "Ask me what I did today.",
    "smaller": "Try a smaller part.",
    "more": "Give me a little more to work with.",
    "later": "Choose a later time.",
    "draft": "Check the address in your contacts.",
    "window": "Open the window first.",
    "setting": "Check my settings.",
    "undo": "Check the last change in the app.",
    "accessory": "Check that it's connected.",
    "link": "Check the address in your browser.",
    "profile": "Check the profile name.",
    "game": "Open the game and check its settings.",
    "chat": "Open the chat and check the name.",
    "model_setup": "Check your sign-in in Apps and models.",
    "load": "Check that the file opens on its own.",
}


def kind(error):
    """The category, including the cause of a wrapped failure. Never parse a path or a message."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if known := getattr(error, "kind", None):
            if known != "other":
                return known
        if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
            return "timeout"
        if isinstance(error, ConnectionError):
            return "down"
        if isinstance(error, MemoryError):
            return "memory"
        if isinstance(error, PermissionError) and not getattr(error, "winerror", None) and not error.filename:
            return "permission"
        if isinstance(error, OSError) and (cause := file_io.reason(error)):
            return cause
        error = error.__cause__ or error.__context__
    return "other"


def reason(key):
    """A clause, where a job already says which part failed."""
    if key in file_io.MESSAGES:
        return file_io.MESSAGES[key].rstrip(".")
    return CAUSES.get(key, CAUSES["other"])


def after_approval(pending, email):
    """Only for wording after an approval has run. Never inspect a draft or its contents."""
    if pending.sending:
        if pending.themselves and not pending.phone_file:
            return "hand_in"
        if pending.allow == "email" or pending.leaving == email:
            return "email_send"
        return "message"
    return pending.allow if pending.allow in ("delete", "purchase", "buy", "print") else ""


def precaution(tool):
    if tool in ("email_send", "email_reply", "email_forward"):
        return "mail"
    if tool in ("message", "whatsapp_send", "whatsapp_file", "send_voice", "send_message"):
        return "message"
    if tool in ("hand_in", "submit"):
        return "submit"
    if tool.startswith("calendar_"):
        return "calendar"
    if tool in ("buy", "purchase", "print", "volume"):
        return "purchase" if tool == "buy" else tool
    if "delete" in tool or "remove" in tool:
        return "remove"
    return ""


def explain(key, caution="", service=""):
    if key in file_io.MESSAGES:
        line = file_io.MESSAGES[key]
        if caution and caution != "volume":
            return line.split(", so ")[0].rstrip(".") + ". " + NEXT[caution]
        return line
    if key not in CAUSES:
        key = "other"
    why = CAUSES[key]
    if service in ("ChatGPT", "Claude"):
        why = {"login": f"I've been signed out of {service}", "timeout": f"{service} took too long",
               "down": f"{service} isn't answering", "limit": f"your {service} allowance is used up",
               "missing": f"{service} isn't installed here", "model": f"your {service} plan doesn't seem to include that"}.get(key, why)
    return f"{why[0].upper()}{why[1:]}. {NEXT[caution or key]}"


def caught(error, tool=""):
    return explain(kind(error), precaution(tool), getattr(error, "service", ""))


# An action can give a reason in words without raising. These patterns are for
# *his* lines only. Never match inside mail, a file, a quotation or a model answer.
_FAILURE = re.compile(
    r"\b(?:I (?:couldn't|can't|cannot|could not|didn't (?:catch|hear|find|get|see|understand|finish)|lost|ran out of)|"
    r"(?:couldn't|can't|cannot|could not|unable to|failed|wouldn't let|didn't work|didn't open|didn't go through|"
    r"isn't (?:there|available|answering|connected|installed|set up|running(?! hot)|working|ready)|not available|"
    r"took too long|timed out|no internet|been signed out|disk is full|something went wrong|I don't know why|"
    r"(?:could|did|does|would|will) not (?:work|open|start|save|let)|"
    r"(?:didn't|doesn't|wouldn't|won't) (?:work|start|load|let|finish|go|open|send|answer|respond|come|save|connect|turn|play|run|"
    r"close|allow|change|take|stop|move|show|stay|copy|upload|download|arrive|give|accept|apply|create|tell)|"
    r"isn't (?:here|open|on|linked|supported|signed in|responding)|aren't available|is unavailable|"
    r"not (?:connected|found|installed|supported|signed in|responding|running|set up)|"
    r"ran out of (?:room|time|space)|lost the connection|out of space|not enough (?:room|space)|"
    r"access denied|permission denied|nothing (?:found|selected|to read)|question has gone|no longer available|"
    r"no longer there|no answer|unexpected error|an error|an unexpected problem|(?:connection|network) error|"
    r"can't be reached|didn't recognise|haven't been able to|not enough space|stopped unexpectedly|"
    r"too (?:large|big|long|short|many)|not enough|gave up|no connection|is missing or empty|"
    r"waiting for this computer to be approved|my private connections are all in use|"
    r"I found no dates|I found nothing to clean|I don't have a checked shortcut|screen access is switched off|"
    r"the teleprompter closed|I stopped before saving the word list|"
    r"GitHub sign-in wasn't finished|nowhere safe to keep your GitHub sign-in|"
    r"MagicDNS is off|I need Tailscale|Tailscale needs permission|is signed out|"
    r"isn't enough room|microphone is muted|has no captions|there are no captions|"
    r"(?:isn't|aren't) switched on|(?:page|video|site) needs a sign-in|"
    r"(?:recording|editing|presentations|teleprompter|feature) (?:is|are) off|"
    r"only do that on Windows|doesn't seem to be running|I don't know how to|"
    r"no microphone found|not allowed|wasn't allowed|reconnecting|no longer have that|"
    r"lost touch|not sure what finished|didn't attach|didn't download|didn't go|"
    r"plan doesn't (?:seem to )?(?:include|cover)|allowance is used up|usage limit|didn't get a usable answer|"
    r"has the file locked|is read-only|file changed|drive is disconnected|ran out of memory|"
    r"I don't know what stopped me|has gone by|have gone by|unavailable|wouldn't (?:put|press|make|have|hold|shut|minimise|do)|"
    r"not working yet|takes too long|(?:file|attachment) is empty|switched off in my settings))\b", re.I)
_STEP = re.compile(
    r"(?:^|[.!?,:…—;\n] |\b(?:so|then|please|but|just) )"
    r"(?:try|check|open|close|choose|pick|type|tap|press|click|say|ask|tell|give|use|make|wait|look|let|turn|"
    r"recalculate|teach|answer|connect|reconnect|plug|allow|sign|send|save|keep|select|highlight|move|rename|free|set|put|take|bring|show|"
    r"change|find|start|restart|run|leave|drop|unlock|download|install|share|add|do|switch|go|see|call|stop|"
    r"enable|refresh|reload|repeat|read|copy|paste|record|play|finish|hold|write|split|link|update|remove|"
    r"reopen|attach|drag|clear|scroll|enter|return|visit|follow|unmute|reset|"
    r"speak|shut|unplug|clean|review|shorten|name|cancel|stick|build|fix|pair|rebuild|restore|edit|draw|"
    r"I'll (?:pick up|send it|carry on|let you know|come back)|I need you to|"
    r"I can still|you can|you'll need|you could|you may|shall I|would you|don't)\b|"
    r"\b(?:instead|yourself|before (?:you|trying)|ask me (?:for|again)|try again|until you|once you|"
    r"you'll have to|need you to|say [“\"]|you can still|I'll tell you when|I'll try again|I'll keep trying)\b|\?$", re.I)
_TECHNICAL = re.compile(r"(?:\b[A-Za-z]:[\\/]|\\\\|(?:^|\s|[“\"'])(?:~?/|\.\./)\w|\b\w+(?:Error|Exception)\b|"
                        r"\b(?:errno|HTTP|HRESULT|WinError|Traceback|EACCES|ECONNREFUSED|ENOENT|ENOSPC|PermissionError)\b|(?i:\b(?:error|code|status)\s*[:#]?\s*\d+)|\b0x[0-9a-f]+\b|https?://)")
# A fixed, privacy-safe explanation for a local failure without a typed exception.
# Match only what was actually said. Don't turn a missing file into a diagnosis of a disconnected drive.
_WORDS = [
    ("launch", "^(?:it|the app) isn't open[.!]?$"),
    ("dates", "I found no dates in the text I could read"),
    ("shortcut", "I don't have a checked shortcut|couldn't (?:confirm|verify) a shortcut"),
    ("terms", "I couldn't verify any key terms"),
    ("clean", "I found nothing to clean"),
    ("expired", "question has gone|question has expired|question is no longer current"),
    ("captions", "has no captions|there are no captions"),
    ("muted", "microphone is muted"),
    ("unsupported", "only (?:do that|use the screen) on Windows|can't do that on a Mac|only works on Windows|isn't available on this computer"),
    ("disabled", "screen access is switched off|(?:isn't|aren't) switched on|switched off in my settings|(?:recording|editing|presentations|teleprompter|feature) (?:is|are) off"),
    ("protected", "(?:page|video|site) needs a sign-in"),
    ("large", "too (?:large|big)|too many (?:files|words|rows|items)|more than I can handle at once"),
    ("memory", "ran out of memory|out of memory"),
    ("full", r"(disk|drive) is full|out of (disk )?space|isn't enough room on the disk"),
    ("locked", r"has the file locked|file is (?:in use|locked)"),
    ("readonly", "read.only"),
    ("cloud", "still in onedrive or icloud"),
    ("drive", "drive is disconnected"),
    ("changed", "file changed"),
    ("gone", "file isn't there (?:any more|now)"),
    ("long", "file path is too long"),
    ("taken", "already used that file name"),
    ("timeout", "didn't open in time|timed out|took too long|took longer than|ran out of time|didn't answer in time"),
    ("offline", "no internet|internet (?:seems to be|is) down|while offline"),
    ("login", "signed out|not signed in"),
    ("limit", "reached its limit|allowance is used up|usage limit"),
    ("permission", "permission denied|access denied|wasn't allowed|not allowed|denied access"),
    ("model", "plan doesn't (?:seem to )?(?:include|cover)"),
    ("odd", "usable answer"),
    ("down", "isn't answering|not answering|got no answer"),
    ("mic", "couldn't hear you|didn't (?:hear|catch that)|make out what you said"),
    ("missing", "isn't installed|not installed"),
    ("find", "(?:can't|couldn't|didn't) find|isn't there|not found|no longer there|no longer have that"),
    ("read", "(?:can't|couldn't) (?:read|open)"),
    ("detail", "didn't catch|(?:can't|couldn't) tell (?:who|which|what)|didn't understand"),
    ("reach", "(?:can't|couldn't) (?:get through|reach|connect)"),
]
_WORDS = [(k, re.compile(pattern, re.I)) for k, pattern in _WORDS]
CAUSES.update(mic="I couldn't hear you clearly", find="I couldn't find a match", read="I couldn't open or read it",
              detail="I couldn't tell which one you meant", reach="I couldn't get through")
NEXT.update(mic="Check which microphone I'm using.", find="Check the name and where it is.",
            read="Check that you can open it yourself.", detail="Give me the missing detail.",
            reach="Check the connection.")


# These words suggest a useful check, never a cause. Specific precautions
# take precedence over instructions to repeat a possibly completed action.
_CHECKS = [
    ("mail", r"sent and drafts|(?:send|sent|sending).*(?:email|mail|draft)|(?:email|outlook).*(?:send|sent)"),
    ("message", r"check the chat before sending|(?:send|sent|sending).*(?:message|whatsapp)|(?:whatsapp|message).*(?:send|sent)"),
    ("purchase", r"order went through|purchase|payment|checkout|buy it|charged"),
    ("submit", r"hand in|handed in|submit|submission"),
    ("shortcut", r"shortcuts?"),
    ("address", r"address|invalid address"),
    ("mail", r"drafts?|already sent|been sent"),
    ("mailbox", r"newsletter|follow-up|mailbox|inbox"),
    ("manual", r"leave .+ to you|control|the pc|my display"),
    ("launch", r"doesn't seem to be running|isn't running|not running"),
    ("name", r"same name|names?|rename"),
    ("pairing", r"computer[s]? (?:aren't|isn't) linked|two computers|my other computer"),
    ("session", r"session is over|already finished|finished already"),
    ("outcome", r"output changed|changed since|not sure what finished|couldn't verify"),
    ("download", r"downloads?|downloaded|downloading|zip|zipped"),
    ("notes", r"obsidian|vaults?"),
    ("key", r"key|keys|key combination"),
    ("later", r"has gone by|have gone by|too late|time has passed|in the past"),
    ("smaller", r"too (?:large|big|long|many)|takes too long|fewer|too much|smaller|too small"),
    ("more", r"too short|not enough (?:information|detail|words)"),
    ("accessory", r"not connected|isn't connected|disconnected|unavailable"),
    ("window", r"no windows|window isn't|couldn't find a .+ window"),
    ("load", r"file is empty|missing or empty|file is damaged"),
    ("profile", r"profile"),
    ("draft", r"recipient|full email address|email address"),
    ("accessory", r"wifi|wi-fi|router|network|bluetooth|usb|devices?|lights?|openrgb|connected|connect|other computer"),
    ("mailbox", r"mail|email|replies|mailbox|address it was sent from"),
    ("chat", r"chat|discord|messages?|contacts?"),
    ("model_setup", r"claude|chatgpt|plan limit"),
    ("link", r"hyperlink|link|web address|url"),
    ("setting", r"turned off|switched off|settings|set up here"),
    ("undo", r"undo|take back|change it back|changed since|restore"),
    ("game", r"game|minecraft|mods?"),
    ("remove", r"delete|remove|recycle bin|trash|take .+ away"),
    ("print", r"print|printer|printing"),
    ("calendar", r"calendar|appointment|meeting"),
    ("whatsapp", r"whatsapp|linked devices"),
    ("outlook", r"outlook|inbox"),
    ("toddle", r"toddle"),
    ("excel", r"excel|spreadsheet|workbook|cells|formula"),
    ("word", r"word document|in word|word is"),
    ("music", r"spotify|music|song|playlist|track"),
    ("camera", r"camera"),
    ("volume", r"microphone|speakers?|sound|volume|audio"),
    ("record", r"recording|record"),
    ("copy", r"clipboard|paste"),
    ("access", r"permission|access to"),
    ("page", r"web page|website|browser|chrome|safari|edge"),
    ("picture", r"photo|picture|image|sketch"),
    ("pair", r"phone|iphone|ipad|pairing|Tailscale|MagicDNS|private connections"),
    ("screen", r"window|screen|in front|keyboard|mouse|clicks?"),
    ("save", r"save|saving|write|folders?|backup|version|move|drive|destination"),
    ("file", r"copies|copy"),
    ("load", r"document|headings?|pages?|text|table|rows?|columns?|slides?|scan|paragraph"),
    ("setting", r"quick box|turned off|settings|switch|blocked"),
    ("screen", r"monitor|button|click|press|on screen|pointer|in front|cursor|on display"),
    ("toddle", r"school|homework|classes?|lessons?|assignments?"),
    ("file", r"files?|documents?|pdf|slides|attachments?"),
    ("time", r"when|what time|which day|which date|date|timer|reminder|alarm"),
    ("place", r"place|city|weather"),
    ("program", r"app|program|macos|windows"),
    ("job", r"job|task|step|errand"),
]
_CHECKS = [(key, re.compile(rf"\b(?:{terms})\b", re.I)) for key, terms in _CHECKS]
_CAUTION = {"mail", "message", "purchase", "submit", "remove", "print", "calendar"}


# "Playing I Can't Get No Satisfaction" and "I'll remind you at 9: the printer isn't working" went well.
# His own reason after a colon ("It hasn't left yet: I can't reach the internet") still counts.
_WENT_WELL = re.compile(r"(?:(?:now )?(?:playing|queuing|adding|sending|opening|starting|showing|searching for|looking for)\b|"
                        r"i'll (?:remind|tell|let|add|note|play|wake|message|send|ask|text|email|put)\b|(?:noted|added|queued|got it|reminder|next up|up next)\b|"
                        r"(?-i:(?:That's|This is|It's) [A-Z]))", re.I)
_QUOTED = re.compile("“")


def recognise(text, tool="", *, failed=False):
    """Only keys from the tables above may survive the turn."""
    line = hidden(text, "").strip().replace("’", "'")
    if not failed and (_WENT_WELL.match(line) or line not in file_io.MESSAGES.values() and not _FAILURE.search(_QUOTED.split(line, maxsplit=1)[0][:400])):
        return None
    if line.startswith(("That's already a ", "That is already a ")):
        return None
    if not line or not failed and line not in file_io.MESSAGES.values() and not _FAILURE.search(line[:400]):
        return None
    if not failed and re.search(r"\b(?:so I asked|but I used|so I used|but it worked|but it.s working now|it worked later)\b", line, re.I):
        return None
    # A path can look exactly like a service, a chat or a reason. Never
    # diagnose an error from a folder name or the tail of an OS diagnostic.
    line = _TECHNICAL.split(line[:500], maxsplit=1)[0]
    key = next((k for k, pattern in _WORDS if pattern.search(line)), "other")
    service = next((n for n in ("ChatGPT", "Claude") if n in line), "")
    hint = precaution(tool) or next((k for k, pattern in _CHECKS if pattern.search(line)), "")
    if key != "other" and hint not in _CAUTION:
        hint = ""
    return key, hint, service


def technical(text):
    return bool(_TECHNICAL.search(hidden(text, "")))


def advised(text, problem=None):
    """Finish a short local reply once, before translation. Leave questions and quoted material alone."""
    problem = problem or recognise(text)
    if not problem:
        return text
    key, caution, service = problem
    if text.startswith(("Something went wrong with the GitHub sign-in,", "The GitHub sign-in wasn't finished,")):
        # Keep the existing question about opening the unsent report as a form.
        follow = text.partition(". ")[2]
        if not _STEP.search(follow):
            follow = "Check the sign-in page."
        return "GitHub sign-in stopped. I don't know why. I'll wait. " + follow
    if text.startswith("This computer has nowhere safe to keep your GitHub sign-in,"):
        return text if "form" in text else text + " Use the form in your browser."
    if technical(text):
        return explain(key, caution, service)
    if "something went wrong" in hidden(text, "").lower():
        text = re.sub("something went wrong", "I don't know what stopped me", text, count=1, flags=re.I)
    if _STEP.search(hidden(text)) or text.endswith("?"):
        return text
    extra = NEXT.get(caution or key)
    if extra is None:  # native file error with just part of the original line
        extra = file_io.MESSAGES[key].split(", so ")[-1]
        extra = extra[:1].upper() + extra[1:]
    if key == "other" and "I don't know" not in text and re.fullmatch(
            r"(?:I couldn't (?:finish|do|manage|start|complete|save)|That didn't work|It failed|I couldn't get through)[^:;]*", text):
        extra = "I don't know why. I'll wait. " + extra
    return text.rstrip(" .") + ". " + extra


class ReaderFailure(str):
    """Mark our own words before a reader can mix them with outside content."""

    def __new__(cls, text, error=None):
        if error is None:
            problem = recognise(text, failed=True)
            words = advised(text, problem)
        else:
            key = kind(error)
            if key == "other" and isinstance(error, (ValueError, TypeError, AttributeError, KeyError)):
                key = "odd"  # missing or malformed answer
            service = getattr(error, "service", "")
            problem = (key if key in CAUSES or key in file_io.MESSAGES else "other", "",
                       service if service in ("ChatGPT", "Claude") else "")
            words = f"{text} {explain(*problem)}".strip()
        obj = super().__new__(cls, words)
        obj.problem = problem
        return obj


def action_error(error, tool):
    """An action may have kept just the task name and chained the real reason."""
    text = str(error)
    problem = recognise(text, tool, failed=True)
    cause = kind(error)
    if problem and (cause in file_io.MESSAGES or cause in CAUSES and cause != "other"):
        key, hint, service = problem
        if key in ("other", "read", "reach") and not _STEP.search(hidden(text)):
            return explain(cause, hint if hint in _CAUTION else "", service)
    if technical(text):
        return advised(text, problem) if problem else caught(error, tool)
    return text


def note_line(brain, text):
    """A failure which goes straight to the box without a conversational reply."""
    problem = recognise(text, failed=True)
    if problem and (review := getattr(brain, "went_wrong", None)):
        review.remember(problem)
    return advised(text, problem)


def note_error(brain, error):
    key, service = kind(error), getattr(error, "service", "")
    problem = (key if key in CAUSES or key in file_io.MESSAGES else "other", "",
               service if service in ("ChatGPT", "Claude") else "")
    if review := getattr(brain, "went_wrong", None):
        review.remember(problem)
    return problem


def finish(brain, reply):
    """At delivery, after any safe retry. A failed attempt which recovered isn't the last failure."""
    if isinstance(reply.text, ReaderFailure):
        if review := getattr(brain, "went_wrong", None):
            review.remember(reply.text.problem)
        return
    local = reply.details.get("local")
    if local in ("went_wrong", "last_failure", "live_show", "dictation", "reading", "quiz", "debate", "show",
                 "interpreting", "ask_page", "ask_video", "ask_my_files", "small_print", "lesson", "call_notes"):
        return
    steps = reply.details.get("steps") or ()
    failed = next((s for s in reversed(steps) if s.get("error") or s.get("result") in ("failed", "gave_up", "error")), None)
    if not failed and reply.model != "instant" and not local and not steps:
        return
    tool = str((failed or {}).get("tool", ""))
    problem = (failed or {}).get("failure") or recognise(reply.spoken, tool, failed=bool(failed))
    if failed and not problem and not hidden(reply.spoken, "").strip():
        problem = ("other", precaution(tool), "")
    if not problem:
        return
    if review := getattr(brain, "went_wrong", None):
        review.remember(problem)
    if not reply.spoken or reply.spoken.rstrip().endswith("?") or not hidden(reply.spoken, "").strip():
        return
    reply.spoken = (advised(reply.spoken, problem)
                    .replace("Turn it on in config.yaml.", "Turn it on in my settings.")
                    .replace("MagicDNS is off.", "Tailscale can't find this computer by name.")
                    .replace("settings.yaml", "my settings file"))
    if reply.text and hidden(reply.text, "").strip():
        reply.text = advised(reply.text, problem)
