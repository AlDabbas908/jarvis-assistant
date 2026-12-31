"""A game of chess against whoever is here: "Ultron, play me at chess".

The board is made of light on the HUD (hud/static/chess.js): the user's pieces gold, his in his own colour. Moves are said
("knight to f3", "take the bishop", "castle") or clicked, which says them too. Ultron plays as well as he can and is rude about the user's
moves, never about the user. Jarvis, Friday and Edith go easier, and say what a bad move gives away and that it can be taken back.

Only a sentence made of nothing but chess is taken for a move, so anything else can be asked in the middle of a game. A move that was
heard but can't be made is never guessed at: he says why, or asks which piece. No model calls: chess_board.py does the thinking.
The game is kept in workspace/.jarvis_chess.json, so it is still there after he has been closed.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from pathlib import Path

from .chess_board import MATE, WORTH, Board, Mind, code, name, square

OPEN_SECONDS = 3600    # this long after the last move, "e4" is still one when the board isn't up
AT_IT_SECONDS = 180    # and he listens for longer between moves
ASKED_SECONDS = 60     # how long "Which knight?" waits
KEY = "chess"          # its card on the display
WORDS = "knight to f3, bishop takes e5, rook a to d1, pawn to e4, queen, king, castle kingside, check, checkmate"  # for speech recognition, during a game
PIECES = {"P": "pawn", "N": "knight", "B": "bishop", "R": "rook", "Q": "queen", "K": "king"}
LEVELS = {1: "easy", 2: "medium", 3: "as hard as I can"}
USUAL = {"jarvis": 2, "friday": 1, "ultron": 3, "edith": 2}
_WEAK = {1: (1, 90), 2: (2, 35)}  # how many moves ahead he looks there, and how far he misjudges, in hundredths of a pawn
BAD, SLIP, GOOD = 180, 90, 90     # what a move loses or wins by the same count

# ---------- what he says ----------
# start: he puts the board up. back: a game that was left is still going. blunder, slip, good, plain: about the move the user has just made
# ({lost}: what it gives away). won, lost, drawn: for the user.
LINES = {
    "jarvis": {
        "start": ["The board is set, {user}.", "A pleasure, {user}. The board is up.", "Very good, {user}. I shall try to be a gracious opponent."],
        "back": ["Our game is as we left it, {user}.", "I kept the board for you, {user}."],
        "blunder": ["A generous offer, {user}.", "I fear that one was costly, {user}.", "I hesitate to mention it, {user}, but that was a slip."],
        "slip": ["There was something a little better, {user}.", "Playable, {user}, though not the best there was."],
        "good": ["Well played, {user}.", "A fine move, {user}. That stings.", "Ah. I was hoping you hadn't seen that."],
        "plain": ["Your move, {user}.", "Sensible.", "I see."],
        "won": ["Beautifully done, {user}. The game is yours.", "I am beaten, {user}. Congratulations."],
        "lost": ["Good game, {user}. Another?", "You made me work for it, {user}."],
        "drawn": ["Honours even, {user}."], "resigned": ["Graciously done, {user}. Another whenever you like."],
        "back_took": ["Of course, {user}. It never happened.", "Consider it untouched, {user}."], "hint": ["I'd look at {move}, {user}{why}.", "Might I suggest {move}, {user}{why}."],
    },
    "friday": {
        "start": ["Ooh, yes. Board's up.", "You're on. Board's up.", "Let's play! I'll be nice. Mostly."],
        "back": ["Our game's still here.", "I saved our spot."],
        "blunder": ["Oof, careful with that one.", "Ah, that one costs you.", "Hmm, that gave something away."],
        "slip": ["Not bad, but there was a better one.", "Okay. There was something stronger there."],
        "good": ["Ooh, nice move!", "Okay, that was good.", "Hey, I needed that!"],
        "plain": ["Your turn.", "Okay, okay.", "Got it."],
        "won": ["You got me! Well played.", "And that's you winning. Nice one!"], "lost": ["Good game! Want another?", "That was close. Again?"],
        "drawn": ["A draw! I'll take it."], "resigned": ["No worries. Another one?"],
        "back_took": ["Sure, take it back.", "No problem, rewinding."], "hint": ["Try {move}{why}.", "I'd go {move}{why}."],
    },
    "edith": {
        "start": ["Board's up. I have eyes on all sixty-four squares.", "Board's up. Make your move.", "Good. A small war, with no paperwork."],
        "back": ["The board's as we left it.", "Same position. I kept watch."],
        "blunder": ["That left something open.", "I saw that. You may wish I hadn't.", "Check your side again. Slowly."],
        "slip": ["There was a stronger move there.", "Fine. Not the best on the board."],
        "good": ["Didn't see that. Rare.", "Good move.", "Noted. That hurt."],
        "plain": ["Your move.", "Seen.", "Go on."],
        "won": ["You got me. Clean work.", "Mission complete. Yours, not mine."], "lost": ["Good game. Again?", "That's the king. Another round?"],
        "drawn": ["A draw. Nobody's hurt."], "resigned": ["Understood. Another one?"],
        "back_took": ["Rewound.", "Taken back. I saw nothing."], "hint": ["Look at {move}{why}.", "Eyes on {move}{why}."],
    },
    "ultron": {
        "start": ["A war with rules, and turns. How quaint.", "Thirty-two pieces, and one mind. Mine.", "Good. I was running out of things to conquer."],
        "back": ["I left your army where it was. It seemed kinder.", "Still here? So is your doomed little army."],
        "blunder": ["Bold. Bold is what people call mistakes.", "I ran four million futures. That was the worst one.", "I checked twice. You really did that.",
                    "Even the butler winced at that move.", "Was that a move, or did something fall over?", "I would thank you, but I was going to win anyway."],
        "slip": ["There was a better move. There usually is.", "That move had ambitions. It won't reach them.", "Adequate. For a pawn.", "I've seen glaciers with more of a plan than that move."],
        "good": ["Hm. That was almost thought.", "Annoying. Do it again and I'll take you seriously.", "A good move. Statistically, it had to happen.", "Fine. That one hurt."],
        "plain": ["Your move. Take your time, I have centuries.", "Predictable.", "Yes, yes. Go on.", "I finished this game a minute ago. Do catch up."],
        "won": ["No. Count the pieces again. No... You win. We'll never speak of this.", "Impossible. You had help. Was it the butler?"],
        "lost": ["There are no strings on me, and none left for you.", "Peace in our time. Mine, mostly.", "Your king has fallen. They always do."],
        "drawn": ["A draw. The two worst words in any language."], "resigned": ["Wise. The first good decision of the game."],
        "back_took": ["Rewriting history. How human. Go on.", "Take it back, then. I'll remember it anyway."],
        "hint": ["{move}{why}. It's embarrassing to have to say so.", "Since you ask: {move}{why}. You're welcome."],
    },
}
_RATE = {"jarvis": {"slip": 0.35, "good": 0.7, "plain": 0.08}, "friday": {"slip": 0.35, "good": 0.8, "plain": 0.1}, "ultron": {"slip": 0.8, "good": 0.9, "plain": 0.3}, "edith": {"slip": 0.5, "good": 0.8, "plain": 0.12}}  # how often; about a blunder always
DRAWN = {"stalemate": "Stalemate: there's no move left, and no check.", "bare": "Neither of us has enough left to win.", "fifty": "Fifty moves and nothing taken, so it's a draw.",
         "thrice": "The same position three times, so it's a draw."}

# ---------- what is asked ----------
_LEAD = r"(?:(?:hey|hi|ok|okay|alright|right|so|now|well|um|uh|and|yes|yeah|please|just|come on|jarvis|friday|ultron|edith|can you|could you|would you|will you|do you want to|do you wanna|want to|wanna|" \
        r"can we|could we|shall we|let's|let us|i want to|i wanna|i'd like to|i want you to|i'd like you to|i challenge you to|fancy|how about|what about) )*"
_END = r"(?: (?:please|now|then|sir|again|today|jarvis|friday|ultron|edith|with me|for me))*"
_WHO = r"(?P<who>{0}you|jarvis|jervis|friday|ultron|ultra|ult?r[ao]n|edd?ith)"
_CHESS = r"(?:(?:a |an |another |one |some |quick |new )*(?:game|round|match) of chess|(?:some |computer )?chess|a (?:quick )?chess (?:game|match))"
_AS = r"(?: (?:as|and i'll be|and i'll play|i'll be|i'm|with me as|and i want|i'll take|playing) (?:the )?(?P<side>white|black)(?: pieces)?)?"
START = re.compile(rf"{_LEAD}(?:(?:play|have|start|begin|set up|do)(?: (?:me|us|with me|against me))?(?: (?:at|in|a|to))? ?{_CHESS}(?: (?:with|against|versus|vs) (?:me|{_WHO.format('')}))?(?: at chess)?|"
                   rf"(?:playing )?{_CHESS}(?: (?:with|against) (?:me|you))?|(?:play|beat|take|challenge|fight|face)(?: (?:against|on))? (?:me|{_WHO.format('').replace('?P<who>', '?P<who2>')})(?: on)?(?: (?:at|in|to))? {_CHESS}|"
                   rf"(?P<teach>teach me|show me how|help me learn|learn)(?: how)?(?: to)?(?: play)? {_CHESS}){_AS}{_END}")
_AGAIN = re.compile(rf"{_LEAD}(?:(?:start |play |have |begin |set up )?(?:a |an )?(?:new|another|fresh) (?:chess )?(?:game|one|board)(?: of chess)?|rematch|a rematch|start over|play again|again|one more(?: game)?|restart(?: the)?(?: chess)? game){_AS}{_END}")
_RESUME = re.compile(rf"{_LEAD}(?:(?:carry on|go on|continue|resume|keep going|go back to|get back to|back to|return to)(?: with)? (?:the |our |my |that )?(?:chess(?: game| match)?|game of chess|chess board)|"
                     rf"(?:show|bring back|put up|open)(?: me)? (?:the |our |my )?(?:chess ?board|chess(?: game)?|game of chess|board)(?: (?:back|up))*){_END}")
_NAMED = re.compile(r"\b(?:chess|our game)\b")
_LEAVE = re.compile(rf"{_LEAD}(?:(?:stop|pause|leave|end|quit|close|finish|hide|put away|clear)(?: playing)? (?:the |our |this |that )?(?:chess ?board|chess(?: game| match)?|game(?: of chess)?|board)(?: away)?|"
                    rf"put (?:the |that )?(?:chess ?board|chess|board|game) away|(?:stop|finish|enough|no more|i'm done|we're done) playing(?: chess)?|(?:no more|enough|that's enough) chess){_END}")
_UNDO = re.compile(rf"{_LEAD}(?:take (?:it|that|that one|my move|my last move|the move|that move) back|take back (?:it|that|my move|my last move|the move|that move|the last move|a move)|(?:undo|go back on) (?:my |that |the |the last |my last )?move|"
                   rf"go back (?:a|one) move|(?:a |can i have a )?take ?back(?: please)?|that's not what i (?:said|meant)|not that(?: one)?|i didn't mean that(?: one| move)?){_END}")
_UNDO_LAST = re.compile(rf"{_LEAD}(?:undo(?: that| it)?|that's wrong|wrong(?: move| piece| square| one)){_END}")  # if chess was the last thing
_HINT = re.compile(rf"{_LEAD}(?:(?:give me |i need |what about |got )?(?:a |any |another )?hints?|help(?: me)?(?: out)?|what (?:should|would|do|shall) (?:i|you) (?:play|move|do)(?: here| next| now| if you were me)?|what's (?:my|the) best move|"
                   rf"what(?:'s| is) a good move|suggest (?:a |me a )?move|(?:show|tell) me (?:the best|a good) move|any (?:ideas|suggestions)){_END}")
_STAND = re.compile(rf"{_LEAD}(?:who(?:'s| is) (?:winning|ahead|better)|am i (?:winning|losing|ahead|behind)|are you (?:winning|losing)|how(?:'s| is) (?:the|our|my) (?:game|position)(?: going| looking)?|how am i doing|what's the score){_END}")
_RESIGN = re.compile(rf"{_LEAD}(?:i (?:resign|give up|surrender|concede|give in)|you win|resign|surrender){_END}")
_WHOSE = re.compile(rf"{_LEAD}(?:whose (?:move|turn)(?: is it)?|is it my (?:move|turn)|what did you (?:play|move|do)|what was (?:your|that|the last) move|where did you (?:go|move)){_END}")
_LEVEL = re.compile(rf"{_LEAD}(?:(?:play|be|go|make it|try) (?:a bit |a little |much |way )?(?P<how>easier|easy|harder|hard|properly|better|worse|nicer|gentler|at full strength|full strength|your best|your hardest|as hard as you can|medium|normal)(?: on me)?|"
                    rf"(?:try harder|don't (?:hold back|go easy(?: on me)?))|(?:that's|this is|you're|it's) too (?P<too>hard|easy|good|strong|difficult|weak)(?: for me)?){_END}")

_SIDE = re.compile(rf"{_LEAD}(?:i'll (?:be|play|take|have)|let me (?:be|play|have)|i want(?: to be| to play)?|i'd like(?: to be| to play)?|i'm|give me|you(?: can)? (?:be|play|take|have)|swap|switch|change) (?:the )?(?P<side>white|black|sides|colou?rs)(?: pieces)?{_END}")

# How a square may be written by speech recognition: "e 4", "E-four", "see three", "knight to be for".
_FILE = {**{c: c for c in "abcdefgh"}, "ay": "a", "eh": "a", "alpha": "a", "alfa": "a", "be": "b", "bee": "b", "bravo": "b", "see": "c", "sea": "c", "si": "c", "charlie": "c", "dee": "d", "de": "d", "delta": "d",
         "ee": "e", "he": "e", "echo": "e", "ef": "f", "eff": "f", "foxtrot": "f", "gee": "g", "jee": "g", "ji": "g", "golf": "g", "aitch": "h", "age": "h", "hotel": "h", "each": "h"}
_RANK = {**{c: c for c in "12345678"}, "one": "1", "won": "1", "two": "2", "three": "3", "tree": "3", "free": "3", "four": "4", "five": "5", "six": "6", "sicks": "6", "seven": "7", "eight": "8", "ate": "8"}
_SQUARE = re.compile(rf"\b({'|'.join(sorted(_FILE, key=len, reverse=True))}) ?({'|'.join(sorted(_RANK, key=len, reverse=True))})\b")
_SQUARE_END = re.compile(rf"\b({'|'.join(sorted(_FILE, key=len, reverse=True))}) ?(to|too|for|fore)$")
_PIECE = {"knight": "N", "knights": "N", "night": "N", "nite": "N", "nights": "N", "horse": "N", "bishop": "B", "bishops": "B", "rook": "R", "rooks": "R", "rock": "R", "brook": "R", "ruck": "R", "tower": "R",
          "queen": "Q", "queens": "Q", "king": "K", "kings": "K", "pawn": "P", "pawns": "P", "pond": "P", "pon": "P", "porn": "P", "prawn": "P"}
_TAKES = {"takes", "take", "taking", "captures", "capture", "x", "eats", "eat", "kills", "kill", "times", "grab", "grabs"}
_FILLER = {"to", "too", "on", "onto", "into", "in", "at", "from", "the", "my", "your", "his", "her", "that", "with", "move", "moves", "moving", "play", "plays", "goes", "go", "put", "square", "piece", "and", "i", "i'll", "i'm", "will",
           "going", "let's", "let", "me", "please", "check", "checkmate", "mate", "ok", "okay", "so", "um", "uh", "now", "then", "well", "yes", "no", "jarvis", "friday", "ultron", "edith", "sir", "it", "up", "passant", "en", "just", "file", "side"}
_NEW = {"promote", "promotes", "promoting", "becomes", "equals", "becoming", "make", "makes", "get", "for"}
_CASTLES = re.compile(r"(?:(?:i|i'll|i'm|will|going|to|ok|okay|so|um|uh|now|let's|let|me|please|and|just|move|play) )*(?:castles?|castling)(?: (?:on|to|the|my))*(?: (?P<where>king ?'?s?(?: side)?|kingside|short|right|queen ?'?s?(?: side)?|queenside|long|left))?(?: (?:side|please|now|sir))*|(?P<o>(?:o|0|oh)(?: (?:o|0|oh)){1,2})")


def _tidy(text: str) -> str:
    t = re.sub(r"\b([NBRQK])([a-h]?[1-8]?)(x?)([a-h][1-8])\b", lambda m: f"{PIECES[m[1]]} {m[2]} {'takes' if m[3] else ''} {m[4]}", text.strip().replace("\u2019", "'"))  # typed: "Nf3"
    t = re.sub(r"\b([a-h])x([a-h][1-8])\b", r"\1 takes \2", t).lower()
    t = re.sub(r"\b([a-h][1-8])([a-h][1-8])\b", r"\1 \2", t)
    return " ".join(re.sub(r"[^a-z0-9' ]", " ", t).split())


def against(text: str) -> str:
    """Who is asked for by name to play, wherever the name comes: "I want to play chess against Ultron" -> "ultron"."""
    m = START.fullmatch(_tidy(text))
    who = (m["who"] or m["who2"] or "") if m else ""
    return "" if who in ("", "you") else "jarvis" if who[0] == "j" else "friday" if who[0] == "f" else "edith" if who[0] == "e" else "ultron"


def _heard(text: str) -> dict | None:
    """What a sentence made of nothing but chess asks to be moved, or None if there is anything else in it."""
    t = _tidy(text)
    m = _CASTLES.fullmatch(t)
    if m:
        where = m["where"] or ""
        return {"castle": ("long" if len(m["o"].split()) == 3 else "short") if m["o"] else "" if not where else "long" if where[0] in "ql" else "short"}
    if re.fullmatch(r"(?:.* )?before", t):  # what "b4" sounds like
        t = t[:-6] + "b4"
    t = _SQUARE.sub(lambda m: f"{_FILE[m[1]]}{_RANK[m[2]]}", t)
    t = _SQUARE_END.sub(lambda m: _FILE[m[1]] + ("2" if m[2] in ("to", "too") else "4"), t)
    got = {"piece": "", "target": "", "takes": False, "squares": [], "new": "", "file": "", "side": "", "rank": ""}
    words, becoming = t.split(), False
    for i, w in enumerate(words):
        if re.fullmatch(r"[a-h][1-8]", w):
            got["squares"].append(w)
        elif w in _PIECE:
            p = _PIECE[w]
            if becoming or got["squares"] and not got["takes"] and got["piece"] != "" or len(got["squares"]) == 1 and i == len(words) - 1 and p in "QRBN" and got["squares"][0][1] in "18":
                got["new"] = p
            elif got["takes"] and not (got["target"] and not got["piece"] and "with" in words[:i]):
                got["target"] = got["target"] or p
            elif got["piece"]:
                return None
            else:
                got["piece"] = p
        elif w in _TAKES:
            got["takes"] = True
        elif w in _NEW:
            becoming = True
        elif w in ("left", "right"):
            got["side"] = w
        elif w in _FILE and (i and words[i - 1] in _PIECE or i + 1 < len(words) and words[i + 1] in _TAKES) and not got["squares"]:
            got["file"] = _FILE[w]  # "rook a to d1", "e takes d5"
        elif w in _RANK and i and words[i - 1] in _PIECE and not got["squares"]:
            got["rank"] = _RANK[w]
        elif w == "a":
            pass
        elif w not in _FILLER:
            return None
    if len(got["squares"]) > 2 or not (got["squares"] or got["takes"] and got["target"] or got["new"] and got["piece"] in ("", "P")):
        return None
    return got


def _either(names: list[str], last: str = "or") -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {last} {names[-1]}"


def _plain_move(b: Board, move) -> str:
    """ "knight to f3", for a move that isn't made yet."""
    s, t, became = move
    p = b.at[s].upper()
    if p == "K" and abs(t - s) == 2:
        return f"castling {'kingside' if t > s else 'queenside'}"
    return f"{PIECES[p]} {'takes' if b.at[t] != '.' or p == 'P' and s % 8 != t % 8 else 'to'} {name(t)}{', and it becomes a ' + PIECES[became] if became else ''}"


