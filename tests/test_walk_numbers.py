"""The numbers come from the page. A change of servings starts from the original recipe every time."""
import copy
import json
from types import SimpleNamespace

import pytest

from jarvis.actions.front_text import Found
from jarvis.conversation import hidden, shown
from jarvis.reminders import Reminders
from jarvis.walk import Walk
from jarvis.walk_plan import Invalid, Problem, SCHEMA, checked, quantities, rendered, spoken
from jarvis.walk_sources import Sources
from test_walk import Kitchen, Ready, recipe, step


class Pages:
    """The search snippet and the metadata deliberately contain an unsupported number."""
    def __init__(self, plan, body, repair=None):
        self.plan, self.body, self.repair = plan, body, repair
        self.asked, self.lookups = [], 0

    def __call__(self, prompt, **options):
        self.asked.append((prompt, options))
        return json.dumps(self.repair if self.repair and (self.lookups or len(self.asked) > 1) else self.plan)

    def research(self, prompt, **options):
        self.lookups += 1
        send = options["on_message"]
        link = self.plan["sources"][0]["url"]
        for key, name, data in [("s", "WebSearch", [{"url": link, "text": "Wait 97 minutes"}]),
                                ("f", "WebFetch", [{"type": "text", "text": self.body, "id": 97}])]:
            use = {"type": "tool_use", "id": key, "name": name, "input": {"url": link}}
            send({"type": "assistant", "message": {"content": [use]}})
            result = {"type": "tool_result", "tool_use_id": key, "content": data}
            send({"type": "user", "message": {"content": [result]}})
        return copy.deepcopy(self.plan)

    def sources(self):
        page = Found("Cloud Kitchen", "page", "here", [("", self.body)], "https://example.com/kitchen")
        return Sources(self, lambda: SimpleNamespace(look=lambda **kw: page))


@pytest.mark.parametrize("material,words", [
    ("½", "1/2 cup of milk"), ("1/2", "half a cup of milk"), ("half", "½ cup of milk"),
    ("1 1/2", "1½ cups of water"), ("one third", "⅓ cup of butter"), ("⅔", "two thirds of a cup"),
    ("1–2 minutes", "1 to 2 minutes"), ("one to two", "1-2 minutes"), ("1-2", "one to two minutes"),
    ("3 cm", "three centimetres"), ("six pieces", "6 pieces"), ("165°F", "74 °C"), ("74 C", "165°F"), ("½ hour", "half an hour"),
    ("212 degrees Fahrenheit", "100 degrees Celsius"), ("20 seconds", "twenty seconds")])
def test_numbers_can_be_written_differently(material, words):
    plan = recipe()
    plan["steps"][0]["say"] = f"Allow {words}."
    assert checked(plan, material=material)["steps"][0]["say"] == f"Allow {words}."


def test_spoken_temperatures_ranges_and_rests():
    s = step(1, "Rest for half an hour.", show="Check after 1–2 minutes.", warning="Keep above 90°F.")
    assert spoken(s["show"]) == "Check after 1 to 2 minutes."
    assert spoken(s["warning"]) == "Keep above 90 degrees Fahrenheit."
    assert rendered(s, [], "", original=2, serves=4)["say"] == s["say"]


@pytest.mark.parametrize("here", [True, False])
def test_only_text_really_read_justifies_a_number_and_only_one_sentence_is_lost(here):
    plan = recipe()
    plan["steps"][0].update(say="Rest for 1 to 2 minutes.", show="Cover it. Wait 97 minutes. Look for a 2.5 cm rise.",
                            warning="Wash your hands for 20 seconds. It must reach 165°F.")
    pages = Pages(plan, "The rest takes 1-2 minutes. Rise 2.5 cm. Twenty seconds. Temperature 74 C. https://example.com/97")
    got = pages.sources().prepare("this recipe" if here else "making cakes", here, lambda cancel: None)
    first = got["steps"][0]
    assert first["warning"] == plan["steps"][0]["warning"]
    assert first["show"] == "Cover it. Look for a 2.5 cm rise."
    assert first["say"] == plan["steps"][0]["say"]
    assert len(pages.asked) == int(here) and pages.lookups == int(not here)


