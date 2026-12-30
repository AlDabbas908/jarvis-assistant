# Timing the test suite

## Results

The full suite took **13 minutes 53 seconds less** on this machine. Both timed runs collected 31,426 tests and reported 31,374 passes, 41 existing skips, 11 failures and 46 warnings. Two tests traded outcomes, as detailed below. No tests were removed, combined, newly skipped, or marked as expected failures.

| Measurement | Main | Faster checks |
| --- | ---: | ---: |
| Full run reported by pytest | 33m 17.12s | 19m 23.75s |
| Full command from start to exit | 33m 23.93s | 19m 30.88s |
| Warm collection alone, one process | 14.19s | 16.81s |
| Setup summed across workers | 2,353.45s | 842.49s |
| Test bodies summed across workers | 4,655.97s | 3,260.61s |
| Teardown summed across workers | 397.32s | 204.72s |

The table compares `d1c552a1` with `883fe55f` on the same Linux host with a four-CPU quota, 16 GiB memory, Python 3.13.5 and four pytest workers. The command took 41.6% less wall time. Pytest reported a 41.7% reduction. Collection alone took 2.62s longer. The initial cold collection on main took 58.20s. Worker times overlap, so their sum exceeds elapsed time.

There was one measured full run per revision. Some low-priority focused checks in a separate worktree overlapped the baseline, so the percentage includes differences in machine load. Guide setups fell from 500.31 to 96.98 worker-seconds, and the loopback web mail module fell from 188.99 to 46.56 worker-seconds including teardown.

### Coverage and failures

* All cases matched in collection order. Three news examples previously had the current UTC minute in their IDs. The comparison verified their original offsets of zero, one hour ago and five hours ahead, then matched them to their new fixed names. Workers can now collect across a minute boundary. All 41 skip outcomes and their reasons matched.
* All 1,766 recorded calls to `understood()` covering 957 distinct phrases matched, including the frequency of each result.
* Seven checks on each run import the copy of `packaging` inside pip. The timed virtual environment was created with `--without-pip` and populated using uv. All seven passed on both revisions with pip 26.3.1 supplied separately.
* Three browser checks failed on both runs. Chromium blocked local file navigation for the two gadget tests. The A4 PDF check timed out after 60 seconds printing a local file. The local file policy and these tests were left intact.
* On main the shared viewing test sometimes read the notice before it was queued. It passed alone on main and in the branch run after waiting for the queue within the existing deadline.
* The branch run found the phone prefix `079` in a HUD timestamp during the Contacts privacy check. The caption was private. After that run the test fixed only the HUD clock, keeping the checks on the complete event, replay, log and spoken text. All 52 Mac Contacts tests passed on four workers. The full suite was run once on the branch, before this final test-only fix.

### Ten slowest tests on the branch

Times include setup, call and teardown for each test. The call column matches the phase reported by pytest. The A4 timeout is included.

| Test ID | Total seconds | Call seconds |
| --- | ---: | ---: |
| `tests/test_hud.py::test_what_is_in_3d_comes_back_after_the_graphics_card_was_reset[chess]` | 164.65 | 164.64 |
| `tests/test_hud.py::test_what_is_in_3d_comes_back_after_the_graphics_card_was_reset[model]` | 81.67 | 81.66 |
| `tests/test_windows_life.py::test_all_nine_checks_in_a_copy` | 81.03 | 81.02 |
| `tests/test_whatsapp_files.py::test_takes_files_out_of_a_chat` | 79.63 | 79.23 |
| `tests/test_paper.py::test_a_real_page_of_a4` | 60.17 | 60.17 |
| `tests/test_public_copy.py::test_a_copy_of_this_version` | 48.22 | 48.22 |
| `tests/test_clean_sound.py::test_two_hours_streamed` | 45.86 | 45.86 |
| `tests/test_hud.py::test_what_is_in_3d_comes_back_after_the_graphics_card_was_reset[mission]` | 39.80 | 39.78 |
| `tests/test_whatsapp_files.py::test_what_is_pinned_to_a_chat_goes_only_there` | 31.65 | 31.60 |
| `tests/test_vision.py::test_a_name_stays_on_its_thing_while_the_camera_moves` | 24.77 | 24.76 |

The slowest setup on main was the Friday laptop comparison example at 3.61s. The slowest remaining setups were the release contents check at 2.03s and two quick-ask safety checks at 1.85s and 1.44s.

### CI and real devices

CI already uses `-n 4`. The long browser and graphics cases make `--dist=worksteal` worth benchmarking on the existing two groups of files. It was not measured here. The workflow is unchanged.

Linux tests used stand-ins for Windows, macOS, iPhone, and signed-in services. No live accounts, desktop controls, or audio devices were used. For device coverage, verify native desktop and phone behavior, GPU recovery, and authorized sign-in flows with each assistant separately. Check the gadget pages and A4 printing in a browser that permits local files.

## How to compare runs

Use the same machine, Python environment, Chromium build and worker count on each revision. Warm the bytecode cache before timing collection. The full run includes collection in each worker. It also includes tests outside the two groups of files that run separately in CI.

```sh
python -m pytest --collect-only -q
python -m pytest -q -n 4 -rs --durations=0 --durations-min=0.01
```

Compare the ordered list of collected test IDs and each ID's outcome, including existing skips. A total alone could hide a lost case. For this comparison, a temporary pytest hook also recorded setup, call and teardown times and the decisions returned by `test_guide.understood()`. Compare the decisions by phrase, route, local handler, ordered tools and matching guide entries, retaining repeated calls even when workers finish in a different order.

## What runs faster

* Each worker parses the default configuration once for the all-features tests. Each test gets a deep copy, a new assistant and its own temporary files. A local settings override still triggers a fresh read. The stand-in screen draws its first image on demand. When the export screen stays still, the test writes the same encoded pixels for each poll. Rewind copies unchanged frames and still processes every sample.
* The workers retain more compiled regular expressions and keep the collected suite out of repeated garbage collection scans. Tests still collect cycles created while they run. The process settings are restored at shutdown.
* For loopback chat, mail and video pages, the polling clock and Chromium's page timers advance together. One test can reuse its own browser across mail or video visits. Successful visits unload the page, and teardown closes the browser. Uploads, downloads, animation checks, and tests of browser lifetime still use real time.
* Alert checks wait for events and cross the notification deadline on a test clock. Local HTTP servers poll for shutdown more frequently. Browser profiles, mock sites, and their data remain separate across workers. The shared viewing test waits for the worker to close the room and queue exactly one notice before checking its wording. The room closes first.

## Checking for lost coverage

Each fault below was introduced in memory for one existing test on each revision. The original function was restored after the test. All five assertions caught their respective faults on both revisions.

| Deliberate fault | Check that failed |
| --- | --- |
| Shift each transcript line forward by one second | Video transcript timestamps |
| Remove the school bag feature from guide matches | Understanding the school packing example |
| Report a delivered message as failed | Delivery status in a loopback chat |
| Interpret a minute as 30 seconds | Screen history from ten minutes ago |
| Add one to the inbox total | Unread mail summary |
