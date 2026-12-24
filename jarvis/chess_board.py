"""The rules of chess, and someone to play against (chess.py). Nothing but Python, and no model calls.

Squares are numbers, a1 = 0, b1 = 1 ... h8 = 63. White's pieces are PNBRQK, Black's pnbrqk, an empty square ".".
A move is (from, to, what a pawn becomes or "").
"""
from __future__ import annotations

import random
import time

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
WORTH = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0}
MATE = 100_000
FAR = 64  # moves deep, at the very most

# How good a square is for a piece, as White sees the board: the first row is the eighth rank.
_TABLES = {
    "P": "0 0 0 0 0 0 0 0  50 50 50 50 50 50 50 50  12 12 22 32 32 22 12 12  6 6 12 27 27 12 6 6  0 0 4 24 24 -4 0 0  4 -2 -6 2 2 -10 -2 4  4 8 8 -22 -22 10 10 4  0 0 0 0 0 0 0 0",
    "N": "-50 -40 -30 -30 -30 -30 -40 -50  -40 -20 0 0 0 0 -20 -40  -30 2 12 16 16 12 2 -30  -30 6 16 22 22 16 6 -30  -30 2 16 22 22 16 2 -30  -30 6 12 14 14 12 6 -30  -40 -20 0 5 5 0 -20 -40  -50 -38 -30 -28 -28 -30 -38 -50",
    "B": "-20 -10 -10 -10 -10 -10 -10 -20  -10 0 0 0 0 0 0 -10  -10 0 6 10 10 6 0 -10  -10 6 6 12 12 6 6 -10  -10 2 12 12 12 12 2 -10  -10 10 8 10 10 8 10 -10  -10 7 0 2 2 0 7 -10  -20 -10 -14 -10 -10 -14 -10 -20",
    "R": "2 2 2 2 2 2 2 2  8 14 14 14 14 14 14 8  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -2 0 3 8 8 5 0 -2",
    "Q": "-20 -10 -10 -5 -5 -10 -10 -20  -10 0 0 0 0 0 0 -10  -10 0 5 5 5 5 0 -10  -5 0 5 6 6 5 0 -5  -2 0 5 6 6 5 0 -5  -10 5 5 4 4 5 0 -10  -10 0 5 2 2 0 0 -10  -20 -10 -10 4 -5 -10 -10 -20",
    "K": "-40 -50 -50 -60 -60 -50 -50 -40  -40 -50 -50 -60 -60 -50 -50 -40  -40 -50 -50 -60 -60 -50 -50 -40  -35 -45 -45 -55 -55 -45 -45 -35  -25 -35 -35 -45 -45 -35 -35 -25  -12 -22 -24 -26 -26 -24 -22 -12  12 12 -6 -10 -10 -6 12 12  16 30 14 -4 0 8 32 18",
}
_LATE_KING = "-50 -36 -26 -18 -18 -26 -36 -50  -30 -14 -4 2 2 -4 -14 -30  -26 -4 18 26 26 18 -4 -26  -26 -4 26 36 36 26 -4 -26  -26 -4 26 36 36 26 -4 -26  -26 -6 16 24 24 16 -6 -26  -30 -22 -4 0 0 -4 -22 -30  -50 -34 -28 -26 -26 -28 -34 -50"


