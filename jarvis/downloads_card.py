"""Say the counts. Put names on the private card, with room for every section even on a busy day."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime

from .conversation import unkept
from .health import short
from .downloads_plan import OLD, within


def number(n, thing, plural=None):
    return f"{n:,} {thing if n == 1 else plural or thing + 's'}"


def _clean(name):
    return re.sub(r"[\x00-\x1f`\u202a-\u202e\u2066-\u2069]", " ", name).strip()


def say_names(names):
    shown = [_clean(n) if len(n) <= 70 else _clean(n[:48] + "…" + n[-12:]) for n in names[:2]]
    if not shown:
        return ""
    more = f" and {len(names) - 2:,} more" if len(names) > 2 else ""
    return unkept(" and ".join(shown) + more)


def summary(plan):
    n, copies, old = len(plan.moves), len(plan.extras()), len(plan.old)
    if not n:
        return f"There's nothing to move {within(plan.called)}."
    folders = len({m.folder for m in plan.moves.values()})
    said = f"I'd move {number(n, 'file')} into {number(folders, 'folder')}."
    also = [number(copies, "extra copy", "extra copies")] if copies else []
    if old:
        also.append(number(old, "large old file"))
    if also:
        said += " I found " + " and ".join(also) + ". I'll ask about those separately."
    if plan.unchecked:
        said += " I reached the limit for comparing files."
    if plan.left:
        said += f" I'll leave {number(len(plan.left), 'item')} alone."
    return said


def _card(title, body):
    return {"title": title, "text": unkept(body), "private": True, "key": "tidy-downloads"}


def _name(name, limit):
    name = _clean(name)
    if len(name) > limit:
        name = name[:limit - 14] + "…" + name[-12:]
    return f"`{name}`"


def _sample(items, most, fmt):
    shown = [fmt(n) for n in items[:most]]
    if len(items) > most:
        shown.append(f"*and {len(items) - most:,} more*")
    return ", ".join(shown)


def _big(m, length, *, moved=False):
    try:
        date = datetime.fromtimestamp(m.mark.modified / 1e9).strftime("%d %b %Y")
    except (ValueError, OSError, OverflowError):
        date = "date unavailable"
    return f"{_name(m.to if moved else m.name, length)} ({short(m.mark.size)}, {date})"


def _details(plan, most, length):
    def name(n):
        return _name(n, length)

    def move(m):
        return name(m.name) if m.name == m.to else f"{name(m.name)} → {name(m.to)}"

    groups, left = defaultdict(list), defaultdict(list)
    for m in plan.moves.values():
        groups[m.folder].append(m)
    for why, n in plan.left:
        left[why].append(n)
    lines = [f"### Move {number(len(plan.moves), 'file')} {within(plan.called)}",
             "Yes moves only. Try “only the pictures”, “leave the zip files” or “not the doubles”."]
    for folder, moves in sorted(groups.items()):
        where = "existing" if plan.folders[folder] else "new"
        lines.append(f"- **{_clean(folder)}** ({len(moves):,}, {where}) · {_sample(moves, most, move)}")
    lines.append(f"\n### Doubles · {number(len(plan.extras()), 'extra copy', 'extra copies')} · separate question")
    for g in plan.doubles[:most]:
        lines.append(f"- Keep {name(g[0])} · {_sample(g[1:], most, name)}")
    if len(plan.doubles) > most:
        lines.append(f"- And {len(plan.doubles) - most:,} more sets")
    if plan.unchecked:
        lines.append(f"Comparison limit reached. {number(len(plan.unchecked), 'file')} not fully checked for doubles.")
    lines.append(f"\n### Large and old · {len(plan.old) + len(plan.held):,}")
    lines.append(f"At least 1 GB and {OLD} days old.")
    if plan.old:
        lines.append(f"- Separate question ({len(plan.old):,}) · " + _sample(plan.old, most, lambda n: _big(plan.moves[n], length)))
    if plan.held:
        lines.append(f"- Excluded from that question, doubles or incomplete checks ({len(plan.held):,}) · " +
                     _sample(plan.held, most, lambda n: _big(plan.moves[n], length)))
    lines.append(f"\n### Left alone · {len(plan.left):,}")
    for why, names in sorted(left.items()):
        lines.append(f"- **{why}** ({len(names):,}) · {_sample(sorted(names), most, name)}")
    return "\n".join(lines)


def card(plan):
    count = len(plan.moves) + len(plan.left)
    for most, length in ((count if count <= 80 else 6, 260), (6, 96), (4, 48), (3, 32)):
        body = _details(plan, most, length)
        if len(body) < 11500:
            break
    return _card(f"{title(plan.called)} · proposed moves", body)


def title(called):
    return called.removeprefix("your ").capitalize() if called == "your desktop" else called.removeprefix("your ")


def outcome(said, left, plan=None, pairs=None, old=None, called="Downloads"):
    lines = [said]
    if left:
        lines.extend([f"\n### Couldn't change · {len(left):,}", _sample(left, 16, lambda n: _name(n, 200))])
    if pairs:
        groups = defaultdict(list)
        for n, keeper in pairs.items():
            groups[keeper].append(n)
        lines.append(f"\n### Extra copies · {len(pairs):,}")
        for keeper, copies in list(groups.items())[:8]:
            lines.append(f"- Keep {_name(plan.moves[keeper].to, 90)} · {_sample(copies, 6, lambda n: _name(plan.moves[n].to, 90))}")
        if len(groups) > 8:
            lines.append(f"- And {len(groups) - 8:,} more sets")
    elif old:
        lines.append(f"\n### Large and old · {len(old):,}")
        lines.extend(f"- {_big(plan.moves[n], 180, moved=True)}" for n in old[:12])
        if len(old) > 12:
            lines.append(f"- And {len(old) - 12:,} more")
    return _card(title(plan.called if plan else called), "\n".join(lines))
