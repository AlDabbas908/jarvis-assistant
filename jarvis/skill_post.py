"""How one of the user's skills (skills.py) sends something on WhatsApp: it hands it to Jarvis, who sends it from his own page.

Left to itself, Claude opens WhatsApp in the user's Chrome and puts the files into the page. On 2026-12-30 WhatsApp showed them, and dropped
them when Send was pressed, three times. Jarvis's own way (whatsapp_files.py) is tried on the real page, checks whose chat is open and
follows what becomes of each message.

What the skill says about being allowed counts for nothing. A message goes only to somebody the user named in asking for something to be sent,
or in the question they said yes to; with files from the job's own folder only; and each file once to each person.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
from pathlib import Path

from .actions.pc import ActionError, NotSent
from .actions.yes_no import confirm_reply
from .downloads_fs import stamp
from .errand_door import NAME, Door
from .second_look import Going
from .whatsapp_files import TOO_BIG

TOOL = "send_whatsapp"
ALLOWED = f"mcp__{NAME}__{TOOL}"
MOST = 5
_VERB = r"(?:send|sending|resend|message|text|whats ?app|forward|share|reply|give|tell|let|deliver|pass|get)"
_SENDS = re.compile(rf"\b{_VERB}\b(?! (?:me|us)\b)", re.I)
_NOT = re.compile(rf"\b(?:don't|dont|do not|never|without)\b[^.!?;,]{{0,40}}\b{_VERB}\b[^.!?;,]{{0,60}}|\b(?:not|except|but not|apart from|instead of|rather than)(?: (?:to|for))? [\w'-]+", re.I)
_THEM = re.compile(r"\b(?:him|her|them)\b", re.I)
_ALSO_WORDS = set("will mark may bill grace hope rose faith joy art dean grant pat rob sue drew chase miles april june august summer dawn".split())  # names that are words too count with a capital only
_YES_AND_MORE = re.compile(r"(?:(?:well|oh|um|uh|so|ok|okay|and) )*(?:yes|yeah|yep|yup|sure|ok|okay|fine|go ahead|please do|of course|correct|exactly|right)\b", re.I)
_REFUSES = re.compile(r"\b(?:no|nope|nah|don't|dont|do not|not yet|never|stop|cancel|wait|hold on|leave it)\b", re.I)
_ASKS = re.compile(r"(?:are|is|was|were|did|do|does|have|has|why|how|what|when|where|who|which)\b", re.I)
_TEXT = {"type": "string"}
_TAKES = {"properties": {"to": {**_TEXT, "description": "the person, by the name the user gave. Never a group"},
                         "text": {**_TEXT, "description": "the message, ready to go. It arrives after the files"},
                         "files": {"type": "array", "items": _TEXT, "description": f"full paths of finished files in your working folder, at most {MOST}"}},
          "required": ["to", "text"]}
_ABOUT = "Send a WhatsApp message to one person, with files if there are any. It has gone, or hasn't, when this answers: go by what it says."
HOW = (f"- To send something on WhatsApp, use the `{TOOL}` tool, and nothing else: never WhatsApp's website or app, which drops files. All that goes to one person at once is one use, files and words "
       "together. Never send again what may have gone. If it says the user has to be asked, do that in `question`, naming the person and what they get.")


def agreed(question: str, answer: str) -> tuple[list[str], list[str]]:
    """(what the user has asked for by answering this, the question if they said yes to it). A question back is neither."""
    said = answer.strip().replace("’", "'")
    if said.endswith("?") or _ASKS.match(said):
        return [], []
    if question and _YES_AND_MORE.match(said) and re.search(r"\b(?:but|instead|rather|except|not|only)\b", said, re.I):
        return [said], []
    if question and (yes := _YES_AND_MORE.match(said)):
        rest = said[yes.end():].lstrip(" ,.")
        rest = re.sub(r"^(?:please|kindly|could you|can you|would you)\b[ ,.]+", "", rest, flags=re.I)
        if _SENDS.match(rest):
            return [said], []
        if (to := re.fullmatch(r"(?:to|for)\s+(.+)", rest, re.I)) and not _asked_for([question], to[1]):
            return [said], []
    if question and (confirm_reply(said, sending=True, asked=question) == "yes" or _YES_AND_MORE.match(said) and not _REFUSES.search(said)):
        return [said, question], [question]
    if question and _SENDS.search(question) and len(said.split()) <= 5 and not _REFUSES.search(said):  # "To Omar", to "Who should it go to?"
        return [said, f"Send it to {re.sub(r'^(?:to|for) ', '', said, flags=re.I)}"], []
    return [said], []


def _asked_for(said: list[str], name: str) -> bool:
    """Whether the user has asked, in one of these, for something to be sent to this person: by name after "send", or as "him" with the name before."""
    from . import arabic_names
    from .messages import _fold, _words, same_contact

    first, number = (_words(name) or [""])[0], re.sub(r"\D", "", name).lstrip("0")
    for one in said:
        one = re.sub(r'"[^"]*"|“[^”]*”|‘[^’]*’|(?<!\w)\'[^\']*\'(?!\w)', " ", one)
        one = _NOT.sub(" ", one.replace("’", "'"))
        if start := _SENDS.search(one):
            # Stop before the message itself, including an instruction to the recipient.
            body = re.search(rf"\b(?:saying|that(?!\s+to\b)|to\s+{_VERB})\b", one[start.end():], re.I)
            if body:
                one = one[:start.end() + body.start()]
        for verb in _SENDS.finditer(one):
            before, after = one[:verb.start()], one[verb.end():]
            after = re.split(r"[!?;,\n]|\.(?!\d)|\b(?:about|because|from|regarding|wrote|said)\b", after, maxsplit=1, flags=re.I)[0].strip()
            to = re.search(r"\bto\s+(.+)", after, re.I)
            recipient = to[1] if to else after
            if len(number) >= 7:
                if digits := re.match(r"\+?\d(?:[ ().-]*\d){6,}", recipient):
                    said_number = re.sub(r"\D", "", digits[0]).lstrip("0")
                    if said_number == number or said_number == "962" + number and name.startswith("0"):
                        return True
                continue  # a number cannot also match as a name prefix
            if arabic_names.arabic(name + recipient):
                # Search drops Arabic marks and folds spellings. Permission needs the actual name.
                given = re.split(r"\s+(?:a|an|the|my|your|his|her|their|on|it|too|please)\b", recipient, maxsplit=1, flags=re.I)[0]
                if same_contact(given, name):
                    return True
                continue
            if not first and _fold(name) and f"{_fold(recipient)} ".startswith(f"{_fold(name)} "):  # in other letters
                return True
            if first and _named(recipient.partition(" ")[0], first):
                full, given = _words(name), _words(recipient)
                for expected, word in zip(full[1:], given[1:]):
                    if word in ("a", "an", "the", "my", "your", "his", "her", "their", "on", "it", "too", "please", "anyway", "phone"):
                        return True
                    if word != expected:
                        break
                else:
                    return True
            if first and _THEM.match(recipient) and _named(before, first):
                return True
    return False


def _named(text: str, first: str) -> bool:
    from .messages import _words

    return any(first in _words(w.removesuffix("'s")) and (first not in _ALSO_WORDS or w[0].isupper()) for w in re.findall(r"[^\W\d_][\w'-]*", text))


def went(job: dict) -> str:
    """What this job has sent, or may have, in words for the user. "" if nothing."""
    said = []
    for g in job.get("sent", ()):
        what = " and ".join(g.get("names") or ()) or "a message"
        said.append({"sent": f"{what} went to {g['name']} on WhatsApp", "waiting": f"{what} goes to {g['name']} when there is a connection",
                     "failed": f"WhatsApp couldn't send {what} to {g['name']}"}.get(g.get("got", ""), f"I can't tell whether all of {what} went to {g['name']}, so please look at the chat"))
    return ". ".join(x[0].upper() + x[1:] for x in said) + "." if said else ""


class _Reviewed:
    """As in chat_files, Chrome asks for the path again after making the preview."""

    def __init__(self, path: Path):
        self.path = path
        try:
            self.mark = stamp(path)
        except OSError as e:
            raise ActionError("Choose an ordinary file from this job.") from e

    def __fspath__(self):
        try:
            if self.mark == stamp(self.path) and self.path.resolve() == self.path:
                return str(self.path)
        except OSError:
            pass
        raise ActionError("The file changed after review. Check the attachment again.")


class SkillPost:
    def __init__(self, post):
        """post: an errand_post.Post."""
        self.post, self._one = post, threading.Lock()  # one at a time, else two uses at once could send the same

    def there(self) -> bool:
        return "whatsapp" in self.post.ways()

    def door(self, job: dict, mine, save, lock) -> Door:
        """mine(): whether the job still goes on. save() puts the job on the disk. lock: held while the job is changed."""
        def use(_, given):
            with self._one:
                return self.send(job, given, mine, save, lock)
        return Door({TOOL: (_ABOUT, _TAKES)}, use)

    @staticmethod
    def _refuse(job: dict, key: str, why: str, save, lock):
        """Nothing was sent. The user is asked, but not over and over."""
        with lock:
            job["refused"] = {**job.get("refused", {}), key: job.get("refused", {}).get(key, 0) + 1}
            save()
            often = job["refused"][key] > 2
        raise ActionError(f"Nothing was sent. {why} " + ("Don't ask again: finish, and tell the user that it wasn't sent and where the files are." if often else
                                                          "Ask the user in `question`, as something to say yes to that names the person and what they get."))

    def send(self, job: dict, given: dict, mine, save, lock) -> str:
        to, text, files = str(given.get("to") or "").strip(), str(given.get("text") or "").strip(), given.get("files") or []
        if not to or not text:
            raise ActionError("Say whom it goes to and what it says.")
        if not isinstance(files, list) or not all(isinstance(f, str) and f.strip() for f in files):
            raise ActionError("Give files as a list of paths.")
        folder = Path(job["folder"]).resolve()
        files = list(dict.fromkeys((folder / f).resolve() for f in files))
        if len(files) > MOST:
            raise ActionError(f"At most {MOST} files go at once. Send the rest in a second use, with other words.")
        for f in files:
            if not f.is_relative_to(folder):
                raise ActionError(f"{f.name} isn't in your working folder. Only what is in there can be sent: put a copy there if the user asked for that very file to be sent.")
            if not f.is_file():
                raise ActionError(f"There is no file {f.name}.")
            if not 0 < f.stat().st_size <= TOO_BIG:
                raise ActionError(f"{f.name} is empty or over 100 megabytes.")
        from .messages import _fold, _words

        who = self.post.whom("whatsapp", to)
        # A first-name lookup cannot override a conflicting surname in the request.
        full = _words(who["name"]) or _fold(who["name"]).split()
        short = _words(to) or _fold(to).split()
        names_to_check = (who["name"],) if len(short) < len(full) and short == full[:len(short)] else (who["name"], to)
        # Their own words. The request can have been put in words by a model, which may have taken "him" for somebody else.
        if not any(_asked_for([*(job.get("said") or [job["request"]]), *job.get("agreed", ())], n) for n in names_to_check):
            self._refuse(job, who["key"], f"The user hasn't asked in so many words for this to be sent to {who['name']}.", save, lock)
        reviewed = [_Reviewed(f) for f in files]
        prints, names = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files], [f.name for f in files]
        if len(set(prints)) != len(prints):
            raise ActionError("Two attachments have the same contents. Include that file only once.")
        yeses = sum(any(_asked_for([q], n) for n in names_to_check) for q in job.get("yeses", ()))  # to questions about sending them something
        before = [g for g in job.get("sent", ()) if g["key"] == who["key"] and (set(g["files"]) & set(prints) or {n.lower() for n in g["names"]} & {n.lower() for n in names}
                                                                                or not files and g["text"] == text)]
        if job.get("handed"):  # whoever goes on with it now didn't write what went, and may have put the same in other words
            before = [g for g in job.get("sent", ()) if g["key"] == who["key"]]
        if before and yeses <= max(g["yeses"] for g in before):
            self._refuse(job, who["key"], f"That, or a part of it, went to {who['name']} already, or may have, and doesn't go twice unless they say so.", save, lock)
        found = self.post.runner.look_over(Going("WhatsApp", tuple(dict.fromkeys((who["name"], to))), text, "", tuple(map(str, files)), tuple(names)))
        if found:
            key = "|".join([who["key"], *sorted(prints)])
            with lock:
                job["doubts"] = {key: yeses, **job.get("doubts", {})}
            if yeses <= job["doubts"][key]:
                self._refuse(job, who["key"], f"Something may be wrong with it: {' '.join(c.say for c in found)} Put it right if you can.", save, lock)
        for file in reviewed:
            os.fspath(file)
        if not mine():
            raise ActionError("The user has stopped this job. Nothing was sent. Finish now.")
        record = {"key": who["key"], "name": who["name"], "text": text, "files": prints, "names": names, "yeses": yeses, "got": ""}
        with lock:
            job["sent"] = [*job.get("sent", ()), record]  # on the disk before it goes: cut off here, it is one that may have gone
            save()
        item = {"whom": who, "text": text, "files": reviewed, "subject": ""}
        id = "skill-" + hashlib.sha256("|".join([job["folder"], who["key"], text, str(yeses), *prints]).encode()).hexdigest()[:32]
        try:
            got = self.post.send(id, item, job["request"])
        except NotSent as e:  # for certain
            with lock:
                job["sent"] = [g for g in job["sent"] if g is not record]
                save()
            raise ActionError(f"Nothing was sent: {e}" + (" You may try once more." if e.again else "")) from e
        with lock:
            record["got"] = got
            save()
        return {"sent": f"Sent to {who['name']}" + (f", with {len(files)} file{'s' * (len(files) != 1)}." if files else "."),
                "waiting": f"It is on its way to {who['name']} and goes as soon as there is a connection. Don't send it again.",
                "failed": "WhatsApp says it couldn't be sent. Don't send it again: tell the user."}.get(
                    got, f"{item.get('partly') or 'It may have gone, but that cannot be told.'} Don't send any of it again: tell the user to look at the chat.")