@pytest.mark.parametrize("bad,material", [
    ("Wait 6 minutes.", "16 minutes"), ("Wait 1 to 4 minutes.", "1-3 minutes"),
    ("Use 1/2 cup.", "1 cup or 2 cups"), ("Use 12 cups.", "1/2 cup"),
    ("Heat to 180 C.", "175 F"), ("Add half a cup of milk.", "one cup of milk")])
def test_no_partial_or_unsupported_match(bad, material):
    plan = recipe()
    plan["steps"][1]["say"] = bad
    with pytest.raises(Invalid) as problem:
        checked(plan, material=material)
    assert problem.value.reason == "unsupported_number" and "Step 2 say" in problem.value.issue


@pytest.mark.parametrize("field", ["say", "warning"])
def test_an_unverified_number_requires_one_repair_and_a_warning_cannot_be_erased(field):
    plan = recipe()
    plan["steps"][2][field] = "Wait 97 minutes."
    fixed = copy.deepcopy(plan)
    fixed["steps"] = [fixed["steps"][2]]
    fixed["steps"][0][field] = "Wait 3 minutes."
    pages = Pages(plan, "Leave this for three minutes.", fixed)
    answer = pages.sources().prepare("making cakes", False, lambda cancel: None)
    assert answer["steps"][2][field] == "Wait 3 minutes."
    assert pages.lookups == len(pages.asked) == 1
    fixed["steps"][0][field] = ""
    with pytest.raises(Problem):
        Pages(plan, "Leave this for three minutes.", fixed).sources().prepare("making cakes", False, lambda cancel: None)


def test_double_only_totals_and_resume_with_no_source_text(tmp_path):
    plan = recipe()
    plan["steps"] = [
        step(1, "Reserve half a cup of cooking water.", show="Cut strips 3 cm wide. Add 1 cup of milk.",
             minutes=2, timer="milk", warning="Wash for 20 seconds. Check for 165°F."),
        step(2, "Use a third of a cup of batter for each cake.", show="Rest for 1 to 2 minutes.", heat="medium-low"),
        step(3, "Whisk two eggs with {1}."),
        step(4, "Add 3 ladles of broth.")]
    material = "Private recipe words. ½ cup. Width 3 cm. 1 cup. 20 seconds. 74°C. 1/3 cup. 1-2 minutes. Two eggs."
    w = Walk(Pages(plan, material).sources(), Reminders(), tmp_path / "place.json")
    Kitchen(w).start()
    w.handle("for four people")
    first = shown(w.handle("ready"))
    assert "1 cup of cooking water" in first and "20 seconds" in first and "165°F" in first
    assert "2 minutes" in first and "3 cm wide. Add 2 cups" in w._step(0)["show"]
    assert "73.9 °C" in shown(w.handle("in Celsius"))
    assert "Private recipe words" not in w.path.read_text(encoding="utf-8")
    again = Walk(None, w.reminders, w.path)
    assert "1 cup of cooking water" in shown(again.handle("where were we"))
    assert "a third of a cup of batter for each cake." in shown(again.handle("next"))
    assert "1 to 2 minutes" in again._step(1)["show"]
    assert "4 eggs with 50 g butter" in shown(again.handle("next"))
    assert "original 2 servings" in shown(again.handle("next"))
    again.handle("for two people")
    assert "half a cup" in again._step(0)["say"]
    mark = json.loads(w.path.read_text(encoding="utf-8"))
    mark["plan"]["steps"][0]["warning"] = "Wait 97 minutes."
    w.path.write_text(json.dumps(mark), encoding="utf-8")
    assert Walk(path=w.path).plan is None


