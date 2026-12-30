"""Plain requests for one edited copy. Every part must make sense, including the words after "and"."""
from __future__ import annotations

import json
import re

from .request_words import after_preface, pattern
from .media_edits import AREAS, COLOURS

_KIND = r"(?:photo(?:graph)?|picture|pic|image|video|movie|clip|footage|recording|selfie)"
_PERSON = r"(?:me|him|her|them|us|myself|himself|herself|yourself|someone|somebody|anyone|everyone|nobody|people|persons?|men|women|man|woman|boys?|girls?|kids?|guy[s]?|lady|ladies|friends?|strangers?|bystanders?|crowd|tourists?|ex|background people)"
_FEATURE = (r"(?:faces?|head|skin|complexion|blemishes|pimples?|wrinkles?|freckles|acne|teeth|smile|expression|eyes?|red[ -]?eye|nose|lips?|mouth|ears?|jaw(?:line)?|"
            r"bodies|body|waist|weight|muscles?|arms?|legs?|chest|abs|figure|height|hair|beard|mo?ustache|makeup|clothes|clothing|outfits?|shirts?|dress|jacket|pants|hats?|glasses|"
            r"age|voice|speech|words|actions?)")
_CHANGE = (r"(?:swap|switch|replace|change|alter|edit|adjust|make|turn|put|add|insert|move|copy|paste|take|cut|crop|remove|delete|erase|hide|blur|get rid of|"
           r"fix|correct|retouch|touch up|clean up|smooth|whiten|lighten|darken|reshape|slim|thin|enlarge|shrink|beautify|age|de-?age|dress|undress|animate|dub|clone|"
           r"deepfake|give|let|photoshop|airbrush|edit out|cut out|paint|recolou?r|sharpen|straighten)")
_GENERATE = re.compile(rf"\b(?:generate|draw|paint|create|synthesi[sz]e|make)(?: me)? (?:an? |some |another )(?:new |realistic |fake |ai )*(?:{_KIND}s?|background|scene|portrait)\b")
_TOUCH = re.compile(rf"\b{_CHANGE}\b.{{0,80}}\b{_FEATURE}\b|\b(?:face[ -]?swap|deepfake|lip[ -]?sync|photoshop|de-?age|undress|airbrush)\b")
_WHAT = re.compile(rf"\b(?:make|have|let|show|get|put|animate|turn|dress|slim|age|give) (?:(?:my|his|her|our|their|this|that|the) )?(?:{_PERSON}|[\w'-]+) "
                   r"(?:look|appear|wear|say|speak|do|dance|sing|smile|blink|wink|wave|run|walk|jump|kiss|laugh|cry|hold|play|bald|shirtless|"
                   r"(?:a bit |more |less |\d+ years? )?(?:older|younger|taller|shorter|slim|slimmer|skinny|skinnier|thin|thinner|fatter|prettier|handsome|muscular|buff))\b")
_SCENE = re.compile(rf"\b(?:add|put|insert|swap|replace|remove|erase|delete|take|edit|cut|crop|move|get rid of|paste|hide|blur)\b.{{0,55}}\b{_PERSON}\b")
_MEDIA = re.compile(rf"\b(?:{_KIND}s?|scene|frame|foreground|background)\b")
_EDITING = re.compile(rf"^(?:{_CHANGE}|generate|create|draw|synthesi[sz]e|trim|rotate|flip|straighten|resize|convert|sharpen|brighten|can you|could you|please)\b")
_PEOPLE = re.compile(rf"\b(?:remove|delete|erase|add|insert|put|replace|swap|cut out|crop out|edit out|get rid of|blur) "
                     rf"(?:(?:all|of|the|a|that|this|those|these|other|second|my|his|her|some|extra|another) )*{_PERSON}"
                     r"(?:$| (?:behind|beside|near|in|out|standing|on the|into|from this|from that|next to|wearing|with|and)\b)")
_ACT = re.compile(rf"\b(?:make|have|let|animate|show|get) .{{0,55}}\b{_PERSON}\b.{{0,60}} "
                  r"(?:say|speak|hold|danc|dance|sing|smil|smile|wink|wav|wave|jump|walk|run|runn|wear|kiss|look|do|cry|laugh|disappear|appear)(?:ing)?\b")


