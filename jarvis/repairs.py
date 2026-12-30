"""What is wrong with something on this computer, and how to put it right: a printer, the sound, Bluetooth, the internet, an app that is stuck.

Nothing here talks to the user. look() only reads, and names the likeliest causes first. question() is what has to be asked before a fix, with
what it costs, and run() does it after a yes, then looks again. fix_pc.py does the talking.

What can be found and what can be done about it are fixed lists (FINDINGS and FIXES), so no model and nobody else can have anything done that isn't
in them. Their words are general ones: never a printer's name, an app's or a number. Those are only in a Finding, which stays on this computer.

No fix deletes files, touches accounts, security software or the firewall, or installs anything.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import failures
from .request_words import pattern
from .actions.pc import ActionError
from .mac import IS_MAC

AREAS = {
    "printer": "the printer", "sound": "the sound", "microphone": "the microphone", "camera": "the camera", "bluetooth": "Bluetooth",
    "internet": "the internet", "screen": "the other screen", "device": "something plugged in", "desktop": "the taskbar and desktop",
    "app": "an app", "update": "Windows Update" if not IS_MAC else "the updates", "clock": "the clock",
}
STUCK_AFTER = 90      # seconds a document waits before it counts as stuck
CLOCK_OFF = 60        # seconds
SETTLE = 6.0          # how long a fix gets to show


@dataclass(frozen=True)
class General:
    """A cause, in words that name nothing on this computer. you: what the user has to do about it by hand."""
    says: str
    you: str = ""


@dataclass(frozen=True)
class Fix:
    """does: finishes "Shall I ...?". friend: a friend's Jarvis may suggest it. admin: Windows itself asks for permission, on this computer's screen."""
    does: str
    friend: bool = True
    admin: bool = False


@dataclass
class Finding:
    id: str
    words: str = ""               # what is wrong, by name: only for the user of this computer
    fixes: tuple[str, ...] = ()
    you: str = ""
    sure: bool = True             # it was seen, and will be seen to have gone. False for "it may help to restart it"
    area: str = ""
    what: str = ""                # what was asked about, to look again
    on: dict = field(default_factory=dict)   # what the fix is done to
    cost: str = ""                # what is lost, said with the question


@dataclass
class Outcome:
    result: str                   # "worked", "not" (done, and it is still wrong) or "couldnt" (nothing was done)
    words: str
    did: str = ""                 # finishes "I ...", for "what did you do today?"
    undo: dict | None = None
    changed: bool = False         # "couldnt", as it isn't what it was when they were asked: it may be offered again
    going: bool = False           # it was begun, and isn't seen to have finished


class StillGoing(ActionError):
    """It was begun, and takes longer than anyone would wait."""


FINDINGS = {
    "print_service_off": General("The part of the computer that prints has stopped."),
    "no_printer": General("No printer is set up on the computer.", "Switch the printer on, then add it in the computer's printer settings."),
    "printer_paper": General("The printer is out of paper.", "Put paper in it."),
    "printer_jam": General("The printer says paper is jammed in it.", "Switch it off, take the paper out gently, and switch it on again."),
    "printer_open": General("The printer says something on it is open.", "Close all its doors and lids."),
    "printer_ink": General("The printer says it is out of ink or toner.", "Put a new cartridge in."),
    "printer_attention": General("The printer wants something done at the printer itself.", "Look at its lights or its little screen."),
    "printer_paused": General("The printer is paused."),
    "printer_offline": General("The computer can't reach the printer.", "Check it's switched on, and on the same Wi-Fi as the computer or that its cable is in."),
    "queue_stuck": General("A document is stuck, and everything behind it is waiting."),
    "wrong_printer": General("The computer prints somewhere else by default."),
    "printing_unclear": General("Nothing looks wrong with the printer from the computer. Restarting the part that prints often clears it."),
    "sound_off": General("The sound is muted."),
    "sound_low": General("The volume is all the way down."),
    "sound_elsewhere": General("The sound may be going to another device."),
    "no_output": General("The computer sees nothing to play sound on.", "Check that the speakers or headphones are on, and plugged in or connected."),
    "sound_service_off": General("The part of the computer that plays sound has stopped."),
    "sound_unclear": General("Nothing looks wrong with the sound. Restarting the part that plays it often helps."),
    "mic_blocked": General("The computer's privacy settings keep apps from the microphone.", "Switch on microphone access in the privacy settings."),
    "mic_muted": General("The microphone is muted in the computer's settings."),
    "no_mic": General("The computer sees no microphone.", "Check that it's plugged in, or that the headset is on."),
    "mic_unclear": General("Nothing looks wrong with the microphone.", "Check for a mute button on the headset, that the app has the right microphone in its own settings, and that it's allowed to use the microphone."),
    "camera_blocked": General("The computer's privacy settings keep apps from the camera.", "Switch on camera access in the privacy settings."),
    "camera_busy": General("Another app is using the camera.", "Close that app, then try again."),
    "camera_unclear": General("Nothing looks wrong with the camera.", "Check for a cover or a switch on it, that the app has the right camera in its own settings, and that it's allowed to use the camera."),
    "bluetooth_off": General("Bluetooth is switched off."),
    "bluetooth_service_off": General("The part of the computer that runs Bluetooth has stopped."),
    "no_bluetooth": General("The computer sees no Bluetooth of its own.", "Restart the computer. If it's still missing, it may be switched off in the computer's start-up settings, or need an adapter."),
    "bluetooth_unclear": General("Bluetooth itself is on.", "Switch the other thing off and on again near the computer. If that doesn't do it, remove it in the Bluetooth settings and pair it again."),
    "wifi_off": General("Wi-Fi is switched off."),
    "network_disabled": General("The network connection is switched off in the computer's settings."),
    "no_network": General("The computer isn't connected to any network.", "Pick the Wi-Fi network again, or push the network cable in at both ends."),
    "sign_in_page": General("The network wants a sign-in first.", "Open the browser and sign in on the page that comes up."),
    "proxy_dead": General("The internet is set to go through a proxy that isn't answering."),
    "router_silent": General("The router isn't answering.", "Unplug the router, wait thirty seconds, plug it in again, and give it two minutes."),
    "provider_down": General("The router answers, but nothing beyond it does.", "Restart the router. If that doesn't help, it's the internet company: ask them if there's a fault."),
    "names_failing": General("The connection works, but addresses can't be looked up."),
    "internet_unclear": General("The connection works from here.", "Try another website. If only one fails, it's that site and not the computer."),
    "device_off": General("A device is switched off in the computer's settings."),
    "device_fault": General("A device is reporting a fault."),
    "device_driver": General("A device has no working driver.", "Look under optional updates in Windows Update for its driver, or on its maker's website."),
    "device_unclear": General("The computer reports nothing wrong with it.", "Unplug it, try another socket, and charge it or change its batteries if it has any."),
    "one_screen": General("The computer is using only one screen."),
    "no_second_screen": General("The computer doesn't see another screen.", "Check it's switched on, set to the right input, and that the cable is in at both ends."),
    "desktop_stuck": General("The taskbar and desktop can be started again on their own."),
    "app_stuck": General("The app isn't answering the computer."),
    "app_hidden": General("The app is running with no window, which can keep it from opening."),
    "app_crashing": General("The app has been crashing.", "Update it. If that doesn't help, uninstall it and install it again."),
    "app_unclear": General("The app looks fine from the outside. Closing it completely and opening it again often helps."),
    "app_closed": General("The app isn't running."),
    "restart_waiting": General("An update is waiting for the computer to restart.", "Save your work, then restart the computer."),
    "disk_full": General("The disk is too full for updates.", "Clear some space first."),
    "update_unclear": General("The updating itself may be stuck. Restarting it often helps."),
    "clock_wrong": General("The clock is wrong."),
    "clock_right": General("The clock agrees with the internet, so it may be the time zone.", "Look at the time zone in the date and time settings."),
}
FIXES = {
    "start_printing": Fix("start it again", admin=True),
    "restart_printing": Fix("restart the printing service", admin=True),
    "resume_printer": Fix("let it carry on"),
    "clear_queue": Fix("clear what's waiting"),
    "use_printer": Fix("make the real printer the usual one"),
    "unmute": Fix("unmute it"),
    "turn_up": Fix("turn it up"),
    "move_sound": Fix("move the sound to the other device"),
    "restart_sound": Fix("restart the sound service", admin=True),
    "unmute_mic": Fix("unmute it"),
    "bluetooth_on": Fix("switch it on"),
    "restart_bluetooth": Fix("restart Bluetooth", admin=True),
    "wifi_on": Fix("switch it on"),
    "enable_network": Fix("switch it on", admin=True),
    "restart_network": Fix("restart the network connection", admin=True),
    "flush_names": Fix("clear the old addresses it remembers"),
    "proxy_off": Fix("switch the proxy off", friend=False),
    "enable_device": Fix("switch it on", admin=True),
    "restart_device": Fix("restart that device", admin=True),
    "find_devices": Fix("have the computer look for new devices again", admin=True),
    "extend_screens": Fix("use both screens"),
    "restart_desktop": Fix("restart the taskbar and desktop"),
    "restart_app": Fix("close it by force and open it again"),
    "open_app": Fix("open it"),
    "restart_updates": Fix("restart Windows Update", admin=True),
    "set_clock": Fix("set it by the internet", admin=True),
    "open_settings": Fix("open the settings for it", friend=False),
}

# ---------- what was said ----------
_WORDS = {
    "printer": r"(?:(?:[\w-]+ )?printers?|printing)",
    "sound": r"(?:(?:pc|computer|laptop|the) )?(?:sound|audio|speakers?|headphones?|headsets?|earphones?|earbuds?|air ?pods)",
    "microphone": r"(?:mic|mike|microphone)",
    "camera": r"(?:web ?cam|camera)",
    "bluetooth": r"(?:bluetooth(?: (?:headphones?|headset|speakers?|mouse|keyboard|controller|connection|devices?))?)",
    "internet": r"(?:wi-?fi|internet|network|ethernet|(?:internet|network|wi-?fi) connection)",
    "screen": r"(?:(?:second|other|external|extra|left|right) (?:monitor|screen|display))",
    "device": r"(?:(?:usb|wireless|wired) )?(?:mouse|keyboard|track ?pad|touch ?pad|controller|gamepad|usb(?: (?:stick|drive|port|key))?|memory stick|external (?:hard )?drive|touch ?screen|scanner|drawing tablet|dongle)",
    "desktop": r"(?:task ?bar|start (?:menu|button)|desktop(?: icons)?|system tray|file explorer|dock|menu bar)",
    "update": r"(?:windows )?updates?",
    "clock": r"(?:(?:computer|pc)(?:'s)? )?clock",
}
_MINE = r"(?:(?:my|the|our|this|any|all) )*(?:(?:pc|computer|laptop|mac)(?:'s)? )?"
_GOOD = r"(?:(?:just |perfectly )?(?:fine|ok|okay|good)|well|perfectly)"
_DEVICE = re.compile(_MINE + "(?:" + "|".join(_WORDS.values()) + ")")
_WAS_FINE = re.compile(rf"(?P<what>(?:my|the|our|this) {_WORDS['printer']}|printers?|printing|{_MINE}wi[ -]?fi(?: connection)?) "
                       rf"(?:(?:was|were) {_GOOD}|(?:worked|was working|were working)(?: {_GOOD})?) "
                       r"(?:until )?(?:yesterday(?: morning| afternoon| evening)?|last night|last week|this morning|this afternoon|earlier(?: today)?)")
_LATELY = r"(?: (?:again|right now|now|today|at all|any ?more|all of a sudden|suddenly|on (?:my|this|the) (?:pc|computer|laptop|mac)|properly|either|for some reason|lately|when i .{2,40}|to (?:my|the|this) (?:pc|computer|laptop|mac|wi-?fi|internet|network|printer)))*"
_SO = r"(?:just|still|suddenly|really|always|now|completely|totally|kind of|sort of|all|also|again) "
_VERB = r"(?:work|connect|pair|print|turn on|switch on|come on|respond|start|load|show(?: up)?|stay connected|charge|move|click|type|open|go|scan|pick (?:me|anything) up|do anything|appear|install|finish|play)"
_DOING = r"(?:working|connecting|pairing|printing|responding|showing(?: up)?|detected|being (?:detected|recogni[sz]ed)|recogni[sz]ed|turning on|coming on|charging|connected|moving|scanning|picking (?:me|anything) up|playing|installing|going|right|loading|coming (?:out|through)|there)"
_BROKEN = r"(?:broken|down|dead|stuck|frozen|gone|missing|offline|acting (?:up|weird|strange)|messed up|playing up|not (?:being )?" + _DOING + r"|crackling|cutting out|wrong|jammed|busted|bugged|glitching|freaking out)"
_BAD = rf"(?:(?:{_SO})*(?:won't|will not|doesn't|does not|can't|cannot|don't|do not|refuses to) (?:{_SO})*(?:even )?{_VERB}|(?:is|are|has|have|'s|went|got|keeps getting|has gone)? ?(?:{_SO})*{_BROKEN}|" \
       rf"(?:is|are|was)n't (?:{_SO})*{_DOING}|(?:{_SO})*(?:has |have |'s )?(?:just |suddenly )?(?:stopped (?:working|printing|responding|connecting|playing)|died|disappeared|vanished|crashed|froze|broke)|" \
       r"keeps? (?:on )?(?:disconnecting|dropping|cutting out|crashing|freezing|failing|stopping|turning off|getting stuck|disappearing|crackling))"
_LEAD = re.compile(r"^(?:(?:hey|hi|ok|okay|so|and|but|well|um|uh|oh|jarvis|sir|please|help(?! me| with)|look|listen|man|bro|dude|ugh|damn|can you|could you|would you|will you|i need you to|i want you to|i think|it seems|it looks like|"
                   r"there's a problem|for some reason|suddenly|now|right|yo) )+")
_TAIL = re.compile(r"(?: (?:please|jarvis|sir|for me|bro|man|dude|thanks|thank you|can you (?:help|fix (?:it|that|them)|sort it(?: out)?|look|take a look)(?: me)?|help(?: me)?|(?:please )?fix (?:it|that|them)|what's wrong(?: with it)?|what do i do|any idea why))+$")
_WISH = r"(?:(?:help me )?(?:fix|repair|troubleshoot|sort out|mend|sort)|help me with|help with|(?:there's |there is )?(?:something(?:'s| is)?|what's|what is) (?:wrong|up|the matter|going on) with|(?:i'm |i am )?having (?:trouble|problems|issues) with|(?:i have |i've got |there's )(?:a |some )?(?:problems?|issues?|trouble) with|" \
        r"get (?=.+ working)|have a look at|take a look at|figure out what's wrong with|find out what's wrong with|(?:find out |tell me )?why (?=.*\bn't\b|.*\bnot\b|.*\bwon't\b|.*\bcan't\b))"
_NAMED = re.compile(r"(?:the )?(?P<app>[a-z0-9][\w.+&' -]{1,34}?)(?:'s| is| has| are)? (?P<how>(?:" + _SO + r")*(?:frozen|stuck|not responding|hanging|crashed|froze)|(?:" + _SO + r")*(?:won't|will not|doesn't|can't|refuses to|isn't|is not|not) (?:" + _SO +
                    r")*(?:even )?(?:open(?:ing)?|start(?:ing)?|launch(?:ing)?|load(?:ing)?|close|quit|respond(?:ing)?|work(?:ing)?|run(?:ning)?)|(?:stopped (?:working|responding)|keeps? (?:on )?(?:crashing|freezing|closing(?: itself)?|quitting|getting stuck|hanging)))")
_NONE_OF = {
    "sound": re.compile(r"(?:(?:there's|there is|i have|i've got|i get|i'm getting|getting) )?no (?:sound|audio)(?: (?:from|on|in|out of|coming from|coming out of) .{2,40})?|i (?:can't|cannot|don't) hear (?:anything|any sound|a thing|my (?:pc|computer|music|game))(?: (?:from|on|in|out of) .{2,40})?|"
                        r"nothing(?:'s| is) (?:coming out of|playing (?:on|through)) (?:my|the) (?:speakers?|headphones?|headset)"),
    "microphone": re.compile(r"(?:(?:nobody|no one)(?: on \w+)? (?:can )?hears?|(?:people|they|my (?:friends?|team|mum|mom|dad|teacher)|everyone|everybody)(?: on \w+)? (?:can't|cannot|don't|couldn't)(?: even)? hear) me(?: (?:on|in) .{2,30})?"),
    "internet": re.compile(rf"(?:there's |there is |i have |i've got |we have )?no (?:internet|wi-?fi|connection)(?: connection| access)?{_LATELY}|(?:i |we )?(?:can't|cannot) (?:connect to|get on|get onto|get|join) (?:the |my |our |any )?(?:internet|wi-?fi|network|online){_LATELY}|i(?:'ve| have)? lost (?:my |the )?(?:internet|wi-?fi|connection)"),
    "printer": re.compile(r"(?:i |it )?(?:can't|cannot|won't) print(?: (?:anything|this|it|my .{2,40}|out .{2,40}|from .{2,40}))?|nothing(?:'s| is)? (?:printing|comes out of the printer|coming out of the printer)|there's a paper jam|the printer(?:'s| is) jammed"),
    "camera": re.compile(r"(?:nobody|no one) (?:can )?see me(?: (?:on|in) .{2,30})?|(?:people|they|my friends?|everyone) (?:can't|cannot) see me(?: (?:on|in) .{2,30})?"),
    "screen": re.compile(rf"(?:my |the )?(?:pc|computer|laptop|mac|windows) (?:doesn't|won't|can't|isn't) (?:see|seeing|detect|detecting|find|finding|recogni[sz]e|recogni[sz]ing|show(?: anything)? on) (?:my |the )?(?:{_WORDS['screen']}|monitor)"),
    "clock": re.compile(r"(?:the |my )(?:time|date|clock)(?:'s| is) wrong(?: on (?:my|this|the) (?:pc|computer|laptop|mac))?|(?:my |the )(?:pc|computer|laptop|mac) (?:shows|has|says) the wrong (?:time|date)"),
}
_A_FAULT = re.compile(r"\b(?:fix|repair|troubleshoot|wrong|trouble|problems?|issues?)\b")
_WHOLE = re.compile(r"(?:my |the |this )?(?:pc|computer|laptop|mac|machine|windows)")


def plainly(text: str) -> str:
    t = re.sub(r"[^\w\s'.+&-]+", " ", text.lower().replace("\u2019", "'"))
    t = re.sub(r"(?<!\w)[.-]|[.-](?!\w)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = _LEAD.sub("", t)
    return _TAIL.sub("", t).strip()


def area_of(text: str, app=lambda name: False) -> tuple[str, str] | None:
    """(area, what was named) for "my printer won't work", "I have no sound", "Word is frozen", or None if that isn't what it is about.
    app: whether something by that name is an app here. ("", "") for "fix my PC": there is something wrong and nothing more is said."""
    t = plainly(text)
    if not t or len(t.split()) > 22:
        return None
    if m := _WAS_FINE.fullmatch(t):
        t = m["what"].replace("wi fi", "wifi") + " won't work"
    # "Why won't my printer print" says the same as "my printer won't print".
    t = pattern(r"^why (won't|isn't|aren't|doesn't|don't|can't|is|are|does|do|has|did) ((?:my |the |our )?.+?) (?=(?:" + _DOING + "|" + _VERB + "|" + _BROKEN + r"|not |frozen|crash|freez|keep|stop|hear|launch|clos|quit|run)\b)").sub(r"\2 \1 ", t)
    t = re.sub(r"^why (?=i |nobody |no one |there's |there is )", "", t)
    for area, said in _NONE_OF.items():
        if said.fullmatch(t):
            return area, ""
    wish = pattern(_WISH).match(t)
    rest = re.sub(r" (?:working|sorted|to work)(?: again)?$", "", t[wish.end():].strip()) if wish else ""
    if wish and _WHOLE.fullmatch(rest) and wish[0].split()[-1] in ("fix", "repair", "troubleshoot", "mend", "sort", "out"):
        return "", ""
    # Avoid building a separate long fault pattern for every device on the first unrelated turn.
    for area, thing in _WORDS.items() if wish or _DEVICE.match(t) else ():
        if area == "update" and not re.search(r"windows|\b(?:install|pc|computer)", t):
            continue  # his own updates, or an app's
        if area == "desktop" and wish and "sort" in wish[0]:
            continue  # tidying it up
        if wish and pattern(_MINE + thing + _LATELY).fullmatch(rest) or pattern(_MINE + rf"(?P<it>{thing}) ?{_BAD}{_LATELY}").fullmatch(t):
            if area in ("sound", "device") and re.search(r"\b(?:connect|pair)", t):
                area = "bluetooth" if not re.search(r"\b(?:usb|wired)\b", t) else area  # "my headphones won't connect"
            name = re.search(r"([\w-]+) printer", t) if area == "printer" else None
            if area == "internet" and re.search(r"wi-?fi", t):
                return area, "wifi"  # it may be off while a cable is in
            return area, name[1] if name and name[1] not in ("my", "the", "our", "this", "a", "fix", "with", "any", "computer", "pc", "laptop") else ""
    named = _NAMED.fullmatch(pattern(_LATELY + "$").sub("", t))
    it = named["app"] if named else rest if wish and _A_FAULT.search(wish[0]) and not re.match(r"(?:the|this|that) ", rest) else ""  # "help me with Word" and "fix the word" are about other things
    it = re.sub(r"^(?:my|the|this) ", "", it).strip()
    if it and it != "settings" and not _WHOLE.fullmatch(it) and app(it):
        return "app", it
    return None


# ---------- looking ----------
_SELDOM = re.compile(r"digital|spdif|s/pdif|hands-free|virtual|steam streaming", re.I)


def _worst_code(code: int) -> str:
    """What one of Windows' numbers for a device that doesn't work means (Device Manager's codes)."""
    return "device_off" if code == 22 else "device_driver" if code in (1, 18, 28, 31, 32, 37, 39, 40, 41, 48, 52) else "device_fault"


class Repairs:
    """side: reads this computer and changes it (fix_windows.py or fix_mac.py)."""

    def __init__(self, side, user: str = "sir", settle: float = SETTLE, sleep=time.sleep):
        self.side, self.user, self.settle, self.sleep = side, user, settle, sleep

    def look(self, area: str, what: str = "") -> list[Finding]:
        """What is wrong, the likeliest first. Changes nothing. What can't be read is left out."""
        if area not in AREAS:
            return []
        found = [f for f in getattr(self, f"_{area}")(what) if f]
        for f in found:
            f.area, f.what = area, what
            f.words = f.words or FINDINGS[f.id].says
            f.you = f.you or FINDINGS[f.id].you
            f.fixes = tuple(x for x in f.fixes if x in self.side.can)
        return [f for f in found if f.fixes or f.you and not f.on.get("again")]

    def _read(self, name: str, *args, otherwise=None):
        try:
            return getattr(self.side, name)(*args)
        except Exception as e:  # one thing that can't be read mustn't hide the others
            print(f"[repairs] {name}: {e.__class__.__name__}: {e}")
            return otherwise

    def _off(self, service: str) -> bool:
        return self._read("service", service) == "stopped"

    def _printer(self, what):
        from .printing import _NOT_PAPER

        if self._off("printing"):
            return [Finding("print_service_off", "The Windows service that does the printing has stopped." if not IS_MAC else "", ("start_printing",))]
        there = self._read("printers")
        if there is None:
            return [Finding("printing_unclear", "", ("restart_printing",), sure=False)]
        real = [p for p in there if not _NOT_PAPER.search(f"{p['name']} {p.get('driver', '')}")]
        if not real:
            return [Finding("no_printer", "", ("open_settings",), on={"page": "printers"})]
        named = [p for p in real if what and what.lower() in p["name"].lower()]
        p = next(iter(named or [p for p in real if p.get("default")] or [p for p in real if not p.get("off")] or real))
        name, on, out = p["name"], {"printer": p["name"]}, []
        at_it = {"paper": f"{name} is out of paper.", "jam": f"{name} says paper is jammed in it.", "open": f"{name} says one of its doors is open.",
                 "ink": f"{name} says it's out of ink or toner.", "attention": f"{name} wants something done at the printer itself."}
        out += [Finding(f"printer_{k}", said, on=on) for k, said in at_it.items() if k in p["wrong"]]
        if p.get("paused"):
            out.append(Finding("printer_paused", f"{name} is paused.", ("resume_printer",), on=on))
        if p.get("off"):
            out.append(Finding("printer_offline", f"This computer can't reach {name}.", on=on))
        stuck = [j for j in p["jobs"] if j["wrong"] or j["age"] > STUCK_AFTER and not j["printing"]]
        if stuck:
            n = len(p["jobs"])
            out.append(Finding("queue_stuck", f"{'A document is' if n == 1 else f'{n} documents are'} stuck waiting for {name}.", ("clear_queue", "restart_printing"), on={**on, "jobs": [j["id"] for j in p["jobs"]]},
                               cost=f"That drops {'it' if n == 1 else f'all {n}'}, so you'd have to print {'it' if n == 1 else 'them'} again."))
        usual = next((x for x in there if x.get("default")), None)
        ready = next((x for x in (named or real) if not x.get("off")), None)
        if ready and usual and usual["name"] != ready["name"] and (usual not in real or usual.get("off")):
            out.append(Finding("wrong_printer", f"This computer prints to {usual['name']} unless told otherwise, not to {ready['name']}.", ("use_printer",), on={"printer": ready["name"], "was": usual["name"]}))
        if "restart_printing" in self.side.can:
            out.append(Finding("printing_unclear", f"{'Beyond that, nothing' if out else 'Nothing'} looks wrong with {name} from here, but restarting the printing service often clears it.", ("restart_printing",), sure=False, on=on))
        elif not out:
            out.append(Finding("printer_attention", f"Nothing looks wrong with {name} from here.", you="Switch the printer off and on again.", sure=False, on=on))
        return out

    def _sound(self, what):
        out = []
        if self._off("sound"):
            return [Finding("sound_service_off", "The Windows service that plays sound has stopped.", ("restart_sound",))]
        outputs, now, level = self._read("outputs"), self._read("output"), self._read("level")
        if outputs == []:
            return [Finding("no_output"), Finding("sound_unclear", "", ("restart_sound",), sure=False)]
        if level and level[1]:
            out.append(Finding("sound_off", "This computer's sound is muted.", ("unmute",)))
        elif level and level[0] < 4:
            out.append(Finding("sound_low", f"The volume is at {level[0]} percent.", ("turn_up",)))
        here = next((n for i, n in outputs or [] if i == now), "")
        for i, name in sorted(outputs or [], key=lambda o: bool(_SELDOM.search(o[1])))[:4]:  # the likely ones first
            if i != now and here:
                out.append(Finding("sound_elsewhere", f"The sound is going to {here}. It could go to {name} instead.", ("move_sound",), on={"to": i, "was": now, "name": name}))
        out += self._devices_wrong("sound")
        out.append(Finding("sound_unclear", "Nothing else looks wrong with the sound, but restarting the service that plays it often helps.", ("restart_sound",), sure=False))
        return out

    def _microphone(self, what):
        out = []
        if self._read("blocked", "microphone"):
            out.append(Finding("mic_blocked", "Windows' privacy settings are keeping apps from your microphone.", ("open_settings",), on={"page": "microphone"}))
        level = self._read("mic_level", otherwise=False)
        if level is None:
            out.append(Finding("no_mic"))
        elif level and level[1]:
            out.append(Finding("mic_muted", "Your microphone is muted in this computer's settings.", ("unmute_mic",)))
        return [*out, *self._devices_wrong("sound"), Finding("mic_unclear", "" if not out else "Beyond that, nothing looks wrong with the microphone.", sure=False)]

    def _camera(self, what):
        out, by = [], self._read("using", "webcam")
        if self._read("blocked", "webcam"):
            out.append(Finding("camera_blocked", "Windows' privacy settings are keeping apps from your camera.", ("open_settings",), on={"page": "camera"}))
        if by:
            out.append(Finding("camera_busy", f"{by} is using the camera, and only one app can have it.", you=f"Close {by}, then try again."))
        return [*out, *self._devices_wrong("camera"), Finding("camera_unclear", "" if not out else "Beyond that, nothing looks wrong with the camera.", sure=False)]

    def _bluetooth(self, what):
        radios = self._read("radios")
        radio, wrong = (radios or {}).get("bluetooth"), self._devices_wrong("bluetooth")
        if radio == "off":
            return [Finding("bluetooth_off", "", ("bluetooth_on",))]
        if self._off("bluetooth") and (radio or wrong or self._read("has_bluetooth", otherwise=True)):  # it is off anyway where there is nothing for it to run
            return [*wrong, Finding("bluetooth_service_off", "The Windows service that runs Bluetooth has stopped.", ("restart_bluetooth",))]
        if radio is None and not wrong and radios is not None:
            return [Finding("no_bluetooth")]
        return [*wrong, Finding("bluetooth_unclear", "" if radio == "on" else "I can't see from here whether Bluetooth is on.", sure=False),
                Finding("bluetooth_unclear", "Bluetooth is on, and restarting it can help when something won't connect.", ("restart_bluetooth",), sure=False, on={"again": True})]

    def _internet(self, what):
        net, radio = self._read("net"), (self._read("radios") or {}).get("wifi")
        if net is None:
            return []
        out = []
        if net.sign_in:
            out.append(Finding("sign_in_page", "This network wants you to sign in first.", you="Open your browser and sign in on the page that comes up."))
        proxy = self._read("proxy")
        if proxy and not self._read("proxy_answers", proxy, otherwise=True):
            out.append(Finding("proxy_dead", "Your internet is set to go through a proxy that isn't answering.", ("proxy_off",), on={"proxy": proxy}))
        if radio == "off" and (not net.connected or what == "wifi"):
            out.append(Finding("wifi_off", "" if not net.connected else "Wi-Fi is switched off. You're online through something else, such as a cable.", ("wifi_on",)))
        if not net.connected or not net.online:
            out += [Finding("network_disabled", f"The connection called {a['name']} is switched off in Windows.", ("enable_network",), on={"index": a["index"]})
                    for a in self._read("adapters", otherwise=[]) if a["disabled"] and not net.connected]
        if not net.connected and not out:
            out.append(Finding("no_network", "", ("open_settings",), on={"page": "wifi"}))
        elif net.connected and not net.online and not net.sign_in:
            out.append(Finding("router_silent" if net.router is False else "provider_down"))
        elif net.online and not net.names:
            out.append(Finding("names_failing", "You're connected, but this computer can't look up websites' addresses.", ("flush_names",)))
        works = net.connected and net.online and net.names and not net.sign_in
        if works:
            out.append(Finding("internet_unclear", f"This computer does reach the internet{f', in {net.ms:.0f} milliseconds' if net.ms else ''}.", sure=False))
        up = [a for a in self._read("adapters", otherwise=[]) if a["up"]]
        if up:
            a = next((x for x in up if x["wifi"]), up[0])
            lead = "If it keeps dropping, restarting this computer's connection can help." if works else "Restarting this computer's own connection can help too."
            out.append(Finding("internet_unclear", lead, ("restart_network",), sure=False, on={"index": a["index"], "again": True}, cost="You'd be offline for about ten seconds."))
        return out

    def _screen(self, what):
        n = self._read("screens")
        if n and n[1] > 1 and n[0] < n[1]:
            return [Finding("one_screen", f"{n[1]} screens are connected, and this computer is using {'only one' if n[0] == 1 else n[0]}.", ("extend_screens",))]
        return [*self._devices_wrong("screen"), Finding("no_second_screen", "" if not n or n[0] < 2 else f"This computer sees {n[0]} screens. If one is missing, it isn't getting through.", sure=False),
                Finding("no_second_screen", "This computer may also be set to use one screen.", ("extend_screens",), sure=False, on={"again": True})]

    def _device(self, what):
        return [*self._devices_wrong("any"), Finding("device_unclear", sure=False, words=""),
                Finding("device_unclear", "This computer can also look for new devices again.", ("find_devices",), sure=False, on={"again": True})]

    def _devices_wrong(self, kind: str) -> list[Finding]:
        out = []
        for d in (self._read("devices", kind) or [])[:4]:
            which = _worst_code(d["code"])
            if which == "device_off" and kind in ("sound", "any") and d["id"].upper().startswith("BTHHFENUM"):
                continue  # a headset's "Hands-Free" half, which people switch off for better sound
            on = {"device": d["id"]}
            if which == "device_off":
                out.append(Finding(which, f"{d['name']} is switched off in Windows.", ("enable_device",), on=on))
            elif which == "device_driver":
                out.append(Finding(which, f"{d['name']} has no working driver.", ("open_settings",), on={**on, "page": "drivers"}))
            else:
                out.append(Finding(which, f"{d['name']} is reporting a fault.", ("restart_device",), on=on))
        return out

    def _desktop(self, what):
        return [Finding("desktop_stuck", "The taskbar and desktop are a program of their own, which can be restarted without touching your apps." if not IS_MAC else "", ("restart_desktop",), sure=False,
                        cost="" if IS_MAC else "Any open folder windows close.")]

    def _app(self, what):
        a = self._read("app", what)
        if a is None:
            return []
        name, on = a["name"], {"app": a["name"], "pids": a["pids"], "mains": a.get("mains", a["pids"])}
        lost = f"Anything unsaved in {name} is lost."
        if a["stuck"]:
            return [Finding("app_stuck", f"{name} isn't answering Windows." if not IS_MAC else f"{name} isn't answering.", ("restart_app",), on=on, cost=lost)]
        crashed = [Finding("app_crashing", f"{name} has crashed {'once' if a['crashes'] == 1 else str(a['crashes']) + ' times'} since yesterday.", ("open_settings",), on={"page": "apps"}, sure=False,
                           you=f"Update {name}. If that doesn't help, uninstall it and install it again.")] if a["crashes"] else []
        if a["pids"] and not a["windows"]:
            return [Finding("app_hidden", f"{name} is running without a window, which can keep it from opening.", ("restart_app",), on=on, cost=lost), *crashed]
        if a["pids"]:
            return [Finding("app_unclear", f"{name} is answering Windows, so it looks fine from outside. Closing it completely and opening it again often helps." if not IS_MAC else "", ("restart_app",), sure=False, on=on, cost=lost), *crashed]
        return [Finding("app_closed", f"{name} isn't running.", ("open_app",), on=on), *crashed]

    def _update(self, what):
        out = []
        if self._read("restart_waiting"):
            out.append(Finding("restart_waiting", "Windows has an update waiting for a restart."))
        free = self._read("free_space")
        if free is not None and free < 10 * 2 ** 30:
            out.append(Finding("disk_full", f"The drive {'macOS' if IS_MAC else 'Windows'} is on has only {free / 2 ** 30:.0f} gigabytes free, which is little for an update.", you="Ask me what's using your storage, and clear some."))
        return [*out, Finding("update_unclear", "", ("restart_updates",), sure=False)]

    def _clock(self, what):
        off = self._read("clock_off")
        if off is not None and abs(off) >= CLOCK_OFF:
            m = round(abs(off) / 60)
            return [Finding("clock_wrong", f"This computer's clock is {'about a minute' if m <= 1 else f'{m} minutes' if m < 120 else f'{m // 60} hours'} {'fast' if off > 0 else 'slow'}.", ("set_clock",))]
        return [Finding("clock_right", "" if off is not None else "I couldn't check the clock against the internet.", ("open_settings",), on={"page": "clock"}, sure=False)]

    # ---------- doing ----------
    def question(self, f: Finding, fix: str) -> str:
        """Everything to know before a yes."""
        it = FIXES[fix]
        does = {"move_sound": f"move it to {f.on.get('name', 'the other one')}", "use_printer": f"make {f.on.get('printer', 'it')} the usual one", "restart_app": f"close {f.on.get('app', 'it')} by force and open it again",
                "open_app": f"open {f.on.get('app', 'it')}", "restart_bluetooth": "restart Bluetooth" if f.id == "bluetooth_unclear" else "start it again", "restart_sound": "restart it" if f.id == "sound_unclear" else "start it again",
                "restart_printing": "restart the printing service", "restart_network": "restart the connection"}.get(fix, it.does)
        cost = {"restart_printing": "" if f.id != "queue_stuck" else "What's waiting may print after all."}.get(fix, f.cost)
        ask = f" {'macOS' if IS_MAC else 'Windows'} will ask for your permission on this computer's screen." if it.admin else ""
        return f"{cost}{ask} Shall I {does}?".strip()

    def _same(self, f: Finding) -> Finding | None:
        """The finding as it is now, or None if it has gone."""
        return next((x for x in self.look(f.area, f.what) if x.id == f.id and all(x.on.get(k) == v for k, v in f.on.items() if k in ("printer", "device", "to", "index", "again", "proxy"))), None)

    def run(self, f: Finding, fix: str) -> Outcome:
        """Do it, after a yes to question(f, fix), and look again."""
        if fix not in FIXES or fix not in f.fixes or fix not in self.side.can:
            return Outcome("couldnt", "That isn't something I can do about it.")
        now = self._same(f)
        if now is None:
            return Outcome("couldnt", "That has changed since I looked, so I've left it alone.", changed=True)
        if set(now.on.get("jobs", ())) - set(f.on.get("jobs", ())):
            return Outcome("couldnt", "Something else has been sent to the printer since I asked, so I've left it alone.", changed=True)
        if fix == "restart_app":
            if set(now.on["mains"]) != set(f.on["mains"]):
                return Outcome("couldnt", f"{f.on['app']} has been opened again since I asked, so I've left it alone.", changed=True)
            f.on["pids"] = now.on["pids"]  # its helpers come and go all the time
        try:
            words, did, undo = getattr(self, f"_do_{fix}")(f)
        except StillGoing as e:
            return Outcome("couldnt", str(e), f"asked {'macOS' if IS_MAC else 'Windows'} to {FIXES[fix].does}", going=True)
        except ActionError as e:
            return Outcome("couldnt", str(e))
        except Exception as e:
            print(f"[repairs] {fix}: {e.__class__.__name__}: {e}")
            return Outcome("couldnt", failures.caught(e))
        if not f.sure or fix in ("open_settings", "restart_app", "open_app", "restart_desktop"):
            return Outcome("worked", words, did, undo)
        end = time.monotonic() + self.settle
        while self._same(f):
            if time.monotonic() >= end:
                return Outcome("not", "I did that, and it hasn't changed anything.", did, undo)
            self.sleep(min(1.0, self.settle or 0.01))
        return Outcome("worked", words, did, undo)

    def note(self, deeds, outcome: Outcome):
        """Write it down, for "undo that" and "what did you do today?"."""
        if deeds and outcome.did:
            deeds.did(outcome.did, outcome.undo and {"do": "repair", **outcome.undo}, why="there's nothing to go back to")

    def undo(self, how: dict) -> str:
        what = how["what"]
        if what == "printer":
            self.side.set_usual(how["was"])
            return f"{how['was']} is the usual printer again."
        if what == "proxy":
            self.side.set_proxy(True)
            return "The proxy is on again."
        if what == "sound":
            self.side.move_sound(how["was"])
            return "The sound is back where it was."
        if what == "mute":
            self.side.mute(True)
            return "It's muted again."
        if what == "mic":
            self.side.mute_mic(True)
            return "Your microphone is muted again."
        raise ActionError("I don't know how to take that back.")

    def _do_start_printing(self, f):
        self.side.restart("printing")
        return "Printing is running again.", "started the printing service", None

    def _do_restart_printing(self, f):
        self.side.restart("printing")
        return "I've restarted the printing service.", "restarted the printing service", None

    def _do_resume_printer(self, f):
        self.side.resume(f.on["printer"])
        return f"{f.on['printer']} is carrying on.", f"let {f.on['printer']} carry on printing", None

    def _do_clear_queue(self, f):
        self.side.clear(f.on["printer"], f.on["jobs"])
        return "The queue is clear. Print it again now.", f"cleared what was waiting for {f.on['printer']}", None

    def _do_use_printer(self, f):
        self.side.set_usual(f.on["printer"])
        return f"{f.on['printer']} is the usual printer now.", f"made {f.on['printer']} the usual printer", {"what": "printer", "was": f.on["was"]}

    def _do_unmute(self, f):
        self.side.mute(False)
        return "It's unmuted.", "unmuted the sound", {"what": "mute"}

    def _do_turn_up(self, f):
        self.side.turn_up(40)
        return "It's at about 40 percent.", "turned the volume up", None

    def _do_move_sound(self, f):
        self.side.move_sound(f.on["to"])
        return f"Sound goes to {f.on['name']} now.", f"moved the sound to {f.on['name']}", {"what": "sound", "was": f.on["was"]}

    def _do_restart_sound(self, f):
        self.side.restart("sound")
        return "I've restarted the sound.", "restarted the sound service", None

    def _do_unmute_mic(self, f):
        self.side.mute_mic(False)
        return "Your microphone is unmuted.", "unmuted your microphone", {"what": "mic"}

    def _do_bluetooth_on(self, f):
        self.side.radio_on("bluetooth")
        return "Bluetooth is on.", "switched Bluetooth on", None

    def _do_restart_bluetooth(self, f):
        self.side.restart("bluetooth")
        return "I've restarted Bluetooth.", "restarted Bluetooth", None

    def _do_wifi_on(self, f):
        self.side.radio_on("wifi")
        return "Wi-Fi is on.", "switched the Wi-Fi on", None

    def _do_enable_network(self, f):
        self.side.network(f.on["index"], restart=False)
        return "The connection is on.", "switched a network connection on", None

    def _do_restart_network(self, f):
        self.side.network(f.on["index"], restart=True)
        return "I've restarted the connection.", "restarted the network connection", None

    def _do_flush_names(self, f):
        self.side.flush_names()
        return "Addresses can be looked up again.", "cleared the website addresses this computer remembered", None

    def _do_proxy_off(self, f):
        self.side.set_proxy(False)
        return "The proxy is off.", "switched the proxy off", {"what": "proxy"}

    def _do_enable_device(self, f):
        self.side.device(f.on["device"], "enable")
        return "It's on.", "switched a device on", None

    def _do_restart_device(self, f):
        self.side.device(f.on["device"], "restart")
        return "I've restarted it, and the fault is gone.", "restarted a device", None

    def _do_find_devices(self, f):
        self.side.find_devices()
        return "I've had it look again.", "looked for new devices", None

    def _do_extend_screens(self, f):
        self.side.extend()
        return "Both screens are in use.", "spread the desktop over both screens", None

    def _do_restart_desktop(self, f):
        self.side.restart_desktop()
        return "I've restarted the taskbar and desktop.", "restarted the taskbar and desktop", None

    def _do_restart_app(self, f):
        name = f.on["app"]
        self.side.end(f.on["pids"])
        try:
            self.side.open_app(f.what or name)
        except ActionError:
            return f"{name} is closed. I couldn't open it again, so open it yourself.", f"closed {name} by force", None
        return f"I've closed {name} and opened it again.", f"closed {name} by force and opened it again", None

    def _do_open_app(self, f):
        self.side.open_app(f.what or f.on["app"])
        return f"I've opened {f.on['app']}.", "", None

    def _do_restart_updates(self, f):
        self.side.restart("updates")
        return "I've restarted Windows Update. Look for updates again.", "restarted Windows Update", None

    def _do_set_clock(self, f):
        self.side.set_clock()
        return "The clock is right again.", "set the clock by the internet", None

    def _do_open_settings(self, f):
        self.side.open_settings(f.on["page"])
        return f"The settings are open. {f.you or 'Have a look there.'}", "", None


def make_repairs(cfg, pc) -> Repairs | None:
    """From config.yaml's `fix_pc:` section; on when it's missing, None when switched off."""
    if not (cfg.raw.get("fix_pc") or {}).get("enabled", True):
        return None
    if IS_MAC:
        from .fix_mac import MacSide as Side
    else:
        from .fix_windows import WindowsSide as Side
    return Repairs(Side(pc), cfg.raw.get("user_name", "sir"))
