"""What Jarvis says as he leads someone through the first-run setup. Each is also shown, so it works with no sound."""
from __future__ import annotations

HEAR_ME = "Hey Jarvis, can you hear me?"
DIFFERENT = "I heard something a little different. Did I get it right?"


def step(key: str, name: str, again: bool, ready: dict[str, bool], typed: bool = False) -> str:
    """As a step opens. again: they closed the setup here and have come back. ready: which sign-ins are done already."""
    you = f", {name}" if name else ""
    said = {
        "you": "I'm Jarvis. Tell me your name, and I'll lead you through the rest.",
        "minds": f"Good to meet you{you}. First I need something to think with. Tell me which you have, and I'll open the page to sign in.",
        "github": "Next, GitHub. It's where a problem with me gets reported.",
        "uses": "Now tick what you use. I'll open each one for you, and leave out the rest.",
        "places": "Let's connect those. I'll open them one at a time.",
        "sound": f"Now let's see if we can hear each other. Say: {HEAR_ME}",
        "permissions": "Your Mac is about to ask what I may do. Press Ask me now, and Allow what you want me to help with.",
        "ready": f"That's everything{you}. Press Start, and I'm at your service.",
    }.get(key, "")
    if key == "minds" and any(ready.get(k) for k in ("chatgpt", "claude")):
        said = f"Good to meet you{you}. You're signed in already, so I have something to think with."
    if key == "sound" and typed:
        said = "You'd rather type, and that's fine. You can still hear me."
    return f"Welcome back{you}. We carry on where we stopped. " + said.replace(f"Good to meet you{you}. ", "") if again else said


def account(a, was: str) -> str:
    """As one sign-in changes from `was`. Empty if there is nothing to say."""
    if a.state == "installing":
        return f"I'm fetching what I need for {a.name}. That takes a minute or two."
    if a.state == "waiting" and was != "waiting":
        if "New Outlook" in a.note:
            return a.note
        if "isn't on this computer" in a.note:
            return f"{a.name} isn't on this computer yet. I've opened its page, so you can download it."
        return a.asks or f"I've opened the page for {a.name}. Sign in there. I'll notice when you're done."
    if a.state == "ready":
        return a.thanks or f"That's {a.name}, signed in."
    if a.state in ("failed", "out") and was in ("waiting", "trying", "installing") and a.note:
        return a.note
    return ""


def heard(state: str) -> str:
    return {"heard": "I hear you loud and clear.", "nothing": f"I didn't catch that. Come a little closer and say: {HEAR_ME}",
            "silent": "Your microphone gives no sound at all. It may be muted, or switched off in the privacy settings.",
            "none": "I can't find a microphone. Plug one in, or type to me instead."}.get(state, "")
