# Guest mode review

**Read [GuestMode](../jarvis/guest.py) first**, especially the order of saving the visit, clearing old questions and checking the owner. Then read [the transition tests](../tests/test_guest_boundaries.py), `_guest_turn` in [main.py](../jarvis/main.py) and the request gates in [the display](../jarvis/hud/__init__.py) and [the phone](../jarvis/phone.py). The [original guest tests](../tests/test_guest.py) inventory the HTTP handlers, routes and loops. Compare `guest-mode` with `guest-mode-attacks` for the second review.

**Limits.** Jarvis cannot protect an unlocked OS account. Someone with file access could replace the program or remove all evidence of a visit. A missing switch *and* missing marker with no temporary file look like first use. The tests cover two windows on one server, process interruption and simulated storage failures. They don't establish durability after hardware failure or coordination between independent processes sharing a directory. A stolen guard PIN, an accepted OS identity or an already authorised phone session can pass the corresponding check. A device label alone proves no identity.

Close private media and other apps before handing over. The existing volume and media keys can resume audio or trigger another app's overlay. Jarvis cannot recall an OS notification, frame, sound or network request already delivered. Linux checks cannot rule out a brief stale display on a sleeping or disconnected native client. Wait for the guest screen on every display. Anyone with access to the guest conversation may see what the guest or the public model says.

## Joined branch review

[The guest inventory](guest-access.txt) records a decision for every enumerated action, job,
undo handler, question, card producer, page, panel, event and delivery site. The [inventory
test](../tests/test_guest_inventory.py) counts repeated calls as well. Review any difference
alongside the route and loop lists in [test_guest.py](../tests/test_guest.py). The list is
an audit aid. The guest dispatcher has its own small set of allowed operations, so adding
an owner action does not give it to guests.

[Integration tests](../tests/test_guest_join.py) exercise the following boundaries.

* **Dispatch and consent.** Only the live guest dispatcher accepts a guest turn. Recheck its
  arrival time after waiting for the floor. Keep guest questions away from the owner's
  quick box, commands, planner, tool runner and pending answers. Keep the top bar, menu,
  shortcuts, lock screen and notification actions behind the same curtain. A new job
  question must wait for an outstanding confirmation, including an undo. Already authorised
  hands-free contacts keep their isolated WhatsApp conversations. Invitations, changes of
  contact, and access to transcripts require the owner. Recheck the original roster at yes.
* **Private turns and undo.** Guest mode takes precedence over off-the-record commands
  and state. Hide receipts, reasons and history. Reject even a saved undo callback.
  A private request leaves no label, inverse or redo. A blank stop in memory prevents
  undo from reaching an older request. Only a live reminder from that exact request
  can still be cancelled immediately. See [the private tests](../tests/test_off_record.py).
* **Work in progress.** Hold questions and results from ChatGPT and local workers. Block
  thread and helper controls. Apply the stage, event and speech checks to all making
  features, including file reviews, captions, recording notes, videos and mind maps. Check
  each guide feature with a private card. Stop the teleprompter before starting a visit.
  Do not let sharing, a returning file transfer, a late tab, or a backup on the other
  computer bypass the current visit.
* **Phone and announcements.** Check pairing and the visit again for delayed replies,
  streams, buttons, downloads and proof. Cover existing phone pages on the next state
  update and reload after return. Keep timer labels, reminders and reasons off the screen,
  phone and speaker. Ring alarms anonymously. Hold ordinary news for the owner and never
  queue private text as news. A proof response belongs to one visit only.

## Entry points and return paths

The table names tests in the two suites above, with the common `test_` prefix omitted. The lists `HUD_GET`, `HUD_POST`, `PHONE_GET`, `PHONE_POST`, `SERVERS` and `LOOPS` give the individual paths and dispatch sites. The inventory is a reminder to review new handlers. The behavioural tests exercise the checks themselves.