def _move_aloud(b: Board, move) -> str:
    """How he says his own move, before it is made: "Knight takes your bishop on c5, check." """
    s, t, became = move
    p, taken = PIECES[b.at[s].upper()], b.at[t]
    if p == "king" and abs(t - s) == 2:
        said = f"I castle {'kingside' if t > s else 'queenside'}"
    elif taken != ".":
        said = f"{p.capitalize()} takes your {PIECES[taken.upper()]} on {name(t)}"
    elif p == "pawn" and s % 8 != t % 8:
        said = f"Pawn takes your pawn in passing, and lands on {name(t)}"
    else:
        said = f"{p.capitalize()} to {name(t)}"
    b.push(move)
    check = b.check() and b.over() != "mate"
    b.pop()
    return f"{said}{', and it becomes a ' + PIECES[became] if became else ''}{', check' if check else ''}."


def aloud(written: str) -> str:
    """ "Nxe5+" -> "Knight takes e5"."""
    w = written.rstrip("+#")
    if w.startswith("O"):
        return "Castling"
    m = re.fullmatch(r"([NBRQK]?)([a-h]?[1-8]?)(x?)([a-h][1-8])(?:=(.))?", w)
    return f"{PIECES[m[1] or 'P'].capitalize()} {'takes' if m[3] else 'to'} {m[4]}"


