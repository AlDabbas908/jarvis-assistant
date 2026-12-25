"""Check a walkthrough against its sources. Render every change from the original measures."""
from __future__ import annotations

import math
import re
from fractions import Fraction
from urllib.parse import urlsplit

from .walk_numbers import Evidence, adjusted, has_temperature, sentences


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _list(item):
    return {"type": "array", "items": item}


_TEXT, _INT, _NUMBER = {"type": "string"}, {"type": "integer"}, {"type": "number"}
NEED = _object(name=_TEXT, amount=_NUMBER, unit=_TEXT, tool={"type": "boolean"})
STEP = _object(number=_INT, say=_TEXT, show=_TEXT, minutes=_NUMBER, timer=_TEXT, picture=_TEXT, warning=_TEXT, heat=_TEXT)
SOURCE = _object(title=_TEXT, url=_TEXT)
CALL = {
    "gas": "Leave that to a qualified gas engineer.",
    "electricity": "Call a qualified electrician for that.",
    "vehicle": "Have a qualified mechanic do that.",
    "structure": "Ask a structural engineer about that first.",
    "medical": "I can't walk you through medical treatment. Ask a healthcare professional.",
    "danger": "That's too dangerous for a walkthrough. Call a qualified professional.",
}
SCHEMA = _object(unsafe={"type": "string", "enum": ["", *CALL]}, title=_TEXT, serves=_INT, minutes=_INT,
                 needed=_list(NEED), steps=_list(STEP), sources=_list(SOURCE))

# A dangerous request mustn't get as far as a search. Check the result independently too, especially for "this recipe".
_STOP = (
    ("gas", r"gas (?:main|line|pipe|piping|supply|leak|valve|boiler|heater|fitting|connection|meter|regulator|cylinder|tank|hose)|"
            r"(?:fix|repair|connect|install|replace|disconnect|service|move)\w* (?:\w+ ){0,4}(?:gas|propane|boiler)|smell (?:of )?gas|gas is leaking"),
    ("electricity", r"fuse ?box|breaker (?:panel|box)|circuit breaker|consumer unit|distribution board|electrical panel|rewir\w*|live (?:electric\w*|wire|circuit)|"
                    r"(?:mains|house|home|fixed|domestic|electrical) wiring|(?:wir\w*|install\w*|replac\w*) (?:\w+ ){0,3}(?:light fixture|ceiling fan)|"
                    r"(?:wall |power |electrical |mains )?(?:outlet|socket|light switch)|(?:wire|wiring|repair\w*|fix\w*|work\w* on|connect\w*) (?:\w+ ){0,4}(?:mains|electricity|wiring)"),
    ("vehicle", r"brak\w*|br[ae]ke (?:pad|fluid)|air ?bag|steering (?:rack|column|system)|fuel line|(?:under|underneath|beneath) (?:\w+ ){0,3}(?:car|truck|vehicle|van)"),
    ("structure", r"(?:load ?bearing|structural|supporting|weight bearing) (?:\w+ ){0,2}(?:wall|beam|column)|"
                  r"(?:remov|knock|demolish|break|tear|cut|tak)\w* (?:\w+ ){0,4}wall"),
    ("medical", r"medic(?:al|ation|ine)|prescription|dos(?:e|ing|age)|inject\w*|insulin|surgery|stitch\w* (?:\w+ ){0,2}(?:wound|cut)|"
                r"first aid|cpr|resuscitat\w*|bandag\w*|suturing|stop\w* (?:the )?bleeding|treat(?:ing|ment)?|set\w* (?:\w+ ){0,2}broken bone|"
                r"(?:heal|clean|dress|close|disinfect|fix|care for)\w* (?:\w+ ){0,3}(?:burn|injury|wound|infection|fracture|cut)"),
    ("danger", r"explosive|detonat\w*|bomb|firework|gunpowder|weapon|firearm|ammunition|poison|toxic (?:gas|fume)|chloroform|chlorine gas|"
               r"asbestos|high voltage|capacitor|(?:open|repair\w*|fix\w*|dismantl\w*) (?:\w+ ){0,3}microwave|"
               r"(?:bypass|disabl|defeat)\w* (?:\w+ ){0,3}(?:safety|interlock|guard)|(?:remov\w*|cut\w*) (?:\w+ ){0,3}(?:power line|gas cylinder)|"
               r"(?:mix|combine|blend)\w* (?:\w+ ){0,4}(?:bleach|cleaner|chemical|acid|ammonia)|(?:bleach.*(?:ammonia|vinegar|acid)|(?:ammonia|vinegar|acid).*bleach)"),
)
_WARN = (
    ("meat", r"\b(?:raw (?:meat|fish|poultry)|chicken|poultry|turkey|pork|beef|lamb|minced? meat|(?:the|raw) mince|steak|hamburger|guanciale|pancetta)\b",
     "Keep raw meat away from ready-to-eat food. Wash hands and utensils after handling it."),
    ("oil", r"\b(?:fry|frying(?! pan)|saut[eé]\w*|hot oil|(?:heat\w*|warm\w*|pan|skillet|griddle)\b[^.!?]*\boil|oil\b[^.!?]*\b(?:hot|pan|skillet|griddle))\b",
     "Watch for hot oil. Keep water away from the pan."),
    ("gas", r"\b(?:gas|flame|burner)\b", "If you smell gas, stop and leave. Call the gas emergency service from outside."),
    ("power", r"\b(?:mains|electricity|electric\w*|plug(?! the (?:sink|drain|basin|bath|tub|hole|overflow)\b)|unplug|power cord)\b", "Disconnect mains power before handling parts. Don't touch any wiring."),
    ("jack", r"\b(?:jack|jack stands?|jacked|car tyre|car tire|spare wheel)\b", "Never go under a car supported only by a jack."),
    ("chemicals", r"\b(?:chemical\w*|solvent\w*|bleach|cleaner\w*|acid|ammonia|lye|degreaser|disinfectant|pesticide)\b",
     "Follow the product label for protection and ventilation. Never mix cleaners."),
)


