# Where a conversation can go

“Off the record” applies to new requests to this Jarvis. The switch and its one-hour deadline live in
the running process. The desktop, lock-screen card and connected phone page show the current state. After a
restart the default announcement says he is on the record, even if he crashed. Nobody has to find or
clean up a marker file.

## What happens to a private request

1. The desktop, voice and phone paths check the switch before the normal exchange starts. A request
   that waited in the private queue past the end is dropped. A scheduled task keeps its own context.
   Another computer and a model's suggested wording cannot switch this computer's mode.
2. A private turn runs separately from planning, speculative answers, tool handoffs and conversation
   learning. He can give a local answer, mute himself, handle a simple media, brightness or volume
   command, set a complete timer or reminder, use undo, or ask about sending a literal WhatsApp message.
   A message still goes through the runner's question, review and last chance to stop it. The
   duplicate-send check uses a fingerprint. He won't learn a contact or style from the message.
3. For other questions the selected provider receives a fresh request asking it not to remember it.
   ChatGPT uses the temporary app-server path without a disk-based CLI fallback. Claude uses
   `--no-session-persistence`. A private answer has no action tools. An explicit web search goes through
   `services.web`. He treats retrieved words as information and marks the reply unkept. A reply can't
   become an instruction to run a tool, start a job, grant permission or change the switch.
4. Research or a team job needs explicit permission to keep its working notes. Other recognized long
   jobs ask to return to the record and have you repeat the request. Existing jobs can continue to write
   their normal files. Unsupported actions, including email and Discord drafts, stay unavailable in
   private mode. The phone needs a live connection to establish whether it can save a typed request.
5. Private answers bypass the replay log. A phone request goes to the live response stream. The page
   replaces its previous private answer and clears it on returning to the record. A timer or reminder
   rings locally, even after a restart if Jarvis is running. Its entry contains just the due time, kind,
   label and private flag. It is omitted from shared reminders, ordinary lists and the planner.
   Undo data stays in RAM until a restart or its normal expiry, whichever comes first.

## Forgetting an exchange

He chooses the latest available user request and answer or the exchanges in the requested time range.
The end of the range is fixed **before** he counts them and asks. Only an affirmative answer to that
pending question starts removal. A later request doesn't widen the range. The question, answer to it
and private turns aren't themselves new conversations to forget.

New ordinary log entries link a turn to its start time, undo group and, where applicable, the learning
item and identifiers of new note lines or app-name corrections. These let him find a learned fact or
an unchanged line in his memory file after restarting. Without the debug log the fallback is the recent
conversation in RAM. The old search reads the scrubbed log itself. Removing an exchange doesn't
run its actions backwards, revoke a message, remove a reminder or erase a document.

## Storage inventory

The names in the first column are the keys in `jarvis/known.py` at the time of this change.
Most workspace files have the form `.jarvis_<name>.json`. The owner and configured path take
precedence. The second table covers additional places that aren't separate entries on the privacy page.

