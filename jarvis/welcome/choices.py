"""What someone chooses in the first-run setup, as settings. No window and no sound here, only the rules."""
from __future__ import annotations

import re

LEVELS = ("IB Diploma", "A levels", "GCSE", "High school", "University")
CALLED = ("sir", "ma'am", "boss")
SPOTIFY = ("play", "song", "dj", "needle", "make_playlist")  # what the guide says he can do with it (guide.FEATURES)

SUNDAYS = ("1", "20", "27", "52", "55", "57", "81", "82", "91", "92", "961", "962", "964", "965", "966", "967", "968", "970", "972", "973", "974")  # where a week begins on one, by country code

# key, title, what it needs or does in his words, and what to say once he is running to sign in.
EXTRAS = (
    ("email", "Email and calendar", "With the classic Outlook app.", ""),
    ("whatsapp", "WhatsApp", "You scan a code with your phone.", "Any new WhatsApps?"),
    ("discord", "Discord", "With the Discord app. I type the message and you press Enter.", ""),
    ("spotify", "Spotify", "With the Spotify app.", ""),
    ("toddle", "Toddle", "Your school site. I can only read it.", "Sign in to Toddle"),
    ("arabic", "Arabic", "I mishear this one more, and my voice is Levantine.", ""),
    ("spanish", "Spanish", "", ""),
    ("french", "French", "", ""),
    ("german", "German", "", ""),
    ("italian", "Italian", "", ""),
    ("portuguese", "Portuguese", "I mishear this one more, and speak it as in Brazil.", ""),
)
LANGUAGES = ("arabic", "spanish", "french", "german", "italian", "portuguese")
ON_A_MAC = {"email": ("Email", "Your calendar works without this. For email I use Outlook on the web.", "Open my email")}

ON_THE_WEB = {"email": ("Email", "With Outlook on the web. Your calendar needs the classic Outlook app, which isn't on this PC.", "Check my email")}  # Windows without it


def extras(mac: bool, web_mail: bool = False) -> list[dict]:
    """web_mail: whether this Windows PC has no classic Outlook."""
    out, other = [], ON_A_MAC if mac else ON_THE_WEB if web_mail else {}
    for key, title, needs, say in EXTRAS:
        if key in other:
            title, needs, say = other[key]
        out.append({"key": key, "title": title, "needs": needs, "say": say, "language": key in LANGUAGES})
    return out


def clean(answers: dict) -> dict:
    """Only what is known, in the shape it should have. It comes from a web page, if only the one on this computer."""
    a = answers if isinstance(answers, dict) else {}
    asked = a.get("extras") if isinstance(a.get("extras"), dict) else {}
    vaults = [v for v in a.get("vaults") or [] if isinstance(v, dict)] if isinstance(a.get("vaults"), list) else []
    return {
        "name": _line(a.get("name"), 40),
        "called": _line(a.get("called"), 40),
        "level": a.get("level") if a.get("level") in LEVELS else "",
        "country": re.sub(r"\D", "", str(a.get("country") or ""))[:5],
        "extras": {e[0]: bool(asked.get(e[0])) for e in EXTRAS},
        "vaults": [{"subject": _line(v.get("subject"), 60), "folder": _line(v.get("folder"), 400)} for v in vaults[:8] if _line(v.get("subject"), 60)],
        "typed": bool(a.get("typed")),
        "minds": [k for k in ("chatgpt", "claude") if isinstance(a.get("minds"), list) and k in a["minds"]],  # which of the two they have
    }


def _line(value, most: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))).strip()[:most]


def settings(answers: dict, chatgpt: bool, claude: bool, voice: dict | None = None) -> dict:
    """settings.yaml for these answers. Whatever they don't use is switched off, so that he never offers it."""
    a = clean(answers)
    on, ib = a["extras"], a["level"] == "IB Diploma"
    messages = on["whatsapp"] or on["discord"]
    out = {
        "user_name": a["called"] or a["name"] or "sir",
        "user_real_name": a["name"],
        "codex": {"enabled": chatgpt},
        "claude": {"enabled": claude},
        # On a Mac the calendar is the Mac's own, and there without any of this.
        "actions": {"outlook": on["email"], "email": on["email"]},
        "messages": {"enabled": messages, "whatsapp": on["whatsapp"], "discord": on["discord"], "default": "whatsapp" if on["whatsapp"] else "discord",
                     "country_code": int(a["country"]) if a["country"] else ""},
        "replies": {"enabled": on["whatsapp"] or on["email"]},
        "inbox": {"enabled": on["email"]},
        "mail_alerts": {"enabled": on["email"]},
        "toddle": {"enabled": on["toddle"]},
        "ia": {"enabled": ib},
        "quiz": {"level": a["level"]},
        "debate": {"level": a["level"]},
        "presenting": {"level": a["level"]},
        "arabic": {"enabled": on["arabic"]},
        "languages": {"speak": [name for name in LANGUAGES[1:] if on[name]]},
        "headsup": {"events": on["email"], "schoolwork": on["toddle"]},
        "paper": {"sections": ["home", "world", "technology"] if a["country"].lstrip("0") == "962" else ["world", "technology"]},  # "home" is Jordan
        "workspaces": {"modes": {"study": {"open": [*(["Toddle"] if on["toddle"] else []), "vault"], "music": "lofi beats" if on["spotify"] else ""}}},
        "focus": {"week_starts": "sunday" if a["country"] in SUNDAYS or not a["country"] else "monday"},
        "not_used": [] if on["spotify"] else list(SPOTIFY),
    }
    talk = {k: v for k, v in (voice or {}).items() if v}
    talk["input_mode"] = "text" if a["typed"] else "wakeword"
    return {**out, "voice": talk}


def on_a_mac(chosen: dict) -> dict:
    """The same, on a Mac: its calendar stays whether or not they want email."""
    return {**chosen, "actions": {**chosen["actions"], "outlook": True}, "headsup": {**chosen["headsup"], "events": True}}


def left_to_do(answers: dict, mac: bool, vaults: bool, connected=(), github: bool = False, web_mail: bool = False) -> dict:
    """What is left for once he is running: sign-ins they put off, as things to say on a card, and vaults to ask him for."""
    a = clean(answers)
    say = [f"- **{e['title']}**: say \"{e['say']}\"" for e in extras(mac, web_mail) if a["extras"][e["key"]] and e["say"] and e["key"] not in connected]
    if github:
        say.append("- **GitHub**, so that you can report a problem: say \"sign in to GitHub\"")
    text = "Say \"Hey Jarvis\", then ask for anything. \"What can you do?\" shows you around."
    if a["typed"]:
        text = "Type to me at the bottom of this window. \"What can you do?\" shows you around."
    if say:
        text += "\n\nStill to sign in to, whenever you like:\n" + "\n".join(say)
    text += "\n\n\"Run your setup\" changes any of this."
    ask = []
    if vaults:
        ask = [f"Build me a vault for {v['subject']}" + (f" from {v['folder']}" if v["folder"] else "") for v in a["vaults"]]
    return {"card": {"title": f"Welcome{', ' + a['name'] if a['name'] else ''}", "text": text}, "ask": ask}
