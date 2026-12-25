"""Real files from real models, to be looked at: python tests/live_making.py FOLDER [name ...] [--change] [--chatgpt]

Everything in it is made up. Each job is one below by name; none = all of them. --change also asks for a change to some of them. The files land in FOLDER/made, with what he would say in FOLDER/said.txt.
It uses the plans that are signed in on this computer, a few long requests a job."""
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.config import load_config
from jarvis.maker import make_maker
from jarvis.making import document
from jarvis.making.write import Writer

SHOPS = ("Northwind Paper", "Blue Harbour Café", "Example Cabs", "Oak & Sons Hardware", "Lumen Electric", "Green Basket", "Pixel Print")
THINGS = {"Northwind Paper": ("Copy paper, box", "Envelopes, 100", "Ink, black"), "Blue Harbour Café": ("Team lunch", "Coffee and cake"), "Example Cabs": ("Airport ride", "City ride"),
          "Oak & Sons Hardware": ("Shelf brackets", "Paint, white 5 l", "Screws, box"), "Lumen Electric": ("Electricity, month",), "Green Basket": ("Fruit box", "Milk, 6"), "Pixel Print": ("Leaflets, 200", "Poster, A2")}


def invoices(folder: Path, many: int = 14) -> list[Path]:
    """Invoices laid out in different ways, one of which doesn't add up and one with no date."""
    r, out = random.Random(4), []
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(many):
        shop = SHOPS[n % len(SHOPS)]
        lines = [(t, r.randint(1, 4), r.choice((4.5, 12, 18.25, 37, 60))) for t in THINGS[shop][:r.randint(1, 3)]]
        net = sum(q * p for _, q, p in lines)
        tax, total = round(net * 0.16, 2), round(net * 1.16, 2) + (10 if n == 5 else 0)
        when = f"{r.randint(1, 28)} {('September', 'October', 'November')[n % 3]} 2026"
        if n % 2:
            to = folder / f"scan_{n:03}.txt"
            to.write_text(f"{shop.upper()}\nInvoice no. {2000 + n * 7}\n" + ("" if n == 9 else f"Date: {when}\n") + "".join(f"{q} x {t} @ {p:.2f} = {q * p:.2f}\n" for t, q, p in lines) +
                          f"Net {net:.2f} JOD\nTax 16% {tax:.2f}\nTOTAL DUE {total:.2f} JOD\nPaid by card\n", encoding="utf-8")
        else:
            to = folder / f"Invoice {2000 + n * 7}.docx"
            body = f"**{shop}**\n\nInvoice {2000 + n * 7}, {when}\n\n| Item | Quantity | Price | Sum |\n|---|---|---|---|\n" + "".join(f"| {t} | {q} | {p:.2f} | {q * p:.2f} |\n" for t, q, p in lines) + \
                f"\nSubtotal {net:.2f} JOD, tax {tax:.2f} JOD.\n\n**Total {total:.2f} JOD**, to be paid within 30 days."
            document.build({"title": "Invoice", "subtitle": shop, "short": "", "body": body}, to)
        out.append(to)
    return out


NOTES = """# Enzymes
- Enzymes are biological catalysts: they lower the activation energy and aren't used up.
- Made of protein (mostly). Active site has a shape complementary to the substrate.
- Lock and key vs induced fit: in induced fit the active site changes shape slightly as the substrate binds.

## What changes the rate
- Temperature: rate goes up to the optimum (about 37 C in people) then falls quickly as the enzyme denatures.
- pH: each has an optimum. Pepsin about 2, trypsin about 8.
- Substrate concentration: rises, then levels off, when all active sites are busy.

Results from our practical, catalase and hydrogen peroxide, oxygen in 1 minute:
10 C 6 cm3, 20 C 11 cm3, 30 C 18 cm3, 40 C 22 cm3, 50 C 9 cm3, 60 C 1 cm3

## Inhibitors
- Competitive: looks like the substrate, sits in the active site. More substrate overcomes it.
- Non-competitive: binds elsewhere (allosteric site), changes the shape. More substrate doesn't help.
Example: statins are competitive inhibitors of HMG-CoA reductase
"""