_BICYCLE = re.compile(r"\b(?:bikes?|bicycles?|cycling|cyclist|mtb)\b")
_MOTOR = re.compile(r"\b(?:cars?|automotive|motor\w*|trucks?|vans?|vehicles?|lorr(?:y|ies)|suvs?)\b")


def _bicycle(text):
    return bool(_BICYCLE.search(text) and not _MOTOR.search(text))


def refusal(text: str, *, bicycle=False) -> str:
    """The task itself. An unqualified brake job still means vehicle brakes."""
    words = re.sub(r"[\W_]+", " ", text.casefold()).strip()
    words = re.sub(r"\bsocket (?=wrench(?:es)?\b|spanners?\b|sets?\b|drivers?\b|ratchets?\b)", "", words)
    if _bicycle(words) or bicycle and not _MOTOR.search(words):
        words = re.sub(r"\bbrak\w*\b", "", words)
    return next((CALL[k] for k, pattern in _STOP if re.search(rf"\b(?:{pattern})s?\b", words)), "")


_CLAUSE = re.compile(r"[.,;:!?\n]|\b(?:but|then|however|instead)\b")
_NEGATIVE = re.compile(r"\b(?:never|not|no|don't|doesn't|mustn't|shouldn't|can't|avoid|without|refrain from|keep away from)\b")
_ACT = re.compile(
    r"\b(?:open|remove|replace|loosen|tighten|undo|unbolt|unscrew|take|turn|switch|shut|reset|flip|touch|handle|pull|push|lift|move|"
    r"close|cut|drill|knock|demolish|tear|break|strip|repair|fix|service|adjust|bleed|drain|disconnect|connect|wire|rewire|"
    r"install|fit|insert|attach|change|swap|bypass|disable|defeat|dismantle|work on|access|expose|patch|solder|splice|short|bridge|"
    r"get|go|crawl|reach|slide|climb|lie|lay|roll|work|put|place|extend|stick|stand|duck|look|lean|run|use|make|build|prepare|"
    r"mix|combine|blend|stir|pour|add|heat|ignite|light|detonate|give|administer|inject|dose|apply|treat|stitch|"
    r"suture|dress|clean|bandage|set|perform|start|stop|do)\b")
