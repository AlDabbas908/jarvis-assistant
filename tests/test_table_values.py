import csv
import io
import zipfile
from datetime import date

import pytest

from jarvis.making.formulas import serial
from jarvis.making.sheet import from_picture
from jarvis.table_values import Reading, typed


def table(*rows):
    return typed([[Reading(v) for v in row] for row in rows])


@pytest.mark.parametrize("inputs, expected", [
    (["1.234,50 €", "(2,00)", "35%", "0,150"], [1234.5, -2, .35, .15]),
    (["$1,234.50", "1,234", "−2.00", "(£1.20)"], [1234.5, 1234, -2, -1.2]),
    (["١٬٢٣٤٫٥٠", "۳۵٪", "(٢)", "١٢٫٣٤٥ JOD"], [1234.5, .35, -2, 12.345]),
    (["31/01/2025", "03/04/2025", "2025-04-03", "3 April 2025"], [serial(date(2025, 1, 31))] + [serial(date(2025, 4, 3))] * 3),
    (["079 555 1234", "0795551234", "00031", "1234567890123456"], ["079 555 1234", "0795551234", "00031", "1234567890123456"]),
])
def test_conventions(inputs, expected):
    cells = table(inputs).rows[0]
    assert [c.value for c in cells] == expected
    assert not any(c.check for c in cells)


def test_unreadable_ambiguous_and_wrong_totals():
    t = table(["Name", "May", "June", "Total"], ["Tima", "1.20", "0.10", "1.30"],
              ["Nilo", "4.50", "2", "7.50"], ["Total", "6.70", "2.10", "8.80"])
    assert t.wrong == [(2, 3), (3, 1)]
    assert t.report(4, 2).startswith("2 cells") and "E6, C7" in t.report(4, 2)
    uncertain = table(["?", "", "[illegible]", "03/04/2025", "1,234"]).rows[0]
    assert all(c.check for c in uncertain)
    assert [c.value for c in uncertain] == [None, None, None, "03/04/2025", "1,234"]


def test_literals_formats_and_highlights():
    words = ['=HYPERLINK("https://example.org")', "+cmd", "-cmd", "@cmd", "  =1+1", "0795551234"]
    t = table(words, ["", "2025-04-03", "12.50%", "€1,234.50", "(42)", "1234567890123456"])
    out = io.BytesIO()
    from_picture(t, out)
    with zipfile.ZipFile(out) as book:
        cells = book.read("xl/worksheets/sheet1.xml")
        assert b"<f" not in cells.replace(b"<formula", b"") and b"hyperlink" not in cells
        assert b' t="s"' in cells and b"<v>0.125</v>" in cells and b"<v>-42</v>" in cells
        styles = book.read("xl/styles.xml")
        assert b"FFEB84" in styles and b"d mmm yyyy" in styles
    out = io.BytesIO()
    from_picture(t, out, csv=True)
    first, second = list(csv.reader(io.StringIO(out.getvalue().decode("utf-8-sig"))))
    assert first == ["'" + w.strip() for w in words]
    assert second == ["", "2025-04-03", "12.50%", "1234.5", "-42.0", "'1234567890123456"]