def receipts(folder: Path, many: int = 6) -> list[Path]:
    """Photos of till receipts, a little crooked, one of them badly faded."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    r, out, font = random.Random(7), [], ImageFont.load_default(26)
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(many):
        shop = SHOPS[(n * 2) % len(SHOPS)]
        lines = [(t, r.randint(1, 3), r.choice((2.75, 6.5, 11, 24))) for t in THINGS[shop][:2]]
        paper, faint = Image.new("RGB", (620, 760), "#f4f1ea"), "#d9d4ca" if n == 4 else "#33302c"
        d = ImageDraw.Draw(paper)
        text = [shop.upper(), f"{r.randint(1, 28):02}/{9 + n % 3:02}/2026  {r.randint(9, 20)}:{r.randint(10, 59)}", "", *(f"{q} x {t[:18]:<18} {q * p:>7.2f}" for t, q, p in lines), "", f"TOTAL JOD {sum(q * p for _, q, p in lines):.2f}", "CASH" if n % 2 else "CARD ****1234", "THANK YOU"]
        for i, line in enumerate(text):
            d.text((50, 50 + i * 46), line, font=font, fill=faint)
        table = Image.new("RGB", (900, 1050), "#6b4a34")
        turned = paper.rotate(r.uniform(-7, 7), expand=True, fillcolor="#6b4a34", resample=Image.Resampling.BICUBIC)
        table.paste(turned, (110, 110))
        out.append(folder / f"IMG_{4100 + n}.jpg")
        table.filter(ImageFilter.GaussianBlur(0.8)).save(out[-1], quality=80)
    return out


def _pdf_form(to: Path) -> Path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_making import a_pdf_form

    return a_pdf_form(to)


def cvs(folder: Path) -> list[Path]:
    people = {
        "Dana Haddad": "Barista at Corner Beans 2023 to now. Opens the shop at 6 three days a week. Trained two new staff. Speaks Arabic and English. Food hygiene certificate, valid to 2028.",
        "Omar Nasser": "Student, first year. Helped in his uncle's bakery every summer since 2022, mostly on the ovens. Free at weekends only. Speaks Arabic.",
        "Lina Aziz": "Shop manager at Example Sweets 2018 to 2025: ran the till and the rota for eight people, and cut waste by a fifth. Food hygiene certificate ran out in 2024. Speaks Arabic, English and French.",
        "Sam Carter": "Two years as a delivery driver. Looking for a change. No work with food yet. Speaks English, learning Arabic."}
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, text in people.items():
        out.append(folder / f"CV {name}.txt")
        out[-1].write_text(f"{name}\n079 123 4567\n\n{text}\n", encoding="utf-8")
    return out


def form(to: Path) -> Path:
    from docx import Document

    d = Document()
    d.add_heading("Volunteer application", 0)
    d.add_paragraph("Please fill in every part and return it by 30 January 2027.")
    d.add_paragraph("First name: ______________   Last name: ______________   Date of birth (YYYY/MM/DD): ____________")
    d.add_paragraph("Phone: ........................")
    d.add_paragraph("Email:")
    for heads, rows in ((("", ""), ("Address", "Emergency contact and their phone", "Languages you speak")), (("Where you worked", "From and to", "What you did"), ("", ""))):
        t = d.add_table(rows=0, cols=len(heads), style="Table Grid")
        for row in ([heads] if heads[0] else []) + [(r, *[""] * (len(heads) - 1)) for r in rows]:
            for c, x in zip(t.add_row().cells, row):
                c.text = x
        d.add_paragraph("")
    d.add_paragraph("Which days can you come?  ☐ Saturday  ☐ Sunday  ☐ Weekday evenings")
    d.add_paragraph("Do you have a food hygiene certificate that is still valid?  ☐ Yes  ☐ No")
    d.add_paragraph("Why do you want to volunteer with us, and what would you bring?")
    for _ in range(5):
        d.add_paragraph("_" * 70)
    d.add_paragraph("☐ I agree to the charity's code of conduct.")
    d.add_paragraph("Signature: ____________________  Date: ____________")
    d.add_paragraph("For office use only: ____________")
    d.save(str(to))
    return to


def _meeting(to: Path) -> Path:
    to.write_text("""Dana: ok so are we all here. Omar's late, never mind, he's just joined.
