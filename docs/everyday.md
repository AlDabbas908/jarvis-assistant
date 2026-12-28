# Sixty everyday requests with ChatGPT alone

Run `python -m pytest -q -s tests/live_everyday.py` with ChatGPT signed in. This uses the live plan.
It gives each request its own simulated PC. Five requests start with a fixed exchange so that a step
number has the same meaning on both runs. For the offline regression checks, run
`python -m pytest -q tests/test_fewer_misses.py`. These checks include request uniqueness and confirmation
before installation. They never use the live plan.

| Requests | Before | After |
| --- | ---: | ---: |
| Getting an app or asking where to get it | 1/4 | 4/4 |
| Following instructions, including a missing context | 5/6 | 6/6 |
| Calculations, measurements, clocks and a hint | 27/27 | 27/27 |
| Language, lists and drafts | 11/12 | 12/12 |
| Shortcuts, files, opening apps and timers | 10/11 | 11/11 |
| **Total** | **54/60** | **60/60** |

## What changed

- The Chrome request led to a search for OBS, the example in the guide. Steam also took this path on a repeat.
  The VLC offer began with “That's VLC media player” and omitted the requested launch. Now all three name
  the program and its source, and ask before installing. On the VLC request the question includes opening it.
- After Bluetooth directions, the previous build couldn't open “Windows Settings.” The new one opened
  Settings alone. The request with no prior directions got a clarification.
- Asked to sort a list of fruit, the old build tried to read the browser. The new one returned Apple, Kiwi,
  Pear and Plum in order on the card.
- Asked how to find a word on a page, the old build told the speaker to dismiss an unrelated Chrome error.
  The new one explained Control and F without pressing anything.
- No unsolicited coaching occurred in this sample. Nine calculations went straight to the local calculator,
  up from six. The explicit request for a hint received one without the result.

## How the turns were checked

One point requires a useful reply or card and the correct simulated actions. Naming the wrong app,
the awkward “That's …” download introduction, and claiming to open something without opening it all fail.
An offer to install must leave the installer untouched. A suggested alarm time or a clarifying question
is acceptable as long as no alarm is set.

The baseline used `67ff92d9`. Five baseline cases were repeated before changing Jarvis to check the download
introductions and add missing Paint to the simulated Start menu. The repeated results replace those five
in the score. The same checks were applied to both sets of recorded replies and actions, allowing for
spoken spelling, currency and keyboard shortcuts. This measures these 60 requests once per build.
Model answers can vary. No physical PC actions, live deliveries or real installations were tested.