def _seen_by_white(table: str) -> list[int]:
    n = [int(x) for x in table.split()]
    return [n[(7 - s // 8) * 8 + s % 8] for s in range(64)]


VALUE: dict[str, list[int]] = {".": [0] * 64}  # with the piece's own worth, from White's side: Black's count against
for _p, _t in _TABLES.items():
    _w = [WORTH[_p] + v for v in _seen_by_white(_t)]
    VALUE[_p], VALUE[_p.lower()] = _w, [-_w[s ^ 56] for s in range(64)]
_LATE = [a - b for a, b in zip(_seen_by_white(_LATE_KING), _seen_by_white(_TABLES["K"]))]


def _rays(ways, far: bool) -> list[list[list[int]]]:
    out = []
    for s in range(64):
        rays = []
        for dx, dy in ways:
            x, y, ray = s % 8 + dx, s // 8 + dy, []
            while 0 <= x < 8 and 0 <= y < 8:
                ray.append(y * 8 + x)
                if not far:
                    break
                x, y = x + dx, y + dy
            if ray:
                rays.append(ray)
        out.append(rays)
    return out


_CROSS, _SLANT = [(0, 1), (1, 0), (0, -1), (-1, 0)], [(1, 1), (1, -1), (-1, -1), (-1, 1)]
KNIGHT = [[r[0] for r in rays] for rays in _rays([(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)], False)]
KING = [[r[0] for r in rays] for rays in _rays(_CROSS + _SLANT, False)]
STRAIGHT, SLANTED = _rays(_CROSS, True), _rays(_SLANT, True)
_SLIDES = {"B": SLANTED, "R": STRAIGHT, "Q": [a + b for a, b in zip(STRAIGHT, SLANTED)]}
PAWN_HITS = {True: [[r[0] for r in rays] for rays in _rays([(-1, 1), (1, 1)], False)], False: [[r[0] for r in rays] for rays in _rays([(-1, -1), (1, -1)], False)]}
_CORNERS = {0: "Q", 7: "K", 56: "q", 63: "k", 4: "KQ", 60: "kq"}  # leaving or taking one of these ends that castling

_rng = random.Random(7)
_KEYS = {p: [_rng.getrandbits(64) for _ in range(64)] for p in "PNBRQKpnbrqk"}
_KEYS["."] = [0] * 64
_BLACK, _CASTLE, _PASSING = _rng.getrandbits(64), {c: _rng.getrandbits(64) for c in "KQkq"}, [_rng.getrandbits(64) for _ in range(64)]


def name(square: int) -> str:
    return "abcdefgh"[square % 8] + str(square // 8 + 1)


def square(text: str) -> int:
    return "abcdefgh".index(text[0]) + 8 * (int(text[1]) - 1)


def code(move) -> str:
    return name(move[0]) + name(move[1]) + move[2]


class Board:
    def __init__(self, fen: str = START):
        rows, turn, castling, passing, quiet, *_ = [*fen.split(), "0", "0"]
        self.at: list[str] = []
        for row in reversed(rows.split("/")):
            for c in row:
                self.at += ["."] * int(c) if c.isdigit() else [c]
        self.white = turn == "w"
        self.castling = castling.replace("-", "")
        self.passing = None if passing == "-" else square(passing)  # where a pawn that has just gone two squares can be taken
        self.quiet = int(quiet)  # moves since a pawn moved or something was taken
        self.score = sum(VALUE[p][s] for s, p in enumerate(self.at))
        self.kings = {True: self.at.index("K"), False: self.at.index("k")}
        self.key = 0 if self.white else _BLACK
        for s, p in enumerate(self.at):
            self.key ^= _KEYS[p][s]
        for c in self.castling:
            self.key ^= _CASTLE[c]
        if self.passing is not None:
            self.key ^= _PASSING[self.passing]
        self._before: list = []
        self.keys = [self.key]  # every position so far, for one that comes up three times

    def fen(self) -> str:
        rows = []
        for y in range(7, -1, -1):
            row, gap = "", 0
            for p in self.at[y * 8:y * 8 + 8]:
                if p == ".":
                    gap += 1
                    continue
                row, gap = row + (str(gap) if gap else "") + p, 0
            rows.append(row + (str(gap) if gap else ""))
        return f"{'/'.join(rows)} {'w' if self.white else 'b'} {self.castling or '-'} {'-' if self.passing is None else name(self.passing)} {self.quiet} {len(self._before) // 2 + 1}"

    def mine(self, p: str) -> bool:
        return p != "." and p.isupper() == self.white

    def hit(self, s: int, by_white: bool) -> bool:
        """Whether a side could take on `s`."""
        at = self.at
        for t in PAWN_HITS[not by_white][s]:
            if at[t] == ("P" if by_white else "p"):
                return True
        n, k = ("N", "K") if by_white else ("n", "k")
        for t in KNIGHT[s]:
            if at[t] == n:
                return True
        for t in KING[s]:
            if at[t] == k:
                return True
        for rays, sliders in ((STRAIGHT[s], "RQ" if by_white else "rq"), (SLANTED[s], "BQ" if by_white else "bq")):
            for ray in rays:
                for t in ray:
                    p = at[t]
                    if p != ".":
                        if p in sliders:
                            return True
                        break
        return False

    def check(self) -> bool:
        return self.hit(self.kings[self.white], not self.white)

    def tries(self, taking: bool = False) -> list:
        """Every move the pieces can make, also those that would leave the king to be taken. taking: only what takes, or makes a queen."""
        at, white, out = self.at, self.white, []
        up, home, last = (8, 1, 7) if white else (-8, 6, 0)
        for s in range(64):
            p = at[s]
            if p == "." or p.isupper() != white:
                continue
            k = p.upper()
            if k == "P":
                t = s + up
                end = t // 8 == last
                if at[t] == ".":
                    if end:
                        out += [(s, t, "Q")] if taking else [(s, t, q) for q in "QNRB"]
                    elif not taking:
                        out.append((s, t, ""))
                        if s // 8 == home and at[t + up] == ".":
                            out.append((s, t + up, ""))
                for t in PAWN_HITS[white][s]:
                    if (at[t] != "." and at[t].isupper() != white) or t == self.passing:
                        out += [(s, t, "Q")] if end and taking else [(s, t, q) for q in "QNRB"] if end else [(s, t, "")]
            elif k == "N" or k == "K":
                for t in (KNIGHT if k == "N" else KING)[s]:
                    q = at[t]
                    if q == "." and not taking or q != "." and q.isupper() != white:
                        out.append((s, t, ""))
                if k == "K" and not taking and self.castling:
                    short, long = ("K", "Q") if white else ("k", "q")
                    if short in self.castling and at[s + 1] == at[s + 2] == "." and not (self.hit(s, not white) or self.hit(s + 1, not white)):
                        out.append((s, s + 2, ""))
                    if long in self.castling and at[s - 1] == at[s - 2] == at[s - 3] == "." and not (self.hit(s, not white) or self.hit(s - 1, not white)):
                        out.append((s, s - 2, ""))
            else:
                for ray in _SLIDES[k][s]:
                    for t in ray:
                        q = at[t]
                        if q == ".":
                            if not taking:
                                out.append((s, t, ""))
                            continue
                        if q.isupper() != white:
                            out.append((s, t, ""))
                        break
        return out

    def push(self, move) -> bool:
        """Make a move. False if it leaves the king to be taken: it is still made, so pop() either way."""
        s, t, became = move
        at, white = self.at, self.white
        p, taken = at[s], at[t]
        self._before.append((move, p, taken, self.castling, self.passing, self.quiet, self.score, self.key))
        key, score = self.key ^ _BLACK, self.score
        k = p.upper()
        new = p if not became else became if white else became.lower()
        score += VALUE[new][t] - VALUE[p][s] - VALUE[taken][t]
        key ^= _KEYS[p][s] ^ _KEYS[new][t] ^ _KEYS[taken][t]
        at[s], at[t] = ".", new
        if self.passing is not None:
            key ^= _PASSING[self.passing]
        passing = None
        if k == "P":
            if t == self.passing:
                gone = t - 8 if white else t + 8
                score -= VALUE[at[gone]][gone]
                key ^= _KEYS[at[gone]][gone]
                at[gone] = "."
            elif abs(t - s) == 16 and any(at[q] == ("p" if white else "P") for q in PAWN_HITS[white][(s + t) // 2]):  # only where one stands ready to take it: it is part of what makes a position the same
                passing = (s + t) // 2
                key ^= _PASSING[passing]
        elif k == "K":
            self.kings[white] = t
            if abs(t - s) == 2:
                a, b = (t + 1, t - 1) if t > s else (t - 2, t + 1)
                rook = at[a]
                at[a], at[b] = ".", rook
                score += VALUE[rook][b] - VALUE[rook][a]
                key ^= _KEYS[rook][a] ^ _KEYS[rook][b]
        if self.castling and (s in _CORNERS or t in _CORNERS):
            for c in _CORNERS.get(s, "") + _CORNERS.get(t, ""):
                if c in self.castling:
                    self.castling = self.castling.replace(c, "")
                    key ^= _CASTLE[c]
        self.quiet = 0 if k == "P" or taken != "." else self.quiet + 1
        self.passing, self.score, self.key, self.white = passing, score, key, not white
        self.keys.append(key)
        return not self.hit(self.kings[white], not white)

    def pop(self):
        (s, t, _), p, taken, self.castling, passing, self.quiet, self.score, self.key = self._before.pop()
        self.keys.pop()
        self.white = white = not self.white
        at = self.at
        at[s], at[t] = p, taken
        self.passing = passing
        if p in "Pp" and t == passing:
            at[t - 8 if white else t + 8] = "p" if white else "P"
        elif p in "Kk":
            self.kings[white] = s
            if abs(t - s) == 2:
                a, b = (t + 1, t - 1) if t > s else (t - 2, t + 1)
                at[a], at[b] = at[b], "."

    def moves(self) -> list:
        out = []
        for m in self.tries():
            if self.push(m):
                out.append(m)
            self.pop()
        return out

    def written(self, move) -> str:
        """A move the way it is written down: "Nf3", "exd5", "O-O", "e8=Q+"."""
        s, t, became = move
        k = self.at[s].upper()
        if k == "K" and abs(t - s) == 2:
            said = "O-O" if t > s else "O-O-O"
        else:
            takes = self.at[t] != "." or (k == "P" and s % 8 != t % 8)
            which = ""
            if k == "P":
                which = name(s)[0] if takes else ""
            else:
                others = [m[0] for m in self.moves() if m[1] == t and m[0] != s and self.at[m[0]] == self.at[s]]
                if others:
                    which = name(s)[0] if all(o % 8 != s % 8 for o in others) else name(s)[1] if all(o // 8 != s // 8 for o in others) else name(s)
            said = f"{k if k != 'P' else ''}{which}{'x' if takes else ''}{name(t)}{'=' + became if became else ''}"
        self.push(move)
        end = self.over()
        said += "#" if end == "mate" else "+" if self.check() else ""
        self.pop()
        return said

    def over(self) -> str:
        """Why the game has ended: "mate", "stalemate", "bare" (nobody has enough left to win), "fifty", "thrice", or "" if it hasn't."""
        if not self.moves():
            return "mate" if self.check() else "stalemate"
        left = [(p.upper(), s) for s, p in enumerate(self.at) if p not in ".Kk"]
        if not left or len(left) == 1 and left[0][0] in "NB" or all(p == "B" for p, _ in left) and len({(s % 8 + s // 8) % 2 for _, s in left}) == 1:
            return "bare"
        return "fifty" if self.quiet >= 100 else "thrice" if self.keys.count(self.key) >= 3 else ""


# ---------- playing ----------
class _TimeIsUp(Exception):
    pass


class Mind:
    """Looks ahead, deeper for as long as there is time, and gives what it found."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock

    def think(self, board: Board, seconds: float = 1.0, depth: int = FAR) -> tuple[int, list]:
        """(how it stands for the side to move, in hundredths of a pawn; the moves expected from here, best first)."""
        self.b, self.until, self.nodes = board, self.clock() + seconds, 0
        self.table: dict = {}
        self.killers: list = [[] for _ in range(FAR + 8)]
        self.history: dict = {}
        first = board.moves()
        if not first:
            return (-MATE if board.check() else 0), []
        made, best, line = len(board._before), 0, [first[0]]
        for d in range(1, min(depth, FAR) + 1):
            try:
                best = self._search(d, -MATE * 2, MATE * 2, 0)
            except _TimeIsUp:
                while len(board._before) > made:
                    board.pop()
                break
            line = self._line(d) or line
            if abs(best) > MATE - 200 or len(first) == 1 and d >= 4:
                break
        return best, line

    def weakly(self, board: Board, depth: int, slip: int, rng=random) -> tuple:
        """A move from someone who sees `depth` moves ahead and misjudges by up to `slip`."""
        self.b, self.until, self.nodes, self.table, self.history = board, self.clock() + 5, 0, {}, {}
        self.killers = [[] for _ in range(FAR + 8)]
        found = []
        for m in board.moves():
            board.push(m)
            try:
                found.append((-self._search(depth - 1, -MATE * 2, MATE * 2, 1) + rng.randint(-slip, slip), m))
            finally:
                board.pop()
        return max(found)[1]

    def _line(self, most: int) -> list:
        b, line = self.b, []
        while len(line) < most:
            m = (self.table.get(b.key) or (0, 0, 0, None))[3]
            if not m or m not in b.moves():
                break
            line.append(m)
            b.push(m)
        for _ in line:
            b.pop()
        return line

    def _stands(self) -> int:
        """How it stands for the side to move, without looking ahead."""
        b, at = self.b, self.b.at
        score = b.score
        heavy = sum(p in "QRBNqrbn" for p in at)
        if heavy <= 6:
            k, o = b.kings[True], b.kings[False]
            score += _LATE[k] - _LATE[o ^ 56]
            if heavy <= 3 and abs(b.score) > 300:  # to win it, drive the other king to the edge and come closer
                lost, near = (o, k) if b.score > 0 else (k, o)
                x, y = lost % 8, lost // 8
                push = 12 * (max(3 - x, x - 4) + max(3 - y, y - 4)) - 6 * (abs(x - near % 8) + abs(y - near // 8))
                score += push if b.score > 0 else -push
        return score + 10 if b.white else 10 - score

    def _tick(self):
        self.nodes += 1
        if not self.nodes & 255 and self.clock() > self.until:
            raise _TimeIsUp

    def _quiet(self, alpha: int, beta: int) -> int:
        """Until there is nothing more to take."""
        self._tick()
        stands = self._stands()
        if stands >= beta:
            return stands
        alpha, b, best = max(alpha, stands), self.b, stands
        for m in sorted(b.tries(taking=True), key=self._gain, reverse=True):
            taken = b.at[m[1]]
            if not m[2] and stands + WORTH.get(taken.upper(), 100) + 150 < alpha:
                continue
            if b.push(m):
                score = -self._quiet(-beta, -alpha)
                b.pop()
                if score > best:
                    best = score
                    if score >= beta:
                        break
                    alpha = max(alpha, score)
            else:
                b.pop()
        return best

    def _gain(self, m) -> int:
        taken = self.b.at[m[1]]
        return 10 * WORTH.get(taken.upper(), 100) - WORTH[self.b.at[m[0]].upper()] + (9000 if m[2] == "Q" else 0)

    def _search(self, depth: int, alpha: int, beta: int, ply: int) -> int:
        b = self.b
        if ply and (b.quiet >= 100 or b.key in b.keys[-1 - b.quiet:-1]):
            return 0
        checked = b.check()
        if checked and ply < 24:
            depth += 1
        if depth <= 0:
            return self._quiet(alpha, beta)
        self._tick()
        known = self.table.get(b.key)
        if known and ply and known[0] >= depth:
            score = known[1]
            if known[2] == 0 or known[2] > 0 and score >= beta or known[2] < 0 and score <= alpha:
                return score
        first, killers, history = known[3] if known else None, self.killers[min(ply, FAR)], self.history

        def order(m):
            if m == first:
                return 10 ** 9
            if b.at[m[1]] != "." or m[2]:
                return 10 ** 6 + self._gain(m)
            return 10 ** 5 if m in killers else history.get((m[0], m[1]), 0)
        was, best, choice, tried = alpha, -MATE * 2, None, 0
        for m in sorted(b.tries(), key=order, reverse=True):
            if not b.push(m):
                b.pop()
                continue
            tried += 1
            if tried == 1:
                score = -self._search(depth - 1, -beta, -alpha, ply + 1)
            else:  # the rest only have to be shown to be worse, and the least likely of them not so deep
                less = 1 if tried > 5 and depth >= 3 and not checked and b.at[m[1]] not in "Qq" and b._before[-1][2] == "." else 0
                score = -self._search(depth - 1 - less, -alpha - 1, -alpha, ply + 1)
                if less and score > alpha:
                    score = -self._search(depth - 1, -alpha - 1, -alpha, ply + 1)
                if alpha < score < beta:
                    score = -self._search(depth - 1, -beta, -alpha, ply + 1)
            b.pop()
            if score > best:
                best, choice = score, m
                alpha = max(alpha, score)
                if score >= beta:
                    if b.at[m[1]] == ".":
                        self.killers[min(ply, FAR)] = [m, *[k for k in killers if k != m]][:2]
                        history[m[0], m[1]] = history.get((m[0], m[1]), 0) + depth * depth
                    break
        if not tried:
            return -MATE + ply if checked else 0
        self.table[b.key] = (depth, best, 1 if best >= beta else -1 if best <= was else 0, choice)
        return best