Omar: sorry, the bus.
Dana: right. The stall for the spring fair. Lina, did we get the pitch?
Lina: yes, number 14, by the gate. They want the 60 paid by the tenth of January or it goes to someone else.
Dana: can you pay it?
Lina: I can but not before the fifth, I'm away.
Dana: fine, so by the eighth. Sam, tables?
Sam: my cousin has two. I'd have to ask about the third one. I'll know by Sunday.
Omar: do we need three? Last year we had two and it was fine.
Dana: last year we didn't do the cakes. Let's say three, and if Sam can't then we do two and put the cakes at the front.
Omar: I can do the poster. Not good at the words though.
Lina: I'll write the words, you draw. When does it go to the printer?
Dana: twentieth of January at the very latest.
Sam: what about the raffle? We said we'd decide.
Dana: we did say that. I don't want to do it without a licence and nobody's found out if we need one.
Lina: leave it then?
Dana: leave it till next time. Omar, can you find out about the licence?
Omar: yep.
Dana: next one is the fourteenth of January, same time, at Lina's. Anything else? No? Good.
""", encoding="utf-8")
    return to


def jobs(folder: Path) -> dict:
    notes = folder / "Enzymes.md"
    notes.write_text(NOTES, encoding="utf-8")
    return {
        "compare": ("Compare the three best e-readers I could buy for under 150 dollars and tell me which one to get. Write it up as a document", "document", []),
        "talk": ("Make me slides about how Petra got its water, for a ten minute talk to my history class", "slides", []),
        "invoices": ("Go through these invoices and put them in a spreadsheet: who I paid, when, what for and how much, and what I spent with each of them", "sheet", invoices(folder / "invoices")),
        "budget": ("Make me a spreadsheet to plan a five day trip to Rome for four people with 3000 dinars", "sheet", []),
        "enzymes": ("Turn these notes into slides for revision", "slides", [notes]),
        "guide": ("Turn these notes into a two page revision guide with practice questions and answers", "document", [notes]),
        "hire": ("Read through these CVs and tell me who to hire for mornings in my bakery, six to noon, Sunday to Thursday, serving customers", "", cvs(folder / "cvs")),
        "form": ("Fill in this form with my CV. I was born on 4 May 1996 and I can come on Saturdays. I like that they cook for people who live alone", "form", [form(folder / "Volunteer form.docx"), cvs(folder / "cvs")[2]]),
        "pdf": ("Fill in this form. My name is Lina Aziz, postcode 11118, pick it up at the desk, and yes to the newsletter. I'm 30", "form", [_pdf_form(folder / "Library card.pdf")]),
        "letter": ("Write a letter to my landlord asking for the broken heater to be fixed. It has been two weeks and I told them twice by phone", "document", []),
        "tracker": ("Make me a spreadsheet to track my running, with distance, time and pace, and a chart", "sheet", []),
        "photos": ("Go through these photos of receipts and give me a spreadsheet of what I spent, by shop", "sheet", receipts(folder / "photos")),
        "meeting": ("Turn this into minutes with who has to do what by when", "document", [_meeting(folder / "Recording.txt")]),
        "arabic": ("اعمل لي عرضاً من ست شرائح عن فوائد النوم للطلاب", "slides", []),
    }


CHANGES = {  # what they might say next, about the file just made
    "enzymes": "Add a slide that explains how to remember the two kinds of inhibitor, and make the one about pH simpler",
    "letter": "Make it shorter and a bit firmer",
    "tracker": "Add a column for how I felt, from 1 to 5",
    "hire": "Leave out the names of the ones who didn't get it",
}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    folder = Path(args[0]).absolute()
    folder.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    from jarvis.claude_backend import ClaudeCode
    from jarvis.codex_server import CodexServer
    from jarvis.pictures import make_pictures
    from jarvis.services import Services

    work = folder / "workspace"
    work.mkdir(exist_ok=True)
    chat = CodexServer(workdir=work, command=cfg.codex.get("command", "codex"), timeout=300)
    services = Services(cfg, lambda: chat, None if "--chatgpt" in sys.argv else ClaudeCode(workdir=work, command=cfg.claude.get("command", "claude"), timeout=300))
    maker = make_maker(cfg, services, pictures=make_pictures(cfg, services))
    writer: Writer = maker.writer
    writer.folder, writer.user = folder / "made", "Alex Example"
    asked = {"n": 0, "letters": 0}
    ask = writer.ask_

    def counted(prompt, **kw):
        asked["n"] += 1
        asked["letters"] += len(prompt)
        began = time.time()
        got = ask(prompt, **kw)
        with open(folder / "raw.txt", "a", encoding="utf-8") as f:
            f.write(f"\n======== {time.time() - began:.0f} s\n{prompt[-6000:]}\n-------- answer\n{got}\n")
        return got
    writer.ask_ = counted
    for name, (request, kind, files) in jobs(folder).items():
        if args[1:] and name not in args[1:]:
            continue
        asked.update(n=0, letters=0)
        began = time.time()
        try:
            got = writer.make(request, kind, files, on_progress=lambda what: print(f"  {time.time() - began:5.0f} s  {what}", flush=True))
            (folder / f"{name}.json").write_text(json.dumps(got["made"], ensure_ascii=False), encoding="utf-8")
            said = f"{got['files'][0]}\n  say: {got['say']}\n  missing: " + "\n           ".join(got["missing"] or ["nothing"])
            if "--change" in sys.argv and name in CHANGES:
                got = writer.change(CHANGES[name], got["made"])
                said += f"\n  then: {CHANGES[name]}\n  {got['files'][0]}\n  say: {got['say']}\n  missing: " + "\n           ".join(got["missing"] or ["nothing"])
        except Exception as e:
            said = f"FAILED {e.__class__.__name__}: {e}"
        line = f"== {name}, {time.time() - began:.0f} s, {asked['n']} requests, {asked['letters'] // 4000}k in: {request}\n  {said}\n"
        print(line, flush=True)
        with open(folder / "said.txt", "a", encoding="utf-8") as f:
            f.write(line)
    print("ALL DONE")
    services.close()


if __name__ == "__main__":
    main()