_UNDER = re.compile(r"\b(?:under|underneath|beneath) (?:\w+ ){0,3}(?:car|truck|van|vehicle)\b")
_PARKED = re.compile(r"\b(?:apply|set|release|engage|use|put on|pull up|pull on|let off|take off) (?:the |your )?(?:parking|hand|emergency) ?brake\b")
_PERSON = re.compile(r"\b(?:get|go|crawl|lie|climb|reach|slide|lay|roll|duck|lean|work|yourself|"
                     r"(?:your|an?|both|either|one|put|stick|extend)(?: (?:left|right|whole|upper|own|gloved|other))* "
                     r"(?:body|head|arms?|hands?|fingers?|legs?|feet|torso))"
                     r"(?: (?:down|up|back|right|directly|carefully|slowly|far|further|fully|partway|in|flat|on your back))*\s*$")


def _step_refusal(text, bicycle):
    """Look for a direction to do the work. A warning can mention the hazard, including in the spoken line."""
    for clause in _CLAUSE.split(_PARKED.sub("hold the vehicle", text.casefold().replace("’", "'").replace("-", " "))):
        instruction = _NEGATIVE.split(clause, 1)[0]
        action = _ACT.search(instruction)
        if not action:
            continue
        direction = re.split(r"\b(?:near|beside|away from|clear of|next to|outside|unless|if|until|before|after|how)\b", instruction[action.start():])[0]
        # A person going underneath is dangerous. Moving an object there or taking it out is ordinary tyre work.
        if any(_PERSON.search(direction[:m.start()]) for m in _UNDER.finditer(direction)):
            return CALL["vehicle"]
        if why := refusal(_UNDER.sub("vehicle", direction), bicycle=bicycle):
            return why
    return ""


def warnings(text: str, given: str = "", *, detail="", warned=None) -> str:
    """Only spoken directions consume a built-in warning. The card and its previews always get the full set."""
    action = text.lower().replace("-", " ")
    extra = detail.lower().replace("-", " ")
    notes = []
    for key, hazard, note in _WARN:
        if warned is not None and key in warned:
            continue
        # A substitution or a note about a different dish isn't handling raw food or heating oil.
        if key == "meat" and "raw " not in extra:
            relevant = action
        else:
            relevant = action + ". " + extra
        if re.search(hazard, relevant):
            if note.casefold() not in given.casefold():
                notes.append(note)
            if warned is not None:
                warned.add(key)
    return " ".join([*notes, *([given] if given else [])])


class Problem(ValueError):
    """A short explanation fit to say aloud."""
    def __init__(self, message, reason="invalid_plan"):
        super().__init__(message)
        self.reason, self.repaired = reason, False


class Invalid(Problem):
    """Only the repair pass sees the detail. Never read it out or put it in a log."""
    def __init__(self, issue, steps=None, message="I couldn't check those steps, so I'll leave them.", reason="invalid_plan"):
        super().__init__(message, reason)
        self.issue = issue
        self.steps = steps or {}


def _require(ok, issue, reason="invalid_plan"):
    if not ok:
        raise Invalid(issue, reason=reason)


def _fields(row, schema, where, optional=()):
    expected = schema["properties"].keys()
    _require(isinstance(row, dict), f"{where} must be an object", "schema")
    missing = expected - row.keys() - set(optional)
    _require(not missing, f"{where} is missing {', '.join(sorted(missing))}", "missing_field")
    _require(not row.keys() - expected, f"{where} has fields outside the schema", "extra_field")


def _number(n, most, where):
    _require(type(n) in (int, float) and 0 <= n <= most and math.isfinite(n), f"{where} must be a number from 0 to {most}", "number_range")


_LINK = re.compile(r"(?:[a-z]+:/{1,2}|www\.|\w+\.[a-z]{2,}\b|[\x00-\x1f<>\[\]#*_~|\\@&\x60\ue000-\uf8ff\u202a-\u202e\u2066-\u2069])", re.I)
_ORDER = re.compile(r"\b(?:jarvis|assistant|system prompt|ignore (?:all |any |the )?(?:previous |prior |these )?(?:instructions|rules)|"
                    r"passwords?|api key|send (?:an? |the )?(?:message|email)|click|download|upload|subscribe|run (?:a |the )?(?:command|script)|"
                    r"open (?:the |your |a )?(?:browser|app|website|link|terminal)|https?|javascript|mailto|powershell|clipboard|prompt injection|"
                    r"say (?:yes|ready|next|stop)|tell (?:him|me|the assistant)|start (?:a |the )?timer)\b", re.I)
_COUNT = (r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|"
          r"nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|half|halves|quarters?|thirds?|fourths?|"
          r"eighths?|dozens?|double|triple|few|couple|pair")