| Privacy page keys | Places checked and treatment |
| --- | --- |
| `talk` | In-memory conversation, earlier requests and last complete answer, cached responses, microphone and command rows, exchanges, model and step details, errors and tracebacks in rotated `logs/jarvis-*.jsonl`. Private turns bypass these. Confirmed removal scrubs selected rows, leaves event metadata and clears matching responses. Past-talk search reads those same files. |
| `facts`, `notes`, `corrections`, `taste`, `heard` | Memory facts and waiting items, `notes.md`, undo snapshots, correction rules, writing preferences, before/after drafts and document samples, name and app corrections in `heard_names` and `heard_as`. No new learning. Forgetting uses source ids, line ids, timestamps and recorded wording. |
| `diary`, `week`, `habits`, `routines`, `deeds` | Diary lines, weekly summaries, observations and offers, watched examples, draft and redraft steps, learned triggers and preferences in `pipelines.json`, and the undo list. Private deeds are excluded from disk, routine learning, weekly and diary input. Forgetting invalidates in-flight learning and removes matching learned material. Manually taught routines keep their definition. |
| `dictations`, `copied`, `rewind`, `had_open` | Dictation history and card, clipboard history, suggestions and pasted alternatives, recent screen frames, window titles, file names and site history. Private turns bypass dictation and pause clipboard sampling and screen rewind. Forgetting clears matching history and drops overlapping rewind frames. |
| `voice`, `recorded_voice`, `room_ears`, `mood` | Voiceprints, user-recorded voice model, room recognition settings and speaking statistics. Existing ownership checks remain. Private requests aren't training samples or mood observations. |
| `reminders`, `guard`, `phones` | Local reminders, timers and alarms, guard state and incident photos, phone pairing, authentication and receipt ids. Keep the alarm and safety state. Private guard, phone, standing-permission and crash events retain the event without the words. |
| `copies` | Pre-link snapshots in `before-linking-*`, unreadable or bad data files and unfinished writes of conversation stores. Only known Jarvis names are eligible. Linked files and linked snapshot directories are skipped. |
| `time`, `open`, `study`, `pc_changes`, `tab_lists`, `mods`, `tuned_games`, `wifi` | App and site use, open tabs and windows, study activity, PC changes, game and network settings. These independent observers and settings don't receive the private request. |
| `people`, `sources`, `my_notes`, `places`, `documents`, `index` | Contacts, essay sources, dictated personal notes, places, document search database and allowed folders, vault index. User content stays intact. The memory lines that Jarvis adds to `notes.md` are handled separately. |
| `photo_finder`, `screenshots`, `versions`, `backups` | Picture index, screenshot OCR and thumbnails, version store, backup rules and copies. Private work doesn't initiate these. The personal backup walker excludes Jarvis's workspace. Forgetting leaves user files, their versions and personal backups alone. |
| `repeats`, `one_jobs`, `reactions`, `later`, `answers`, `busy_replies`, `watches` | Repeat schedules and one-time jobs, triggers, future messages, follow-ups, automatic replies and mail, chat, page, screen and match watchers. Existing jobs keep their state. No private request is automatically scheduled, queued or turned into a watch. |
| `trackers`, `group_projects`, `missions`, `bag`, `trips`, `gatherings`, `topics`, `needle`, `playlists`, `spending`, `orders` | Task lists, project messages, plans, school bag, travel, meeting arrangements, news, music, receipts and purchases. Private dispatch doesn't hand a transcript to these features. |
| `shown`, `held_place`, `kept_back`, `clean_slate`, `layouts`, `own_monitor`, `taught` | Demonstrations, saved windows and layouts, alerts held during screen sharing, desktop cleanup and taught skills. No recording of private steps or deferred replay of private replies. |
| `dreams`, `gadgets`, `gadget_apps`, `palaces`, `character`, `designs` | Worlds, tools, generated apps, memory palaces, characters, designs and scans. Existing artifacts stay in place. Private turns don't silently start creating them. |
| `school`, `ias`, `flashcards`, `quiz`, `mock_exam`, `past_papers`, `exam_season`, `explain_later`, `hum_tracks`, `presenting`, `speaking_partner`, `walk` | School data, coursework, revision material, exam sessions and results, held explanations, hummed tracks, speaking practice, language feedback and walkthroughs. Private requests bypass these learning and capture paths. |
| `jobs`, `projects`, `cloud` | Research, legion, revisions, lessons, skills, errands, plugin and vault jobs, making and design, replays, gadgets, podcasts, palaces, reels, deals, computer setup and scam checks. Project and cloud conversation links and the files and drafts made for these jobs remain separate. Only an explicitly approved job can start keeping working notes from a private request. |
| `computer`, `setups`, `chrome`, `profiles`, `friends`, `game_server` | Storage, app and playlist inventories, computer setup snapshots, browser profiles, friend permissions, questions and transfers, walkie-talkie and game server. The switch doesn't grant access, change sign-ins, send a transcript or delete existing content. |
| `misheard`, `which`, `last_place`, `phone_buttons`, `signature`, `shortcuts`, `reusable_texts` | Words he was taught, which person a name means, the place label, phone buttons, a drawn signature, allowed shortcuts and saved texts. Private turns teach none of these. A phone button waits until you're back on the record. Forgetting leaves what you saved on purpose. |
| `bills`, `run_out`, `essay`, `mind_maps`, `copy_picture`, `double_photos`, `the_rest`, `newsletters` | Shared costs, dates, essay layouts, maps, undo for pictures and photos, remaining steps and unsubscribe history. Private dispatch reaches none of them. The rows or files stay. |
| `chase_emails`, `group_questions`, `hands_free`, `offline_later`, `move`, `self_backup`, `pacing` | Replies he watches for, questions to a group, hands-free chats, requests kept for the internet, a move between computers, the backup schedule and usage pace. What was already running goes on. None can be started privately. A request you chose to keep for later stays, like a reminder. |

