"""Makes the iPhone shortcuts that call Jarvis: with one press (jarvis/phone_button.py), through Siri in the car (jarvis/phone_car.py),
and on an Apple Watch (jarvis/phone_watch.py).

An iPhone only takes a shortcut that Apple's own tool has signed, which runs on a Mac:

    python tools/make_shortcut.py Jarvis-unsigned.shortcut
    shortcuts sign --mode anyone --input Jarvis-unsigned.shortcut --output jarvis/hud/static/phone/jarvis.shortcut

    python tools/make_shortcut.py car Jarvis-car-unsigned.shortcut
    shortcuts sign --mode anyone --input Jarvis-car-unsigned.shortcut --output jarvis/hud/static/phone/jarvis-car.shortcut

    python tools/make_shortcut.py watch Jarvis-watch-unsigned.shortcut
    shortcuts sign --mode anyone --input Jarvis-watch-unsigned.shortcut --output jarvis/hud/static/phone/jarvis-watch.shortcut

It holds nothing private: the address and the key are asked for when it is added to the phone."""
import plistlib
import sys
import uuid

HOLE = "\ufffc"  # stands for a value within a text
actions: list[dict] = []


def do(what: str, name: str = "", **more) -> dict:
    """Add an action. Returns what stands for its result in later ones."""
    id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"jarvis-voice/{len(actions)}/{what}")).upper()  # the same each time
    actions.append({"WFWorkflowActionIdentifier": f"is.workflow.actions.{what}", "WFWorkflowActionParameters": {"UUID": id, **more}})
    return {"OutputName": name, "OutputUUID": id, "Type": "ActionOutput"}


def only(result: dict) -> dict:
    return {"Value": result, "WFSerializationType": "WFTextTokenAttachment"}


def text(*parts) -> dict:
    """Words and results, one after the other."""
    words, results = "", {}
    for p in parts:
        if isinstance(p, dict):
            results[f"{{{len(words)}, 1}}"] = p
        words += HOLE if isinstance(p, dict) else p
    return {"Value": {"string": words, **({"attachmentsByRange": results} if results else {})}, "WFSerializationType": "WFTextTokenString"}


def table(**rows) -> dict:
    return {"Value": {"WFDictionaryFieldValueItems": [{"WFItemType": 0, "WFKey": text(k), "WFValue": v} for k, v in rows.items()]},
            "WFSerializationType": "WFDictionaryFieldValue"}


def value(key: str, of: dict) -> dict:
    return do("getvalueforkey", "Dictionary Value", WFInput=only(of), WFDictionaryKey=key, WFGetDictionaryValueType="Value")


def block(what: str, group: int, mode: int, **more):
    do(what, GroupingIdentifier=str(uuid.uuid5(uuid.NAMESPACE_URL, f"jarvis-voice/block/{group}")).upper(), WFControlFlowMode=mode, **more)


def when(group: int, result: dict, there: bool):
    block("conditional", group, 0, WFInput={"Type": "Variable", "Variable": only(result)}, WFCondition=100 if there else 101)


def keep(name: str, result: dict):
    """Give a result a name, so a later round of the loop has it too."""
    do("setvariable", WFVariableName=name, WFInput=only(result))


def kept(name: str) -> dict:
    return {"Type": "Variable", "VariableName": name}


def when_it_is(group: int, name: str, word: str):
    block("conditional", group, 0, WFInput={"Type": "Variable", "Variable": only(kept(name))}, WFCondition=4, WFConditionalActionString=word)


def otherwise(group: int):
    block("conditional", group, 1)


def end(group: int):
    block("conditional", group, 2)


def begin() -> tuple[dict, dict]:
    """The address, and what goes with everything that is sent there."""
    actions.clear()
    given = do("gettext", "Text", WFTextActionText="")
    given = do("detect.dictionary", "Dictionary", WFInput=only(given))
    at, key = value("at", given), value("key", given)
    return at, {"Authorization": text("Bearer ", key), "Origin": text(at)}  # Origin: Jarvis takes nothing that doesn't say where it is from


