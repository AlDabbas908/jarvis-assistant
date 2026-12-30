"""No model, clock or web search can supply missing dates."""
from docx import Document
from test_vault_maker import pdf

from jarvis.timeline_dates import DATED, HIJRI, UNCLEAR, Passage, events, read, selected


def extract(*texts):
    return events(Passage(f"Paragraph {n}", text) for n, text in enumerate(texts, 1))


def test_quoted_dates_in_order_and_an_unplaced_season():
    parts = ("The theatre opened in the early 1960s.", "That summer the roof leaked.",
             "The bridge fell around 1914.", "In 44 BC the gates closed. In 330–320 BC a hall was built.",
             "AD 106: A new road.", "15 March 71 BC: A statue.")
    rows = extract(*parts)
    assert [r.date for r in rows] == ["330–320 BC", "15 March 71 BC", "44 BC", "AD 106", "around 1914", "early 1960s", "That summer"]
    assert rows[-1].section == UNCLEAR and rows[-1].words == "the roof leaked"
    assert rows[-2].words == "The theatre opened"
    assert all(r.date in parts[int(r.place.split()[1])-1] for r in rows)


def test_numeric_formats_same_year_and_unjustified_order():
    rows = extract("2 December 2000: Reopening", "2000-04-30: Launch", "05/06/2000: Review",
                   "February 29, 2000: First meeting", "30/11/2000: End", "2000: Whole report",
                   "29 February 2001: Not a leap day", "March 4: No year", "Before 1950: Foundation")
    assert [r.date for r in rows if r.section == DATED] == ["February 29, 2000", "2000-04-30", "30/11/2000", "2 December 2000"]
    assert [r.date for r in rows if r.section == UNCLEAR] == ["05/06/2000", "2000", "29 February 2001", "March 4", "Before 1950"]


def test_spans_once_ordered_by_start_and_never_flipped():
    rows = extract("From 1914 to 1918: repairs", "1915: flood", "40 BC–AD 12: transition", "1919–23: rebuilding",
                   "Between 1880 and 1890 the port opened.", "2000–1995: disputed", "April–June 2012: exhibition",
                   "4–6 March 2012: fair", "July 1–4, 2012: festival", "3 May – 6 June 2012: concerts")
    assert [r.date for r in rows] == ["40 BC–AD 12", "Between 1880 and 1890", "From 1914 to 1918", "1915",
                                      "1919–23", "4–6 March 2012", "April–June 2012", "3 May – 6 June 2012",
                                      "July 1–4, 2012", "2000–1995"]
    assert rows[-1].section == UNCLEAR


def test_hijri_kept_in_its_own_order_without_inventing_equivalents():
    rows = extract("بدأ العمل في ١ رمضان ١٤٤٥ هـ.", "افتتح في ٢ آذار ٢٠١٢.", "AH 900: A chronicle.",
                   "سنة ١٤٠٠–١٤٠٥هـ توسع الميناء.", "١٥ ق.م. أسس الميناء.", "١ محرم ١٤٤٥ هـ انطلق الموسم.",
                   "في ذلك الصيف جف النهر.", "٢٠٢١م عاد المطر.", "1446 AH: new school.")
    assert [(r.date, r.section) for r in rows] == [
        ("١٥ ق.م.", DATED), ("٢ آذار ٢٠١٢", DATED), ("٢٠٢١م", DATED), ("AH 900", HIJRI), ("١٤٠٠–١٤٠٥هـ", HIJRI),
        ("١ محرم ١٤٤٥ هـ", HIJRI), ("١ رمضان ١٤٤٥ هـ", HIJRI), ("1446 AH", HIJRI), ("ذلك الصيف", UNCLEAR)]


def test_printed_numbers_are_not_necessarily_dates():
    assert not extract("ID 2023. Page 1945. Phone 079 555 1995. 2300 students. £1500. 1200 km. 2024.75. X2000.")
    assert not extract("A title with no dates at all.")
    assert [r.date for r in extract("In 1914 it opened and in 1914 it closed.")] == ["1914", "1914"]
    assert [r.section for r in extract("1990s: study", "1991: proposal")] == [DATED, UNCLEAR]


def test_no_crowding_and_every_mention_is_available_to_check():
    rows = extract(*(f"In {1900+n} work resumed." for n in range(35)), "That winter it closed.", "AH 960: a map.")
    show = selected(rows)
    assert len(rows) == 37 and len(show) == 20 and {0, 34, 35, 36} <= show
    assert all(rows[i].place == f"Paragraph {i+1}" for i in range(35))
    assert selected(rows[:20]) == set(range(20))


def test_real_word_and_pdf_places(tmp_path):
    path = tmp_path / "Made up.docx"
    doc = Document()
    doc.add_heading("Our school", level=1)
    doc.add_paragraph("The first school opened in 1938.")
    doc.add_table(1, 1).cell(0, 0).text = "In 1923 a library opened."
    doc.save(path)
    rows, blank, tracked = read(path)
    assert not blank and not tracked
    assert [r.place for r in rows] == ["Table 1, row 1, column 1", "Paragraph 2"]
    path = path.with_suffix(".pdf")
    pdf(path, ["The first school opened in 1938.", "In 1923 a library opened."])
    assert [r.place for r in read(path)[0]] == ["Page 2", "Page 1"]


def test_same_sentence_capsules_and_qualifiers_never_swapped():
    assert [r.words for r in extract("In 1910, we came, in 1913, we left.")] == ["we came", "we left"]
    assert [r.words for r in extract("War began in 1914, peace in 1918.")] == ["War began", "peace"]
    assert [r.words for r in extract("عام ١٩١٤م بدأت الحرب وفي عام ١٩١٨م انتهت.")] == ["بدأت الحرب", "انتهت"]
    assert [r.date for r in extract("Late 1960s: gallery.", "Early 1960s: school.", "c.450 BC: arch.",
                                   "3rd century BC: wall.")] == ["c.450 BC", "3rd century BC", "Early 1960s", "Late 1960s"]
    assert not extract("Call 079-555-1980 for 1000 seats. It cost 1500.")