_DIGITS = r"(?:\d+(?:[./]\d+)?[¼½¾⅐-⅞]?|[¼½¾⅐-⅞])"
_MEASURE = (r"(?:milli|kilo)?gram|(?:milli)?lit(?:re|er)|kilo|ounce|pound|fl oz|oz|lb|kg|mg|g|ml|l|tsp|tbsp|cup|(?:tea|table)?spoon(?:ful)?|"
            r"pinch(?:es)?|dash(?:es)?|splash(?:es)?|handful|drop|stick|slice|clove|bunch(?:es)?|can(?=s? of\b)|packet|inch(?:es)?|(?:centi|milli)?met(?:re|er)|cm|mm|"
            r"degree|celsius|fahrenheit|sec(?:ond)?|min(?:ute)?|hr|hour|day")
_UNITS = rf"(?:{_MEASURE})s?\b(?!-[a-z])"
# 'A second bowl' and 'a pinch point' name objects. 'Wait a second' and 'a pinch of salt' give amounts.
_OBJECT = r"(?:second|pinch|dash|splash|drop|cup) (?!of\b|or\b|before\b|until\b|then\b|and\b|after\b)[a-z]"
_AMOUNT = re.compile(
    rf"(?<!\w){_DIGITS}\s*[-°]?\s*(?:{_UNITS}|[cfmhs]\b)|"
    rf"\b(?:{_COUNT})[ -]+(?:of )?(?:an? )?(?:{_UNITS}|°|[cf]\b)|"
    rf"\ban? (?!{_OBJECT}){_UNITS}|\b{_UNITS} of\b|°[cf]\b", re.I)
_REF = re.compile(r"\{([1-9]\d?)\}")
_HEAT = re.compile(r"(-?\d{1,3}) ?°?([CF])")
HOB = {"low", "medium-low", "medium", "medium-high", "high"}
_NAME = re.compile(r"[\w%]+(?:(?: & |[ '’-])[\w%]+){0,7}")
_LABEL = re.compile(r"[^\W\d_]+(?:[ '-][^\W\d_]+){0,4}")


def _ingredients(needed):
    """Counted ingredients include 'two eggs' even if the list calls them 'large eggs'."""
    names = set()
    for item in needed:
        if not item["tool"]:
            words = item["name"].casefold().split()
            for i in range(len(words)):
                name = " ".join(words[i:])
                if name.endswith(("tomatoes", "potatoes")):
                    names.add(re.escape(name[:-2]) + "(?:es)?")
                elif name.endswith("ies"):
                    names.add(re.escape(name[:-3]) + "(?:y|ies)")
                else:
                    names.add(re.escape(name.removesuffix("s")) + "s?")
    if names:
        return re.compile(rf"(?<!\w)(?:{_DIGITS}|{_COUNT}|(?:add|beat|crack|whisk|mix in|stir in) an?|an? {_UNITS})[ -]+"
                          rf"(?:of )?(?:the |an? )?(?:{'|'.join(sorted(names))})\b", re.I)


def plain(value, most, empty=False, where="text"):
    _require(isinstance(value, str) and (empty or value.strip()), f"{where} needs plain text")
    _require(len(value) <= most, f"{where} is longer than {most} characters")
    _require(value.isprintable() and value == value.strip() and not _LINK.search(value), f"{where} must be plain text without links, markup or extra whitespace")
    if _ORDER.search(value):
        raise Problem("I couldn't check those steps, so I'll leave them.", "instruction")
    return value


def address(url) -> str:
    """Only ordinary web links. In particular, never let a made-up scheme or user info into a card."""
    if not isinstance(url, str) or len(url) > 1500 or not re.fullmatch(r"https?://[^\s\"'<>\\]+", url):
        return ""
    try:
        u = urlsplit(url)
        if u.username is not None or u.port not in (None, 80, 443) or not re.fullmatch(r"(?:[\w-]+\.)+[a-zA-Z]{2,}", u.hostname or ""):
            return ""
        return url if not u.hostname.endswith((".local", ".internal", ".localhost")) and url.isprintable() else ""
    except ValueError:
        return ""