def whole(name: str, *where: str) -> dict:
    """where: "Watch" has it show on their Apple Watch by itself."""
    return {"WFWorkflowName": name, "WFWorkflowActions": list(actions), "WFWorkflowClientVersion": "2607.0.3", "WFWorkflowHasOutputFallback": False,
            "WFWorkflowMinimumClientVersion": 900, "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": 59446, "WFWorkflowIconStartColor": 4274264319},
            "WFWorkflowImportQuestions": [{"ActionIndex": 0, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "",
                                           "Text": "Paste what you copied on Jarvis's page. It lets this shortcut, and nothing else, reach him."}],
            "WFWorkflowInputContentItemClasses": [], "WFWorkflowOutputContentItemClasses": [], "WFWorkflowTypes": list(where)}


def build() -> dict:
    at, who = begin()

    block("repeat.count", 1, 0, WFRepeatCount=8)
    heard = do("dictatetext", "Dictated Text", WFSpeechLanguage="en-US", WFDictateTextStopListening="After Pause")
    got = do("downloadurl", "Contents of URL", WFURL=text(at, "/api/press"), WFHTTPMethod="POST", ShowHeaders=True, WFHTTPHeaders=table(**who),
             WFHTTPBodyType="JSON", WFJSONValues=table(text=text(heard)))
    got = do("detect.dictionary", "Dictionary", WFInput=only(got))
    when(2, value("voice", got), True)
    sound = do("downloadurl", "Contents of URL", WFURL=text(at, "/api/voice"), WFHTTPMethod="GET", ShowHeaders=True, WFHTTPHeaders=table(**who))
    do("playsound", WFInput=only(sound))
    block("conditional", 2, 1)
    do("speaktext", WFText=text(value("say", got)), WFSpeakTextWait=True)
    block("conditional", 2, 2)
    when(3, value("more", got), False)
    do("exit")
    block("conditional", 3, 2)
    block("repeat.count", 1, 2)
    return whole("Jarvis")


def talk(his_voice: bool):
    """Siri runs it, so "Ask for Input" is asked and answered by voice, where "Dictate Text" wants the phone's own screen. Jarvis says
    what comes next: "ask" (he wants an answer), "wait" (there is more to come) or "end"."""
    at, who = begin()
    keep("Next", do("gettext", "Text", WFTextActionText="ask"))
    block("repeat.count", 1, 0, WFRepeatCount=60)
    when_it_is(2, "Next", "ask")
    keep("Said", do("ask", "Provided Input", WFAskActionPrompt="Yes?", WFInputType="Text"))
    end(2)
    got = do("downloadurl", "Contents of URL", WFURL=text(at, "/api/press"), WFHTTPMethod="POST", ShowHeaders=True, WFHTTPHeaders=table(**who),
             WFHTTPBodyType="JSON", WFJSONValues=table(text=text(kept("Said")), next=text(kept("Next"))))
    got = do("detect.dictionary", "Dictionary", WFInput=only(got))
    if his_voice:
        when(3, value("voice", got), True)
        sound = do("downloadurl", "Contents of URL", WFURL=text(at, "/api/voice"), WFHTTPMethod="GET", ShowHeaders=True, WFHTTPHeaders=table(**who))
        do("playsound", WFInput=only(sound))
        otherwise(3)
    say = value("say", got)
    when(4, say, True)
    do("speaktext", WFText=text(say), WFSpeakTextWait=True)
    end(4)
    if his_voice:
        end(3)
    then = value("next", got)
    when(5, then, False)  # it wasn't Jarvis who answered
    do("speaktext", WFText="I couldn't reach Jarvis.", WFSpeakTextWait=True)
    do("exit")
    end(5)
    keep("Next", then)
    when_it_is(6, "Next", "end")
    do("exit")
    end(6)
    block("repeat.count", 1, 2)


def build_car() -> dict:
    talk(his_voice=True)
    return whole("Talk to Jarvis")


def build_watch() -> dict:
    """The same without his own voice: Apple doesn't say whether "Play Sound" works on a watch, and a shortcut with an action that
    doesn't may never show up there. All that is left in it does."""
    talk(his_voice=False)
    return whole("Ask Jarvis", "Watch")


if __name__ == "__main__":
    with open(sys.argv[-1], "wb") as f:
        plistlib.dump({"car": build_car, "watch": build_watch}.get(sys.argv[1], build)(), f, fmt=plistlib.FMT_BINARY)