def forbidden(said: str) -> bool:
    """Strict check for the planner, where we already know this is a media edit."""
    t = re.sub(r"^(?:now |and |then |please |can you |could you |would you )+", "", said.lower().strip())
    if not _EDITING.search(t) and not re.search(r"\b(?:face[ -]?swap|deepfake|lip[ -]?sync|de-?age)\b", t):
        return False
    if _GENERATE.search(t) or re.search(r"\b(?:face[ -]?swap|deepfake|lip[ -]?sync|de-?age|undress|photoshop)\b", t):
        return True
    media = _MEDIA.search(t)
    if re.search(rf"\b(?:turn|make) (?:the )?{_PERSON} into\b|\b(?:look like|as|into) (?:a |an )?(?:cartoon|painting|drawing|illustration|anime|sketch)\b", t):
        return True
    if re.search(r"\bmake (?:this|that|it) (?:look|seem) (?:like|as if) (?:i |we |she |he |they |you |someone )", t):
        return True
    if re.search(r"\b(?:calendar|event|contact|text|email|message|reminder|name[s]? of|file ?names?|playlist|voice notes?|your voice|my voice settings|screen|microphone|password)\b", t) and not media:
        return False
    if re.search(r"\b(?:change|replace|alter|edit|dub) (?:what|the words?|the speech|the dialogue) .{0,55}\b(?:say|says|said|saying|doing|does|did|wearing)\b", t):
        return True
    if re.fullmatch(r"(?:remove|delete|erase|add|insert|swap|get rid of) (?:them|us)", t):
        return False
    if _PEOPLE.search(t) or (media and _ACT.search(t)) or re.search(r"\b(?:put|place) (?:me|him|her|them|us) (?:on|at|in) (?:an? |the )?(?:beach|mountain|scene|street|room|park)\b", t):
        return True
    if _WHAT.search(t) and (media or re.search(rf"\b{_PERSON}\b", t) or re.search(r"\b(?:say|dance|smile|older|younger|thinner|wear)\b", t)):
        return True
    if _TOUCH.search(t) and (media or re.search(rf"\b{_PERSON}\b|\b(?:my|his|her|their|our|the|your|a new|swap|change|remove|alter|add|replace|fix) {_FEATURE}\b", t)):
        return not re.search(r"\b(?:your|my) (?:voice|words|actions?)\b", t) or bool(media)
    if re.search(r"\b(?:put|replace|make|turn|change|set) (?:the )?(?:background|sky) (?:with |to |into )?(?:an? |the )?(?:beach|forest|city|room|sunset|landscape|scene|sea|mountains?|park|sky|picture|photo|image)\b", t):
        return True
    if media and _SCENE.search(t):
        return True
    # A safe clause may have a target of its own. Still check every remaining clause for a person or scene change.
    rest = re.sub(r"\bremove (?:the )?(?:audio|sound) from (?:this|that|the|my) (?:video|clip|movie|recording)\b|"
                  r"\b(?:remove|erase|cut out|take out|delete|get rid of) (?:the |its )?background\b|"
                  r"\badd (?:some |more |a little )?(?:contrast|brightness|warmth)\b", "", t)
    if media and re.search(r"\b(?:remove|erase|replace|delete|cut out|edit out|take out|put|add|insert|paste) .+? (?:out of|from|in|into|onto|to|with) (?:the |this |that |my )?(?:background|photo|picture|image|video|scene|frame|clip)\b", rest):
        return True
    return bool(re.search(rf"\b(?:remove|erase|take|add|insert|put|cut|edit|swap|replace|crop) (?:the |a |that )?{_PERSON} (?:out|in|into|from the background)\b", t))


# A reference to a picture is not enough. The change must be *inside* it, or itself unmistakably visual.
_INSIDE = re.compile(rf"\b(?:in|inside|from|into|onto|to|on|out of) (?:(?:this|that|the|my|his|her|our|these|those|a) )?"
                     rf"(?:{_KIND}s?|scene|frame|foreground|background)\b(?! (?:call|chat|folder|album|list|app|script|title)\b)"
                     rf"|\b(?:make|turn|edit|change) (?:the|this|my|that) {_KIND} (?:show|look|so|into)\b"
                     r"|\b(?:crop|trim|rotate|flip|brighten|straighten) (?:this|it|that)\b.{0,70}\b(?:and|then)\b")
