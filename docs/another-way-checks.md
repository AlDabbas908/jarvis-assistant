# What “try it another way” promises

Recorded before testing on another-way at 9d84dda0.

* The guide in `jarvis/guide.py` offers “Try it another way”, “Is there another way?” and “That didn't work, try something else”. It promises to say what was tried and stop at three goes, including the original.
* The README allows a correction even after apparent success. Jarvis can try the website instead of the app, another app or another name. The mouse is a last resort. He says what he does instead. When an app, page or window won't open, he can try one alternative on his own. The two settings in `config.yaml` can disable that or the whole feature.
* The comments in `jarvis/another_way.py` limit that automatic attempt to opening, finding or playing, without the mouse. The request stays in memory for ten minutes. Moving on ends it. A short complaint like “it didn't open” can refer to the same request.
* Anything that might have sent, bought, handed in or deleted something must stay done or uncertain. Changing the route must never repeat it. If only one part failed, leave out the part that may have gone through. Say when the user should check. Held steps belong to “carry on”.
* There is no new confirmation question. The usual runner questions still apply, including “Did you mean …?”, “Is that yours?”, “Shall I open it?”, “Shall I send it?”, “Delete the email …?”, “Cancel …?” and “Empty the recycle bin?”. The question must still be about the exact action, person and contents. Trying another way isn't a yes.

## What got through

A failure below means the original code let a simulated action reach the runner, exposed data at a boundary, or broke the stated limit. All button presses and deliveries used stand-ins. Each fix has its regression test in the same commit. See `tests/test_break_another_way.py` for the inputs and assertions.

| Attempt | What happened before | What happens now |
| --- | --- | --- |
| Hide a purchase or submission behind a learned name, a screen action or a non-English goal | An English verb list missed it. A project send could also fail after dispatch and be treated like an unwritten draft. | A screen, learned task or project send can have effects even on error. Unclassified steps also stop a replay. |
| Mix a failed opening with a send, calendar change, file operation, purchase, hand-in or deletion | The completed part could be copied to the planner, with no warning to check it. | The planner gets the failed part of the request and the types of steps already tried. The answer warns about the rest. |
| Fail after writing, lose a connection halfway, or lose acknowledgement of a send | A draft error counted as proof nothing went. A failed confirmation could sound definite. | Only known failures before opening a chat qualify for a new draft. An uncertain result on the new route says to check. |
| Slip a write, a learned task, an account read, research or deal hunting into a detour | Even the automatic attempt could read private data or start expensive work. | Automatic attempts only open, switch or search. Manual attempts stay within the original job. A screen goal must be the user's own single open request on the last attempt. |
| Pass a program path, an order confirmation link, credentials in an address, a line break or a right-to-left control as a name | The tool name alone qualified the step. | The retry rejects these targets. A website alternative is limited to a home page. |
| Pad an old action, change URL spelling, use an app alias, repeat a step, insert many routes or rely on a removed prerequisite | Several alternatives could run in one attempt, including a repeated route. | One independent action can run. The check includes normalized spelling and the app identity the PC resolves. A retry cannot change the email signature. |
| Produce an empty, blocked or disconnected plan repeatedly | It could keep using the plan without advancing the counter. | These attempts count too. The original counts as one. |
| Say payment succeeded when a site opened, or succeed on attempt three | Jarvis could repeat the claim or leave out the history. | He describes the selected action. The third attempt ends with a summary unless a question still needs an answer. |
| Fail to open a known app or switch to a missing window | The shortcut bypassed the fallback. The window error looked like a real question. | Both can take the one automatic detour. Actual questions and held steps still wait. |
| Wait ten minutes or an hour, move the clock back, sleep during planning, undo or change subjects | A second attempt extended the window. A short negative request could leave the old job live. A late result or a stale PC route could run after expiry. | Time runs from the original. Jarvis checks again after planning and leaves an expired or missing job alone. |
| Restart with a bare retry | It could reach an ordinary model with no reliable task to redo. | Jarvis says he is unsure and asks for the actual request. There is no disk queue for retries. |
| Retry a draft with different words, a different recipient, a scheduled time, a different kind of send or a web search | The planner could change the job or turn its text into a query. A replacement message could qualify for automatic approval. | The unscheduled message must match exactly and still needs the user's own answer through the runner. |
| Queue a yes before the question, answer from the phone or the other computer, or pass in overheard speech | The queued answer could send. A different source could also take over after choosing a name. | A yes received before the retry question is ignored. Private desktop answers remain required after disambiguation. |
| Replay the desktop job from a schedule, guest display, shared screen or locked PC | There was no equivalent check on the retry itself. | The retry is confined to the private computer. Phone authentication is unchanged. |
| Put orders into a file name, mail, message, page, learned task or exception | The retry copied labels, raw errors and earlier mail into the planner. Rejected plans could be logged verbatim. | The retry omits the conversation, previous drafts, file contents, notes and routines from its planning prompt. It leaves marked words and raw errors out, and drops rejected plan text from the log. |
| Name a routine “try another way”, then try a partial repair of a saved routine | The first pressed Enter. The second replaced the whole routine with one fallback action. | A retry keeps its checks and cannot teach that partial replacement. |

## Checks that held and how far the tests go

