# A week without a restart

The biggest changes were in what Jarvis kept for a single session. After 1,050 requests, he still had all seven notes, all seven HTML reports and 162 entries in the record of what he did. The following counts are from the last evening of the ChatGPT-only runs.

| What was still there | Before | After |
|---|---:|---:|
| Request IDs used to decide whether “undo that” is immediate | 1,050 | 2 |
| Requests available with the up arrow | 778 | 60 |
| Phone line numbers used to detect repeats | 2,100 | 80 |
| Phone timers after pairing again in the same tab each day | 11 | 5 |
| Automatic answers cached | 70 | 12 |
| Cache size in bytes | 10,490 | 1,800 |
| HUD listening sockets after stopping the server | 1 | 0 |

New cache writes remove expired answers, including ones nobody asked for a second time. Ten to twelve answers still fell within the 24-hour window at the last write of each day. Both the saved action list and the debug logs continued to grow within their existing retention periods. The seven daily logs accounted for 369,578 of the 492,131 bytes on disk after the fixes. Each run used a fresh temporary folder.

## Daily measurements

A pair of numbers in a cell gives the result on `6f53cb72` followed by the result on `cd1d5df2`, with only the ChatGPT stand-in. RSS covers the Python process including the test harness. The JavaScript heap covers the page and phone frame after garbage collection. Disk totals include the files used by the stand-ins and exclude the browser profile.

| Day | RSS (MiB) | JS heap (MiB) | Disk (KiB) | Local answer (ms) | Phone timers |
|---|---:|---:|---:|---:|---:|
| 1 | 185.11 → 185.99 | 2.83 → 2.82 | 127.4 → 127.4 | 16.36 → 20.13 | 5 → 5 |
| 2 | 185.55 → 186.16 | 2.96 → 2.95 | 186.8 → 185.2 | 13.79 → 14.74 | 6 → 5 |
| 3 | 185.64 → 186.26 | 3.03 → 2.99 | 246.5 → 243.8 | 13.56 → 16.83 | 7 → 5 |
| 4 | 185.93 → 186.27 | 3.06 → 3.04 | 306.7 → 302.2 | 14.16 → 16.47 | 8 → 5 |
| 5 | 186.18 → 186.68 | 3.09 → 3.06 | 367.2 → 361.4 | 13.53 → 15.81 | 9 → 5 |
| 6 | 186.43 → 186.92 | 3.11 → 3.08 | 428.3 → 420.7 | 15.66 → 15.15 | 10 → 5 |
| 7 | 186.68 → 187.16 | 3.16 → 3.08 | 489.3 → 480.6 | 17.87 → 15.45 | 11 → 5 |

Every evening, all three runs had 10 threads, 3 open regular files, 5 network sockets and 9 child processes including Chromium. The desktop page had 7 recurring timers and 1–3 pending timeouts. No panel timer remained after closing the panels. After the fixes, stopping the HUD released its stream and port. The phone monitor exited without waiting for its next five-minute check.

The daily time is the median of ten “What's 15 percent of 240?” turns through the regular response path with a silent speaker. The median of those seven daily values was 14.16 ms before and 15.81 ms after. There was no consistent day-by-day slowdown. These runs do not establish a speedup. Python RSS grew 1.57 MiB from day one to day seven before the fixes and 1.17 MiB after. The final RSS was slightly higher in the second process.

### Where the disk space went

These are cumulative sizes in bytes for the ChatGPT run. The cache column shows both runs. The other columns show the files after the fixes. Each new note added 46 bytes and each new report added 1,786 bytes. Phone settings stayed at 268 bytes across all 70 visits.

| Day | Cache before → after | Daily logs combined | Action history | Notes | HTML reports | Research index |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 1,490 → 1,490 | 51,617 | 4,851 | 204 | 1,786 | 700 |
| 2 | 2,990 → 1,500 | 103,606 | 9,552 | 250 | 3,572 | 1,400 |
| 3 | 4,490 → 1,800 | 156,002 | 14,253 | 296 | 5,358 | 2,100 |
| 4 | 5,990 → 1,500 | 208,909 | 18,954 | 342 | 7,144 | 2,800 |
| 5 | 7,490 → 1,650 | 262,089 | 23,655 | 388 | 8,930 | 3,500 |
| 6 | 8,990 → 1,500 | 315,814 | 28,356 | 434 | 10,716 | 4,200 |
| 7 | 10,490 → 1,800 | 369,578 | 33,057 | 480 | 12,502 | 4,900 |

### Claude alone after the fixes

| Day | RSS (MiB) | JS heap (MiB) | Disk (KiB) | Local answer (ms) | Phone timers |
|---|---:|---:|---:|---:|---:|
| 1 | 185.07 | 2.79 | 127.4 | 14.56 | 5 |
| 2 | 185.22 | 2.96 | 185.3 | 16.75 | 5 |
| 3 | 185.89 | 3.00 | 243.9 | 14.90 | 5 |
| 4 | 186.17 | 3.03 | 302.3 | 14.77 | 5 |
| 5 | 186.56 | 3.05 | 361.5 | 15.64 | 5 |
| 6 | 186.62 | 3.09 | 421.0 | 16.39 | 5 |
| 7 | 187.25 | 3.09 | 480.9 | 16.20 | 5 |

## Repeating the check

Run `JARVIS_WEEK=1 python -m pytest -qs tests/test_week_without_restart.py` on Linux with Chromium available. Without the environment variable, pytest runs 15 requests each day per service. The full weeks took 27–31 seconds each on the test computer with Python 3.13.5.

One brain, HUD and phone server stay up through seven days of typed requests, recognised speech and paired phone requests. The clock jumps overnight and twice across a two-hour sleep with a pending timer. On day four a local answer works during a simulated internet outage, followed by three successful connection checks. Real research workers use a fake service through `services.web`. The HTTP phone client uses a fake private network identity and a pairing key. A separate iPhone frame displays the lines it receives and uses stand-ins for account and network calls.

The browser runs muted. The clock advances between requests while browser callbacks and operating system timeouts run in real time. Windows, macOS, iPhone and both accounts used stand-ins. A real-device check still needs sleep and wake on both desktops, Safari reconnects and pairing, and a network interruption during a signed-in job with each service separately.
