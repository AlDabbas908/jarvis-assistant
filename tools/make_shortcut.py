"""Makes the iPhone shortcut that calls Jarvis with one press (jarvis/phone_button.py).

An iPhone only takes a shortcut that Apple's own tool has signed, which runs on a Mac:

    python tools/make_shortcut.py Jarvis-unsigned.shortcut
    shortcuts sign --mode anyone --input Jarvis-unsigned.shortcut --output jarvis/hud/static/phone/jarvis.shortcut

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


def build() -> dict:
    actions.clear()
    given = do("gettext", "Text", WFTextActionText="")
    given = do("detect.dictionary", "Dictionary", WFInput=only(given))
    at, key = value("at", given), value("key", given)
    who = {"Authorization": text("Bearer ", key), "Origin": text(at)}  # Origin: Jarvis takes nothing that doesn't say where it is from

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
    return {"WFWorkflowName": "Jarvis", "WFWorkflowActions": list(actions), "WFWorkflowClientVersion": "2607.0.3", "WFWorkflowHasOutputFallback": False,
            "WFWorkflowMinimumClientVersion": 900, "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": 59446, "WFWorkflowIconStartColor": 4274264319},
            "WFWorkflowImportQuestions": [{"ActionIndex": 0, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "",
                                           "Text": "Paste what you copied on Jarvis's page. It lets this shortcut, and nothing else, reach him."}],
            "WFWorkflowInputContentItemClasses": [], "WFWorkflowOutputContentItemClasses": [], "WFWorkflowTypes": []}


if __name__ == "__main__":
    with open(sys.argv[1], "wb") as f:
        plistlib.dump(build(), f, fmt=plistlib.FMT_BINARY)
