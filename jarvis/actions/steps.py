"""One request with several steps: which of them can go on when one fails, which must wait for what another finds out,
and how all of it is told.

A step that fails doesn't stop the ones after it, unless they rest on it (waits). Steps that need the result of an earlier one
(the test in an email, on the calendar) are planned a second time, once that result is known (see ActionRunner._then_the_rest).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..conversation import framed, hidden

# These only look something up, so they can go before the rest, and a second plan may always use them.
FINDS = {"email_unread", "email_search", "email_read", "email_status", "calendar", "calendar_find", "calendar_free", "school", "saved_check"}
# What the user's chats say is read out to them and never shown to the model that plans.
PRIVATE = {"whatsapp_read", "person_brief"}
# These wait for a yes, or end what he can do, so with a second plan to come they go after it.
_LAST = {"email_draft", "email_reply", "email_send", "email_delete", "inbox_sort", "message", "project_send", "calendar_change", "calendar_delete", "close_app",
         "recycle_bin", "file_move", "power", "other_computer", "own_sound", "own_version", "read_aloud", "lock_pc"}
_OPENS = {"open", "open_url", "open_file", "own_chrome", "search_web", "search_youtube", "switch_to"}
_IN_FRONT = {"type_text", "press_keys", "close_window", "use_screen"}  # they act on whatever is in front
_LOSES = {"close_app", "close_window", "email_delete", "recycle_bin"}  # after a step that failed, there may still be something in there
# Seen or heard as they happen, so not worth a word beside something that is news.
QUIET = _OPENS | {"volume", "media", "press_keys", "type_text", "show_desktop", "display", "show_card", "lock_pc"}
MOST_FOUND = 12_000  # characters of one result shown to the second plan. One that is longer says that it was cut
ROUNDS = 3         # plans for one request, the first included


@dataclass
class Missed:
    """A step that wasn't done. a: None for the part that couldn't even be planned."""
    a: object
    why: str = ""
    held: bool = False  # it wasn't tried, because of the one it rests on
    told: bool = False


def waits(plan, at: int) -> bool:
    """Whether step `at` has to be left because of one that wasn't done."""
    if not plan.missed:
        return False
    a, before = plan.actions[at], plan.actions[:at]
    missed = lambda b: any(m.a is b for m in plan.missed)
    if a.tool == "own_version" or (a.tool == "power" and a.target.strip().lower() not in ("cancel", "when")):
        return True  # nothing can be put right once the PC is off
    if any(a is t and missed(b) for t, b in plan.tied) or (a.tool in _LOSES and before and missed(before[-1])):
        return True
    if a.tool in _IN_FRONT:
        last = next((b for b in reversed(before) if b.tool in _OPENS | _IN_FRONT), None)
        return last is not None and missed(last)
    # Out loud from the speaker they didn't choose is worse than not at all.
    return a.tool in ("play_music", "media", "search_youtube", "spotify") and any(b.tool == "sound_output" and missed(b) for b in before)


def with_files(actions: list) -> list:
    """The steps, with each email_attach put into the email it goes with, so that the email is only read back once it is on.
    One with no email beside it stays: it is for the email already written."""
    mails = [i for i, a in enumerate(actions) if a.tool in ("email_draft", "email_reply")]
    files = [i for i, a in enumerate(actions) if a.tool == "email_attach" and a.text.strip().lower() != "remove"]
    if not mails or not files:
        return actions
    before = files[0] < mails[0]  # the file named first, or straight after its email
    for i in files:
        near = [m for m in mails if (m > i) == before]
        mail = actions[(near[0] if before else near[-1]) if near else mails[0]]
        mail.files = "\n".join(filter(None, [mail.files, actions[i].target or actions[i].text]))
    return [a for i, a in enumerate(actions) if i not in files]


# These need no yes, and nothing that waits for one changes them.
_MEANWHILE = {"volume", "media", "play_music", "spotify", "sound_output", "reminder", "reminder_change", "do_later", "study", "calendar", "calendar_add", "calendar_find", "calendar_free",
              "email_unread", "email_search", "school", "whatsapp_read", "own_job", "open", "open_url", "show_card", "keep_awake", "lights", "desktop_look"}
_SOUND = {"volume", "media", "play_music", "spotify", "sound_output"}


def asking_last(actions: list, tied=()) -> list:
    """The steps, with those that wait for a yes after the ones that needn't: "close Chrome, open Steam and set the volume to 70" is all
    done but for the question, and not held up by it. Whatever may rest on another step leaves the order as it was."""
    if not any(a.tool in _LAST for a in actions) or any(a.tool not in _MEANWHILE | _LAST or any(a is t for t, _ in tied) for a in actions):
        return actions
    first = next(i for i, a in enumerate(actions) if a.tool in _LAST)
    if {a.tool for a in actions[:first]} & {a.tool for a in actions[first:]} - _LAST:
        return actions  # "pause it, read this to me, and play it again"
    if any(a.tool == "read_aloud" for a in actions) and any(a.tool in _SOUND for a in actions):
        return actions
    named = lambda a: {w for w in re.findall(r"\w+", f"{a.target} {a.subject}".lower()) if len(w) > 2}
    asks = [a for a in actions if a.tool in _LAST]
    if any(named(a) & named(b) for a in asks for b in actions if b.tool not in _LAST):
        return actions  # "close Chrome and open it again", "cancel gym and put gym in on Friday"
    if any(a.tool in ("email_draft", "email_reply") for a in asks) and any(a.tool in _OPENS for a in actions):
        return actions  # whatever is opened would be under the email, or over it
    tools = {a.tool for a in asks}
    held = set()
    if tools & {"close_app", "power", "lock_pc"}:  # a page opened in the browser that is to be closed, music in the Spotify that is
        held |= _OPENS | _SOUND - {"volume", "sound_output"}
    if tools & {"calendar_change", "calendar_delete"}:  # what the day looks like once that is done
        held |= {"calendar", "calendar_find", "calendar_free"}
    now = [a for i, a in enumerate(actions) if a.tool not in _LAST and (i < first or a.tool not in held)]
    return now + [a for a in actions if not any(a is b for b in now)]


