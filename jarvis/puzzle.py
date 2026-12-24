"""A sudoku for the printed paper. Made here, the same one all day, and with exactly one answer."""
from __future__ import annotations

import random

ALL = 0b1111111110


def _open(grid: list[int], at: int) -> int:
    """The numbers that could go there, as bits."""
    r, c = divmod(at, 9)
    used = 0
    for i in range(9):
        used |= 1 << grid[r * 9 + i] | 1 << grid[i * 9 + c] | 1 << grid[(r // 3 * 3 + i // 3) * 9 + c // 3 * 3 + i % 3]
    return ALL & ~used


def answers(grid: list[int], most: int = 2, rng: random.Random | None = None) -> list[list[int]]:
    """Up to `most` ways of filling it in."""
    best, choices = -1, 0
    for at in range(81):
        if not grid[at]:
            could = _open(grid, at)
            if best < 0 or could.bit_count() < choices.bit_count():
                best, choices = at, could
                if could.bit_count() < 2:
                    break
    if best < 0:
        return [grid[:]]
    numbers, found = [n for n in range(1, 10) if choices >> n & 1], []
    if rng:
        rng.shuffle(numbers)
    for n in numbers:
        grid[best] = n
        found += answers(grid, most - len(found), rng)
        if len(found) >= most:
            break
    grid[best] = 0
    return found


def sudoku(seed: str, given: int = 32) -> list[int]:
    """81 numbers, 0 for an empty square, with about `given` filled in."""
    rng = random.Random(seed)
    grid = answers([0] * 81, 1, rng)[0]
    left = 81
    for at in rng.sample(range(41), 41):  # in pairs, opposite each other, as they are in newspapers
        pair = {at, 80 - at}
        if left - len(pair) < given:
            break
        kept = {i: grid[i] for i in pair}
        for i in pair:
            grid[i] = 0
        if len(answers(grid[:])) != 1:
            for i, n in kept.items():
                grid[i] = n
        else:
            left -= len(pair)
    return grid
