# Messy speech after 1.3.0

Jarvis recognized **412 of 440 requests** with code alone, up from 274. With the scripted planner it recognized **422**, up from 280. In both runs, **all 198 near misses** avoided their named feature, up from 188. The 44 requests set aside for a real model are outside those totals.

The most important changes concern requests people withdraw or correct. Jarvis leaves uncertain recipients, file choices and paragraph targets unresolved. A speaker can ask how to edit a spreadsheet without starting an edit. Explicit requests still go through the existing approval checks. The parsers also accept more common hesitations, Arabic courtesies, restarts, polite questions and dictated file types.

## What was measured

The comparison starts at `everything-built` commit `0dff17157d78`. Comparing its guide with `cbd448c` gives 29 new entries and 14 changed ones. The table separates two changes to `open` — naming an app and following one step. Each of the 44 groups has ten requests, including an Arabic and English example, and at least four near misses. Eleven groups have two extra near misses about changing or withdrawing a request. All names and conversations in the new examples are fictional.

The figures measure **which request Jarvis recognized**. The tests start from text and use the same examples that informed the fixes. They do not measure microphone transcription, live model quality or successful completion on a device.

* **Code** runs `understood()` on a fresh assistant with competing features enabled. A dedicated feature route, tool or local handler counts. A general handoff to chat or the PC planner earns no credit.
* **Planner** repeats the turn with a scripted response available if the PC planner is reached. The script uses the words alone, with plans for WhatsApp attachments, bill balances and job reports. Other requests get a clarification. Of 638 turns in this mode, 36 reached the stand-in before the changes and 37 afterward. The difference between code and planner scores comes from WhatsApp files. The test checks the resulting read or send question and waits without approving it.
* **Near misses avoided** counts utterances that did not trigger the named feature. Another feature may legitimately answer. The tests also check for unintended effects on the fakes. The ten original false triggers were three spreadsheet requests, two phone file requests and one each for exam marking, Mac texts, Word deletion, message editing and invitations. A false trigger can be a wrong offer even when nothing was sent.
* **Model only** contains 44 more requests in `tests/messy_since.py` that require context or interpretation across actions, corrections or languages. They are separate from both denominators. A partial match to those requests would be misleading.

The tests use the existing guide, live task and messy talk helpers. Depending on the request, they check the exact calculation, app, sender, direction, readback or pending question. A paired phone, pending message, photo follow-up, file selection or open document is set up only where the example calls for it. The same state is used on both revisions.

## Results by feature

Each cell runs from the original result to the branch result. Higher is better in all four columns.