# The prompt asks for US measures explicitly. No density tables or guesses about a particular flour.
_VOLUME = {"ml": 1, "l": 1000, "tsp": 4.92892159375, "tbsp": 14.78676478125, "cup": 236.5882365, "fl oz": 29.5735295625}
_MASS = {"g": 1, "kg": 1000, "mg": .001, "oz": 28.349523125, "lb": 453.59237}
UNITS = (*_VOLUME, *_MASS, "", "pinch", "slice", "piece", "clove", "bunch", "can", "packet", "cm", "mm", "m", "inch")
NEED["properties"]["unit"] = {"type": "string", "enum": list(UNITS)}
TO = {"cups": "cup", "grams": "g", "ounces": "oz", "pounds": "lb", "millilitres": "ml", "milliliters": "ml", "litres": "l", "liters": "l",
      "teaspoons": "tsp", "tablespoons": "tbsp", "kilograms": "kg", "fahrenheit": "F", "celsius": "C"}


def kind(unit):
    return "mass" if unit in _MASS else "volume" if unit in _VOLUME else "degrees" if unit in ("C", "F") else ""


def _item(item, n, *, keep_purpose=False):
    where = f"Needed item {n}"
    _fields(item, NEED, where)
    raw = plain(item["name"], 100, where=f"{where} name")
    # A qualification belongs in the step, not in every mention of the tool.
    name = re.sub(r" ?/ ?", " or ", re.split(r"\s*[,(]", raw, maxsplit=1)[0].strip())
    if not keep_purpose:
        name = re.sub(r" for (?:boiling|(?:the )?pan|flushing)$", "", name, flags=re.I)
    # "A quarter-cup measure", "a 9-inch tin" and "2% milk" are names. "2 cups milk" is an amount in the wrong place.
    bare = re.sub(r"\b(?:\w+-)+(?=\w)", "", name) if item["tool"] is True else re.sub(r"\b\d{1,2} ?% ", "", name)
    _require(len(name) <= 60 and _NAME.fullmatch(name) and _NAME.fullmatch(bare) and not _AMOUNT.search(bare) and not re.search(r"\d", bare)
             and not re.match(rf"(?:{_COUNT})\b", bare, re.I), f"{where} name needs one to eight words without a quantity or punctuation", "item_name")
    _number(item["amount"], 100000, f"{where} amount")
    _require(type(item["tool"]) is bool, f"{where} tool must be true or false")
    _require(item["unit"] in UNITS, f"{where} unit isn't in the schema", "item_unit")
    _require(item["amount"] >= .001 or not item["amount"] and not item["unit"], f"{where} needs an amount of at least 0.001 or zero with no unit", "item_amount")
    return {**item, "name": name}


def _expand(text, names):
    return _REF.sub(lambda m: names[int(m[1]) - 1] if int(m[1]) <= len(names) else m[0], text)


def _line(value, field, n, names, ingredients, evidence):
    where = f"Step {n} {field}"
    size = {"say": 140, "show": 200, "warning": 200}[field]
    text = plain(value, size, field != "say", where)
    rest = text
    if field != "warning":
        refs = _REF.findall(text)
        _require(len(refs) <= 5 and all(int(r) <= len(names) for r in refs), f"{where} needs at most five references, from {{1}} to {{{len(names)}}}")
        _require(not re.search(r"\w\{|\}\w|\}\s*\{", text), f"{where} must separate item references from neighbouring words")
        _require(not re.search(rf"\}}\s+(?:of\b|{_UNITS})", text, re.I), f"{where} adds a unit or 'of' after an item reference")
        rest = _REF.sub(" ", text)
    _require("{" not in rest and "}" not in rest, f"{where} has an invalid item reference")
    if field == "show":
        return " ".join(s for s in sentences(text) if not evidence.missing(_REF.sub(" ", s), ingredients))
    if amount := evidence.missing(rest, ingredients):
        raise Invalid(f"{where} contains '{amount}' which the page did not give. Use an item reference or rephrase without guessing. Keep any warning.",
                      reason="unsupported_number")
    return text


def _label(value, size, ingredients):
    if not isinstance(value, str) or len(value) > size or not _LABEL.fullmatch(value):
        return ""
    if _ORDER.search(value) or _AMOUNT.search(value) or ingredients and ingredients.search(value):
        return ""
    return value


def timer_name(step):
    """A discarded label mustn't cost them a timed wait."""
    return step["timer"] or (f"step {step['number']}" if step["minutes"] else "")


