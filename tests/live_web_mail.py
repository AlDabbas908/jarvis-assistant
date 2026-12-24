"""Email on the real Outlook on the web, in the Chrome Jarvis is signed in to. Sends nothing, and prints no names, subjects or text.

python tests/live_web_mail.py [Jarvis's folder]            looks at the inbox and searches
python tests/live_web_mail.py [Jarvis's folder] --read     also opens the newest email that was already read
python tests/live_web_mail.py [Jarvis's folder] --write    also has an email and a reply ready to go, checks both, and discards them
"""
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from jarvis.own_chrome import OwnChrome  # noqa: E402
from jarvis import web_mail  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
mail = web_mail.WebMail(OwnChrome(Path(args[0] if args else Path(__file__).parents[1]).expanduser() / "workspace/chrome"))
mask = lambda s: re.sub(r"[^\W\d_]+", lambda m: m[0] if m[0] in WORDS else "x" * min(len(m[0]), 9), str(s))
WORDS = set("You have unread emails email The latest is from about at yesterday on AM PM Your inbox clear No In your Sent Items to It says subject From Re Fwd I found no matching in".split())


def say(what, does):
    at = time.time()
    try:
        got = does()
    except Exception as e:
        got = f"{e.__class__.__name__}: {mask(e) if '--full' not in sys.argv else e}"
    print(f"{what}: {got} ({time.time() - at:.1f} s)")


def kinds():
    with mail._page() as page:
        s = page.eval(web_mail.STATE)
        r = s["rows"]
        unread = mail._only_unread(page)["rows"] if s["unread"] else []
        full = lambda rows: {k: sum(bool(x[k]) for x in rows) for k in ("who", "address", "subject", "at", "unread", "attached", "important")}
        return {"rows": len(r), **full(r), "unread by the folder": s["unread"], "after the filter": {"rows": len(unread), **full(unread)}}


def scrolling():
    with mail._page() as page:
        rows = mail._more(page, page.eval(web_mail.STATE)["rows"], lambda all_: len(all_) >= 40)
        return {"rows": len(rows), "out of order (pinned ones come first)": sum(a["at"] < b["at"] for a, b in zip(rows, rows[1:]))}


def searching():
    with mail._page() as page:
        rows = mail._more(page, page.eval(web_mail.STATE)["rows"], lambda all_: len(all_) >= 40)
    if len(rows) < 30:
        return "too few emails"
    old = rows[-1]
    with mail._page() as page:
        found = mail._find(page, f"{old['who']} {old['subject']}", 5)
        return {"an email further down was found again by its words": any(f["at"] == old["at"] for f in found), "found": len(found)}


def reading():
    with mail._page() as page:
        row = next(r for r in page.eval(web_mail.STATE)["rows"] if not r["unread"])
        m = mail._open(page, row)
        return {"subject": m["subject"] == row["subject"], "from": bool(m["from"]), "at": m["at"], "row at": row["at"], "letters": len(m["text"]), "files": len(m["files"]),
                "quotes the older ones": bool(re.search(r"(?m)^\s*(From|Sent):", m["text"]))}


# The shape of the page around the button To: tags, roles and how long each text is, never the text.
AROUND_TO = r"""(() => { const b = [...document.querySelectorAll('button, [role=button]')].find(e => e.getClientRects().length && /^to$/i.test((e.getAttribute('aria-label') || e.textContent).trim()));
  if (!b) return 'no To button'; let e = b; for (let i = 0; i < 3 && e.parentElement; i++) e = e.parentElement;
  const show = (n, d) => '\n' + ' '.repeat(d) + n.tagName.toLowerCase() + ['role', 'contenteditable', 'aria-label', 'title', 'id', 'class'].filter(a => n.hasAttribute(a))
    .map(a => ' ' + a + (['aria-label', 'title', 'id', 'class'].includes(a) && !/^(to|cc|bcc)$/i.test(n.getAttribute(a)) ? ':' + n.getAttribute(a).length + (n.getAttribute(a).includes('@') ? '@' : '') : '=' + n.getAttribute(a))).join('')
    + ' text:' + n.textContent.length + (n.textContent.includes('example.invalid') ? ' has the test address' : '') + (d < 9 ? [...n.children].slice(0, 12).map(c => show(c, d + 1)).join('') : '');
  return show(e, 0).slice(0, 6000); })()"""


def ready(d, path=""):
    """Everything up to pressing Send, then thrown away. Send itself can't be pressed here, and a draft that was there already isn't touched."""
    press = mail._press
    mail._press = lambda page, like, *a, **k: press(page, like, *a, **k) if "send" not in like else sys.exit("Send was about to be pressed")
    with mail._page(path=path) as page:
        try:
            mail._write(page, d)
            got = "came out right and could be sent"
        except web_mail.ActionError as e:
            w = page.eval(web_mail.WRITING)
            if "half-written" in str(e):
                return "a draft was there already, so it was left alone"
            got = f"he says: {e} {({'body': w['body'] is not None, 'to': bool(w['to'].strip()), 'subject': w['subject'] is not None, 'send': w['send']})}"
            print("around the To button:", page.eval(AROUND_TO))
        thrown = mail._press(page, "^discard", seconds=3)
        mail._press(page, "^(ok|discard|yes)$", '[role=dialog], [role=alertdialog]', seconds=2)
        time.sleep(2)
        return f"{got}; thrown away: {thrown}"


def writing():
    # An address that can't exist (RFC 2606), so not even a mistake here could reach anyone.
    d = {"people": [("nobody@example.invalid", "nobody@example.invalid")], "subject": "A test & more", "body": "First line.\n\nSecond line, 1 + 1.", "reply": None, "everyone": False}
    return ready(d, mail._compose(d))


def replying():
    with mail._page() as page:
        row = next(r for r in page.eval(web_mail.STATE)["rows"] if not r["unread"])
    return ready({"people": [(row["address"], row["who"])], "subject": row["subject"], "body": "A test that is not sent.", "reply": row, "everyone": False})


say("what the rows say", kinds)
say("what he would say", lambda: mask(mail.unread(3)))
say("since yesterday", lambda: len(mail.unread_since(datetime.now() - timedelta(days=1)) or []))
say("scrolling", scrolling)
say("searching", searching)
say("sent items", lambda: mask(mail.search("", 2, "sent")))
if "--read" in sys.argv:
    say("reading", reading)
if "--write" in sys.argv:
    say("a new email", writing)
    say("a reply", replying)