| Where information or approval can enter | Expected behaviour during a visit | Checks to start with |
| --- | --- | --- |
| Wake word, open microphone, talk button, interruption or console input | Guest words use plain transcription and a separate conversation. Commands, a name correction, a yes and a spoken code cannot act as owner proof. Drop recognition that crosses a change. | `scripted_voice_loop_including_the_turn_that_straddles_return`, `console_never_exits_or_routes_guest_words`, `code_spoken_during_proof_is_not_a_web_question` |
| Display text box, preview, command queue, second window | Tie guest messages and proof to that visit. Drop late text and old page requests. The display's page identifier cannot end a visit from a phone. | `both_typed_loops_and_queued_guest_at_exit`, `two_pages_delayed_yes_and_proof_are_for_the_old_visit` |
| Quick box, hotkey, right-click service, selected text, pasted or dropped files, picture capture | Cancel the held key and prepared inputs. Reject a late capture and new requests. Never type text recognised across a visit. | `quick_selection_drop_capture_shortcut_and_service_in_flight`, `voice_typing_cannot_span_an_entire_visit` |
| Menu bar, notification reply, snooze, done, show, undo, hand gestures, walkie-talkie and room listening | Hide owner actions and block local replies, even to a banner issued before the visit. | `quick_menu_drop_and_notification_buttons`, `gestures_dictation_walkie_talkie_room_and_rewind` |
| Local page addresses, streams, card actions, account choices, uploads and settings | Only the curtain, limited public controls and proof remain. Reject attempts to select Gmail, approve a draft, edit a job or reach files. | `every_hud_route_under_the_curtain`, `gmail_cannot_choose_an_account_or_confirm_a_draft` |
| Pending free text, timer or reminder follow-up, voice note, a yes and a countdown | Forget unanswered prompts without running callbacks or discarding drafts. Keep an approved send counting down. Ignore guest undo, including one that returns late. | `automatic_cancel_never_answers_free_text_or_discards_a_draft`, `timer_gap_and_deferred_announcement`, `yes_already_given_survives_the_curtain`, `countdown_finishes_even_with_a_delayed_voice_undo`, `no_private_playback_or_recording` |
| Jobs, helper threads, scheduled or offline work and the running errand's private connection | Running work can finish. Results and questions wait. No visitor answer, new local approval or replay through a scheduled turn. Existing job credentials still apply. | `threads_continue_but_their_questions_wait`, `job_worker_completes_without_presenting_or_asking`, `no_side_entrance_to_a_pending_yes` |
| Hands-free WhatsApp | Existing contacts keep only their configured permissions. Other contacts remain blocked. A request for a private file waits for the owner. | `whatsapp_keeps_its_scope_but_nothing_reaches_the_room`, `whatsapp_request_for_an_owner_file_still_waits` |
| Phone page, browser, watch, shortcuts, location, photos, audio, uploaded files and queued replies | Preserve private network, login, origin and key checks. A previously paired mobile page may see minimal visit state and return with the current ticket. Block new pairing, other requests and push alerts. | `paired_phone_only`, `phone_mobile_key_shortcut_photo_and_upload_are_separate`, `slow_page_and_queued_push_cannot_deliver_owner_data` |
| Other linked computer | Reject requests and transfers, including pages, clipboard, files, follow and party messages that bypass normal conversation. | `other_computer_cannot_open_a_page_copy_or_drop_files`, `transfer_already_copying_cannot_finish_in_downloads` |
| Setup, sleeping page and restart | Initial setup precedes normal use. The power control can restart Jarvis. Restart must rebuild the curtain before serving owner data. | `every_route_has_a_guest_decision`, `restart_on_uncertain_state_requires_proof`, `first_run_and_interrupted_first_start` |

## What can leave Jarvis

* **Voice and notifications.** Refuse to start during speech, a call, recording or screen watching. Hold the owner's text. Ring repeated alarms without their labels, even during a slow answer. Stop guest speech at return and clear the guest echo and microphone buffers. See `alarm_repeats_without_label_even_when_busy`, `end_during_speech_interrupts_and_clears_echo` and `microphone_forgets_buffered_guest_frames`.
* **Display.** Clear queued frames on entry and return. Check the stage, cards, wallpaper, lock view, menu, floating strip, captions, banners, recording labels, retry button, song, lyrics and cover. See `windows_already_open_and_private_events_on_both_sides` and the stand-in page in [tests/show.js](../tests/show.js). Restore an existing screen-sharing curtain on return.
* **Log, memory and history.** Never copy guest turns into the owner's planner or history. Pause clipboard collection, window history and screen rewind. Discard the four-exchange guest context at return. See `no_owner_history_tools_commands_or_log`, `no_clipboard_window_or_voice_history` and `late_response_and_console_input_do_not_cross_visits`.
* **Web.** A model provider receives the guest question and recent guest context. Only public web search is available through `services.web`. Ignore owner personalisation, display replies as text, mark them unkept and never pass them to the action runner. If search is unavailable, stop there. See `public_web_only_on_each_plan_and_no_followup_to_owner` and `no_web_service_is_never_a_fallback_to_the_owner`.

## Owner verification

A visit writes its marker first and removes it last. Reserve each PIN attempt before running the worker. Three wrong attempts impose a five-minute pause measured independently of the wall clock. An interrupted write or inconsistent record also imposes a pause. A cancelled, timed-out or stale system result leaves the curtain up. Loss of every proof method requires restoring an existing owner check. There is no guest reset. See the restart, two-window, clock, crash, cancelled proof and no-remaining-proof cases at the start of the transition suite.

## Linux comparison

I ran the guide's `test_every_example_is_understood` with its normal fixtures on `guest-mode` at `ad08d9e7` and again on this branch. Both runs passed all 955 examples. For each phrase I compared the route, local handler, features from `shown_by` and ordered action tools returned through `understood()`. The results matched, including duplicate examples. The extra guest and neighbouring requests in `tests/together.py` exercise routing alongside guard, reminders, screen sharing, settings and opening Downloads.

The Linux checks used Python 3.13, loopback services, temporary files, stand-ins for the two desktop platforms, iPhone and signed-in tools, and a simulated display in Node. No physical input, sound, real account or live send was used. The virtual environment was created without pip. A separate directory supplied the marker parser imported from pip by the existing installer tests.

The single full pytest run had **31,526 passes, 41 skips and 7 failures**. Four failures passed together in a focused serial rerun without edits. These covered phone alerts for a closed page, reading long WhatsApp messages, the disappearing send countdown and the Windows launcher simulation. This leaves possible timing issues under load. No test was disabled, relaxed or removed.

The remaining three headless Chromium checks also failed on the unchanged `guest-mode` code here. The gadget tests `test_trying_one_out` and `test_nothing_gets_out_of_an_app` could not load their local pages. The paper test `test_a_real_page_of_a4` timed out printing to PDF. Recheck these in a working headless Chromium environment.

## Checks still needed on real systems

1. Try Windows Hello and Touch ID, including cancellation, timeout, the paired phone returning during verification, restart during a visit and the PIN pause across a reboot.
2. Check both native displays, the Mac menu and Services, Windows shortcuts, previously delivered notifications, microphone interruption, camera gestures, playback keys and alarm audio.
3. Try an already paired iPhone on the private network, a second linked computer, approved countdowns and the permitted and unpermitted WhatsApp cases with controlled accounts. Verify each model alone and inspect the tools and context it actually receives. Check signed-in mail and job approvals with disposable drafts.