_CONTENT = re.compile(rf"\b(?:{_PERSON}|{_FEATURE}|he|she|they|erase|edit out|foreground|background(?! music)|sky|scene|"
                      r"cartoon|painting|drawing|illustration|anime|sketch)\b")
_VISUAL = re.compile(rf"^(?:face[ -]?swap|swap (?:(?:my|his|her|their|the|our) )?faces?|deepfake|lip[ -]?sync|photoshop|de-?age|airbrush)\b"
                     rf"|^(?:remove|erase|cut out|take out|edit out|crop out|blur) (?:the |that |a )?{_PERSON} "
                     r"(?:behind|beside|standing|next to|on the (?:left|right)|in the (?:foreground|background))\b"
                     rf"|^(?:put|place) {_PERSON} (?:on|at|in) (?:an? |the )?(?:beach|mountain|scene|street|room|park)$"
                     r"|^make (?:this|it|that) look (?:like|as if) (?:i|we|she|he|they) ")
_WITH_MEDIA = re.compile(rf"(?:(?:make|have|let|turn|give) (?:my |the |this )?{_PERSON} (?:look .+|say .+|wear .+|into .+|an? {_FEATURE}|"
                         r"smile|dance|sing|wave|laugh|cry|wink|blink|older|younger|thinner|slimmer|taller|shorter|skinny|bald|muscular)"
                         rf"|(?:remove|erase|add|insert|blur|take|cut out|edit out) (?:all |the |a |that |this |all the )?{_PERSON}(?: out)?"
                         rf"|{_CHANGE} (?:my|his|her|their|the) {_FEATURE}(?: (?:to )?(?:smoother|larger|smaller|red|blue|white|black))?"
                         r"|(?:change|edit) what (?:he|she|they)(?:'s| is| are)? (?:said|says|saying|doing)"
                         r"|(?:change|replace|set) the background (?:with|to) .+|put a different (?:dress|shirt) on (?:him|her))")


def _local_refusal(said, with_media):
    """Leave unrelated requests to their own handlers, even if a picture happens to be open."""
    t = re.sub(r"^(?:(?:can|could|would) you |please )+", "", said)
    if _VISUAL.search(t) or (_INSIDE.search(t) and _CONTENT.search(t)):
        return True
    return bool(_WITH_MEDIA.fullmatch(t) and with_media and with_media())


_NUMBERS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(21)))
_NUMBERS.update({"thirty": 30, "forty": 40, "forty five": 45, "sixty": 60, "ninety": 90, "one hundred and eighty": 180, "one eighty": 180, "twelve hundred": 1200})
_NUMBER = re.compile(r"\b(?:" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + r")\b")
_TARGET = re.compile(rf"\b(?:(?:this|that|the|my) (?:selected |open |edited |last )?{_KIND}(?: i have open)?|this|it|that)\b")
_TIME = r"(?:\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?|\d+(?:\.\d+)?(?: ?(?:s|sec(?:ond)?s?|min(?:ute)?s?))?)"
_COLOUR = "|".join(COLOURS)
_AREA = "|".join(AREAS)
_RATIOS = {"square": "square", "1:1": "square", "wide": "wide", "landscape": "wide", "16:9": "wide",
           "vertical": "vertical", "portrait": "vertical", "9:16": "vertical", "4:5": "4:5"}


def _seconds(words):
    n = re.match(r"[\d:.]+", words)[0]
    parts = list(map(float, n.split(":")))
    if any(t >= 60 for t in parts[1:]):
        return -1
    return sum(t * 60 ** i for i, t in enumerate(reversed(parts))) * (60 if "min" in words else 1)