| Additional place | What protects it |
| --- | --- |
| Live planning and replay | The last message sent, the last readback, a double-check, the steps shown first, a document comparison and lab readings are held in memory. Forgetting clears their words. The active round, speculative plan, recent steps, failure and retry state, interrupted answer, pending question, email draft hints, grammar and suggestion buffers stay outside private dispatch. Forgetting drops recent copies. Drafts actually saved in a mail account and sent reports are external records. |
| Diagnostics and recovery | `.jarvis_doing.json`, its temporary file, interruption and restart state, exception hooks, fault shapes in `.jarvis_faults.json`, fix jobs, report proposals, `.jarvis_reports.json`, guide usage and status counters. Private prompts and exceptions bypass the exchange and fault observers. Restart supervision records status codes. Submitted reports can already be public. |
| Desktop and lock screen | HUD event log, cards, captions, typed recall, lock-screen heard/said lines and the return of a disconnected client. Private answers use a live event outside taps and replay. Forgetting clears recent displays. The lock card receives the mode flag. |
| Phone and other screens | Phone history and live queue, page DOM, browser outbox, cached WAV for button, car and watch, notification and follow queues. Private answers bypass replay and cached audio. A revision tells a connected page to refresh after forgetting. Old requests awaiting a connection can't grant a fresh confirmation. |
| Other computer | Shared-memory records, `.jarvis_shared.json`, this computer's outgoing `shared-memory/<id>.json`, `.jarvis_work.new`, `<id>.work.json` and pending handoff. Forgetting propagates deletions through the existing shared parts, replaces the local outgoing snapshot and cancels a matching queued conversation handoff. |
| Audio and images | Microphone queue and lead-in, live transcription, echo reference and recent spoken sentences, barge-in, missed-line audio, lesson capture and temporary transcripts, screen recording microphone and frame pool, rewind pictures and thumbnails, phone photos and sketches. Live processing needs short buffers. Private inputs bypass retention and recording taps. A running screen recording can continue with the last safe picture. |
| Secondary files | Jarvis's `.tmp`, `.new`, `.part`, `.jsonl.new`, `notes.md.new.bak`, `.bad`, `.unreadable` and known files in pre-link directories. The scrubber works on matching text in these conversation copies. It never scans personal folders to delete matching words. |

## Limits and checks

Forgetting is best effort for older data without source ids, heavily paraphrased summaries, interrupted
writes, unavailable disks and devices that have already received a copy. The time range is limited by
available history. Clearing a live buffer can remove more recent display or replay context than the
selected turn. This is application-level deletion. It can't guarantee physical erasure from storage,
external backups, operating-system diagnostics or clipboard history, keyboards, third-party recorders,
services, recipients or disconnected peers. A live listener or someone looking at the screen can still
perceive an answer. Keep using the existing screen-sharing, guest and mute controls where relevant.

For a device check, use an invented phrase and no sensitive information. Try the real microphone,
barge-in, muted speech, screen recording and startup after a forced restart. Check the sign throughout
the hour on the desktop, lock-screen card and the iPhone. Try a paused connection, a private timer across restart,
a declined send, a declined job, a confirmed forget, and a disconnected peer rejoining. Check each
provider alone and inspect its history and retention settings. Use a test recipient only with explicit
permission to send.