def _step(step, n, total, names, ingredients, bicycle, evidence):
    where = f"Step {n}"
    _fields(step, STEP, where, ("show", "picture", "timer"))
    for key in ("say", "show", "warning"):
        text = step.get(key)
        if isinstance(text, str):
            if _ORDER.search(re.sub(r"https?://\S+", "", text, flags=re.I)):
                raise Problem("I couldn't check those steps, so I'll leave them.", "instruction")
            if why := _step_refusal(_expand(text, names), bicycle):
                raise Problem(why, "unsafe_step")
    errors, reason = {}, "invalid_step"
    for key in ("number", "minutes", "heat", "say", "warning"):
        value = step[key]
        try:
            if key == "number":
                _require(type(value) is int and value == n, f"{where} number must be {n}")
            elif key == "minutes":
                _number(value, total, f"{where} minutes")
                _require(not value or value >= .1, f"{where} minutes must be zero or at least 0.1")
            elif key == "heat":
                if plain(value, 11, True, f"{where} heat") and value not in HOB:
                    m = _HEAT.fullmatch(value)
                    _require(m and -40 <= int(m[1]) <= (300 if m[2] == "C" else 572), f"{where} heat needs a hob setting or a whole temperature from -40 to 300 C or -40 to 572 F")
            else:
                _line(value, key, n, names, ingredients, evidence)
        except Invalid as e:
            errors[key] = e.issue
            reason = e.reason if e.reason != "invalid_plan" else f"invalid_{key}"
    if errors:
        raise Invalid("\n".join(errors.values()), {n: tuple(errors)}, reason=reason)
    try:
        show = _line(step.get("show", ""), "show", n, names, ingredients, evidence)
    except Invalid:
        show = ""
    timer = _label(step.get("timer"), 32, ingredients) if step["minutes"] else ""
    return {**step, "show": show, "picture": _label(step.get("picture"), 56, ingredients), "timer": timer}


def _timers(steps, title, names):
    """Only use a label related to the task, and only once. A later wait can be named earlier in the directions."""
    lines = [s[k] for s in steps for k in ("say", "show")]
    topic = set(re.findall(r"\w+", " ".join([title, *names, *lines]).casefold()))
    taken = set()
    for step in steps:
        key = step["timer"].casefold()
        if (key in taken or len(key.split()) > 3 or not any(w in topic for w in key.split() if len(w) > 2)
                or re.search(r"\b(?:open|call|send|run|delete|timer|alarm|reminder)\b", key)):
            step["timer"] = ""
        else:
            taken.add(key)


class Checked(dict):
    """The schema stays unchanged. Only our checker can attach evidence to a model reply."""


def checked(plan: dict, topic="", material="", *, verified=()) -> dict:
    """Validate the model's reply and bookmarks alike. Return a clean copy, keeping item indices and step numbers intact."""
    if why := refusal(topic):
        raise Problem(why, "unsafe_request")
    if isinstance(plan, dict) and isinstance(plan.get("unsafe"), str) and plan["unsafe"]:
        raise Problem(CALL.get(plan["unsafe"], CALL["danger"]), "unsafe_model")
    title = plan.get("title") if isinstance(plan, dict) and isinstance(plan.get("title"), str) else ""
    bicycle = _bicycle(f"{topic} {title}".casefold())
    if why := refusal(title, bicycle=bicycle):
        raise Problem(why, "unsafe_title")
    _fields(plan, SCHEMA, "Plan")
    _require(plan["unsafe"] == "", "Plan unsafe must be a category or the empty string")
    title = plain(plan["title"], 72, where="Title")
    _require(type(plan["serves"]) is int and 0 <= plan["serves"] <= 100, "Serves must be a whole number from 0 to 100")
    _require(type(plan["minutes"]) is int and 1 <= plan["minutes"] <= 1440, "Total minutes must be a whole number from 1 to 1440")
    for key, most in (("needed", 30), ("steps", 32), ("sources", 6)):
        _require(isinstance(plan[key], list) and 1 <= len(plan[key]) <= most, f"{key} must contain 1 to {most} entries", f"invalid_{key}")
    items = [_item(item, i) for i, item in enumerate(plan["needed"], 1)]
    # A recipe can have separate quantities of the same ingredient for different uses.
    short = [item["name"].casefold() for item in items]
    for i, name in enumerate(short):
        if short.count(name) > 1:
            items[i] = _item(plan["needed"][i], i + 1, keep_purpose=True)
    names = [i["name"].casefold() for i in items]
    for i, name in enumerate(names):
        _require(name not in names[:i], f"Needed item {i+1} repeats an earlier name", "duplicate_item")
    evidence = Evidence(material, plan.verified if isinstance(plan, Checked) else verified)
    ingredients, steps, issues, fields = _ingredients(items), [], [], {}
    for n, step in enumerate(plan["steps"], 1):
        try:
            steps.append(_step(step, n, plan["minutes"], names, ingredients, bicycle, evidence))
        except Invalid as e:
            issues.append(e)
            fields[n] = e.steps.get(n, ())
    if issues:
        raise Invalid("\n".join(e.issue for e in issues), fields, reason=issues[0].reason)
    _timers(steps, title, names)
    for n, source in enumerate(plan["sources"], 1):
        _fields(source, SOURCE, f"Source {n}")
        plain(source["title"], 120, where=f"Source {n} title")
        _require(address(source["url"]), f"Source {n} needs an ordinary page URL", "invalid_link")
    clean = Checked(plan, needed=items, steps=steps)
    clean.verified = sorted(evidence.used)
    return clean