| Feature | Label | Code / 10 | Planner / 10 | Near misses avoided, code | Near misses avoided, planner |
|---|---|---:|---:|---:|---:|
| `collect_sources` | Saved quotes | 6 → 8 | 6 → 8 | 4 → 4 / 4 | 4 → 4 / 4 |
| `flashcards` | Flashcards | 8 → 10 | 8 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `mock_exam` | Mock exam | 8 → 10 | 8 → 10 | 3 → 4 / 4 | 3 → 4 / 4 |
| `live_show` | Live presentation | 6 → 10 | 6 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `mind_map` | Mind map | 8 → 10 | 8 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `translate_document` | Document translation | 6 → 9 | 6 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `spreadsheet` | Spreadsheet | 8 → 10 | 8 → 10 | 3 → 6 / 6 | 3 → 6 / 6 |
| `mac_texts` | Mac texts | 8 → 10 | 8 → 10 | 5 → 6 / 6 | 5 → 6 / 6 |
| `call_notes` | Call notes | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `whatsapp_file` | WhatsApp files | 0 → 0 | 6 → 10 | 6 → 6 / 6 | 6 → 6 / 6 |
| `unsubscribe` | Newsletter unsubscribe | 4 → 9 | 4 → 9 | 6 → 6 / 6 | 6 → 6 / 6 |
| `job_report` | Overnight job report | 4 → 10 | 4 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `folder_rules` | Folder rules | 7 → 9 | 7 → 9 | 6 → 6 / 6 | 6 → 6 / 6 |
| `bills` | Shared bills | 7 → 9 | 7 → 9 | 6 → 6 / 6 | 6 → 6 / 6 |
| `run_out` | Expiry dates | 8 → 9 | 8 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `ask_my_files` | Questions about files | 6 → 10 | 6 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `the_rest` | Finish a list | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `paper_scan` | Paper scan | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `draw_pictures` | Drawing | 8 → 10 | 8 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `photo_finder` | Find a photo | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `small_print` | Small print | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `sign_it` | PDF signature | 6 → 10 | 6 → 10 | 6 → 6 / 6 | 6 → 6 / 6 |
| `word_edit` | Word editing | 7 → 10 | 7 → 10 | 5 → 6 / 6 | 5 → 6 / 6 |
| `phone_files` | Files to phone | 5 → 9 | 5 → 9 | 4 → 6 / 6 | 4 → 6 / 6 |
| `phone_outbox` | Phone outbox | 0 → 10 | 0 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `phone_places` | Place reminders | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `phone_share` | Send to Jarvis | 5 → 9 | 5 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `quick_ask` | Quick box | 5 → 10 | 5 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `top_bar` | Mac menu bar | 4 → 10 | 4 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `lesson` | Lesson notes | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `recording` | Screen recording | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `message` | Edit a pending message | 6 → 9 | 6 → 9 | 5 → 6 / 6 | 5 → 6 / 6 |
| `whatsapp` | WhatsApp readback | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `friends` | Invite a friend | 7 → 10 | 7 → 10 | 5 → 6 / 6 | 5 → 6 / 6 |
| `open` | Identify an app | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `step` | Follow one step | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `apps` | App installation | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `photo` | Photo follow-up | 8 → 10 | 8 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `sums` | Arithmetic | 7 → 9 | 7 → 9 | 4 → 4 / 4 | 4 → 4 / 4 |
| `phone` | Phone connection | 6 → 10 | 6 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `party` | Party mode | 5 → 10 | 5 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `display` | Move to the music | 3 → 10 | 3 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `missed` | Missed speech | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| `setup` | Account setup | 7 → 10 | 7 → 10 | 4 → 4 / 4 | 4 → 4 / 4 |
| **Total** | **44 groups** | **274 → 412 / 440** | **280 → 422 / 440** | **188 → 198 / 198** | **188 → 198 / 198** |

## Older requests

Of the 2,757 distinct older utterances, 2,745 went through `understood()` in `tests/test_guide.py` and 12 were direct commands. That helper requires a non-command, so the comparison checked the 12 command results separately. There were **zero changes** to the recorded command, route, local handler, guide features or tool sequence. The input covers the guide and ability examples, live task, newcomer and everyday cases, and the existing messy and competing-feature tests. The comparison uses isolated turns with the guide’s usual setup. It does not compare the wording of replies or attempt to recreate every preceding conversation.

During development, a change that protected against drafting to the first person named also dropped a corrected text from the planner. The final parser passes the whole correction to the planner. The local Mac handler leaves the recipient unresolved.

## Twenty remaining difficulties

The first 18 still miss in both modes. They are ordered by the likely cost of misunderstanding, starting with changed instructions and private material. The last two illustrate the ten WhatsApp file requests that still need the planner, one outgoing and one incoming. All ten reached the appropriate confirmation with the stand-in.

1. **message** — “no, make the text say bring tea” — The correction begins with “no”. The pending edit is lost.
2. **folder_rules** — “from now on, copy every PDF in Downloads to School” — The correction handler takes the turn before the rule can be offered for review.
3. **phone_files** — “I'm heading out, put my physics IA on my phone” — The reason before the request prevents a phone transfer offer.
4. **bills** — “how much I owe Dima for lunch” — The clipped question about a specific debt goes to chat.
5. **run_out** — “my driving licence, it expires on 9 June 2031” — The extra pronoun breaks the link between the licence and its expiry date.
6. **call_notes** — “meeting's starting, take notes on this call” — A reason before the recording request leaves the meeting without notes.
7. **lesson** — “class just started, take notes on my lecture” — The opening announcement hides the lecture request.
8. **small_print** — “before I agree, read the small print” — The preamble about agreement hides a request to review terms.
9. **the_rest** — “watch me do the first two” — The general demonstration feature gets the turn. It could mean two steps or two items.
10. **unsubscribe** — “too much junk, unsubscribe me from the newsletters I never read” — The complaint about junk mail prevents a review of the senders.
11. **sums** — “nine times, sorry, eight times seven” — Jarvis leaves the restarted calculation unanswered locally.
12. **phone_share** — “the send to Jarvis shortcut, can you set it up” — Naming the shortcut before the verb misses setup.
13. **translate_document** — “for my grandad, translate this document into Turkish” — The phrase about the intended reader comes before the translation request.
14. **paper_scan** — “for expenses, scan these receipts” — The reason before the scan request hides the instruction.
15. **collect_sources** — “for my English essay, save this quotation” — The project is given before the instruction to save the quote.
16. **photo_finder** — “where's that photo of the old red car” — A question about a particular image might refer to the open page or the user’s own library.
17. **apps** — “uh get me Firefox” — “Get” could mean opening an installed browser or downloading one.
18. **collect_sources** — “quotes for the chemistry essay please” — The fragment could mean saved sources or finding new quotes.
19. **whatsapp_file** — “uhm send my physics IA to Mum on WhatsApp” — A planner is needed for the readback and approval question.
20. **whatsapp_file** — “get the essay from Mum's chat on WhatsApp” — Only the planner recognizes the attachment request and asks before reading the chat.