@pytest.mark.parametrize("setting", ["low", "medium-low", "medium", "medium-high", "high"])
def test_hob_settings_are_not_degrees(setting):
    p = recipe()
    p["steps"][0] = step(1, "Warm the pan.", heat=setting)
    got = checked(p)
    assert rendered(got["steps"][0], quantities(got, 2, {}), "F")["say"] == f"Warm the pan on {setting} heat."


def test_short_item_names():
    p = recipe()
    for item, name in zip(p["needed"], ["butter (optional)", "hot water, not boiling", "tube, correct size", "tyre, if replacing"]):
        item["name"] = name
    assert [x["name"] for x in checked(p)["needed"]] == ["butter", "hot water", "tube", "tyre"]


def test_only_copied_steps_go_back_and_plain_inventories_stay():
    p = recipe()
    for name in ("fresh pears", "brown sugar", "baking powder", "flour", "cinnamon"):
        p["needed"].append(dict(name=name, unit="", amount=0, tool=False))
    inventory = "Fresh pears, brown sugar, baking powder, flour, cinnamon, butter and milk."
    p["steps"][0]["show"] = inventory
    line = "Hold the bowl at a slight angle while you whisk the mixture."
    other = "Watch the sides of the pan until you see small bubbles all around."
    p["steps"][1]["say"] = line
    p["steps"][3]["show"] = other
    page = " ".join([inventory, line, other])
    fix = recipe()
    fix["steps"] = [step(2, "Tip the bowl a little and whisk."), step(4, "Bake.", show="Look for bubbles at the edges.")]
    pages = Pages(p, page, fix)
    out = pages.sources().prepare("making cakes", False, lambda cancel: None)
    assert out["steps"][0]["show"] == inventory
    assert out["steps"][1]["say"] == fix["steps"][0]["say"] and out["steps"][3]["show"] == fix["steps"][1]["show"]
    assert out["steps"][1]["minutes"] == 2 and out["steps"][2] == p["steps"][2]
    assert len(pages.asked) == 1
    prompt, options = pages.asked[0]
    assert options["output_schema"] == SCHEMA and "say this in your own words" in prompt.lower()
    assert line in prompt and other in prompt and inventory not in prompt and p["steps"][2]["say"] not in prompt
    assert line not in hidden(prompt)


def test_copied_wording_and_an_unsupported_warning_share_one_repair():
    plan = recipe()
    copied = "Hold both sides of the bowl and slowly tip the mixture towards you."
    plan["steps"][0]["say"] = copied
    plan["steps"][2]["warning"] = "Wait 97 minutes."
    fixed = recipe()
    fixed["steps"] = [step(1, "Gently tilt the bowl towards you."), step(3, "Pour.", warning="Wait 5 minutes.")]
    pages = Pages(plan, copied + " Let the pan cool for five minutes.", fixed)
    got = pages.sources().prepare("making cakes", False, lambda cancel: None)
    assert len(pages.asked) == 1
    prompt = pages.asked[0][0]
    assert "Step 1 say" in prompt and "Step 3 warning" in prompt and "Melt" not in prompt
    assert got["steps"][0]["say"] == fixed["steps"][0]["say"]
    assert got["steps"][2]["warning"] == "Wait 5 minutes."


def test_refusal_log_has_a_reason_and_repair_flag_but_no_content():
    p = recipe()
    p["steps"][0]["warning"] = "Allow 97 minutes."
    w = Walk(Pages(p, "Private page words").sources())
    records = []
    w.log = lambda kind, **fields: records.append((kind, fields))
    assert "steps" in Kitchen(w).start()
    assert "mechanic" in w.handle("Walk me through fixing car brakes")
    assert records == [("walk_refused", {"reason": "unsupported_number", "repair": True}),
                       ("walk_refused", {"reason": "unsafe_request", "repair": False})]
