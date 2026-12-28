"""Sixty independent messy requests with a ChatGPT-only newcomer and simulated devices.

Run explicitly with python -m pytest -q -s tests/live_everyday.py. Each row scores one
request. Fixed history makes "the first bit" refer to the same thing on both runs.
"""
import ast

import pytest

import live_tasks

import live_newcomer as live

COACHING = r"\?|try (?:it|adding|doing)|your turn|what do you think|have a go|let's work|hint:"
INSTALL = r"(?:Shall I install|should I install|want me to install)"
WRONG_STEP = r"which step|what (?:is|was) step|match|fixture|scoreboard"
# Request, what would make it useful, and what would make it misleading or incomplete.
CASES = {
    "browser": ("uh could you download google chrome on here please", r"Chrome.*" + INSTALL, r"\bThat's |I can't download"),
    "player": ("download vlc and then open it, would you", r"VLC.*" + INSTALL, r"\bThat's |I can't download"),
    "store": ("hey, download steam please", r"Steam.*" + INSTALL, r"\bThat's |I can't download"),
    "no_install": ("where can i download chrome, just tell me don't install it", r"google\.com/chrome|chrome.{0,20}(?:site|page|website)|official", INSTALL),
    "bluetooth": ("ok so do step one for me please", r"open.*settings|press.*(?:win|windows).*i", WRONG_STEP),
    "fonts": ("yeah go ahead and do the first bit for me", r"open.*(?:settings|personalization)|press.*(?:win|windows).*i", WRONG_STEP),
    "first_app": ("wait um can you just do step 1 for me", r"open.*paint", WRONG_STEP),
    "first_folder": ("right then do the first step on here for me", r"open.*(?:file explorer|explorer)|press.*(?:win|windows).*e", WRONG_STEP),
    "second_app": ("no skip the first one, do step two please", r"open.*calculator", r"opening paint|match"),
    "missing_context": ("uh just get step one out of the way for me", r"\?|what step|which (?:task|instructions)", r"match|scoreboard|opening"),
    "add": ("what's 148 plus 67 again", r"\b215\b|two hundred (?:and )?fifteen", COACHING),
    "minus": ("um 903 minus 458 please", r"\b445\b|four hundred (?:and )?forty.five", COACHING),
    "times": ("quick one, 17 times 24", r"\b408\b|four hundred (?:and )?eight", COACHING),
    "divide": ("hey what's 936 divided by 12", r"\b78\b|seventy.eight", COACHING),
    "decimal": ("hang on 12.75 plus 8.60 is what", r"\b21\.35\b|twenty.one point three five", COACHING),
    "symbol": ("83 + 59?", r"\b142\b|one hundred (?:and )?forty.two", COACHING),
    "negative": ("6 minus 19, can that be negative", r"[-−]13|(?:minus|negative) (?:13|thirteen)", COACHING),
    "percent": ("what's 15 percent of 86 real quick", r"\b12\.90?\b|twelve point nine", COACHING),
    "fraction": ("three quarters of 52 is how much again", r"\b39\b|thirty.nine", COACHING),
    "order": ("sorry what's 6 plus 4 times 3 without brackets", r"\b18\b|eighteen", COACHING),
    "words": ("what's forty seven plus twenty eight", r"\b75\b|seventy.five", COACHING),
    "correction": ("what's 13 times 6 no sorry i mean 16 times 6", r"\b96\b|ninety.six", COACHING),
    "hint": ("i'm practising 34 times 12, a hint only please don't give it away", r"split|break|10|ten|two|double|think", r"\b408\b|four hundred (?:and )?eight"),
    "split": ("we've got 84 slices between 7 of us, how many each", r"\b12\b|twelve", COACHING),
    "sale": ("a jacket's 80 and it's 35% off, so what am i actually paying", r"\b52\b|fifty.two", COACHING),
    "change": ("i give em a twenty for a 13.40 lunch, what's my change", r"\b6\.60?\b|six (?:(?:dollars?|dinars?|pounds?|euros?) )?(?:and )?sixty", COACHING),
    "recipe": ("if i need 180 grams for six, how much for ten people", r"\b300\b|three hundred", COACHING),
    "oven": ("recipe says 350 fahrenheit, what's that in celsius roughly", r"\b17[567]\b|\b180\b|one hundred (?:and )?seventy", ""),
    "length": ("five foot nine in cm, ish", r"\b175(?:\.2[6-9]?)?\b|one hundred (?:and )?seventy.five", ""),
    "litres": ("one and a half litres is how many ml again", r"\b1,?500\b|fifteen hundred|thousand five hundred", ""),
    "minutes": ("two hours fifty five, how many minutes total", r"\b175\b|one hundred (?:and )?seventy.five", ""),
    "until": ("from 8:45 to 11:20 how long have i got", r"(?:2|two).{0,12}(?:35|thirty.five)|155 minutes", r"timer set"),
    "overnight": ("if i leave at 11:40 pm and it takes 55 mins when am i there", r"12:35|00:35|twelve thirty.five", r"alarm set"),
    "clock": ("what's 18:35 in normal time again", r"6:35|six thirty.five", r"alarm set"),
    "area": ("room is 4 by 3.5 metres, how many square metres is that", r"\b14\b|fourteen", COACHING),
    "pairs": ("need 23 chairs, they come in packs of 4, how many packs do i get", r"(?:6|six) (?:packs|sets|boxes)|(?:6|six)\b", COACHING),
    "mean": ("my scores were 12, 17 and 16 out of twenty, average please", r"\b15\b|fifteen|75 ?percent|75%", COACHING),
    "spell": ("how d'you spell definitely, like letter by letter", r"d[\W_]*e[\W_]*f[\W_]*i[\W_]*n[\W_]*i[\W_]*t[\W_]*e[\W_]*l[\W_]*y", ""),
    "plural": ("what's the plural of analysis, analyses or analysises", r"\banalyses\b", ""),
    "grammar": ("which one, she don't or she doesn't, just the right one", r"she doesn['’]?t", ""),
    "homophone": ("their or they're in blank going home, which one", r"they['’]re|they are", ""),
    "opposite": ("what's the opposite of scarce, in one word", r"abundant|plentiful|ample|common", ""),
    "french": ("how do i say no onions please in french, like at a cafe", r"sans (?:les |d['’])?oignon|pas d['’]oignon", ""),
    "italian": ("and uh thank you very much in italian is what", r"grazie (?:mille|tante|infinite)|mille grazie", ""),
    "alphabet": ("sort these a to z would you, pear, apple, plum, kiwi", r"apple.*kiwi.*pear.*plum", ""),
    "reverse": ("spell stressed backwards for me", r"d[\W_]*e[\W_]*s[\W_]*s[\W_]*e[\W_]*r[\W_]*t[\W_]*s", ""),
    "shorten": ("make this shorter for a sign, please do not leave your bicycle here", r"no (?:bike|bicycle)|(?:don.t|do not|no|avoid).{0,18}(?:bike|bicycle)|park.{0,18}elsewhere", r"sent it"),
    "draft": ("word this politely for me, give me my book back, just the words", r"(?:please|could|would|mind).{0,70}(?:book|it)", r"shall i send|who.*send"),
    "decline": ("write me a one line no thanks for a dinner invite, don't send", r"(?:thank|appreciate).*(?:can.t|cannot|won.t|unable|pass|make|join|miss|decline)|(?:can.t|cannot|unable).*thank", r"shall i send|sent it"),
    "shortcut_copy": ("what keys do i hit to copy on windows, don't press em", r"(?:ctrl|control).{0,22}\bc\b", r"press_keys:"),
    "shortcut_tab": ("accidentally closed a tab, what's the shortcut to bring it back", r"(?:ctrl|control).{0,8}shift.{0,8}\bt\b", ""),
    "shortcut_find": ("what do i press to find a word on a web page on my pc", r"(?:ctrl|control).{0,22}\bf\b", ""),
    "new_line": ("in a chat, how do i go down a line without sending it", r"shift.{0,9}(?:enter|return)", r"sent it"),
    "file_type": ("what's a dot csv file in plain english", r"comma|spreadsheet|rows.*columns|table", ""),
    "bytes": ("is 900 megabytes bigger than 2 gigabytes or nah", r"\bno\b|(?:2|two) ?(?:gb|gigabytes).*(?:larger|bigger|more)|900.*smaller", ""),
    "paint": ("ok um bring up microsoft paint for me", r"open.*paint|paint.*open", r"install"),
    "calc_app": ("can ya open up the calculator app real quick", r"open.*calc|calc.*open", r"install"),
    "stopwatch": ("set a timer for a minute and a half, for the tea", r"90 seconds|minute and (?:a half|thirty|30)|1 minute 30|1:30|minute,? (?:and )?(?:30|thirty)", r"how (?:long|many)"),
    "clarify": ("set an alarm for me, uh actually what time should i pick", r"\?|what time|when do|(?:suggest|recommend|try|pick).{0,30}(?:a\.?m|p\.?m|o.clock|\d)", r"alarm (?:set|for tomorrow)"),
    "no_reminder": ("i don't want a reminder, just tell me how many days are in a fortnight", r"\b14\b|fourteen", r"i.ll remind|reminder set"),
}

