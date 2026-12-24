"""Everyday requests about email, the recycle bin and the app in front, with no model call: "any emails from Ms Dina?",
"what did Abbas say in his email?", "empty the recycle bin", "undo", "new tab".

Only what can't be taken another way. Everything else is left to a model.
"""
from __future__ import annotations

import re

_MAIL = r"(?:e-?mails?|mail)"
# A person, as in "Ms Dina" or "Omar Dean": not "my teacher", "the bank" or "yesterday".
_NAME = (r"(?P<who>(?!(?:my|the|a|an|your|our|his|her|their|this|that|these|those|some\w*|any\w*|every\w*|no|people|who|it|me|you|he|she|they|we|"
         r"today|yesterday|tomorrow|last|earlier|school|work|home|and|or|teachers?|friends?|family|classmates|students|important|real)\b)[^\W\d_][\w'.-]*"
         r"(?: (?!(?:about|on|in|to|with|and|or|since|regarding|saying|that|from|for|today|yesterday|this|last|yet|email\w*|mail)\b)[^\W\d_][\w'.-]*){0,2})")
_NEWEST = r"(?:latest|last|newest|most recent|recent|new)"
_FROM = re.compile(rf"(?:(?:do i have|have i got|did i get|have i had|are there|is there|got|check for|look for|find|show me|show) )?(?:any |an |the )?(?:{_NEWEST} |unread )?{_MAIL} from {_NAME}(?: yet| today| recently)?|"
                   rf"(?:did|has) {_NAME.replace('?P<who>', '?P<who2>')} (?:e-?mail(?:ed)?|sent) me(?: (?:an? |any )?{_MAIL})?(?: back)?(?: yet| today| recently)?")
_SAYS = re.compile(rf"(?:read|tell|give)(?: me)?(?: out)? (?:the |my )?(?:{_NEWEST} )?{_MAIL} from {_NAME}|read(?: me)?(?: out)? {_NAME.replace('?P<who>', '?P<who2>')}'s? (?:{_NEWEST} )?{_MAIL}|"
                   rf"what (?:does|did) (?:the |that |my )?(?:{_NEWEST} )?{_MAIL} from {_NAME.replace('?P<who>', '?P<who3>')} say|"
                   rf"what (?:does|did) {_NAME.replace('?P<who>', '?P<who4>')} (?:say|write|want)(?: to me)? in (?:his|her|their|the|that) (?:{_NEWEST} )?{_MAIL}|"
                   rf"what did {_NAME.replace('?P<who>', '?P<who5>')} e-?mail me(?: about)?")
_NEWEST_ONE = re.compile(rf"(?:read|check|what(?:'s| is))(?: me)?(?: out)? (?:my |the )?{_NEWEST} {_MAIL}(?: say)?|what does (?:my |the )?{_NEWEST} {_MAIL} say")
_HOW_MANY = re.compile(rf"how many (?:unread |new )?{_MAIL}(?: do i have| have i got| are there)?(?: unread)?|(?:do i have|have i got) unread {_MAIL}|who(?:'s| has)? e-?mailed me")
_DELETE = re.compile(rf"(?:delete|bin|get rid of) (?:the |that )?(?:{_NEWEST} )?{_MAIL} from {_NAME}|(?P<that>delete (?:that|this) {_MAIL})")

_SAVE = re.compile(rf"(?:save|download)(?: me)? (?:the |that |all the )?(?:attachments?|attached files?|files?)(?: attached)? (?:from|in|on|to) (?:"
                   rf"(?:the |my |that )?(?:{_NEWEST} )?{_MAIL} (?P<way>from|to|i sent(?: to)?) {_NAME}|{_NAME.replace('?P<who>', '?P<who2>')}'s? (?:{_NEWEST} )?{_MAIL}|"
                   rf"(?:the |my )?{_NEWEST} {_MAIL})")
_BIN = re.compile(r"(?:empty|clear|clear out|clean out)(?: out)? (?:the |my )?(?:recycle bin|recycling bin|recycling|trash(?: can)?|rubbish bin|bin)(?: on (?:my|the) (?:pc|computer|laptop))?")
_IN_BIN = re.compile(r"(?:what(?:'s| is)|how much is|is there anything) in (?:the |my )?(?:recycle bin|trash(?: can)?|bin)")

