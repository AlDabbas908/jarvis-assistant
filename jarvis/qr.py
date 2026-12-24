"""A QR code for a short link, so a phone can open it from the screen. Standard library only: an update of Jarvis
installs nothing. Bytes, error correction L, versions 1 to 5 (up to 106 characters), which is one block of data."""
from __future__ import annotations

SIZES = {1: (19, 7), 2: (34, 10), 3: (55, 15), 4: (80, 20), 5: (108, 26)}  # version: bytes of data, of correction
MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
         lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3,
         lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)

_EXP, _LOG = [1] * 512, [0] * 256
for _i in range(1, 512):
    _EXP[_i] = _EXP[_i - 1] << 1 ^ (0x11D if _EXP[_i - 1] & 128 else 0)
for _i in range(255):
    _LOG[_EXP[_i]] = _i


def _times(a: int, b: int) -> int:
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _correction(data: list[int], n: int) -> list[int]:
    by = [1]
    for i in range(n):
        by = [a ^ _times(b, _EXP[i]) for a, b in zip([*by, 0], [0, *by])]
    left = [*data, *[0] * n]
    for i in range(len(data)):
        k = left[i]
        for j, b in enumerate(by):
            left[i + j] ^= _times(b, k)
    return left[-n:]


def _words(text: bytes, version: int) -> list[int]:
    size, n = SIZES[version]
    bits = f"0100{len(text):08b}" + "".join(f"{b:08b}" for b in text)
    bits += "0" * min(4, size * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(size - len(data))]
    return data + _correction(data, n)


def _ugly(grid) -> int:
    """How hard it would be to read: long runs and solid squares of one colour, and too much of either."""
    score = 0
    for lines in (grid, list(zip(*grid))):
        for line in lines:
            run = 1
            for a, b in zip(line, [*line[1:], None]):
                if a == b:
                    run += 1
                    continue
                score += run - 2 if run >= 5 else 0
                run = 1
    n = len(grid)
    score += 3 * sum(grid[r][c] == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    return score + 10 * int(abs(sum(map(sum, grid)) * 20 / n / n - 10))


def qr(text: str) -> list[str]:
    """The code as rows of "1" (dark) and "0", without the empty margin of 4 it needs round it."""
    raw = text.encode("utf-8")
    version = next((v for v, (size, _) in SIZES.items() if len(raw) + 2 <= size), None)
    if version is None:
        raise ValueError("too long for a QR code")
    n = 17 + 4 * version
    base = [[None] * n for _ in range(n)]
    for top, left in ((0, 0), (0, n - 7), (n - 7, 0)):  # the three corners
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < n and 0 <= left + c < n:
                    ring = max(abs(r - 3), abs(c - 3))
                    base[top + r][left + c] = int(ring in (0, 1, 3))
    if version > 1:
        for r in range(-2, 3):
            for c in range(-2, 3):
                base[n - 7 + r][n - 7 + c] = int(max(abs(r), abs(c)) != 1)
    for i in range(8, n - 8):
        base[6][i] = base[i][6] = 1 - i % 2
    places = [([(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)][i],
               (n - 1 - i, 8) if i < 7 else (8, n - 15 + i)) for i in range(15)]
    for pair in places:
        for r, c in pair:
            base[r][c] = 0
    base[n - 8][8] = 1
    bits = iter("".join(f"{w:08b}" for w in _words(raw, version)))
    free, up, right = [], True, n - 1
    while right > 0:
        if right == 6:
            right -= 1
        for i in range(n):
            r = n - 1 - i if up else i
            free += [(r, c, int(next(bits, "0"))) for c in (right, right - 1) if base[r][c] is None]
        up, right = not up, right - 2
    best = None
    for k, mask in enumerate(MASKS):
        grid = [list(row) for row in base]
        for r, c, bit in free:
            grid[r][c] = bit ^ (mask(r, c) == 0)
        form = 0b01 << 3 | k  # correction L, and which mask
        rest = form << 10
        for i in range(14, 9, -1):
            if rest >> i & 1:
                rest ^= 0b10100110111 << i - 10
        form = (form << 10 | rest) ^ 0b101010000010010
        for i, pair in enumerate(places):
            for r, c in pair:
                grid[r][c] = form >> 14 - i & 1
        score = _ugly(grid)
        if best is None or score < best[0]:
            best = score, grid
    return ["".join(map(str, row)) for row in best[1]]
