# Messy speech after 1.5.0

On 410 spoken-style requests, Jarvis recognised **408 locally**, up from 306, and **410 with a scripted PC planner**, up from 307. In each mode **155 of 155 near misses** avoided the named feature, up from 152. The two planner-dependent requests combine opening Calculator and checking new mail, in opposite orders.

These are regression scores on the same examples used to develop the fixes. They measure routing from text. A microphone test would measure transcription, and a live model test would show how often a model picks the intended actions. Neither is part of this score.

## What changed

* Local handlers reuse the existing cleanup for hesitation, repeated courtesies and Arabic lead-ins. The source, recipient and message stay intact. File and display requests also cover dictated extensions, homophones and regional words such as “autocue”.
* A single corrected duration or percentage can reach the existing reminder, slide notes, GIF or text-size handler. Withdrawn print requests and redaction followed by a second action no longer start the first job.
* “Could you forget what I just said” now asks about the conversation. In the original run it erased an unrelated fact on the fake computer.
* A restarted ordinal can choose a draft recipient for a fresh readback. It cannot approve the send or teach a new preferred contact. Ambiguous choices get one short question.
* The preview can interpret ordinal step numbers and a corrected step order. The tests check that editing the preview opens nothing.

## How the score works

The guide comparison from 1.5.0 (`ead791e8`) to `codex-joined-11` (`59142b3a`) identified 49 new or changed entries. The fiftieth group exercises follow-ups. The table uses `old_copies` for the privacy inventory with older copies present, `word_pdf` for the original conversion direction and `phone_queue` for the phone outbox. A Mac suffix separates updated contexts from earlier tests of the same feature.

The existing [request blocks](../tests/messy_since.py), [score](../tests/score_since.py) and [all-features fixtures](../tests/together.py) play each example on a fresh assistant. Each cell gives the original score on `59142b3a` and the branch score, followed by the number tested.

* **Local** counts the intended handler, action or dedicated route. A generic PC or chat route earns nothing. A necessary clarification counts when it asks the right question. Recognition does not imply a file was successfully produced or a job completed.
* **With scripted planner** repeats the turn with a fixed stand-in available. Of the 565 new turns, 14 reached the PC planner on the branch, including the two compound mail requests. Both steps must run on the stand-ins in the requested order.
* **Near misses** count only when the tested feature stays out. An older feature may answer. Both modes gave the same results.
* The [regression tests](../tests/test_messy_since.py) also check tool arguments, time and range corrections, pending questions, and prompts for speaker notes, word lists, spreadsheet operations and shortcut lookup. They replay model handoffs with each service simulated alone. The extra checks do not enlarge the score.