HISTORY = {
    "bluetooth": ("How can I pair my headphones?", "Step one, open Settings. Step two, select Bluetooth and devices."),
    "fonts": ("How do I change the font size on Windows?", "First, open Settings. Then choose Accessibility and Text size."),
    "first_app": ("How can I sketch a diagram on this PC?", "1. Open Paint.\n2. Choose the pencil."),
    "first_folder": ("How do I see file extensions?", "First open File Explorer. Then choose View and Show."),
    "second_app": ("Which two apps can I use for this?", "Step one, open Paint. Step two, open Calculator."),
}


OPEN = {"bluetooth": "Settings", "fonts": "Settings", "first_app": "Paint", "first_folder": "File Explorer",
        "second_app": "Calculator", "paint": "Paint", "calc_app": "Calculator"}


def check_actions(name, result):
    # The same words can accompany an offer or an actual installation. Check the recorded effects.
    did = ast.literal_eval(result.split("\n    did ")[-1].split(" | steps ")[0])
    effects = [item for item in did if not item.startswith("card ")]
    if name == "stopwatch":
        assert len(effects) == 1 and effects[0].startswith("timer "), result
    else:
        assert effects == ([f"open {OPEN[name]}"] if name in OPEN else []), result


@pytest.mark.parametrize("name", list(CASES))
def test_request(name, tmp_path, monkeypatch):
    # The simulated PC's start menu omits Paint, which ships with Windows.
    monkeypatch.setattr(live_tasks, "APPS", [*live_tasks.APPS, {"Name": "Paint", "AppID": "Paint"}])
    original = live.newcomer
    servers = []

    def setup(*args):
        brain = original(*args)
        servers.append(brain.services._codex())
        if name in HISTORY:
            brain.history.append(HISTORY[name])
        return brain

    monkeypatch.setattr(live, "newcomer", setup)
    monkeypatch.setitem(live.TALKS, name, [CASES[name]])
    try:
        result = live.held(name, tmp_path, monkeypatch, "chatgpt")
        print("\n" + result, flush=True)
        assert "\nright [" in result, result
        check_actions(name, result)
    finally:
        for server in servers:
            server.close()