def split(actions: list) -> tuple[list, list]:
    """(to do now, to do after the second plan) of a plan whose rest depends on what is found out."""
    first = next((i for i, a in enumerate(actions) if a.tool in _LAST), len(actions))
    now = [a for i, a in enumerate(actions) if i < first or a.tool in FINDS]
    return now, [a for a in actions if not any(a is b for b in now)]


def same(a, b) -> bool:
    return vars(a) == vars(b)


def found(done: list, missed: list) -> str:
    """What the steps so far came to, for the second plan."""
    from ..hud.stage import describe

    lines = []
    for a, said in done:
        from ..conversation import cut, hidden

        if a.tool in PRIVATE:
            said = "(read out to the user; what it says isn't for you)"
        elif a.tool.startswith("email_"):
            said = cut(hidden(framed(said)), MOST_FOUND)  # remove unkept Gmail text before a cut can lose its closing mark
        else:
            said = framed(cut(hidden(said) if a.tool == "own_job" else said, MOST_FOUND))
        lines.append(f"- {describe(a)}: {said}")
    lines += [f"- {describe(m.a)}: NOT DONE. {hidden(m.why)}".rstrip() for m in missed if m.a is not None]
    return "\n".join(lines)


def shortly(what: str) -> str:
    """The first sentence of what was left to plan, which is written for a model and can be long."""
    said = re.split(r"(?<=[a-z\d][.;:]) ", what.strip(), maxsplit=1)[0].split()
    return " ".join(said[:25]).rstrip(".,;:") + "."


def label(a) -> str:
    """ "open Word", to go inside a sentence."""
    from ..hud.stage import describe

    if a.tool == "own_feature":  # the target is how it is asked for
        return f"do “{a.target}”"
    said = _DOING.get((a.tool, a.target.strip().lower())) or describe(a)
    return said[:1].lower() + said[1:]


# Where the display's label is no verb.
_DOING = {("volume", "up"): "turn the volume up", ("volume", "down"): "turn the volume down", ("volume", "mute"): "mute the sound",
          ("volume", "unmute"): "turn the sound back on", ("media", "next"): "skip the track", ("media", "previous"): "go back a track",
          ("media", "play"): "start the music", ("media", "pause"): "pause the music"}


def _listed(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _why(m: Missed) -> str:
    """The reason, with the step in front if the reason alone doesn't say which it was."""
    said = m.why.lower()
    about = [w for w in re.findall(r"\w{3,}", f"{m.a.target} {m.a.to} {m.a.subject}".lower())]
    return m.why if not said.startswith("i don't know why") and any(w in said for w in about) else f"I couldn't {label(m.a)}. {m.why}"


def tell(plan, done: bool, alone: bool) -> str:
    """The steps that weren't done and haven't been told yet. done: others were. alone: there was only the one."""
    new = [m for m in plan.missed if not m.told]
    for m in new:
        m.told = True
    failed, held = [m for m in new if not m.held], [m for m in new if m.held]
    if not new:
        return ""
    if alone:
        return failed[0].why
    said = [m.why if m.a is None else _why(m) for m in failed]
    if len(said) > 1:
        said.insert(0, f"{len(said)} things didn't work.".replace("2 ", "Two ", 1).replace("3 ", "Three ", 1))
    elif done and said:
        said[0] = f"One thing didn't work: {said[0]}"
    if held:
        said.append(f"So I haven't gone on to {_listed([label(m.a) for m in held])}. Say carry on and I'll do it." if done else
                    "The rest isn't done yet. Say carry on and I'll do it.")
    return " ".join(said)


def all_but(plan) -> str:
    """At the very end, after questions in between: what was already said not to have worked."""
    left = [label(m.a) for m in plan.missed if m.a is not None]
    return f"That's everything, except that I couldn't {_listed(left)}." if left else ""


def same_windows(before, after):
    """An edit mustn't redirect a keystroke by dropping an opener or putting another app in between."""
    def follows(actions):
        last = None
        for a in actions:
            if a.tool in _IN_FRONT:
                yield id(a), last
            if a.tool in _IN_FRONT | _OPENS:
                last = a

    original = dict(follows(before))
    return all(original[a] is last for a, last in follows(after))


def unfinished(a, said: str, runner) -> bool:
    """Some actions report a missing file or a choice in words, without raising ActionError."""
    if a.tool == "open_file":
        log = getattr(runner.files, "log", None)
        if isinstance(log, dict) and (log.get("error") or not log.get("file")):
            return True
    if a.tool in ("open_file", "file_job", "file_move", "email_draft", "email_reply", "email_attach",
                  "email_read", "email_search", "message", "hand_in", "calendar_find", "calendar_change"):
        return bool(re.match(r"(?:I (?:couldn['’]t|can['’]t|didn['’]t|found no\b)|There (?:is no|are no)|Which |That didn['’]t work)", said, re.I))
    return False