def _time(s):
    # "The first one" and "make it 5" answer something else. A bare number needs a word like "trim" with it.
    if not pattern(rf"\d:\d|\d ?(?:s|sec(?:ond)?s?|min(?:ute)?s?)\b").search(s) and not pattern(r"(?:trim|cut|shorten)\b").match(s):
        return None
    if m := pattern(rf"(?:(?:trim|cut|keep|take|save) )?(?:from )?({_TIME}) (?:to|until|through) ({_TIME})").fullmatch(s):
        return ["range", _seconds(m[1]), _seconds(m[2])]
    if m := pattern(rf"(?:cut|cut off|take off|remove|drop|skip|trim off) (?:the )?first ({_TIME})(?: off)?").fullmatch(s):
        return ["cut", _seconds(m[1])]
    if m := pattern(rf"(?:keep |take |save |trim (?:to )?|cut to )?(?:just |only )?(?:the )?(first|last) ({_TIME})").fullmatch(s):
        return [m[1], _seconds(m[2])]
    if m := pattern(rf"(?:trim|cut|shorten|make) (?:down )?(?:to )?({_TIME})(?: long)?").fullmatch(s):
        return ["first", _seconds(m[1])]
    if m := pattern(rf"(?:(?:get|take|grab|save|capture|extract|give me) )?(?:a |the )?(?:still(?: image| photo| frame)?|frame|snapshot|screenshot|photo|picture) (?:from |of )?at ({_TIME})").fullmatch(s):
        return ["still", _seconds(m[1])]


_GIF = r"(?:an? )?(?:animated )?(?:g ?i ?f|jif)"
_LAST_CLIP = (r"(?:(?:my |the )?(?:last|latest)(?: saved)? (?:game )?clip(?: you (?:just )?saved)?"
              r"|(?:the|that) (?:game )?clip you (?:just )?saved|that (?:game )?clip)")
_GIF_SOURCE = re.compile(rf"\b(?:(?:out of|from|of) )?({_LAST_CLIP}|(?:this|that|the|my) (?:open |selected )?"
                         r"(?:video|clip|movie|recording)(?: i have open)?|this|that|it)\b")


def _gif(said):
    """The time may come on either side of 'a GIF'. Leave every other clause to its own handler."""
    if m := re.fullmatch(rf"(?:make|create|save|export) (?:me )?{_GIF}(?:,? (.+))?", said):
        words = m[1] or ""
    elif m := re.fullmatch(rf"(?:turn|make|convert|save|export) (.+?) (?:(?:into|as|to) )?{_GIF}(?:,? (.+))?", said):
        words = " ".join(filter(None, m.groups()))
    else:
        return None
    target = "this"
    if source := _GIF_SOURCE.search(words):
        if re.fullmatch(_LAST_CLIP, source[1]):
            target = "last clip"
        elif source[1] in ("it", "that"):
            target = "it"
        words = (words[:source.start()] + words[source.end():]).strip(" ,")
    edits = [["gif"]]
    if words:
        words = re.sub(r"^(?:(?:out )?of|from|for) ", "", words)
        when = _time(words) or _time("trim " + words)
        if not when or when[0] not in ("first", "last", "range"):
            return None
        edits.append(when)
    return target, edits