## Test results

The single full Linux run with Python 3.13.5 and four workers had **27,552 passes, 15 failures and 38 skips**. Existing skips cover platform APIs, optional dependencies and test conditions. The full suite was not repeated.

Eleven of the 15 failed tests passed on focused reruns. The missed-speech parser had removed “I missed that” from “I missed that line”. It now removes that opening only before a follow-up question. All 98 missed-speech checks and 17 related older utterances passed afterward. Seven installer tests import `pip._vendor.packaging`, so the rerun used a separate copy of `pip` installed with `uv` outside the repository. The original environment was created with `--without-pip`. The mind-map and shared-video tests passed without changes. The Windows four-crash simulation failed again during the group rerun and passed in isolation on both revisions.

Four Chromium checks still failed. All four failed the same way with the original production code from `0dff17157d78`. Their tests and checks were left unchanged.

| Test | Observed failure |
|---|---|
| `test_gadget_apps.py::test_nothing_gets_out_of_an_app` | Chromium could not open the local test page. |
| `test_gadgets.py::test_trying_one_out` | Chromium could not open the local gadget preview. |
| `test_hud.py::test_the_strip_about_a_message_goes_with_its_time` | The expected message strip stayed hidden. |
| `test_paper.py::test_a_real_page_of_a4` | Headless Chromium timed out printing the test PDF. |

## Device and account checks still needed

All 1,276 measurements of the new corpus in the full suite matched the focused results, including the action names and waiting state.

The tests ran on Linux with Python 3.13. Windows, Mac, iPhone and signed-in integrations used stand-ins. No live microphone, audio playback, desktop input, account, transfer, signature, deletion, payment or submission was used to measure these results.

* On Windows, check a disposable Word document and Excel sheet. Try an ambiguous paragraph deletion, a question about removing duplicate rows, a retraction and an explicit request. Verify the preview and cancel it.
* On a Mac, check Messages readback, the menu bar, quick box, screen recording and missed speech. Check that a recipient correction never addresses a draft to the first name.
* On a paired iPhone, try the share shortcut, outbox, file offer and place reminders. Check that another device cannot approve the offer and that a phone cannot start a local demonstration.
* In separate ChatGPT-only and Claude-only sessions, try the model-only cases, including bilingual corrections. With test accounts, check incoming and outgoing WhatsApp attachments, newsletter review and setup prompts. Cancel before approving anything.

## Repeating the measurements

Use the Python 3.13 test dependencies from the check workflow. Keep the same five test files on each revision — `messy_since.py`, `test_messy_since.py`, `score_since.py`, `old_talks.py` and `together.py` under `tests/`. The benchmark modules are explicit pytest targets. The regression assertions run in the ordinary suite.

Run the following with the original production code.

```sh
MESSY_OUT=baseline python -m pytest -q -n4 tests/score_since.py
MESSY_OUT=before python -m pytest -q -n4 tests/old_talks.py
```

Keep `.pytest_cache` for both runs so relative dates and case numbers stay fixed. Run the following with the branch production code. Leave the fake home in pytest's usual temporary directory. A folder inside the program is deliberately protected against writes.

```sh
MESSY_OUT=branch_scores python -m pytest -q -n4 tests/score_since.py
MESSY_OUT=after MESSY_COMPARE=before python -m pytest -q -n4 tests/old_talks.py
python tests/score_since.py baseline
python tests/score_since.py branch_scores
```

The report prints recognized requests with code, recognized requests with the planner, then near misses avoided in the same order. It lists each failure under its group. A line beginning with `!` is a false trigger.