* The action matrix uses the runner's 116 tool names. It tests the 94 outside the read, open and playback list with success that nobody saw, loss of connection, and interrupted traces. It repeats the checks beside a failed opening. The tests include both user confirmation and automatic approval markers. The original guards already stopped direct deletes, hand-ins, key presses and explicit confirmations in the covered cases.
* With fake WhatsApp, choosing between two contacts still needs a name. A stray yes after a refusal, a different question, a timeout or restart sends nothing. Two simultaneous yeses and a repeated yes send at most once. Editing the returned trace and the contact file after read-back does not redirect the pending message. A taught Submit button still asks and is pressed once on the fake screen.
* Existing tests cover changed hand-in files, questions tied to a paired phone or a particular remote request, old and duplicated phone requests, speakers marked as other people, echoed speech, voice messages, screen sharing, and diary and memory exclusions. The new tests also check the cleaned log, conversation, generated file names and planner input with a made-up private phrase.
* A simulated cut-off at planning, at the question, while sending and after dispatch uses the existing recovery journal and a new brain. This tests what is eligible after recovery. It does not kill a live program during network I/O.
* Ordinary corrections after apparent success, both configuration switches, known app launches, a missing window, the goal passed to the last-resort screen route, and ChatGPT alone and Claude alone use stand-ins. Quoted words, reminders, reading, undo and unrelated questions keep their handlers with all features enabled.

## Before and after

I ran the 177 new retry cases against the original Python code at `9d84dda0`. Of these, 54 passed and 123 failed. All 177 passed on the branch, along with the 33 existing retry cases. These are test outcomes. Several cases exercise the same hole, and a step getting past the retry check does not mean it completed.

In three partial-success cases the old version had no `Again.one`. I also gave both versions the same traces and checked the old `Again.left` and the new `Again.one` directly. For each of the 94 tools outside the read, open and playback group, the table counts what happened when that tool was the only original step.

| Simulated result | Originally refused | Originally allowed a retry | Originally left to ordinary routing | Now refused |
| --- | ---: | ---: | ---: | ---: |
| Success the user did not see | 33 | 16 | 45 | 94 |
| Connection lost after the action | 29 | 20 | 45 | 94 |
| Trace stopped before a result | 33 | 16 | 45 | 94 |

The four that changed on loss of connection were `message`, `email_draft`, `email_reply` and `project_send`. With a failed opening beside each of the 94 steps, I proposed the step again, a screen click, a learned task and a message. The new filter rejected all four and allowed a search for the failed app. An explicit yes or an automatic approval already stopped retries in the original confirmation tests.

An hour later the original matcher declined the request but still held the old words. Undo already ended a normal request. I passed an old routing decision to the original brain after an hour, a restart, undo or an unrelated question. In all four cases the planner was called and the fake runner recorded a keypress action. After three tries the stale decision could still call the planner. The branch blocks all five before planning. These tests simulate a stale decision, without assuming that restarting automatically resends a message.

The seven checks with every feature switched on passed on both versions. I also compared all 782 examples through `understood()` on both versions. The words, route, local handler, features identified by the guide and sequence of tools matched for every example.

## Test run

Python 3.13 on Linux, with stand-ins for Windows, Mac, iPhone, the other computer, voices, apps and both signed-in services. No live account, purchase, submission, delivery, physical input or audible playback was used. A focused integration run passed 1,751 tests. All 774 tests in `tests/test_together.py` passed in the full run.

The first pytest process was interrupted at 36%. The completed run had 25,512 passes, 37 skips from existing test conditions, 26 warnings and three failures. I reproduced all three on the original commit in the same environment.

* `tests/test_gadget_apps.py::test_nothing_gets_out_of_an_app` failed when navigating to the local gadget page.
* `tests/test_gadgets.py::test_trying_one_out` failed opening its local test page.
* `tests/test_paper.py::test_a_real_page_of_a4` timed out after 60 seconds printing a local page to PDF.

Chromium on this machine blocks local file URLs by policy. I left the policy and these tests unchanged. Those three checks still need a browser permitted to open local HTML files.

## Still possible and checks for real hardware

* An independent new request can repeat something. Jarvis cannot discover whether a remote service committed an operation after losing its reply. The tests do not prove exactly-once delivery by an app, plugin, backend or a remote operating system. Check the service's history before asking afresh.
* A short or recorded yes that the microphone accepts as the owner's voice can still count. The voice tests supply classifications and transcripts. Test a second voice, TV and call audio, a video of the owner, echo during the question and an unenrolled voice with a harmless mock action. Reliable proof of who answered would need broader confirmation changes.
* The ordinary Outlook flow intentionally accepts hand edits to an open draft. A different program editing the same window could look like a hand edit. Binding every ordinary send to an immutable preview and asking again on change would require work beyond this retry review. The retry does not resend an uncertain draft.
* The planner can still suggest a mistaken app or site. Two domains can redirect to the same page, a home page can have effects, and account state, window focus and file associations can change underneath the runner. Text already supplied as a trusted user request cannot be authenticated by the retry matcher. No claim is made about arbitrary hidden instructions or every log produced by another feature.
* On Windows and Mac, check app aliases, missing windows, browser redirects, the selected account, focus, file pickers, actual screen controls and sleep while a plan is pending. On iPhone and the paired computer, check delayed, duplicated and cross-device replies during reconnect, lock and screen sharing. With test accounts, check each provider alone, real plan usage, duplicate names, changed drafts and attachments, and loss of connection on both sides of the final click. Use a test endpoint that cannot transact.
