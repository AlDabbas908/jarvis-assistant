"""Chess: the rules, what is taken for a move, and the game as a whole."""
import json
import random

import pytest
import together

from jarvis.cast import Cast
from jarvis.chess import LINES, Chess, against, aloud
from jarvis.chess_board import MATE, START, Board, Mind, code, name, square
from jarvis.hud import EventBus
from jarvis.hud.stage import Stage


def count(b: Board, depth: int) -> int:
    n = 0
    for m in b.tries():
        if b.push(m):
            n += count(b, depth - 1) if depth > 1 else 1
        b.pop()
    return n


# ---------- the rules ----------
@pytest.mark.parametrize("fen, depth, positions", [  # the usual ones to check a chess program with
    (START, 3, 8902),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 2, 2039),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 3, 2812),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 3, 9467),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 2, 1486)])
def test_the_number_of_positions_is_right_and_nothing_is_left_behind(fen, depth, positions):
    b = Board(fen)
    was = (b.fen(), b.score, b.key, list(b.keys))
    assert count(b, depth) == positions
    assert (b.fen(), b.score, b.key, list(b.keys)) == was


@pytest.mark.parametrize("fen, why", [("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "stalemate"), ("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", "mate"), ("7k/8/6K1/8/8/8/8/6N1 b - - 0 1", "bare"),
                                      ("7k/8/6K1/8/8/8/8/6R1 b - - 100 90", "fifty"), (START, "")])
def test_how_a_game_ends(fen, why):
    assert Board(fen).over() == why


def test_the_same_position_three_times():
    b = Board()
    for m in "g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1 f6g8".split():
        assert b.over() == ""
        b.push((square(m[:2]), square(m[2:]), ""))
    assert b.over() == "thrice"


def test_he_finds_a_mate_and_puts_the_board_back():
    b = Board("kbK5/pp6/1P6/8/8/8/8/R7 w - - 0 1")
    was = b.fen()
    score, line = Mind().think(b, 5)
    assert score > MATE - 200 and code(line[0]) == "a1a6" and b.fen() == was


def test_time_running_out_leaves_the_board_as_it_was():
    b = Board()
    ticks = iter(range(10 ** 9))
    Mind(clock=lambda: next(ticks)).think(b, 12)
    assert b.fen() == Board().fen() and len(b.keys) == 1


# ---------- a game ----------
class Now:
    t = 1000.0

    def __call__(self):
        return self.t


def game(file=None, fen="", white=True, **section):
    c = Chess(file, {"seconds": 0.1, **section}, now=Now(), rng=random.Random(1))
    c.stage = Stage(EventBus())
    c.handle("play me at chess" + ("" if white else ", I'll be black"))
    if fen:
        c.board = Board(fen)
    return c


def test_a_move_is_answered_and_shown():
    c = game()
    said = c.handle("Pawn to E4.")
    assert c.lines[0] == "e4" and len(c.lines) == 2 and said.split()[0] in ("Pawn", "Knight")
    card = c.stage.card
    assert card["kind"] == "chess" and card["yours"] and card["at"][28] == "P" and "d4" in card["can"]["d2"]


@pytest.mark.parametrize("said, move", [("E 4.", "e2e4"), ("Night F3.", "g1f3"), ("knight to see three", "b1c3"), ("pawn to e for", "e2e4"), ("before", "b2b4"), ("e2 to e4", "e2e4"), ("e2e4", "e2e4"),
                                        ("Nf3", "g1f3"), ("I'll move my knight to c3", "b1c3"), ("Ultron, D4", "d2d4"), ("f3 check", "f2f3")])
def test_moves_as_they_are_heard(said, move):
    c = game()
    c.handle(said)
    assert code(c.played[0]) == move


BUSY = "r3k2r/ppp2ppp/2n5/3pb3/4N3/3P4/PPP2PPP/R3K2R w KQkq - 0 1"


@pytest.mark.parametrize("fen, said, move", [
    (BUSY, "castle kingside", "e1g1"), (BUSY, "O-O-O", "e1c1"), ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e takes d5", "e4d5"), ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "take the pawn", "e4d5"),
    ("7k/P7/8/8/8/8/8/K7 w - - 0 1", "a8", "a7a8Q"), ("7k/P7/8/8/8/8/8/K7 w - - 0 1", "a8 knight", "a7a8N"), ("7k/P7/8/8/8/8/8/K7 w - - 0 1", "promote to a rook", "a7a8R"),
    ("4k3/8/8/4n3/8/3B1N2/8/4K3 w - - 0 1", "take the knight on e5 with the knight", "f3e5"), ("4k3/8/8/8/8/8/4K3/R6R w - - 0 1", "rook a to d1", "a1d1"), ("4k3/8/8/8/8/8/4K3/R6R w - - 0 1", "the right rook to d1", "h1d1")])
def test_moves_that_need_the_board(fen, said, move):
    c = game(fen=fen)
    c.handle(said)
    assert code(c.played[0]) == move


@pytest.mark.parametrize("fen, said, answer", [
    (START, "knight to e5", "No knight of yours can get to e5."), (START, "e2 to e5", "Your pawn can't go from e2 to e5."), (START, "e4 to e5", "You have nothing on e4."), (START, "castle", "You can't castle right now."),
    ("4r2k/8/8/8/8/8/4B3/4K3 w - - 0 1", "bishop to d3", "That would leave your king in check."), ("4r2k/8/8/8/8/8/3B4/4K3 w - - 0 1", "bishop to c3", "You're in check, and that doesn't get you out of it."),
    (START, "take the queen", "There's no queen you can take that way."), ("4k3/8/8/8/8/8/8/4K2R w - - 0 1", "queen to d4", "You have no queen left.")])
def test_what_cannot_be_done_is_never_guessed_at(fen, said, answer):
    c = game(fen=fen)
    assert c.handle(said) == answer and not c.played


def test_he_asks_which_and_takes_the_answer():
    fen = "4k3/8/8/8/8/8/4K3/R6R w - - 0 1"
    c = game(fen=fen)
    assert c.handle("rook to d1") == "Which rook, the one on a1 or the one on h1?" and c.handle("the one on h1") and code(c.played[0]) == "h1d1"
    c = game(fen=fen)
    c.handle("rook to d1")
    c.handle("the left one")
    assert code(c.played[0]) == "a1d1"
    c = game(fen=BUSY)
    assert c.handle("castle") == "Kingside or queenside?" and c.handle("queenside") and code(c.played[0]) == "e1c1"


@pytest.mark.parametrize("said", ["set a timer for 4", "to be or not to be", "what's the weather", "I see four people", "no", "call me at 8", "yes", "play some music", "open chess.com", "who invented chess",
                                  "thanks", "tell Omar I'll be there at 6", "turn it up", "stop", "that's all", "good night"])
def test_everything_else_is_left_alone(said):
    c = game()
    assert not c.wants(said) and c.handle(said) is None


@pytest.mark.parametrize("said", ["e4", "undo that", "give me a hint", "I give up", "again", "who's winning"])
def test_nothing_is_a_move_without_a_game(said):
    assert not Chess().wants(said)


def test_what_could_be_about_something_else_is_only_the_game_when_that_was_last():
    c = game()
    c.handle("e4")
    for said in ("undo that", "take it back", "help", "I give up", "play harder"):
        assert c.wants(said) and not c.wants(said, last=False), said
    assert c.wants("take back my move", last=False) and c.wants("knight f3", last=False)


def test_taking_back():
    c = game()
    c.handle("e4")
    assert "Pawn to e4 is undone" in c.handle("take that back")
    assert c.board.fen() == Board().fen() and not c.lines
    assert c.handle("take that back") == "There's no move of yours to take back."
    c = game(white=False)
    c.handle("take that back")
    assert len(c.played) == 1  # his own first move stays


def test_black_is_answered_first_and_winning_ends_it():
    c = game(white=False)
    assert len(c.played) == 1 and c.stage.card["yours"]
    c = game(fen="7k/8/6K1/8/8/8/8/R7 w - - 0 1")
    said = c.handle("rook to a8", "ultron")
    assert said.startswith("Checkmate.") and not c.on and c.stage.card["fallen"] == "h8" and c.stage.card["can"] == {}
    assert not c.wants("king to f7") and c.handle("again") and c.on


def test_losing_a_queen_is_noticed():
    c = game(level="hard")
    c.handle("e4", "jarvis")
    c.board = Board("rnbqkb1r/pppp1ppp/5n2/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR w KQkq - 0 1")
    c._hoped = 0
    said = c.handle("a4", "jarvis")
    assert "Knight takes your queen on h5." in said and "Your queen was there to be taken. Say take it back" in said
    c.handle("take it back", "jarvis")
    assert any(line in c.handle("a4", "ultron") for line in LINES["ultron"]["blunder"])


def test_a_hint_and_who_is_winning():
    c = game(fen="4k3/8/8/3q4/4P3/8/8/R3K3 w - - 0 1")
    assert "pawn takes d5, sir: it takes the queen." in c.handle("what should I play?")
    assert c.stage.card["hint"] == ["e4", "d5"] and "You are" in c.handle("who's winning?")


def test_the_level():
    c = game()
    assert c.handle("play harder") and c.level == 3 and c.handle("play harder") == "This is me trying already."
    assert c.handle("that's too hard") and c.level == 2 and c.handle("go easy on me") and c.level == 1


def test_put_away_and_back_after_a_restart(tmp_path):
    c = game(tmp_path / "chess.json")
    c.handle("e4")
    assert c.at_it and c.handle("put the board away") and not c.at_it and "card" not in c.stage.open
    again = Chess(tmp_path / "chess.json", {"seconds": 0.1})
    assert again.lines == c.lines and not again.at_it and not again.wants("d4")
    assert "Your move" in again.handle("back to the chess") and again.wants("d4")
    (tmp_path / "chess.json").write_text(json.dumps({"moves": ["e2e5"], "white": True, "level": 0, "who": "jarvis", "ended": ""}))
    assert Chess(tmp_path / "chess.json").board is None
    (tmp_path / "chess.json").write_text("[1")
    assert Chess(tmp_path / "chess.json").board is None


def test_a_game_that_is_going_is_not_thrown_away():
    c = game()
    c.handle("e4")
    assert "Say new game to start over" in c.handle("let's play chess") and len(c.lines) == 2
    c.handle("let's play a new game of chess")
    assert not c.lines


def test_moves_said_aloud():
    assert aloud("Nxe5+") == "Knight takes e5" and aloud("O-O-O") == "Castling" and aloud("e8=Q#") == "Pawn to e8" and name(0) == "a1"


# ---------- with the rest of him ----------
def test_naming_a_rival_brings_them():
    assert against("I want to play chess against Ultron") == "ultron" and against("play me at chess") == ""
    cast = Cast()
    said, details, rest = cast.calls_over("play chess against Ultron")
    assert cast.who == "ultron" and details["to"] == "ultron" and Chess.starts(rest)
    assert cast.calls_over("play chess against Ultron") is None
    assert cast.calls_over("play chess with Jarvis")[1]["to"] == "jarvis"


def test_in_the_middle_of_everything(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.chess.seconds = 0.05
    assert not brain.at_chess() and together.owner(brain, "play me at chess").startswith("chess") and brain.at_chess()
    for said in ("knight to f3", "take that back", "Castle", "give me a hint", "who's winning?", "d4", "undo that"):
        assert brain.overheard(said) == "no" and together.owner(brain, said).startswith("chess"), said
    assert together.owner(brain, "set a timer for ten minutes").startswith("reminder")
    assert not together.owner(brain, "undo that").startswith("chess") and together.owner(brain, "e4").startswith("chess")
    assert brain.command("stop") == "stop" and brain.command("I resign") is None
    brain.debate.turns, brain.debate._last = [("Zoos are cruel", "Then who would save the oryx?")], 1e12
    assert not brain._for_chess("e4")


def test_one_piece_with_two_things_to_take_goes_where_he_is_told():
    c = game(fen="4k3/8/8/2p1p3/3P4/3N4/8/4K3 w - - 0 1")
    assert c.handle("knight takes pawn") == "Which one? Your knight can go to e5 or c5."
    c.handle("e5")  # and not the pawn, which could take there as well
    assert code(c.played[0]) == "d3e5"


def test_the_same_position_counts_from_a_pawns_two_squares_that_nothing_could_take():
    b = Board()
    for m in "e2e4 g8f6 g1f3 f6g8 f3g1 g8f6 g1f3 f6g8 f3g1".split():
        assert b.over() == ""
        b.push((square(m[:2]), square(m[2:]), ""))
    assert b.over() == "thrice"  # the board after 1. e4, three times