| Feature | Local | With scripted planner | Near misses avoided in both runs |
|---|---:|---:|---:|
| `guest` | 2 → 8 / 8 | 2 → 8 / 8 | 4 → 4 / 4 |
| `off_record` | 4 → 8 / 8 | 4 → 8 / 8 | 4 → 4 / 4 |
| `undo` | 7 → 8 / 8 | 7 → 8 / 8 | 4 → 4 / 4 |
| `last_failure` | 2 → 8 / 8 | 2 → 8 / 8 | 3 → 3 / 3 |
| `double_files` | 7 → 9 / 9 | 7 → 9 / 9 | 4 → 4 / 4 |
| `same_letter` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `speaker_notes` | 7 → 9 / 9 | 7 → 9 / 9 | 3 → 3 / 3 |
| `old_copies` | 6 → 8 / 8 | 6 → 8 / 8 | 2 → 2 / 2 |
| `clock_travel` | 5 → 9 / 9 | 5 → 9 / 9 | 2 → 2 / 2 |
| `arabic_names` | 8 → 8 / 8 | 8 → 8 / 8 | 2 → 2 / 2 |
| `pdf_to_word` | 5 → 8 / 8 | 5 → 8 / 8 | 4 → 4 / 4 |
| `compare_folders` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `photo_collage` | 7 → 9 / 9 | 7 → 9 / 9 | 3 → 3 / 3 |
| `pdf_stamps` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `teleprompter` | 6 → 9 / 9 | 6 → 9 / 9 | 3 → 3 / 3 |
| `clip_to_gif` | 6 → 9 / 9 | 6 → 9 / 9 | 3 → 3 / 3 |
| `what_colour` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `word_list` | 8 → 8 / 8 | 8 → 8 / 8 | 3 → 3 / 3 |
| `timeline` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `app_shortcuts` | 5 → 8 / 8 | 5 → 8 / 8 | 3 → 3 / 3 |
| `join_tables` | 5 → 8 / 8 | 5 → 8 / 8 | 4 → 4 / 4 |
| `clean_table` | 4 → 8 / 8 | 4 → 8 / 8 | 4 → 4 / 4 |
| `follow_ups` | 8 → 9 / 9 | 8 → 9 / 9 | 3 → 3 / 3 |
| `essay` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `live_show_mac` | 8 → 8 / 8 | 8 → 8 / 8 | 3 → 3 / 3 |
| `table_from_picture` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `spreadsheet_mac` | 8 → 8 / 8 | 8 → 8 / 8 | 3 → 3 / 3 |
| `recording_mac` | 8 → 8 / 8 | 8 → 8 / 8 | 3 → 3 / 3 |
| `hands_free` | 7 → 8 / 8 | 7 → 8 / 8 | 4 → 4 / 4 |
| `apple_mail` | 7 → 8 / 10 | 8 → 10 / 10 | 3 → 3 / 3 |
| `self_backup` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `black_out` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 4 / 4 |
| `photo_finder_mac` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `clean_recording` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `printing` | 7 → 8 / 8 | 7 → 8 / 8 | 2 → 4 / 4 |
| `word_pdf` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `pdf_pages` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `word_edit_mac` | 5 → 8 / 8 | 5 → 8 / 8 | 3 → 3 / 3 |
| `wrong_keyboard` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `look_back` | 5 → 8 / 8 | 5 → 8 / 8 | 2 → 2 / 2 |
| `sharing` | 7 → 8 / 8 | 7 → 8 / 8 | 3 → 3 / 3 |
| `move_to_other` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `show_first` | 4 → 8 / 8 | 4 → 8 / 8 | 3 → 3 / 3 |
| `phone_queue` | 7 → 8 / 8 | 7 → 8 / 8 | 2 → 2 / 2 |
| `phone_buttons` | 6 → 8 / 8 | 6 → 8 / 8 | 4 → 4 / 4 |
| `easy` | 5 → 9 / 9 | 5 → 9 / 9 | 3 → 3 / 3 |
| `wallpaper` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `slow_internet` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `offline_later` | 5 → 8 / 8 | 5 → 8 / 8 | 2 → 2 / 2 |
| `trouble` | 6 → 8 / 8 | 6 → 8 / 8 | 3 → 3 / 3 |
| `all` | 306 → 408 / 410 | 307 → 410 / 410 | 152 → 155 / 155 |

## Reproducing the comparison

Run the same scorer and fixtures with both revisions of Jarvis. Commit `c7820529` contains the new examples on the original Jarvis code. Use separate output names on each revision and keep the same working directory for the cache.

```sh
MESSY_OUT=before python -m pytest -q -n 4 tests/score_since.py
MESSY_OUT=after python -m pytest -q -n 4 tests/test_messy_since.py
python tests/score_since.py before
python tests/score_since.py after
```

The reports also include the previous 44 groups. The table above counts only `SINCE_150`. For the separate compatibility check, run the first command below on `59142b3a` and the second on the branch. Keep the original input and results in the pytest cache between runs.

```sh
MESSY_OUT=base python -m pytest -q -n 4 tests/old_talks.py
MESSY_OUT=compared MESSY_COMPARE=base python -m pytest -q -n 4 tests/old_talks.py
```

The comparison uses `understood()` from [the guide tests](../tests/test_guide.py) and checks commands, routes, local handlers, feature credit and tools. All 3,988 earlier turns matched, including every one of the 1,046 guide phrases.

## Verification on Linux

All 4,883 focused tests passed with Python 3.13. The full suite ran once with four workers. It reported 36,090 passes, 41 skips and three known Chromium failures. The two gadget tests could not open a local copy, and printing the A4 page timed out. No tests were disabled or excluded for this run.

Windows, Mac, iPhone and signed-in services were simulated. Real-device checks still include Office edits, Apple Mail and Photos, phone pairing, guest return and private readbacks. Try spoken corrections and code-switching with a real microphone. Check compound requests and ambiguous follow-ups with each service signed in alone, stopping at any send or delete confirmation.
