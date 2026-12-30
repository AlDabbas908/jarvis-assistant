"""Append selected tables by heading. Only the user can approve a fuzzy match."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .request_words import after_preface
from . import arabic_names
from .actions.pc import ActionError
from .actions.runner import tidy
from .conversation import shown, unkept
from .excel_table import _words
from .personality import normalize
from .table_values import _digits
from .workbook_tables import Selection, TableJob

_FILES = r"(?:(?:all|of|the|these|those|my|both|selected|two) )*(?:spread ?sheets|workbooks|(?:excel )?(?:sheets|tables)|(?:excel|csv|xlsx) files)"
_JOIN = re.compile(rf"(?:put {_FILES} together|(?:combine|join|merge|append|stack) {_FILES}(?: together)?)"
                   r"(?: (?:in|into|as) (?:a |one |a single )?(?:new )?(?:spreadsheet|workbook|table|sheet|excel file))?")
_GROUPS = (("qty", "quantity", "الكمية", "كمية"), ("amt", "amount", "المبلغ", "مبلغ"),
           ("customer", "client", "العميل", "الزبون"), ("name", "الاسم", "اسم"),
           ("price", "سعر", "السعر"), ("date", "تاريخ", "التاريخ"), ("phone", "telephone", "mobile", "رقمالهاتف"),
           ("customername", "clientname", "اسمالعميل"), ("id", "identifier"), ("cost", "التكلفة"))
_ALIASES = {word: i for i, group in enumerate(_GROUPS) for word in group}


def key(heading):
    text = _words(unicodedata.normalize("NFKC", heading))
    return re.sub(r"[\s_ـ\u200b-\u200f\u061c]", "", _digits(text)) or heading.casefold()


def _similar(a, b):
    # Cross-script similarities are suggestions only, never automatic matches.
    if arabic_names.key(a) == arabic_names.key(b) or a in _ALIASES and _ALIASES[a] == _ALIASES.get(b):
        return True
    if min(len(a), len(b)) < 3:
        return False
    if max(len(a), len(b)) > min(len(a), len(b)) * 1.6:
        return False
    return SequenceMatcher(None, a, b).ratio() >= .74


class Columns:
    def __init__(self, sheets):
        self.heads, self.uses, self.pairs = {}, {}, []
        for i, sheet in enumerate(sheets):
            for name in sheet.heads:
                k = key(name)
                if i in self.uses.setdefault(k, set()):
                    raise ActionError("Two headings on the same sheet look identical. Give them distinct names first.")
                self.uses[k].add(i)
                self.heads.setdefault(k, name)
        # Never offer to put two cells of the same row in one column.
        earlier = {}
        for k in self.heads:
            # Never match different years, months or numbered fields.
            group = earlier.setdefault(tuple(re.findall(r"\d+", k)), [])
            for old in group:
                if self.uses[old].isdisjoint(self.uses[k]) and _similar(old, k):
                    self.pairs.append((old, k))
            group.append(k)

    def question(self):
        items = [f'{i}. “{self.heads[a]}” with “{self.heads[b]}”' for i, (a, b) in enumerate(self.pairs, 1)]
        return ("Which headings should I match? " + unkept(". ".join(items)) +
                ". Say yes for all, no to keep them separate, or just the pair numbers.")

    def layout(self, chosen):
        mapping = {k: k for k in self.heads}
        uses = {k: v.copy() for k, v in self.uses.items()}
        for i, (a, b) in enumerate(self.pairs, 1):
            if i not in chosen:
                continue
            a, b = mapping[a], mapping[b]
            if a == b:
                continue
            if not uses[a].isdisjoint(uses[b]):
                raise ActionError("Those matches would put two cells in the same place. I haven't joined the files. Choose distinct headings.")
            uses[a].update(uses[b])
            mapping = {k: a if v == b else v for k, v in mapping.items()}
        keys = list(dict.fromkeys(mapping.values()))
        source = "Source"
        while key(source) in self.heads:
            source += " file"
        positions = {k: j for j, k in enumerate(keys)}
        return [self.heads[k] for k in keys] + [source], {k: positions[v] for k, v in mapping.items()}


def _rows(sheets, width, positions):
    for sheet in sheets:
        columns = [positions[key(h)] for h in sheet.heads]
        source = sheet.source
        for n, values in sheet.rows:
            if n not in sheet.totals:
                # A sheet may supply only a few of the columns in a wide join.
                row = dict(zip(columns, values))
                row[width - 1] = source
                yield row


class JoinTables(TableJob):
    @staticmethod
    def request(text):
        return shown(text) == text and _JOIN.fullmatch(normalize(tidy(after_preface(text))))

    def start(self):
        files = Selection(self.brain, 2, 50)
        sheets = files.read()
        columns = Columns(sheets)
        files.check()

        def finish(chosen):
            heads, positions = columns.layout(chosen)
            path = files.save("Joined tables", heads, _rows(sheets, len(heads), positions))
            if deeds := getattr(self.brain, "deeds", None):
                deeds.finished("joined the tables", [path], deeds.group, local=True)
            totals = sum(len(s.totals) for s in sheets)
            empty = sum(s.empty for s in sheets)
            count = sum(len(s.rows) for s in sheets) - totals
            texts = sum(s.text_numbers for s in sheets)
            formulas = sum(s.formulas for s in sheets)

            def rows(n):
                return "row" if n == 1 else "rows"

            report = (f"I joined {count:,} {rows(count)} in {path.name} beside the originals. "
                      f"I left out {totals:,} total {rows(totals)} and {empty:,} empty {rows(empty)}.")
            if texts:
                report += f" I kept {texts:,} numeric {'entry' if texts == 1 else 'entries'} as text."
            if formulas:
                report += f" I used the saved values of {formulas:,} formulas." if formulas > 1 else " I used saved values for one formula."
            return report

        if not columns.pairs:
            return finish(set())

        def answer(reply):
            said = normalize(tidy(reply))
            if said in ("yes", "all", "all of them", "match all"):
                chosen = set(range(1, len(columns.pairs) + 1))
            elif said in ("no", "none", "keep them separate"):
                chosen = set()
            else:
                words = re.sub(r"\b(?:only|and|pairs?|numbers?)\b", "", said).split()
                digits = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
                chosen = {int(w) if w.isdecimal() and len(w) < 6 else digits.get(w, 0) for w in words}
                if not chosen or min(chosen) < 1 or max(chosen) > len(columns.pairs):
                    return None
            return lambda: self.checked(lambda: finish(chosen))

        return self.choose(columns.question(), answer)