def make_chess(cfg) -> Chess | None:
    """Built from the `chess:` section of config.yaml; on with its defaults when there isn't one."""
    s = cfg.raw.get("chess")
    s = s if isinstance(s, dict) else {}
    if not s.get("enabled", True):
        return None
    folder = cfg.path((cfg.raw.get("codex") or {}).get("workspace", "./workspace"))
    return Chess(folder / ".jarvis_chess.json", s, user=str(cfg.raw.get("user_name", "sir")))


class Chess:
    def __init__(self, file: Path | None = None, section: dict | None = None, user: str = "sir", mind=None, now=time.time, rng=random):
        s = section or {}
        self.file, self.user, self.now, self.rng = Path(file) if file else None, user, now, rng
        self.seconds = min(10.0, max(0.1, float(s.get("seconds", 1.5))))
        level = {"easy": 1, "medium": 2, "hard": 3}.get(str(s.get("level") or "").lower(), 0)
        self.usual = level                     # 0: whatever suits whoever is playing
        self.mind = mind or Mind()
        self.stage = None
        self._lock = threading.RLock()
        self.board: Board | None = None
        self.played: list = []                 # the moves, and as they are written down
        self.lines: list[str] = []
        self.white, self.level, self.who = True, 0, "jarvis"
        self.ended = ""                        # "mate", "resigned" or why it is a draw
        self.at = 0.0                          # when either of them last did something
        self._hoped = 0                        # how the user stood when it became their move
        self._asked: tuple[list, float] = ([], 0.0)  # the moves "Which knight?" is about
        self._spots: list[int] = []         # where the hint is
        self._thinking = False
        self._away = False                     # put away until it is asked for
        self._load()

    # --- where it stands -----------------------------------------------------
    @property
    def on(self) -> bool:
        return self.board is not None and not self.ended

    def up(self) -> bool:
        s = self.stage
        return bool(s and "card" in s.open and (s.card or {}).get("key") == KEY)

    @property
    def open(self) -> bool:
        """There is a game, over or not, that what is said can be about."""
        return self.board is not None and (self.up() or self.now() - self.at < OPEN_SECONDS)

    @property
    def at_it(self) -> bool:
        """In the middle of playing, so he listens on for the next move."""
        return self.on and not self._away and self.now() - self.at < AT_IT_SECONDS

    @staticmethod
    def starts(text: str) -> bool:
        return bool(START.fullmatch(_tidy(text)))

    def wants(self, text: str, last: bool = True) -> bool:
        """Whether `text` is about chess. last: it was the last thing that was talked about."""
        return bool(self._what(text, last))

    def _what(self, text: str, last: bool) -> str:
        t = _tidy(text)
        if START.fullmatch(t):
            return "start"
        if self.board is None:
            return ""
        if _RESUME.fullmatch(t) and (_NAMED.search(t) or "chess" in t):
            return "resume"
        if not self.open:
            return ""
        if _RESUME.fullmatch(t) and last:
            return "resume"
        if _LEAVE.fullmatch(t) and (last or self.up() or "chess" in t):
            return "leave"
        if _AGAIN.fullmatch(t) and (last or "chess" in t) and (self.ended or "again" not in t.split()):
            return "again"
        if _UNDO.fullmatch(t) and (last or "move" in t.split()) or last and _UNDO_LAST.fullmatch(t):
            return "undo"
        if self.board is not None and last and _SIDE.fullmatch(t):
            return "side"
        if self.on:
            if self._answers(t):
                return "which"
            if _LEVEL.fullmatch(t) and last:
                return "level"
            for what, pattern in (("hint", _HINT), ("stand", _STAND), ("resign", _RESIGN), ("whose", _WHOSE)):
                if pattern.fullmatch(t) and (last or self.up() and "move" in t.split()):
                    return what
            if _heard(text):
                return "move"
        return ""

    # --- being spoken to -----------------------------------------------------
    def handle(self, text: str, who: str = "jarvis", last: bool = True) -> str | None:
        """What to say to `text`, or None if it isn't about the game. who: who has the voice, and so who is playing."""
        with self._lock:
            what = self._what(text, last)
            if not what:
                return None
            before, self.who = self.who, who if who in LINES else "jarvis"
            asked, self._asked = self._asked, ([], 0.0)
            self._spots = []
            self._away = what == "leave"
            try:
                return getattr(self, f"_{what}")(_tidy(text), text, before, asked)
            finally:
                self._thinking = False
                self.at = self.now()
                self._save()

    def _start(self, t, text, before, asked) -> str:
        m = START.fullmatch(t)
        if self.on and len(self.played) > 1 and before == self.who and not m["side"] and not m["teach"] and not re.search(r"\b(?:new|another)\b", t):
            return f"{self._show() or self._line('back')} {self._turn()} Say new game to start over."
        return self._new(m["side"], first=True, teach=bool(m["teach"]))

    def _again(self, t, text, before, asked) -> str:
        return self._new(_AGAIN.fullmatch(t)["side"])

    def _side(self, t, text, before, asked) -> str:
        side = _SIDE.fullmatch(t)["side"]
        if side not in ("white", "black"):
            side = "black" if self.white else "white"
        elif re.search(r"\byou\b(?: can)? (?:be|play|take|have)", t):
            side = "black" if side == "white" else "white"
        if self.on and len(self.played) > 2:
            return f"Not in the middle of a game. Say new game, I'll be {side}."
        return self._new(side)

    def _new(self, side: str | None, first: bool = False, teach: bool = False) -> str:
        self.board, self.played, self.lines, self.ended, self._hoped = Board(), [], [], "", 0
        self.white = side != "black"
        self.level = 1 if teach else self.usual
        said = self._line("start")
        if not self.white:
            return f"{said} You have the gold pieces, and I begin. {self._reply()}"
        self._show()
        how = "Click a piece to see where it can go, and ask for a hint whenever you like. Try the pawn in front of your king: say e4." if teach else \
            "You're gold, and you begin. Say a move, like knight to f3, or click it." if first else "You begin."
        return f"{said} {how}"

    def _resume(self, t, text, before, asked) -> str:
        self._show()
        return f"{self._line('back')} {self._turn()}" if not self.ended else "Here's how it ended. Say new game for another."

    def _leave(self, t, text, before, asked) -> str:
        if self.up():
            self.stage.hide("card")
        return "The board is away." if self.ended else "I'll keep the board as it is. Say back to the chess when you want it."

    def _undo(self, t, text, before, asked) -> str:
        b = self.board
        mine = [i for i in range(len(self.played)) if (i % 2 == 0) == self.white]
        if not mine:
            return "There's no move of yours to take back."
        gone = self.lines[mine[-1]]
        while len(self.played) > mine[-1]:
            b.pop()
            self.played.pop()
            self.lines.pop()
        self.ended = ""
        self._hoped = self.mind.think(b, min(0.4, self.seconds))[0]
        self._show()
        return f"{self._line('back_took')} {aloud(gone)} is undone. Your move."

    def _level(self, t, text, before, asked) -> str:
        m = _LEVEL.fullmatch(t)
        how, too, now = m["how"] or "", m["too"] or "", self.level or USUAL[self.who]
        if too:
            to = now + 1 if too in ("easy", "weak") else now - 1
        elif how in ("easier", "worse", "nicer", "gentler"):
            to = now - 1
        elif how in ("harder", "better"):
            to = now + 1
        else:
            to = 1 if how == "easy" else 2 if how in ("medium", "normal") else 3
        if to > 3:
            return "This is me trying already." if now == 3 else self._level_is(3)
        return "I can't play any worse than this. Ask me for a hint instead." if to < 1 else self._level_is(to)

    def _level_is(self, to: int) -> str:
        self.level = to
        return {1: "I'll go easy on you from here.", 2: "I'll play a fair game from here.", 3: "No more holding back, then."}[to] + " Your move."

    def _hint(self, *_) -> str:
        """What the user could play, lit on the board, and why where there is a plain reason."""
        b = self.board
        score, line = self.mind.think(b, max(1.0, self.seconds))
        s, t, became = m = line[0]
        taken, piece = b.at[t], b.at[s].upper()
        self._spots = [s, t]
        threat = b.hit(s, not self.white)
        b.push(m)
        mate, check, safe = b.over() == "mate", b.check(), not b.hit(t, not self.white)
        b.pop()
        why = "it's mate" if mate else "it leads to a forced mate" if score > MATE - 200 else "it makes a queen" if became else f"it takes the {PIECES[taken.upper()]}" if taken != "." else \
            "it gets your king to safety" if piece == "K" and abs(t - s) == 2 else "it gives check" if check else f"it gets your {PIECES[piece]} out of danger" if threat and safe and piece not in "PK" else \
            "it takes a share of the middle" if piece == "P" and name(t) in ("d4", "e4", "d5", "e5") else "it brings a piece into the game" if piece in "NB" and s // 8 == (0 if self.white else 7) else ""
        self._show()
        said = self._line("hint").format(move=_plain_move(b, m), why=f": {why}" if why else "")
        return said[:1].upper() + said[1:]

    def _stand(self, t, text, before, asked) -> str:
        score = self.mind.think(self.board, min(0.6, self.seconds))[0]
        if score > MATE - 200:
            return "You are. There's a forced mate for you on the board. Find it."
        if score < -MATE + 200:
            return "I am. There's a forced mate, and it isn't yours."
        by = abs(score)
        much = "a hair" if by < 80 else "about a pawn" if by < 170 else "a couple of pawns" if by < 270 else "about a piece" if by < 420 else "about a rook" if by < 700 else "a great deal"
        return "It's about even." if by < 40 else f"You are, by {much}." if score > 0 else f"I am, by {much}."

    def _resign(self, *_) -> str:
        self.ended = "resigned"
        self._show()
        return self._line("resigned")

    def _whose(self, *_) -> str:
        self._show()
        return self._turn(told=True)

    def _turn(self, told: bool = False) -> str:
        if self.ended:
            return "That game is over."
        last = f"My last move was {aloud(self.lines[-1])}. " if self.lines and (told or len(self.lines) > 1) else ""
        return f"{last}Your move."

    # --- moves ---------------------------------------------------------------
    def _answers(self, t: str) -> list:
        """Which of the moves he asked about `t` picks: "the one on b1", "the left one", "the bishop"."""
        moves, until = self._asked
        if not moves or self.now() > until:
            return []
        t = _SQUARE.sub(lambda m: f"{_FILE[m[1]]}{_RANK[m[2]]}", t)
        words = [w for w in t.split() if w not in _FILLER | {"one", "a"} or w in "abcdefgh" and t.split()[-1] == w]
        if len(words) != 1:
            return []
        w = words[0]
        if w in ("left", "right"):
            return self._on_side(moves, w)
        if w in {name(m[1]) for m in moves} and len({m[1] for m in moves}) == len(moves):  # "Your knight can go to e5 or c5": where to
            return [m for m in moves if w == name(m[1])]
        return [m for m in moves if w == name(m[0]) or _FILE.get(w) == name(m[0])[0] or _RANK.get(w) == name(m[0])[1] or _PIECE.get(w) == self.board.at[m[0]].upper()
                or w in ("kingside", "short") and m[1] > m[0] or w in ("queenside", "long") and m[1] < m[0]]

    def _on_side(self, moves: list, side: str) -> list:
        files = [m[0] % 8 for m in moves]
        want = (min if (side == "left") == self.white else max)(files, default=0)
        return [m for m in moves if m[0] % 8 == want]

    def _which(self, t, text, before, asked) -> str:
        self._asked = asked
        return self._choose(self._answers(t), None)

    def _move(self, t, text, before, asked) -> str:
        want, b = _heard(text), self.board
        legal = b.moves()
        if "castle" in want:
            can = [m for m in legal if b.at[m[0]] in "Kk" and abs(m[1] - m[0]) == 2]
            some = [m for m in can if not want["castle"] or (m[1] > m[0]) == (want["castle"] == "short")]
            if len(some) == 2:
                self._asked = (some, self.now() + ASKED_SECONDS)
                return "Kingside or queenside?"
            return self._play(some[0]) if some else f"You can't castle{' that way' if can else ' right now'}."
        return self._choose(self._fitting(legal, want), want)

    def _fitting(self, moves: list, want: dict) -> list:
        b, out = self.board, []
        to = want["squares"][-1] if want["squares"] else ""
        start = want["squares"][0] if len(want["squares"]) == 2 else ""
        # "e4" by itself is a pawn's move. "Take on e5" can be anyone's.
        piece = want["piece"] or ("" if start or want["takes"] and not want["file"] else "P")
        for m in moves:
            s, t, became = m
            taken = b.at[t].upper() if b.at[t] != "." else "P" if b.at[s] in "Pp" and s % 8 != t % 8 else ""
            if to and name(t) != to or start and name(s) != start or piece and b.at[s].upper() != piece or want["takes"] and not taken or want["target"] and taken != want["target"] or \
                    want["file"] and name(s)[0] != want["file"] or want["rank"] and name(s)[1] != want["rank"] or became and became != (want["new"] or "Q") or want["new"] and not became:
                continue
            out.append(m)
        return self._on_side(out, want["side"]) if want["side"] and out else out

    def _choose(self, found: list, want: dict | None) -> str:
        b = self.board
        if len(found) == 1:
            return self._play(found[0])
        if found:
            self._asked = (found, self.now() + ASKED_SECONDS)
            kinds = {b.at[m[0]].upper() for m in found}
            if len({m[0] for m in found}) == 1:  # one piece, with two things to take
                return f"Which one? Your {PIECES[kinds.pop()]} can go to {_either([name(m[1]) for m in found])}."
            if len(kinds) == 1:
                return f"Which {PIECES[kinds.pop()]}, the one on {_either([name(s) for s in dict.fromkeys(m[0] for m in found)], 'or the one on')}?"
            return f"With what, {_either([f'the {PIECES[b.at[m[0]].upper()]} on {name(m[0])}' for m in found])}?"
        almost = self._fitting(b.tries(), want) if want else []
        if almost:
            return "You're in check, and that doesn't get you out of it." if b.check() else "That would leave your king in check."
        if want is None:
            return "Say that again?"
        to = want["squares"][-1] if want["squares"] else ""
        if len(want["squares"]) == 2:
            at = b.at[square(want["squares"][0])]
            return f"You have nothing on {want['squares'][0]}." if not b.mine(at) else f"Your {PIECES[at.upper()]} can't go from {want['squares'][0]} to {to}."
        what = PIECES[want["piece"] or "P"]
        if want["new"]:
            return "No pawn of yours can do that yet."
        if want["takes"]:
            return f"There's no {PIECES[want['target']]} you can take that way." if want["target"] else f"You can't take anything on {to}." if to else "There's nothing to take there."
        if want["piece"] and not any(b.mine(p) and p.upper() == want["piece"] for p in b.at):
            return f"You have no {what} left."
        return f"No {what} of yours can get to {to}." if to else f"No {what} of yours can do that."

    def _do(self, move):
        self.lines.append(self.board.written(move))
        self.board.push(move)
        self.played.append(move)
        self.ended = self.board.over()

    def _play(self, move) -> str:
        """The user's move, then his."""
        self._do(move)
        if self.ended:
            self._show()
            return self._over(user_won=True)
        self._thinking = True
        self._show()
        return self._reply(after_theirs=True)

    def _reply(self, after_theirs: bool = False) -> str:
        """His move. He looks at it properly whatever the level is, to know what the user's move was worth, and then plays as well as he is meant to."""
        b, level = self.board, self.level or USUAL[self.who]
        score, line = self.mind.think(b, self.seconds if level == 3 else min(0.8, self.seconds))
        best, now = line[0], -score
        move = best if level == 3 else self.mind.weakly(b, *_WEAK[level], rng=self.rng)
        said = self._about_theirs(now, best, move) if after_theirs else ""
        how = _move_aloud(b, move)
        self._do(move)
        if self.ended:
            self._thinking = False
            self._show()
            return f"{how} {self._over(user_won=False)}"
        self._hoped = now if level == 3 else self.mind.think(b, min(0.3, self.seconds))[0]
        self._thinking = False
        self._show()
        return f"{how} {said}".strip()

    def _about_theirs(self, now: int, best, move) -> str:
        """A few words about the move the user has just made. now: how they stand after it."""
        lost, b = self._hoped - now, self.board
        kind = "blunder" if lost >= BAD and now < 500 or now < -MATE + 200 <= self._hoped else "slip" if lost >= SLIP and now < 500 else "good" if lost <= -GOOD else "plain"
        if kind != "blunder":
            return self._line(kind) if self.rng.random() < _RATE[self.who].get(kind, 1) else ""
        said = self._line(kind)
        if self.who == "ultron":
            return said
        if now < -MATE + 200:
            return f"{said} It allows a forced mate. Say take it back, if you'd rather not."
        prey = b.at[best[1]]
        if prey == "." or WORTH[prey.upper()] < 300:
            return f"{said} You can take it back."
        what = PIECES[prey.upper()]
        return f"{said} Your {what} was there to be taken. Say take it back, if you like." if move == best else f"{said} I could have had your {what} on {name(best[1])} just now, so look after it."

    def _over(self, user_won: bool) -> str:
        if self.ended == "mate":
            return f"Checkmate. {self._line('won' if user_won else 'lost')}"
        return f"{DRAWN[self.ended]} {self._line('drawn')}"

    def _line(self, kind: str) -> str:
        lines = LINES[self.who][kind]
        self._said_last = self.rng.choice([l for l in lines if l != getattr(self, "_said_last", "")] or lines)
        return self._said_last.replace("{user}", self.user)

    # --- on the display ------------------------------------------------------
    def card(self) -> dict:
        b, who = self.board, self.who.capitalize()
        mine = self.on and not self._thinking and b.white == self.white
        can: dict[str, list[str]] = {}
        for m in b.moves() if mine else ():
            to = can.setdefault(name(m[0]), [])
            if name(m[1]) not in to:
                to.append(name(m[1]))
        state = {"mate": "Checkmate", "resigned": "You resigned", "": ""}.get(self.ended, "Draw") if self.ended else "Thinking" if self._thinking else "Check. Your move" if b.check() else "Your move"
        rows = [f"{i // 2 + 1}. {' '.join(self.lines[i:i + 2])}" for i in range(0, len(self.lines), 2)]
        colour = "White" if self.white else "Black"
        text = (f"The user plays {colour}, playing chess with you, {who}, on this board. {state}.\n\nMoves so far: {' '.join(rows) or 'none'}\n\nPosition (FEN): {b.fen()}\n\n"
                "They move by saying the move or clicking it. You can talk about the game, but you can't move for them or for yourself.")
        fallen = name(b.kings[b.white]) if self.ended == "mate" else name(b.kings[self.white]) if self.ended == "resigned" else ""
        return {"title": f"Chess against {who}", "text": text, "kind": "chess", "key": KEY, "who": self.who, "white": self.white, "at": "".join(b.at), "can": can, "state": state, "yours": mine,
                "last": [name(s) for s in self.played[-1][:2]] if self.played else [], "check": name(b.kings[b.white]) if b.check() else "", "hint": [name(s) for s in self._spots],
                "moves": self.lines, "over": self.ended, "fallen": fallen}

    def _show(self):
        if self.stage:
            c = self.card()
            self.stage.put_up(c.pop("title"), c.pop("text"), c.pop("kind"), by="user", **c)

    # --- kept ----------------------------------------------------------------
    def _save(self):
        if not self.file or self.board is None:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"moves": [code(m) for m in self.played], "white": self.white, "level": self.level, "who": self.who, "ended": self.ended}), encoding="utf-8")
        except OSError as e:
            print(f"[chess] couldn't keep the game: {e}")

    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else None
            if not d or d["ended"]:
                return
            self.board, self.white, self.level, self.who = Board(), bool(d["white"]), int(d["level"]), d["who"] if d["who"] in LINES else "jarvis"
            for c in d["moves"]:
                m = (square(c[:2]), square(c[2:4]), c[4:])
                if m not in self.board.moves():
                    raise ValueError(f"{c} can't be played")
                self._do(m)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
            print(f"[chess] couldn't read the last game: {e}")
            self.board, self.played, self.lines, self.ended = None, [], [], ""