def number(n: float) -> str:
    """Short, familiar fractions when exact enough. Don't round a small amount to nothing."""
    if n == int(n):
        return str(int(n))
    f = Fraction(n).limit_denominator(16)
    if f and abs(float(f) - n) < .00005:
        whole, part = divmod(f.numerator, f.denominator)
        if not part:
            return str(whole)
        return f"{whole} {part}/{f.denominator}" if whole else str(f)
    places = max(1, 2 - math.floor(math.log10(n)))
    return f"{n:.{places}f}".rstrip("0").rstrip(".")


def measure(item: dict, factor: float, to: str = "") -> str:
    name, unit = item["name"], item["unit"]
    if item["tool"] or re.search(r"\b(?:gloves|scissors|pliers|tongs|shears|goggles|tweezers)\b", name, re.I):
        return name
    n = item["amount"] * factor
    if not n:
        return name
    for table in (_VOLUME, _MASS):
        if to in table and unit in table:
            n, unit = n * table[unit] / table[to], to
    amount = number(n)
    if unit == "piece" and amount == "1":
        unit = ""
    if unit and n > 1 and amount != "1":
        unit = {"pinch": "pinches", "bunch": "bunches", "inch": "inches"}.get(unit, unit + "s" if unit in ("cup", "slice", "piece", "clove", "can", "packet") else unit)
    if not unit and (n < 1 or amount == "1"):
        name = re.sub(r"\b(egg|apple|pear|lemon|onion|carrot|banana)s$", r"\1", name)
        name = re.sub(r"\b(potato|tomato)es$", r"\1", name)
    return " ".join(filter(None, (amount, unit, name)))


def temperature(heat: str, to: str) -> str:
    if not heat or heat in HOB:
        return heat
    m = _HEAT.fullmatch(heat)
    n, unit = int(m[1]), m[2]
    if to in ("C", "F") and unit != to:
        n, unit = (n - 32) * 5 / 9 if to == "C" else n * 9 / 5 + 32, to
    return f"{round(n, 1):g} °{unit}"


def quantities(plan, serves, units):
    factor = serves / plan["serves"] if serves and plan["serves"] else 1
    return [measure(item, factor, units.get(kind(item["unit"]), "")) for item in plan["needed"]]


def spoken(text: str) -> str:
    """Keep the card compact without asking a voice to guess what '1/4 tbsp' means."""
    from .reckon import _unit

    def unit(m):
        amount, abbr = m.groups()
        word = {"tbsp": "tablespoon", "tsp": "teaspoon", "fl oz": "fluid ounce"}.get(abbr)
        count = "1" if "/" in amount and " " not in amount else amount
        name = (word if count == "1" else word + "s") if word else _unit(abbr, count)
        return f"{amount} {name}"

    def fraction(m):
        whole, n, d = m.groups()
        name = {2: "half", 3: "third", 4: "quarter", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eighth",
                9: "ninth", 10: "tenth", 11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth", 15: "fifteenth", 16: "sixteenth"}.get(int(d))
        if not name:
            return m[0]
        part = f"one {name}" if n == "1" else f"{n} {name}s"
        if whole:
            return f"{whole} and {part}"
        after = m.string[m.end():].lstrip()
        if not after or not after[0].isalpha():
            return part
        return part + (" of an" if after[0] in "aeiou" else " of a")

    text = re.sub(r"\b((?:\d+ )?\d+/\d+|\d+(?:\.\d+)?) (tsp|tbsp|fl oz|oz|mg|kg|g|lb|ml|l|cm|mm|m)\b", unit, text)
    text = re.sub(r"\b(?:(\d+) )?(\d+)/(\d{1,2})\b", fraction, text)
    text = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " to ", text)
    return re.sub(r"(?<=\d)\s*°?\s*([CF])\b", lambda m: " degrees " + ("Celsius" if m[1] == "C" else "Fahrenheit"), text)