_THIS = r"(?: (?:this|that|it))?"
_KEYS = [(re.compile(said), keys, reply) for said, keys, reply in (
    (rf"copy{_THIS}(?: text)?", "ctrl+c", "Copied."), (rf"paste{_THIS}(?: here| in here)?", "ctrl+v", "Pasted."), (rf"cut{_THIS}(?: out)?", "ctrl+x", "Cut."),
    (r"undo", "ctrl+z", "Undone."), (r"redo", "ctrl+y", "Redone."), (r"select (?:all|everything|it all)", "ctrl+a", "All selected."),
    (r"save (?:this|the|my) (?:file|document|doc|work|essay|page)|save my work", "ctrl+s", "Saved."),
    (r"(?:open )?(?:a )?new (?:browser )?tab", "ctrl+t", "New tab."), (r"(?:re-?open|bring back|open)(?: up)? (?:the |that |my )?(?:last|closed|last closed) tab(?: again| i closed)?", "ctrl+shift+t", "It's back."),
    (r"next tab|go to the next tab", "ctrl+tab", "Next tab."), (r"(?:previous|last) tab|go to the previous tab", "ctrl+shift+tab", "Previous tab."),
    (r"(?:refresh|reload)(?: (?:the|this) (?:page|tab|website|site))?", "f5", "Refreshed."),
    (r"go back (?:a|one) page|go back to the (?:last|previous) page", "alt+left", "Back a page."), (r"go forward (?:a|one) page", "alt+right", "Forward a page."),
    (r"(?:go |make (?:it|this) |exit |leave |come out of |get out of )?full ?screen", "f11", "Done."),
    (r"(?:scroll|page) down(?: a bit| a little| a page| the page)?", "page down", "Further down."), (r"(?:scroll|page) up(?: a bit| a little| a page| the page)?", "page up", "Further up."),
    (r"(?:scroll|go) to the (?:top|start)(?: of the page)?", "ctrl+home", "At the top."), (r"(?:scroll|go) to the (?:bottom|end)(?: of the page)?", "ctrl+end", "At the end."),
    (r"(?:press|hit) (?P<key>escape|esc|space|the space ?bar|tab|enter|return|backspace)", "", "Pressed."))]


def _said(name: str, text: str) -> str:
    """The name with the capitals it had."""
    at = text.lower().find(name)
    return text[at:at + len(name)] if at >= 0 else name


def asked(text: str) -> list | None:
    """The one Action this asks for, in a list, or None. The words to say with a key press are in its `subject`."""
    from .runner import Action, tidy

    text = tidy(text.replace("’", "'"))
    t = text.lower()
    if len(t.split()) > 14:
        return None
    who = lambda m: next((_said(v, text) for k, v in m.groupdict().items() if v and k.startswith("who")), "")
    m = _SAYS.fullmatch(t)
    if m:
        return [Action("email_read", who(m))]
    m = _FROM.fullmatch(t)
    if m:
        return [Action("email_search", who(m), text="inbox", count=3)]
    if _NEWEST_ONE.fullmatch(t):
        return [Action("email_read")]
    if _HOW_MANY.fullmatch(t):
        return [Action("email_unread", count=5)]
    m = _DELETE.fullmatch(t)
    if m:
        return [Action("email_delete", who(m))]
    m = _SAVE.fullmatch(t)
    if m:
        return [Action("email_save", who(m), to="inbox" if m["way"] in (None, "from") else "sent")]
    if _BIN.fullmatch(t):
        return [Action("recycle_bin", "empty")]
    if _IN_BIN.fullmatch(t):
        return [Action("recycle_bin", "look")]
    for rx, keys, reply in _KEYS:
        m = rx.fullmatch(t)
        if m:
            key = (m.groupdict().get("key") or "").replace("the ", "")
            return [Action("press_keys", keys or ("space" if key.startswith("space") else key), subject=reply)]
    return None
