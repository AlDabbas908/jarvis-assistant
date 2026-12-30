"""What each action really did, told to deeds.py once it has worked, with how to take it back.

before() looks at what an action is about to change, write_down() is called after a step that is done, and after_yes() after
one that waited for a yes. None of them may get in the way of the action, so whatever goes wrong here only means a gap.
What is kept on this PC (reminders, trips, study sessions, ...) isn't here: deeds.py sees those change by itself.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from ..conversation import unkept

_TEXT_EDITS = re.compile(r"(?:ctrl\+(?:v|x|b|i|u)|delete|backspace)")
_MOVES_ON = re.compile(r"ctrl\+(?:z|y|c|a)|(?:page|up|down|left|right|home|end|tab|esc|escape)\b.*")


class NoDeeds:
    """For an ActionRunner by itself, with nowhere to write anything down."""
    group, card = "", None

    def _nothing(self, *a, **k):
        pass
    did = supersede = let_go = taken_back = carry_on = _nothing

    def undo_last(self, sure: bool = False) -> str:
        return "I haven't kept a list of what I did, so I can't take it back."

    def undo_named(self, what: str, anyway: bool = False) -> str:
        return self.undo_last()

    def tell(self, when: str = "") -> str:
        return "I haven't kept a list of what I did."


def _and(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _short(s: str, most: int = 80) -> str:
    return s if len(s) <= most else s[:most].rsplit(" ", 1)[0] + "..."


def _on(due: datetime, now: datetime) -> str:
    """ "at 6 PM", or "on Friday 25 December at 6 PM": it is read on other days too, so never "tomorrow"."""
    at = due.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return f"at {at}" if due.date() == now.date() else f"on {due:%A} {due.day} {due:%B} at {at}"


def before(hands, a) -> dict:
    was, t = {}, a.tool
    try:
        if t == "volume" and not a.text.strip():
            was["volume"] = hands.pc.volume_now()
        elif t == "volume" and a.text.strip().lower() == "spotify" and not isinstance(hands.deeds, NoDeeds):
            if "spotify_volume_now" in dir(hands.pc):
                was["spotify"] = hands.pc.spotify_volume_now()
        elif t == "keep_awake":
            from ..deed_changes import awake_now
            was["awake"] = awake_now(hands.pc)
        elif t == "own_sound" and hands.own_sound:
            was["muted"] = dict(hands.own_sound.bus.muted)
        elif t == "sound_output" and hands.sound:
            was["sound"] = hands.sound.now()
        elif t == "arrange_windows" and hands.workspaces:
            ws = hands.workspaces
            was.update(moves=ws.moves, mode=ws._on.get("name"), back=bool(ws._before))
        elif t == "screenshot":
            from ..deeds_kept import captures
            was["captures"] = captures()
        elif t == "press_keys" or t == "type_text":
            was["title"] = hands.pc.front_title()
    except Exception as e:
        print(f"(couldn't note how things were: {e.__class__.__name__}: {e})")
    return was


def write_down(hands, a, kind: str, said: str, was: dict):
    if kind == "ask" and a.tool not in ("email_draft", "email_reply"):  # those are written already; only sending waits
        return
    try:
        if a.tool in _BRINGS_UP:
            hands.deeds.let_go("desktop", "there have been other windows up since")
        note = _NOTES.get(a.tool)
        if note:
            note(hands, a, said, was)
    except Exception as e:
        print(f"(couldn't write down what I did: {e.__class__.__name__}: {e})")


def after_yes(hands, a, said: str, was: dict):
    try:
        note = _AGREED.get(a.tool)
        if note:
            note(hands, a, said, was)
    except Exception as e:
        print(f"(couldn't write down what I did: {e.__class__.__name__}: {e})")


# ---------- one step each ----------
def _small(words):
    return lambda hands, a, said, was: hands.deeds.did(words(a, said), small=True)


def _awake(hands, a, said, was):
    from ..deed_changes import awake_now

    before, now = was.get("awake"), awake_now(hands.pc)
    if a.target == "status" or "already" in said or "wasn't on" in said:
        return
    what = "turned keep awake " + ("off" if a.target == "off" else "on")
    if before in ("off", "on") and now != before and "Vorssaint" not in said:
        hands.deeds.did(what, {"do": "awake", "was": before, "now": now}, kept=False)
    else:
        hands.deeds.did(what, why="I can't restore the earlier sleep timer")


def _volume(hands, a, said, was):
    how, level = a.target.strip().lower(), was.get("volume")
    if a.text.strip().lower() == "spotify":
        before = was.get("spotify")
        level = re.fullmatch(r"Spotify's volume is at (\d+) percent\.", said)
        undo = {"do": "spotify_volume", "was": before, "now": int(level[1])} if before is not None and level else None
        hands.deeds.did(f"turned Spotify {how}" if how != "set" else f"set Spotify's volume to {a.count} percent",
                        undo, back="Spotify is as loud as it was.", why="I didn't see how loud Spotify was before or after")
        return
    did = {"up": "turned the volume up", "down": "turned the volume down", "mute": "muted the sound", "unmute": "turned the sound back on"}.get(how, f"set the volume to {a.count} percent")
    if how in ("mute", "unmute"):
        if level and level[1] == (how == "mute"):
            return  # it was already
        undo = {"to": "unmute" if how == "mute" else "mute"}
        back = "The sound is back on." if how == "mute" else "It's muted again."
    elif level:
        undo, back = {"to": "set", "count": level[0]}, f"The volume is back at {level[0]} percent."
    elif how in ("up", "down"):
        undo, back = {"to": "down" if how == "up" else "up", "count": a.count}, "The volume is back where it was."
    else:
        undo, back = None, ""
    if undo and level and (now := hands.pc.volume_now()):
        undo.update(was=list(level), now=list(now))
    hands.deeds.did(did, {"do": "volume", **undo} if undo else None, back=back, why="I couldn't see how loud it was before")


def _sound(hands, a, said, was):
    now, old = hands.sound.now(), was.get("sound")
    if old and now != old:
        hands.deeds.did(f"moved the sound to {_place(a.target)}", {"do": "sound", "was": old, "now": now}, back="The sound is back where it was.")


def own_sound(hands, muted: dict):
    """His own voice or microphone was switched off or on. muted: how they were before."""
    now = dict(hands.own_sound.bus.muted)
    changed = [w for w in ("voice", "mic") if now[w] != muted.get(w, now[w])]
    if changed:
        names = {"voice": "my voice", "mic": "my microphone"}
        hands.deeds.did(f"{'muted' if now[changed[0]] else 'unmuted'} {_and([names[w] for w in changed])}", {"do": "own_sound", "was": {w: muted[w] for w in changed}, "now": {w: now[w] for w in changed}},
                        back="")


def _place(target: str) -> str:
    return re.sub(r"^(?:the |my |your )?", "your ", target.strip()) if target.strip() else "another device"


def _windows(hands, a, said, was):
    ws, deeds = hands.workspaces, hands.deeds
    if ws._on.get("name") and ws.moves != was["moves"] and ws._on["name"] != was["mode"]:
        deeds.let_go("windows", "they've been moved again since")
        deeds.did(f"set your PC up for {ws._on['name']} mode", {"do": "mode_off", "name": ws._on["name"],
                                                                     "turn": ws.moves, "now": ws.desktop.snapshot()}, kept=False)
    elif ws.moves != was["moves"] and "already" not in said:
        deeds.let_go("windows", "they've been moved again since")
        deeds.did("moved your windows around", {"do": "windows", "turn": ws.moves, "now": ws.desktop.snapshot()}, kept=False, back="Your windows are back where they were.", tag="windows")
    elif was["mode"] and not ws._on:
        deeds.taken_back(do="mode_off")
    elif was["back"] and not ws._before:
        deeds.taken_back("windows")


def _opened(hands, a, said, was):
    if said.startswith("Opening"):
        hands.deeds.did(f"opened {said.removeprefix('Opening ').rstrip('.')}", small=True)


def _keys(hands, a, said, was):
    keys = re.sub(r"\s+", "", a.target.lower())
    if _MOVES_ON.fullmatch(keys):
        return
    if _TEXT_EDITS.fullmatch(keys):
        hands.deeds.did(f"pressed {a.target}{_in(was)}", {"do": "ctrl_z", "title": was.get("title", "")}, kept=False)
    else:
        hands.deeds.did(f"pressed {a.target}", small=True)


def _typed(hands, a, said, was):
    hands.deeds.did(f"typed something{_in(was)}", {"do": "ctrl_z", "title": was.get("title", "")}, kept=False)


def _in(was: dict) -> str:
    return f" in {unkept(_short(was['title'], 50))}" if was.get("title") else ""


def _spotify(hands, a, said, was):
    if m := re.search(r"Added (.+) to your Liked Songs\.", said):
        hands.deeds.did(f"added {m[1]} to your Liked Songs", {"do": "unlike", "song": m[1]}, back=f"{m[1]} is out of your Liked Songs.")
    elif m := re.search(r"Added (.+) to (.+?)\.$", said):
        hands.deeds.did(f"added {m[1]} to your {m[2]} playlist",
                        {"do": "screen", "ask": f"I can take {m[1]} out of {m[2]} again, with the mouse.",
                         "goal": f"In the Spotify app, open the user's own playlist called {m[2]}, find the song {m[1]} in it, the newest one if it is there twice, "
                                 f"and remove it from this playlist with the song's own menu. Remove nothing else, and don't delete the playlist."},
                        why="only Spotify's own window can take a song out, and using the screen is switched off")
    elif m := re.search(r"Queued (.+)\.", said):
        hands.deeds.did(f"queued {m[1]}", why="I can't reach into Spotify's queue, but you can skip it when it comes on")
    elif m := re.search(r"Shuffle is (on|off)\.", said):
        other = "off" if m[1] == "on" else "on"
        hands.deeds.did(f"turned shuffle {m[1]}", {"do": "shuffle", "to": other}, back=f"Shuffle is {other} again.")
    elif said.startswith("Playing"):
        _played(hands, a, said, was)


def _made_playlist(hands, a, said, was):
    d = hands.playlists.deed
    if d and d["kind"] == "new":
        hands.deeds.did(f"made you a playlist called {d['name']}", {"do": "forget_playlist", "uri": d["uri"], "name": d["name"]} if d["kept"] else None,
                        back=f"{d['name']} is out of your Spotify library.", why="it isn't in your library")
    elif d:
        hands.deeds.did(f"changed the playlist {d['name']}: {_short(d['how'])}", {"do": "playlist_songs", "uri": d["uri"], "was": d["was"], "now": d["now"]},
                        back=f"{d['name']} has the songs it had before.")


def _played(hands, a, said, was):
    if m := re.match(r"Playing (.+?)\.(?: |$)", said):
        hands.deeds.did(f"played {m[1]}", small=True)


def _media(hands, a, said, was):
    what = {"next": "skipped a track", "previous": "went back a track", "pause": "paused the music"}.get(a.target.lower(), "started the music again")
    hands.deeds.did(what, small=True)


def _screenshot(hands, a, said, was):
    from ..deeds_kept import captures, files_how

    new = captures() - was["captures"] if "captures" in was else set()
    how = files_how(hands.brain, list(new)) if len(new) == 1 else None
    hands.deeds.did("took a screenshot", how, why="I couldn't tell which picture was mine")


def _lights(hands, a, said, was):
    if hands.lights.did:  # through OpenRGB
        (what, before, now), hands.lights.did = hands.lights.did, None
        hands.deeds.did(what, {"do": "lights", "to": before, "now": now}, back="Your lights are as they were.")
        return
    if not said.startswith("Turning"):
        return  # they were like that already, or he only looked
    lights = hands.lights
    how = re.search(r"\b(?:on|off)\b", said)[0]
    other = "on" if how == "off" else "off"
    hands.deeds.did(f"turned your PC's lights {how}", {"do": "lights", "to": other, "now": how}, tag=lights.tag)
    if lights.missed == lights.tag:  # it has gone wrong already
        hands.deeds.supersede(lights.tag)


def _desktop(hands, a, said, was):
    hands.deeds.did("put all your windows away", {"do": "desktop", "at": time.time()}, back="Your windows are up again.", tag="desktop")


def on_screen(hands, goal: str, job: str, steps: list[str]):
    """After a job with the mouse and keyboard, also one that stopped to ask. job: the same for all of its parts."""
    if not any(not re.match(r"\((?:looked|the user)|(?:scroll|wait|move)\b", s) and ": not done." not in s for s in steps):
        return  # it only looked
    # Not the words to be typed: they may be a message, or a password.
    what = re.sub(r"[\"“'‘].*|\b(?:saying|that says|with the text|the text|type)\b.*", "", goal, flags=re.S).strip(" ,:.")
    hands.deeds.did(f"used the mouse and keyboard to {_short(what[:1].lower() + what[1:], 90)}" if what else "used the mouse and keyboard for you", tag=job,
                    why="I don't keep each click I make in other programs. Tell me what should be changed back and I'll do that")


def _sent_to_project(hands, a, said, was):
    if not re.search(r"\b(?:couldn't|didn't|can't|not)\b", said):
        hands.deeds.did(f"sent a message to your {a.target} project", why="it has been delivered. You can send another to put it right")


def _handed_in(hands, a, said, was):
    if hands.hand_in.last:
        title, name = hands.hand_in.last
        hands.deeds.did(f"handed in {title} on Toddle{f' with {_short(name, 60)}' if name else ''}", why="your teacher may have seen it. You can take it back on Toddle yourself")
        hands.hand_in.last = None


# ---------- email and calendar ----------
def _draft(hands, a, said, was):
    if getattr(hands.outlook, "apple_mail", None):
        if hands.outlook.has_draft:
            hands.deeds.let_go("draft", "I only keep hold of the last one I wrote")
            hands.deeds.did("wrote an unsent email in Mail", {"do": "draft"}, back="I've thrown that draft away.", tag="draft", kept=False)
        return
    if getattr(hands, "_new_draft", True):
        hands.deeds.let_go("draft", "it's in your Drafts, and I only keep hold of the last one I wrote")
    who = hands.right_names.mail_to(a.to.strip()) if a.tool == "email_draft" else ""
    about = f" about {_short(a.subject.strip(), 60)}" if a.subject.strip() else ""
    hands.deeds.did(f"wrote {'an email' if a.tool == 'email_draft' else 'a reply to an email'}{f' to {who}' if who else ''}{about}, which hasn't been sent",
                    {"do": "draft"}, back="I've thrown that email away.", tag="draft", kept=False)


def sent(hands, last_before):
    """An email of his was sent, if Outlook has a newer one than `last_before`."""
    try:
        s = hands.outlook.last_sent()
        if s is None or s is last_before:
            return
        to, about = f" to {hands.right_names.mail_to(s.to)}" if s.to else "", f" about {_short(s.subject, 60)}" if s.subject else ""
        hands.deeds.supersede("draft")
        app = "Mail" if getattr(hands.outlook, "apple_mail", None) else "Outlook"
        hands.deeds.did(f"sent an email{to}{about}" if s.state == "sent" else f"told {app} to send an email{to}{about}, though I haven't seen it leave yet",
                        why="a sent email can't be called back. I can write another to put it right" if s.state == "sent" else
                            "it may have gone already. If it's still in your Outbox, you can delete it there")
    except Exception as e:
        print(f"(couldn't write down what I did: {e.__class__.__name__}: {e})")


def saved(hands, paths):
    from ..deeds_kept import files_how

    names = [unkept(Path(p).name) for p in paths]
    hands.deeds.did(f"saved {_and(names)} to your Downloads", files_how(hands.brain, paths),
                    back=f"{'It is' if len(names) == 1 else 'They are'} out of your Downloads.", why="I've lost track of where that went")


def _email_deleted(hands, a, said, was):
    c = _change(hands, "email_restore")
    hands.deeds.did(f"deleted the email {c['about']}" if c else "deleted an email", c, back="It's back in your inbox.", why="you'd have to get it out of Deleted Items yourself")


def _change(hands, do: str) -> dict | None:
    """What Outlook noted about the change it has just made."""
    c = getattr(hands.outlook, "last_change", None)
    return c if isinstance(c, dict) and c.get("do") == do else None


def _event(e: dict) -> str:
    start = datetime.fromisoformat(e["start"])
    return f"{start:%A} {start.day} {start:%B}" if e["all_day"] else _on(start, datetime.now()).removeprefix("on ")


def noted_event(hands, title: str) -> tuple[str, dict | None]:
    """For the list of what he has done: the event he has just added, and how to take it off again."""
    c = _change(hands, "calendar_add")
    weekly = " every week from" if c and c["now"].get("until") else ""
    return f"added {title or 'an event'} to your calendar" + (f"{weekly or ','} {_event(c['now'])}" if c else ""), c


def _added(hands, a, said, was):
    hands.deeds.did(*noted_event(hands, a.subject),
                    back=f"{a.subject or 'It'} is off your calendar again.", why="I didn't keep what I'd need to find it again")


def _deleted(hands, a, said, was):
    c = _change(hands, "calendar_delete")
    hands.deeds.did(f"took {c['was']['subject']}, {_event(c['was'])}, off your calendar" if c else f"took {a.target} off your calendar", c,
                    why="it was gone before I could note what it said. It should be in Outlook's Deleted Items")


def _changed(hands, a, said, was):
    c = _change(hands, "calendar_change")
    if not c:
        hands.deeds.did(f"changed {a.target} on your calendar", why="I didn't note how it was before")
        return
    old, new = c["was"], c["now"]
    did = [f"moved {old['subject']} on your calendar from {_event(old)} to {_event(new)}"] if old["start"] != new["start"] else []
    if old["subject"] != new["subject"]:
        did.append(f"renamed {old['subject']} to {new['subject']} on your calendar")
    if not did:
        did = [f"made {new['subject']} on your calendar {new['minutes']} minutes long"]
    hands.deeds.did(" and ".join(did), c, back=f"{old['subject']} is back to {_event(old)}.")


def _closed(hands, a, said, was):
    hands.deeds.did(f"closed {a.target}", {"do": "open", "name": a.target}, back=f"{a.target} is open again, though anything that wasn't saved in it is gone.")


_BRINGS_UP = {"open", "open_url", "open_file", "search_web", "search_youtube", "own_chrome", "game", "switch_to", "arrange_windows"}
_NOTES = {
    "open": _opened, "game": _opened, "open_file": _opened, "volume": _volume, "sound_output": _sound, "own_sound": lambda hands, a, said, was: own_sound(hands, was.get("muted", {})), "arrange_windows": _windows, "press_keys": _keys, "type_text": _typed,
    "open_url": _small(lambda a, said: f"opened {re.sub(r'^https?://(?:www[.])?', '', a.target).split('/')[0]}"),
    "search_web": _small(lambda a, said: f"searched the web for {a.target}"),
    "search_youtube": _small(lambda a, said: f"looked up {a.target} on YouTube"),
    "pictures": _small(lambda a, said: f"showed you {'a video about' if a.text.startswith('video') else 'pictures of'} {a.target}"),
    "model_3d": _small(lambda a, said: f"showed you {a.target} in 3D"),
    "mission": _small(lambda a, said: "looked at your mission" if a.target in ("show", "status", "close") else "worked on your mission"),
    "little_tool": lambda hands, a, said, was: None,  # deeds_kept.py sees what was built, changed or deleted
    "find_cheaper": lambda hands, a, said, was: None,  # deeds_kept.py sees what was begun
    "podcast": lambda hands, a, said, was: None,  # likewise
    "memory_palace": lambda hands, a, said, was: None,  # likewise
    "design_3d": lambda hands, a, said, was: None,  # deeds_kept.py sees what was designed, changed or deleted
    "physics_lab": lambda hands, a, said, was: None,  # only shown; "undo that" about it is the lab's own
    "dream_world": lambda hands, a, said, was: None,  # only shown; "undo that" about it is the world's own
    "globe": _small(lambda a, said: f"showed you {a.target} on the globe" if a.target else "showed you the globe"),
    "own_chrome": _small(lambda a, said: f"opened {a.target.strip() or 'a page'} in my own Chrome"),
    "lock_pc": _small(lambda a, said: "locked the PC"),
    "keep_awake": _awake,
    "close_app": _small(lambda a, said: "closed my own Chrome"),  # any other is asked about first
    "close_window": lambda hands, a, said, was: hands.deeds.did(f"closed {said.removeprefix('Closed ').rstrip('.')}" if said != "Closed it." else "closed a window",
                                                                why="I can't bring back a window once it's closed. Ask me to open it again"),
    "spotify": _spotify, "make_playlist": _made_playlist, "play_music": _played, "media": _media, "lights": _lights, "screenshot": _screenshot, "show_desktop": _desktop, "project_send": _sent_to_project,
    "email_draft": _draft, "email_reply": _draft, "calendar_add": _added,
}
_AGREED = {
    "hand_in": _handed_in,
    "lights": _lights, "close_app": _closed, "project_send": _sent_to_project, "email_delete": _email_deleted, "calendar_delete": _deleted, "calendar_change": _changed,
    "recycle_bin": lambda hands, a, said, was: hands.deeds.did("emptied the recycle bin", why="what was in it is gone for good"),
    "pc_health": lambda hands, a, said, was: hands.deeds.did("closed a program that was slowing the PC down", why="I can't bring back what was open in it. Ask me to open it again"),
}