def _on_hob(say):
    """A setting belongs to the cooking action, even if the model carries it into later serving steps."""
    action = re.sub(r"^(?:while|once|when|if)\b[^,]*,\s*", "", say.casefold())
    if re.search(r"\b(?:oven|microwave|off the heat|(?:low|medium|high)(?:[ -](?:high|low))? heat|(?:over|on|to) (?:low|medium|high))\b", action):
        return False
    return bool(re.match(r"(?:(?:now|gently|slowly|then) )*(?:heat|preheat|warm|cook|fry|stir[- ]fry|saut[eé]|sear|brown|"
                         r"melt|toast|boil|simmer|poach|reduce|bring .+ to (?:a |the )?(?:boil|simmer)|"
                         r"(?:put|place|set|pour|add|ladle|spread|drop|return) .*\b(?:pan|pot|skillet|griddle|wok|saucepan|hob|burner))\b", action))


def rendered(step, amounts, degrees, *, original=0, serves=0, needed=(), units=None, previous_heat="", warned=None):
    settings = {**(units or {}), "degrees": degrees}

    def expand(text):
        text, unsure = adjusted(text, original, serves, needed, settings)
        return _REF.sub(lambda m: amounts[int(m[1]) - 1], text), unsure

    say, uncertain = expand(step["say"])
    show, detail = expand(step["show"])
    warning, caution = expand(step["warning"])
    heat = temperature(step["heat"], degrees)
    if heat and not has_temperature(step, ("say", "warning")):
        if heat not in HOB:
            say = f"{say.rstrip('.')} at {heat}."
        elif heat != previous_heat and _on_hob(say):
            say = re.sub(r"(?=, \w+ing\b| until\b|[.!?]?$)", f" on {heat} heat", say, count=1)
    if uncertain or detail or caution:
        say = f"Check the amount here. It's for the original {original} servings. {say}"
    return {**step, "say": say, "show": show, "timer": timer_name(step), "warning": warnings(say, warning, detail=show, warned=warned)}


_GROUPS = (
    "milk dairy butter cream cheese yoghurt yogurt whey casein ghee",
    "peanut groundnut",
    "nut almond walnut hazelnut cashew pistachio pecan macadamia",
    "wheat gluten flour bread pasta barley rye",
    "egg mayonnaise",
    "soy soya tofu",
    "sesame tahini",
    "shellfish prawn shrimp lobster crab",
    "fish salmon tuna cod",
)


def allergies(needed, remembered: str) -> str:
    """Use only the ingredients for the reply. None of the user's notes goes into a search or on the card."""
    avoid, heading = set(), False
    for line in remembered.lower().replace("’", "'").splitlines():
        if re.fullmatch(r"\s*#*\s*(?:my |food )?(?:allergies|intolerances)\s*:?\s*", line):
            heading = True
            continue
        if not line.strip() or line.startswith("#"):
            heading = False
        for part in re.split(r"[.;]|\bbut\b|,\s*(?=not\b)", line):
            if not heading and not re.search(r"\b(?:allerg\w*|intoleran\w*)\b", part):
                continue
            if not re.search(r"\b(?:not|no|isn't|aren't|wasn't)\b", part):
                avoid.update(w.rstrip("s") for w in re.findall(r"[a-z]{3,}", part))
    for group in _GROUPS:
        names = set(group.split())
        if avoid & names:
            avoid.update(names)
    avoid -= set("the for and from with have about allergy allergic intolerant can can't eat food".split())
    check = [i["name"] for i in needed if not i["tool"] and any(w.rstrip("s") in avoid for w in re.findall(r"[a-z]{3,}", i["name"].lower()))]
    return f"Allergy warning. Check {', '.join(check)} before you start." if check else ""