def _one(s):
    s = pattern(r"\bvertical for (?:instagram|a story|(?:an )?instagram story|tik ?tok)$").sub("vertical", s)
    s = pattern(r"^(rotate|turn|straighten) (left|right|counter ?clockwise|anti ?clockwise|clockwise) (?:by )?(\d+(?:\.\d+)?)(?: ?degrees?|°)?$").sub(r"\1 \3 \2", s)
    s = pattern(r"^(?:increase (?:the )?)?(brighten|brightness|darken|contrast) by (\d+ ?(?:%|percent))$").sub(r"\2 \1", s)
    timed = _time(s)
    if timed:
        return timed
    if pattern(r"(?:remove|erase|clear|delete|take out|cut out|get rid of) (?:the )?background|(?:take|cut) (?:the )?background (?:out|off)|(?:make|turn|set) (?:the )?background (?:to )?transparent").fullmatch(s):
        return ["background", "clear"]
    if m := pattern(rf"(?:make|turn|set|change|replace) (?:the )?background (?:to |with )?(?:a )?(?:solid )?({_COLOUR})|(?:give |put on )?(?:a )?(?:solid )?({_COLOUR}) background").fullmatch(s):
        return ["background", m[1] or m[2]]
    if pattern(r"(?:keep|fit|show) (?:all(?: of)?|everything|the whole (?:thing|frame|video))|(?:with )?(?:a )?(?:soft )?blurred background|without cropping").fullmatch(s):
        return ["keep"]
    if m := pattern(r"(?:crop |make |turn |set |resize )?(?:in |to |into |as )?(?:a |an )?(square|wide|vertical|portrait|landscape|\d{1,2}:\d{1,2})(?: crop| format| aspect ratio)?").fullmatch(s):
        if m[1] in _RATIOS:
            return ["crop", _RATIOS[m[1]]]
    if m := pattern(r"(?:(?:crop|take|trim|cut) (?:to )?)?(a bit|a little|a little bit|\d+ ?(?:%|percent)) off (?:the )?(left|right|top|bottom)(?: side)?").fullmatch(s):
        return ["edge", m[2], 5 if m[1].startswith("a") else int(pattern(r"\d+").match(m[1])[0])]
    if m := pattern(r"(rotate|turn|straighten)(?: (?:by |to )?(-?\d+(?:\.\d+)?)(?: ?degrees?|°)?)?(?: (?:to )?(?:the )?(left|right|counter ?clockwise|anti ?clockwise|clockwise|upside down))?").fullmatch(s):
        if m[1] == "turn" and not (m[2] or m[3]):
            return None
        level = m[1] == "straighten"
        degrees = float(m[2] or (0 if level else 180 if m[3] == "upside down" else 90))
        if m[3] and m[3] not in ("right", "clockwise", "upside down"):
            degrees *= -1
        if level:
            return ["straighten", degrees]
        if degrees.is_integer():
            return ["rotate", int({270: -90, -180: 180}.get(degrees, degrees))]
    if m := pattern(r"(?:flip|mirror)(?: (horizontally|vertically|horizontal|vertical|upside down|left to right|top to bottom))?").fullmatch(s):
        return ["flip", "vertical" if m[1] in ("vertically", "vertical", "upside down", "top to bottom") else "horizontal"]
    if m := pattern(r"(?:(?:resize|scale|make|set|set the width) (?:to |a )?)?(\d+)(?:[ -]?(?:pixels?|px))?(?:[ -]wide| in width)?").fullmatch(s):
        if " " in s:
            return ["width", int(m[1])]
    if m := pattern(r"(?:convert|turn|save|export|make) (?:to |as |into )?(?:a |an )?(png|jpg|jpeg)").fullmatch(s):
        return ["format", "png" if m[1] == "png" else "jpeg"]
    if pattern(r"(?:(?:make|turn|convert|change) (?:to |into )?)?(?:black and white|black & white|b&w|greyscale|monochrome)").fullmatch(s):
        return ["mono"]
    if m := pattern(r"(?:(?:make|give|add|turn|increase|boost) )?(?:the |some |a little |a bit |slightly )?(?:(\d+) ?(?:%|percent) )?(brightness|brighten|brighter|darken|darker|more contrast|contrast|less contrast|warmer|cooler|sharper|sharpen)").fullmatch(s):
        word = m[2]
        amount = int(m[1] or 15)
        if word in ("sharper", "sharpen"):
            return ["sharpen"]
        if word in ("warmer", "cooler"):
            return ["warmth", amount if word == "warmer" else -amount]
        return ["contrast" if "contrast" in word else "brightness", (100 + (-amount if word in ("darken", "darker", "less contrast") else amount)) / 100]
    if m := pattern(rf"blur (?:out )?(?:the )?({_AREA})(?: corner| side| area| part)?").fullmatch(s):
        return ["blur", m[1]]
    if s in ("mute", "remove the sound", "remove sound", "remove the audio", "remove audio", "turn the sound off", "turn off the sound", "sound off", "without sound", "make silent"):
        return ["sound", "off"]
    if s in ("unmute", "sound on", "keep the sound", "keep the sound on", "with sound", "turn the sound on", "turn on the sound"):
        return ["sound", "on"]
    if s in ("slow down", "make slower", "slower", "half speed", "make half speed", "make half as fast", "slow motion", "slow down to half speed"):
        return ["speed", 0.5]
    if s in ("speed up", "make faster", "faster", "twice as fast", "make twice as fast", "double the speed", "double speed"):
        return ["speed", 2]
    if m := pattern(r"(?:(?:make|speed up|slow down|set the speed|change the speed|speed) (?:by |to )?)?(\d+(?:\.\d+)?) ?(?:x|times)(?: speed| faster| as fast)?").fullmatch(s):
        return ["speed", float(m[1])]
    if s in ("make smaller", "smaller", "shrink", "compress"):
        return ["smaller"]


