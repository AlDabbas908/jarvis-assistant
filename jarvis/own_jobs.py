"""The small things Jarvis does by himself (counting words, your school bag, the sky) as steps a plan can use.

Each is recognised by its own words, so "find my essay, tell me how long it is and email it" or a wording nobody thought of never
reached them: the model that plans didn't know they were there. It is told of them here, each with the sentences that work, and
picks one. What that sentence does is then exactly what it does when the user says it.

Only what reads, shows or keeps something on this computer belongs here: nothing that sends, deletes or spends.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Job:
    what: str
    say: tuple[str, ...]  # sentences that work, for the prompt. "..." is for a name, a day or a subject
    do: Callable          # (brain, sentence) -> what to say, or None if it isn't one of those
    of: Callable          # brain -> what does it, or None when that is switched off here
    there: bool = False   # only for someone who is at this computer


def _by(name: str) -> dict:
    return {"of": lambda b: getattr(b, name, None), "do": lambda b, said: getattr(b, name).handle(said)}


def _helpers(brain, said):
    from .helper_voice import handle

    return handle(brain, said)


JOBS = {
    "count_words": Job("how many words a document of theirs has, or what is highlighted or in front, and the IB's limit for it", ("how many words is my ...", "how many words is this"), **_by("word_count")),
    "my_files": Job("which of their files are the newest, or where one of them is, without opening it", ("what did I just download", "what did I download yesterday", "where is my ..."), **_by("files")),
    "needs_me": Job("all that is waiting for them today: what is due, who waits for a reply, what waits for a yes. It knows nothing of the calendar, so for a day or an evening use calendar too", ("what needs me",),
                    lambda b, said: b.needs.answer(b.cfg.raw.get("user_name", "sir")), lambda b: getattr(b, "needs", None)),
    "screen_time": Job("how long they were on the computer, an app, a website or a game", ("where did my day go", "where did my week go", "how long was I on ... today", "how long was I on ... this week"), **_by("my_day")),
    "song": Job("which song is playing", ("what song is this",), **_by("gaming")),
    "cite": Job("a reference for the web page in front, put on the clipboard", ("cite this page", "cite this page in APA", "cite this page in Harvard"), there=True, **_by("citer")),
    "school_bag": Job("what to pack for school, and what they said they need", ("what do I need for school tomorrow", "what do I need for school on ...", "put my ... in my bag for tomorrow", "I need my ... for maths", "I need my ... on Sundays",
                                                                                "take my ... out of my bag"), **_by("bag")),
    "sky": Job("tonight's sky, the planets and stars in it, and the space station", ("show me tonight's sky", "where is ... tonight", "when can I see the space station"), **_by("heavens")),
    "planes": Job("the planes and helicopters above them right now, and where those come from and go", ("what plane is that", "show me the planes above me", "what's that helicopter in the ..."), **_by("planes")),
    "copied": Job("what they copied earlier today", ("what did I copy today", "paste the link I copied before lunch", "paste what I copied ... ago"), there=True, **_by("copied")),
    "had_open": Job("a site, page, video or file they had open in the last month, by what they half remember of it", ("what was that site I saw on ...", "find the page I had open about ...", "open the article I was reading ... about ..."),
                    lambda b, said: b.had_open.by_model(said, there=not (b.away_speaker or b.on_schedule)), lambda b: getattr(b, "had_open", None)),
    "record_screen": Job("a recording of the screen", ("record my screen", "record my screen for ... minutes", "stop recording"), there=True, **_by("recordings")),
    "background_jobs": Job("what you are working on in the background", ("what are you working on",), _helpers, lambda b: getattr(b, "helpers", None)),
    "heads_ups": Job("the warnings you give before events and deadlines", ("what heads-ups do you have", "warn me ... minutes before my meetings"), **_by("headsup")),
    "your_health": Job("whether ChatGPT, Claude and the internet are working for you", ("is everything working",), **_by("recovery")),
    "plan_usage": Job("how much of their ChatGPT and Claude plans is used", ("how much usage do I have left",),
                      lambda b, said: b.services.usage_reply(said.lower()), lambda b: getattr(b, "services", None)),
}


def about(brain) -> str:
    """For the prompt: those there are here."""
    return "\n".join(f"- {name}: {j.what}. " + " / ".join(f"\"{s}\"" for s in j.say) for name, j in JOBS.items() if j.of(brain) is not None)


# What does these also takes "forget what I copied" or "turn off all heads-ups". A plan may only do what is in the list.
_UNDOES = re.compile(r"\b(?:forget|clear|delete|erase|wipe|empty|reset|remove|discard|bin|scrap|cancel|stop|end|kill|pause|turn|switch|disable|mute|don't|do not|never|no more|keep(?:ing)?|start over)\b", re.I)


def _allowed(job: Job, said: str) -> bool:
    listed = any(re.fullmatch(r"[^,;.]+".join(map(re.escape, s.split("..."))), said, re.I) for s in job.say)
    return listed or not _UNDOES.search(said.replace("\u2019", "'"))


def do(brain, name: str, said: str) -> tuple[str, dict | None]:
    """What came of it, in words, and a card to put up, if any. Raises ActionError."""
    from .actions.pc import ActionError

    job = JOBS.get(name.strip().lower())
    if job is None or job.of(brain) is None:
        raise ActionError("I haven't got that switched on here.")
    if job.there and (brain.on_schedule or brain.away_speaker):
        raise ActionError("That one is only for when you're at the computer.")
    said = said.strip().rstrip(".?!") or job.say[0]
    if not _allowed(job, said):
        raise ActionError("That one you have to ask me for yourself, in those words.")
    it = job.of(brain)
    if getattr(it, "card", None) is not None:
        it.card = None  # an earlier one's
    told = job.do(brain, said)
    if told is None and "..." not in job.say[0]:
        told = job.do(brain, job.say[0])  # in other words than it knows: the usual question then
    if not told:
        raise ActionError(f"I couldn't find out {job.what.split(',')[0]}.")
    card = getattr(it, "card", None)
    return told, card if isinstance(card, dict) else None