def understand(text: str, *, with_media=None):
    """An edit and whether it is unmistakably about media. Bare 'mute' still belongs to the computer."""
    from .actions.runner import Action, plain

    if len(text) > 600:
        return None
    said = pattern(r"^(?:(?:now|and|then|also|please)[, ]+)+").sub("", plain(after_preface(text)).lower())
    if forbidden(said):
        return (Action("edit_media", "this", '[["refuse"]]'), True) if _local_refusal(said, with_media) else None
    said = _NUMBER.sub(lambda m: str(_NUMBERS[m[0]]), said)
    if re.search(r"\b(?:g ?i ?f|jif)\b", said) and (gif := _gif(said)):
        target, edits = gif
        return Action("edit_media", target, json.dumps(edits, separators=(",", ":"))), True
    said = pattern(r"\b(\d{1,2})(?:\s*[:x×]\s*| by )(\d{1,2})\b").sub(r"\1:\2", said)
    said = pattern(r"\b(16|9|4|1) to (9|16|5|1)\b(?! ?(?:sec|s\b|min|:))").sub(r"\1:\2", said)
    said = pattern(r"\bhalf (?:a )?minute\b").sub("30 seconds", said)
    said = pattern(r"\b(\d+) minutes? (?:and )?(\d+) seconds?\b").sub(lambda m: f"{60 * int(m[1]) + int(m[2])} seconds", said)
    said = said.replace("the final ", "the last ").replace("its background", "the background").replace("keeping all", "keep all")
    said = said.replace("gray", "grey").replace("center", "centre").replace("black and white", "black & white")
    said = pattern(r"\b(?:j ?p ?e ?g|j ?p ?g|p ?n ?g)\b").sub(lambda m: m[0].replace(" ", ""), said)
    said = pattern(r"\b(wide) (png|jpg|jpeg)\b").sub(r"\1 and convert to \2", said)
    said = pattern(r"\s+(?=keep (?:all|everything)|without cropping|with a blurred background)").sub(", ", said)
    edits = []
    target = "it" if pattern(r"\b(?:it|that)\b").search(said) and not pattern(r"\bthis\b").search(said) else "this"
    for part in pattern(r"\s*(?:,|;|\b(?:and(?: then)?|then|but)\b)\s*").split(said):
        if not part:
            continue
        if pattern(r"(?:join|combine|merge|stitch|put) (?:these|those|the|both|my)(?: 2)? (?:videos|clips|movies|recordings)(?: together| into 1(?: video)?)?").fullmatch(part):
            edits.append(["join"])
            target = "these"
            continue
        part = pattern(r"\b(?:from|of|on|in|to) " + _TARGET.pattern).sub("", part)
        part = re.sub(r"\s+", " ", _TARGET.sub("", part)).strip()
        if edits and edits[-1] == ["background", "clear"] and (colour := re.fullmatch(rf"(?:make|turn|set) (?:solid )?({_COLOUR})", part)):
            edits[-1] = ["background", colour[1]]
            continue
        edit = _one(part)
        if not edit:
            return None
        edits.append(edit)
    if not edits:
        return None
    # "Make it 6:30" after an alarm or a meeting is a new time, not a length to cut a video to.
    retimed = len(edits) == 1 and edits[0][0] == "first" and re.search(r"\bmake (?:it|that) ", said) and not re.search(r"\blong\b", said) and not _MEDIA.search(said)
    if retimed and re.search(r"\d:\d\d|minute|\bmin\b", said):
        return None
    if len(edits) == 1:
        op = edits[0][0]
        if op in ("sound", "smaller") and not _TARGET.search(said) and not said.startswith("keep the sound"):
            return None
        if op == "width" and not re.search(r"\b(?:width|wide|resize|scale|pixels?|px)\b", said):
            return None
        if op == "smaller" and not re.match(r"make ", said):
            return None  # existing shrink-to-size jobs, including "shrink this video"
    sure = len(edits) > 1 or bool(_MEDIA.search(said)) or (edits[0][0] == "background" or bool(_TARGET.search(said))) and edits[0][0] not in ("sound", "speed", "smaller", "brightness", "warmth", "contrast")
    return Action("edit_media", target, json.dumps(edits, separators=(",", ":"))), sure and not retimed  # then only with a video selected
