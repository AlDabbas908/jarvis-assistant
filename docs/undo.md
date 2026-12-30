# Undo by entry point

A row names the commands that share a policy. The last column points to related suites in `tests/test_*.py`. The inventory test compares the names here with the dispatch tables, page handlers, settings, local routes, guide and background workers. When adding a command, record its effect and test the before and after state in the corresponding suite.

The undo column uses names from `deeds_kept.HOW` plus the two special cases in `Deeds.undo`. Several names on a row describe different outcomes. A background build can be cancelled while pending, for example, and its exported file can be withdrawn after completion. An undo of a file moves it aside. It does not erase it.

* **read** means a lookup. **temporary** means a temporary view, conversation or control.
* **delegate** uses the action that actually ran. **protected** requires the original settings or security flow. Undo never restores access, capture consent or deliberately forgotten data.
* **external** marks effects that can outlive Jarvis. Warn before confirming a final send, submission, purchase or print. Existing copies, printed pages and third-party activity cannot be recalled.

Undo works newest first, with one group per request, click or worker. A changed target stops the sequence. A yes to a recheck never grants permission to overwrite a later change. Eligible receipts last one day across restarts. Private material such as saved text and old button labels stays in memory. A restart loses those inverses.

## Guest access and explanations

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| instant | guest | protected | Owner proof is required to return. | guest_boundaries |
| instant | last_failure | read | A reason cannot retry an action. | say_why |
| guide | guest last_failure | protected | No access to owner history while visiting. | guest say_why |
| desktop | guest | protected | Local owner check only. | guest_boundaries |
| phone | guest | protected | Requires an existing paired mobile page and the current visit. | guest |
| button/guest | back verify try to | protected | Return and proof cannot be undone. A volume setting is temporary. | guest |
| button/hands_free | show | read | Display existing WhatsApp permissions only. | hands_free |

## tool

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| tool | arrange_windows show_desktop switch_to open open_file open_url | open windows desktop layout | Restore recorded positions or desktop. Leave a window in use alone. | windows_life deeds |
| tool | close_app close_window lock_pc power | external reminders | An outstanding power timer can be cancelled. Locking or closing cannot recover unsaved work. | power deeds |
| tool | briefing get_answer calendar_find calendar_free find_time desktop_look email_read email_search email_status email_unread email_show pc_health person_brief reply_ideas reply_owed school search_web search_youtube | read | Query or preview only. Opening a result uses its own action. | guide |
| tool | calendar calendar_add calendar_change calendar_delete | calendar_add calendar_change calendar_delete | Check the event before removing, restoring or moving it. Invitations already delivered stay delivered. | deeds actions |
| tool | email_alerts whatsapp_alerts | mail_alerts whatsapp_alerts | Restore watched senders and reply alerts. | deeds alerts |
| tool | email_draft email_attach email_reply email_delete inbox_sort | draft email_restore inbox the_rest external | Draft, recoverable removal or folder move only. A delivered reply cannot be recalled. | deeds inbox the_rest |
| tool | email_save whatsapp_file | files external | Move saved attachments aside. Sending a file is final. | whatsapp_files deeds |
| tool | message project_send email_send project_ask busy_replies hand_in | external | Read back before delivery or submission. No reliable recall. A draft and the eventual send are different states. | messages hand_in yes_and_no |
| tool | send_later | later external | Withdraw a queued send before delivery only. | later offline_later |
| tool | design_3d model_3d | design_job designs files | Cancel running design or restore its model and move new output aside. | workshop solids |
| tool | display | look temporary | Restore a recorded display choice. A temporary overlay ends with the session. | deeds own_monitor |
| tool | do_later one_job repeat when_happens | one_job repeat reaction | Revert the schedule or trigger. Finished runs have their own effects. | one_job repeats reactions |
| tool | dream_world game globe physics_lab | temporary | Interactive scene or game. Exit to stop it. No rollback of an external game. | guide |
| tool | edit_media | edit_media files | Move generated media aside or restore a guarded edit. | media_edits video_captions photo_collage |
| tool | errand | errand_job delegate | Stop the exact running job. Steps keep their own receipts. | errands threads |
| tool | file_move recycle_bin | renamed moved made downloads double_photos double_files external | Restore names and locations or withdraw copies after change checks. Permanent emptying cannot be undone. | file_moves downloads double_files double_photos |
| tool | file_job | files made | Move new output into the workspace undo folder. Keep the input untouched. | file_jobs undo_everything undo_exports |
| tool | make_file | making_job files | Cancel pending generation or move only the recorded output. | maker deeds |
| tool | make_vault | vault_job files | Stop creation or withdraw recorded output. Never reissue access. | vault_maker vaults |
| tool | make_playlist spotify play_music | forget_playlist playlist_songs unlike shuffle spotify_volume temporary | Reverse recorded playlist, like, shuffle and volume changes. Elapsed playback stays elapsed. | playlist_maker spotify_volume deeds |
| tool | find_cheaper research | research deals_job scam_job legion_job files | Cancel pending work or move completed files aside. No purchase is implied by a lookup. | deals scam_check research legion |
| tool | fix_pc | repair pc_change new_pc clean_slate privacy self_backup mods game_tuner external | Restore recorded local changes. External installs and destructive repairs have no general inverse. | fix_pc fixes new_pc privacy_sweep mods |
| tool | full_control use_screen press_keys type_text | screen ctrl_z external | Ask before an app-specific reversal. No replay of a submission, purchase or reservation. | screen deeds |
| tool | group_project | group_projects external | Restore local project state. Cannot retract messages sent to teammates. | group_projects |
| tool | hands_free | delegate | Each authorised step has the policy of its own tool. | hands_free |
| tool | ia | ia ia_plan exam_season | Restore the affected plan, deadline or task. | ia ia_plan exam_season |
| tool | keep_awake | awake | Compare the current hold and restore the previous expiry. | keep_awake undo_everything |
| tool | leave | leave place | Revert plans and stored places. Never restore revoked location access. | leaving phone_places |
| tool | lights | lights | Restore known light values when available. | lights deeds |
| tool | little_tool | gadget_job gadgets gadget_apps gadget_data | Stop generation, restore a tool version or revert local saved data. | gadgets gadget_apps |
| tool | memory_palace | palace_job palace temporary | Cancel construction. A walk through the result is transient. | palace |
| tool | mission | mission | Restore mission state. | missions |
| tool | my_note | my_note note apple_note diary_line | Restore the affected entry. Private text stays in memory. | my_notes notes diary |
| tool | newspaper | paper_topics print_queue files external | Restore subscriptions, withdraw exports or cancel the same waiting job. Ink on paper is final. | paper print_jobs undo_everything |
| tool | orders | orders spending | Reverse local tracking and receipts only. No refund or reinstatement of a sold place. | orders spending |
| tool | other_computer | external protected | Remote effects depend on the receiving computer and its permissions. | other_computer move_to_other |
| tool | own_chrome own_feature own_job own_version | versions backups delegate | Restore recorded version and backup choices. Other maintenance follows the selected tool. | versions backups |
| tool | own_sound sound_output volume | own_sound sound volume | Compare device, level and mute state when available. | sound sound_devices undo_everything |
| tool | pictures | temporary files | Playback is transient. Keep receipts for exported files. | pictures replays |
| tool | podcast | podcast_job files | Cancel production or withdraw the recorded export. | podcast |
| tool | read_aloud media | temporary | Stop audio or captions. Already heard sound cannot be reversed. | aloud |
| tool | reminder reminder_change | reminders | Reverse additions, cancellations and rescheduling before the due time. | reminders deeds |
| tool | saved_check watch_page watch_screen shown_task | page_watch screen_watch shown | Revert monitor or demonstrated task definitions. Notifications already seen stay seen. | page_watch screen_help shown |
| tool | screenshot | screenshot screenshots | Move an unchanged capture aside or reverse a recorded screenshot operation. | screenshot_brain deeds |
| tool | show_card | temporary | Presentation only. Ticks and edits have their own record. | stage |
| tool | split_bill | bills | Restore the ledger. Payment or delivered requests are external. | bills |
| tool | study | session mode_off | Stop a session or restore a mode. | revision deeds |
| tool | take_back | delegate | Use the grouped journal and only redo an invertible operation. | deeds undo_everything |
| tool | take_correction | memory correction protected | Revert recorded additions and corrections. Never recover intentionally forgotten private data. | memory corrections |
| tool | track | trackers | Restore the tracking list after checking its current contents. | trackers undo_everything |
| tool | trip | trip | Check the itinerary including packing ticks. | trips undo_everything |
| tool | use_plugin use_skill | plugin_job skill_job taught_skill skill_phrase external | Stop a worker or restore a teaching. Remote effects cannot be recalled. | plugins skills skill_maker |
| tool | what_i_did whatsapp_read | read | Inspect or explain. Any follow-up command goes through its normal dispatcher. | guide |

## instant

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| instant | windows apps had_open | open windows desktop layout | Restore recorded positions or desktop. Leave a window in use alone. | windows_life deeds |
| instant | briefing | read | Query or preview only. Opening a result uses its own action. | guide |
| instant | the_rest chase_emails | draft email_restore inbox the_rest external | Draft, recoverable removal or folder move only. A delivered reply cannot be recalled. | deeds inbox the_rest |
| instant | whatsapp_file | files external | Move saved attachments aside. Sending a file is final. | whatsapp_files deeds |
| instant | send_voice busy_replies unsubscribe call_notes discord_call sharing | external | Read back before delivery or submission. No reliable recall. A draft and the eventual send are different states. | messages hand_in yes_and_no |
| instant | send_later offline_later | later external | Withdraw a queued send before delivery only. | later offline_later |
| instant | design_3d | design_job designs files | Cancel running design or restore its model and move new output aside. | workshop solids |
| instant | display own_monitor | look temporary | Restore a recorded display choice. A temporary overlay ends with the session. | deeds own_monitor |
| instant | one_job repeat reaction | one_job repeat reaction | Revert the schedule or trigger. Finished runs have their own effects. | one_job repeats reactions |
| instant | dream_world physics_lab heavens chess game_server holo_table gaming board | temporary | Interactive scene or game. Exit to stop it. No rollback of an external game. | guide |
| instant | clean_recording clip photo_collage video_captions reel | edit_media files | Move generated media aside or restore a guarded edit. | media_edits video_captions photo_collage |
| instant | errand | errand_job delegate | Stop the exact running job. Steps keep their own receipts. | errands threads |
| instant | file_move compare_folders file downloads double_photos double_files folder_rule | renamed moved made downloads double_photos double_files external | Restore names and locations or withdraw copies after change checks. Permanent emptying cannot be undone. | file_moves downloads double_files double_photos |
| instant | file_job same_letter table_from_picture sketch mind_map handwriting paper_scan photo recording_notes dictations collect_sources compare_documents | files made | Move new output into the workspace undo folder. Keep the input untouched. | file_jobs undo_everything undo_exports |
| instant | make_file | making_job files | Cancel pending generation or move only the recorded output. | maker deeds |
| instant | make_vault vault | vault_job files | Stop creation or withdraw recorded output. Never reissue access. | vault_maker vaults |
| instant | deals scam_check research legion | research deals_job scam_job legion_job files | Cancel pending work or move completed files aside. No purchase is implied by a lookup. | deals scam_check research legion |
| instant | fix_pc fix new_pc clean_slate privacy_sweep self_backup mods game_tuner | repair pc_change new_pc clean_slate privacy self_backup mods game_tuner external | Restore recorded local changes. External installs and destructive repairs have no general inverse. | fix_pc fixes new_pc privacy_sweep mods |
| instant | screen app_menus | screen ctrl_z external | Ask before an app-specific reversal. No replay of a submission, purchase or reservation. | screen deeds |
| instant | group_projects | group_projects external | Restore local project state. Cannot retract messages sent to teammates. | group_projects |
| instant | hands_free | delegate | Each authorised step has the policy of its own tool. | hands_free |
| instant | ia exam_season | ia ia_plan exam_season | Restore the affected plan, deadline or task. | ia ia_plan exam_season |
| instant | leave | leave place | Revert plans and stored places. Never restore revoked location access. | leaving phone_places |
| instant | little_tool | gadget_job gadgets gadget_apps gadget_data | Stop generation, restore a tool version or revert local saved data. | gadgets gadget_apps |
| instant | memory_palace | palace_job palace temporary | Cancel construction. A walk through the result is transient. | palace |
| instant | mission | mission | Restore mission state. | missions |
| instant | my_note note_added diary | my_note note apple_note diary_line | Restore the affected entry. Private text stays in memory. | my_notes notes diary |
| instant | paper printing | paper_topics print_queue files external | Restore subscriptions, withdraw exports or cancel the same waiting job. Ink on paper is final. | paper print_jobs undo_everything |
| instant | orders spending | orders spending | Reverse local tracking and receipts only. No refund or reinstatement of a sold place. | orders spending |
| instant | other_computer move_to_other | external protected | Remote effects depend on the receiving computer and its permissions. | other_computer move_to_other |
| instant | version versions backups | versions backups delegate | Restore recorded version and backup choices. Other maintenance follows the selected tool. | versions backups |
| instant | own_sound sound_devices | own_sound sound volume | Compare device, level and mute state when available. | sound sound_devices undo_everything |
| instant | pictures replay | temporary files | Playback is transient. Keep receipts for exported files. | pictures replays |
| instant | podcast | podcast_job files | Cancel production or withdraw the recorded export. | podcast |
| instant | saved page_watch screen_watch | page_watch screen_watch shown | Revert monitor or demonstrated task definitions. Notifications already seen stay seen. | page_watch screen_help shown |
| instant | screenshots | screenshot screenshots | Move an unchanged capture aside or reverse a recorded screenshot operation. | screenshot_brain deeds |
| instant | show | temporary | Presentation only. Ticks and edits have their own record. | stage |
| instant | bills | bills | Restore the ledger. Payment or delivered requests are external. | bills |
| instant | study | session mode_off | Stop a session or restore a mode. | revision deeds |
| instant | deeds | delegate | Use the grouped journal and only redo an invertible operation. | deeds undo_everything |
| instant | correction memory | memory correction protected | Revert recorded additions and corrections. Never recover intentionally forgotten private data. | memory corrections |
| instant | trackers | trackers | Restore the tracking list after checking its current contents. | trackers undo_everything |
| instant | trip | trip | Check the itinerary including packing ticks. | trips undo_everything |
| instant | teach_skill | plugin_job skill_job taught_skill skill_phrase external | Stop a worker or restore a teaching. Remote effects cannot be recalled. | plugins skills skill_maker |
| instant | house_party match character | party house_party match character | Return effects and character choices to their earlier state. | party house_party match_day own_character |
| instant | headsup welcome_back | headsup welcome_back | Restore the previous notification preference. | headsup welcome_back |
| instant | school_bag run_out | school_bag run_out | Restore checklist items and expiry dates. | school_bag run_out |
| instant | quick_command | routine | Restore the stored routine. Each completed step retains its own effect. | deeds |
| instant | settings | settings easy character protected | Only restore validated, non-sensitive preferences. See individual settings below. | settings undo_everything undo_roundtrips |
| instant | needs | dismissed | Restore an unchanged dismissal. | needs undo_everything |
| instant | held_place tab_cleaner | held_place tabs | Restore saved place or closed tabs where possible. | held_place tab_cleaner |
| instant | copied copy_picture cite | clipboard copied | Restore only prior plain text still in local clipboard history with the same sequence number. Pasting uses its own window guard. | copied copy_picture cite undo_everything |
| instant | spreadsheet word_edit essay selection wrong_keyboard finish_this | spreadsheet word_edit essay selection wrong_keyboard finish_form clipboard | Check the target document or selection. Never blindly replace a later edit. | spreadsheet word_edit essay selection wrong_keyboard copied finish_this |
| instant | pdf_marks | pdf_marks signed_copy | Revert recorded annotations or handle a signed copy in its protected location. | pdf_marks sign_it |
| instant | phone_buttons phone_files | phone_buttons phone_file external | Revert button edits or withdraw an offer. Downloaded copies remain. | phone_buttons phone_files undo_everything |
| instant | recording rewind recorded_voice | restore_recording files protected | Restore available recording state or withdraw an export. Forgetting is final. | recording rewind |
| instant | helpers walk wifi_devices | helpers walk wifi_name | Restore recorded helper, walking and device-name choices. | helpers walk wifi_devices |
| instant | always_allow guard known phone_remote my_voice room_ears screen_share black_out | protected | Privacy, access, device or startup control. Use the original protected flow for a new choice. | known phone guard always_allow |
| instant | ask_group ask_my_files ask_page ask_video check_references guide hum_it insides instant_answer lab_results mac_contacts missed my_day needle past past_papers photo_finder planes reading recheck small_print teacher_comments usage week went_wrong what_changed what_heard which_ai word_count important_mail newsletter schedule | read | Inspect or explain. Any follow-up command goes through its normal dispatcher. | guide |
| instant | agreed another_way cache confirmation follow friend_help left_out needs_chatgpt pipeline pipeline_command pipeline_file show_first show_how sorry style suggestion their trouble wake_up wrap_up | delegate | Route, review or combine actions. Each change uses the receipt of the underlying action. | guide together |
| instant | cast friend_beam friend_plan friends walkie watch_together | external | Connection or sharing. Disconnecting cannot recall anything sent. | friends walkie |
| instant | reusable_texts | saved_text external | Revert the local entry. Pasting and delivery in another application have separate limits. | reusable_texts |
| instant | mock_exam | mock_exam session files | Restore the timer and local exam, and withdraw the paper and mark scheme. | mock_exam undo_exports |
| instant | draw_pictures | files temporary | Study or preview in the session. Withdraw recorded exports. | guide |
| instant | circle council debate dictation gestures glasses interpreting language lesson live_show look_back pacing partner presenting project_screen quiz subtitles | temporary | Display, conversation, practice or temporary input. Stop the session to leave. | guide |
| instant | habits mood taste | protected | Learning, sync and focus controls keep their own privacy and permission checks. | guide |
| instant | off_record | protected | Forget on request. Never use a receipt to recover forgotten information or turn logging back on. | off_record |
| instant | app_shortcuts | read | Show shortcuts. Do not press them. | app_shortcuts |
| instant | teleprompter | temporary | Stop the private reading session with Stop. Speech is not a source of commands. | teleprompter |
| instant | what_colour | clipboard | Restore previously remembered plain text only if the clipboard is unchanged. Never log the pixel. | what_colour undo_exports |
| instant | timeline | files | Verify all formats before moving the image, table and optional slide as one request. | timeline undo_exports |
| instant | word_list | files flashcards | Withdraw the exported list. A subsequent deck is a separate, checked change. | word_list undo_exports |
| instant | join_tables | files | Withdraw the joined workbook, leaving all source sheets alone. | join_tables undo_exports |
| instant | clean_table | made | Confirm withdrawal of the same cleaned copy at this computer. Keep the original and any later edit. | clean_table |

## guide

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| guide | windows open desktop_tidy apps had_open | open windows desktop layout | Restore recorded positions or desktop. Leave a window in use alone. | windows_life deeds |
| guide | lock power | external reminders | An outstanding power timer can be cancelled. Locking or closing cannot recover unsaved work. | power deeds |
| guide | briefing get_answer find_time desktop_look reply_ideas reply_owed answers health weather look people free | read | Query or preview only. Opening a result uses its own action. | guide |
| guide | calendar | calendar_add calendar_change calendar_delete | Check the event before removing, restoring or moving it. Invitations already delivered stay delivered. | deeds actions |
| guide | email_alerts whatsapp_alerts | mail_alerts whatsapp_alerts | Restore watched senders and reply alerts. | deeds alerts |
| guide | email_attach email inbox_sort inbox email_tidy the_rest chase_emails gmail apple_mail | draft email_restore inbox the_rest external | Draft, recoverable removal or folder move only. A delivered reply cannot be recalled. | deeds inbox the_rest |
| guide | email_save whatsapp_file whatsapp_voice | files external | Move saved attachments aside. Sending a file is final. | whatsapp_files deeds |
| guide | message send_voice busy_replies whatsapp mac_texts hand_in unsubscribe airdrop call_notes discord_call sharing | external | Read back before delivery or submission. No reliable recall. A draft and the eventual send are different states. | messages hand_in yes_and_no |
| guide | send_later offline_later | later external | Withdraw a queued send before delivery only. | later offline_later |
| guide | design_3d model_3d | design_job designs files | Cancel running design or restore its model and move new output aside. | workshop solids |
| guide | display own_monitor | look temporary | Restore a recorded display choice. A temporary overlay ends with the session. | deeds own_monitor |
| guide | one_jobs repeats reactions | one_job repeat reaction | Revert the schedule or trigger. Finished runs have their own effects. | one_job repeats reactions |
| guide | dream_world games globe physics_lab heavens chess game_server holo_table stars whiteboard | temporary | Interactive scene or game. Exit to stop it. No rollback of an external game. | guide |
| guide | edit_media clean_recording clip photo_collage video_captions reel | edit_media files | Move generated media aside or restore a guarded edit. | media_edits video_captions photo_collage |
| guide | errands | errand_job delegate | Stop the exact running job. Steps keep their own receipts. | errands threads |
| guide | file_move compare_folders files downloads double_photos double_files recycle_bin folder_rules | renamed moved made downloads double_photos double_files external | Restore names and locations or withdraw copies after change checks. Permanent emptying cannot be undone. | file_moves downloads double_files double_photos |
| guide | file_job pdf_pages pdf_to_word figure translate_document same_letter table_from_picture sketch mind_map handwriting paper_scan scan photo recording_notes dictations collect_sources compare_documents | files made | Move new output into the workspace undo folder. Keep the input untouched. | file_jobs undo_everything undo_exports |
| guide | make_file routine_files | making_job files | Cancel pending generation or move only the recorded output. | maker deeds |
| guide | make_vault vault | vault_job files | Stop creation or withdraw recorded output. Never reissue access. | vault_maker vaults |
| guide | make_playlist play dj song | forget_playlist playlist_songs unlike shuffle spotify_volume temporary | Reverse recorded playlist, like, shuffle and volume changes. Elapsed playback stays elapsed. | playlist_maker spotify_volume deeds |
| guide | deals scam_check research legion | research deals_job scam_job legion_job files | Cancel pending work or move completed files aside. No purchase is implied by a lookup. | deals scam_check research legion |
| guide | fix_pc fixes new_pc clean_slate privacy_sweep self_backup mods game_tuner | repair pc_change new_pc clean_slate privacy self_backup mods game_tuner external | Restore recorded local changes. External installs and destructive repairs have no general inverse. | fix_pc fixes new_pc privacy_sweep mods |
| guide | screen_job app_menus control | screen ctrl_z external | Ask before an app-specific reversal. No replay of a submission, purchase or reservation. | screen deeds |
| guide | group_projects projects | group_projects external | Restore local project state. Cannot retract messages sent to teammates. | group_projects |
| guide | hands_free | delegate | Each authorised step has the policy of its own tool. | hands_free |
| guide | ia ia_plan ia_thread exam_season | ia ia_plan exam_season | Restore the affected plan, deadline or task. | ia ia_plan exam_season |
| guide | keep_awake | awake | Compare the current hold and restore the previous expiry. | keep_awake undo_everything |
| guide | leaving phone_places | leave place | Revert plans and stored places. Never restore revoked location access. | leaving phone_places |
| guide | lights light_colours | lights | Restore known light values when available. | lights deeds |
| guide | little_tool gadget_apps | gadget_job gadgets gadget_apps gadget_data | Stop generation, restore a tool version or revert local saved data. | gadgets gadget_apps |
| guide | memory_palace | palace_job palace temporary | Cancel construction. A walk through the result is transient. | palace |
| guide | missions | mission | Restore mission state. | missions |
| guide | my_notes notes apple_notes diary | my_note note apple_note diary_line | Restore the affected entry. Private text stays in memory. | my_notes notes diary |
| guide | paper printing | paper_topics print_queue files external | Restore subscriptions, withdraw exports or cancel the same waiting job. Ink on paper is final. | paper print_jobs undo_everything |
| guide | orders spending | orders spending | Reverse local tracking and receipts only. No refund or reinstatement of a sold place. | orders spending |
| guide | other_computer move_to_other | external protected | Remote effects depend on the receiving computer and its permissions. | other_computer move_to_other |
| guide | versions backups | versions backups delegate | Restore recorded version and backup choices. Other maintenance follows the selected tool. | versions backups |
| guide | own_sound volume sound sound_devices | own_sound sound volume | Compare device, level and mute state when available. | sound sound_devices undo_everything |
| guide | pictures replay | temporary files | Playback is transient. Keep receipts for exported files. | pictures replays |
| guide | podcast | podcast_job files | Cancel production or withdraw the recorded export. | podcast |
| guide | aloud captions | temporary | Stop audio or captions. Already heard sound cannot be reversed. | aloud |
| guide | reminders | reminders | Reverse additions, cancellations and rescheduling before the due time. | reminders deeds |
| guide | saved page_watch screen_watch watch shown | page_watch screen_watch shown | Revert monitor or demonstrated task definitions. Notifications already seen stay seen. | page_watch screen_help shown |
| guide | screenshots | screenshot screenshots | Move an unchanged capture aside or reverse a recorded screenshot operation. | screenshot_brain deeds |
| guide | show | temporary | Presentation only. Ticks and edits have their own record. | stage |
| guide | bills | bills | Restore the ledger. Payment or delivered requests are external. | bills |
| guide | study study_mode game_mode | session mode_off | Stop a session or restore a mode. | revision deeds |
| guide | undo | delegate | Use the grouped journal and only redo an invertible operation. | deeds undo_everything |
| guide | corrections memory | memory correction protected | Revert recorded additions and corrections. Never recover intentionally forgotten private data. | memory corrections |
| guide | trackers | trackers | Restore the tracking list after checking its current contents. | trackers undo_everything |
| guide | trips | trip | Check the itinerary including packing ticks. | trips undo_everything |
| guide | plugins skills teach_skill | plugin_job skill_job taught_skill skill_phrase external | Stop a worker or restore a teaching. Remote effects cannot be recalled. | plugins skills skill_maker |
| guide | centre | centre | Restore the layout after a voice change or a panel close. | centre undo_roundtrips |
| guide | easy | easy | Restore readability, caption and motion choices. | easy |
| guide | party house_party match character | party house_party match character | Return effects and character choices to their earlier state. | party house_party match_day own_character |
| guide | headsup welcome_back | headsup welcome_back | Restore the previous notification preference. | headsup welcome_back |
| guide | school_bag run_out | school_bag run_out | Restore checklist items and expiry dates. | school_bag run_out |
| guide | routines shortcuts | routine | Restore the stored routine. Each completed step retains its own effect. | deeds |
| guide | settings | settings easy character protected | Only restore validated, non-sensitive preferences. See individual settings below. | settings undo_everything undo_roundtrips |
| guide | needs | dismissed | Restore an unchanged dismissal. | needs undo_everything |
| guide | held_place where_was_i tab_cleaner | held_place tabs | Restore saved place or closed tabs where possible. | held_place tab_cleaner |
| guide | copied copy_picture cite | clipboard copied | Restore only prior plain text still in local clipboard history with the same sequence number. Pasting uses its own window guard. | copied copy_picture cite undo_everything |
| guide | spreadsheet word_edit essay selection wrong_keyboard finish_this | spreadsheet word_edit essay selection wrong_keyboard finish_form clipboard | Check the target document or selection. Never blindly replace a later edit. | spreadsheet word_edit essay selection wrong_keyboard copied finish_this |
| guide | pdf_marks sign_it | pdf_marks signed_copy | Revert recorded annotations or handle a signed copy in its protected location. | pdf_marks sign_it |
| guide | phone_buttons phone_files phone_share | phone_buttons phone_file external | Revert button edits or withdraw an offer. Downloaded copies remain. | phone_buttons phone_files undo_everything |
| guide | recording rewind recorded_voice | restore_recording files protected | Restore available recording state or withdraw an export. Forgetting is final. | recording rewind |
| guide | helpers walk wifi_devices | helpers walk wifi_name | Restore recorded helper, walking and device-name choices. | helpers walk wifi_devices |
| guide | always_allow guard known phone_remote phone phone_network phone_alerts phone_outbox mac_notifications always updates setup my_voice room_ears screen_share black_out | protected | Privacy, access, device or startup control. Use the original protected flow for a new choice. | known phone guard always_allow |
| guide | ask_group ask_my_files ask_page ask_video check_references hum_it insides lab_results mac_contacts missed my_day needle past past_paper photo_finder planes recheck small_print teacher_comments usage week went_wrong what_changed what_heard word_count github job_report lyrics marks queue_watch reports self_test slow_internet sums youtube | read | Inspect or explain. Any follow-up command goes through its normal dispatcher. | guide |
| guide | another_way follow friend_help show_first show_how style trouble wake_up changes edith friday morning_check quick_ask second_look toddle ultron vision wrap_up | delegate | Route, review or combine actions. Each change uses the receipt of the underlying action. | guide together |
| guide | friend_beam friend_plans friends walkie watch_together | external | Connection or sharing. Disconnecting cannot recall anything sent. | friends walkie |
| guide | reusable_texts | saved_text external | Revert the local entry. Pasting and delivery in another application have separate limits. | reusable_texts |
| guide | explain_later | explanation | Confirm removal after matching the saved item and any picture. | explain_later undo_roundtrips |
| guide | flashcards | flashcards files | Check the deck before removing it or restoring a review date. Withdraw exports separately. | flashcards undo_exports |
| guide | mock_exam | mock_exam session files | Restore the timer and local exam, and withdraw the paper and mark scheme. | mock_exam undo_exports |
| guide | draw_pictures speaker_notes | files temporary | Study or preview in the session. Withdraw recorded exports. | guide |
| guide | circle council debate dictation gestures interpreting lesson live_show look_back pacing project_screen quiz subtitles arabic arabic_names car clock_travel cut_off fullscreen orb present speaking_partner top_bar wallpaper | temporary | Display, conversation, practice or temporary input. Stop the session to leave. | guide |
| guide | habits mood taste cloud mac_focus | protected | Learning, sync and focus controls keep their own privacy and permission checks. | guide |
| guide | off_record | protected | Forget on request. Never use a receipt to recover forgotten information or turn logging back on. | off_record |
| guide | app_shortcuts | read | Show shortcuts. Do not press them. | app_shortcuts |
| guide | teleprompter | temporary | Stop the private reading session with Stop. Speech is not a source of commands. | teleprompter |
| guide | what_colour | clipboard | Restore previously remembered plain text only if the clipboard is unchanged. Never log the pixel. | what_colour undo_exports |
| guide | timeline | files | Verify all formats before moving the image, table and optional slide as one request. | timeline undo_exports |
| guide | word_list | files flashcards | Withdraw the exported list. A subsequent deck is a separate, checked change. | word_list undo_exports |
| guide | join_tables | files | Withdraw the joined workbook, leaving all source sheets alone. | join_tables undo_exports |
| guide | clean_table | made | Confirm withdrawal of the same cleaned copy at this computer. Keep the original and any later edit. | clean_table |
| guide | clip_to_gif | edit_media external | Check and confirm the GIF before recycling it. A sent copy cannot be recalled. | clip_to_gif |
| guide | pdf_stamps | made files | Confirm withdrawal of the stamped copy only. Protect the original and any later edit. | pdf_stamp_jobs |

## worker

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| worker | Changes Check Lessons | temporary | Refresh or lesson activity. Stop current work. | background lessons |
| worker | Deals ScamCheck Research Legion | deals_job scam_job research legion_job files | Cancel matching search or withdraw its output. | deals research legion |
| worker | Maker VaultMaker Workshop Gadgets | making_job vault_job design_job gadget_job files designs gadgets | Cancel a running build or use the owned result. | maker workshop gadgets |
| worker | Palaces Podcasts | palace_job podcast_job files | Cancel pending work. Withdraw recorded output. | palace podcast |
| worker | Plugins Skills | plugin_job skill_job external | Cancel a running call. No recall of completed external effects. | plugins skills |
| worker | Errands | errand_job delegate | Stop work or undo its own completed steps. | threads errands |
| worker | Fixes NewPC | repair new_pc external | Restore recorded local changes only. | fixes new_pc |
| worker | Recordings Reels Replays VideoCaptions | restore_recording files edit_media | Stop processing or reverse an export. Playback is transient. | recording reels replays video_captions |

## job

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| job | open | open windows desktop layout | Restore recorded positions or desktop. Leave a window in use alone. | windows_life deeds |
| job | calendar_free desktop_look pc_health | read | Query or preview only. Opening a result uses its own action. | guide |
| job | project_ask | external | Read back before delivery or submission. No reliable recall. A draft and the eventual send are different states. | messages hand_in yes_and_no |
| job | make_playlist | forget_playlist playlist_songs unlike shuffle spotify_volume temporary | Reverse recorded playlist, like, shuffle and volume changes. Elapsed playback stays elapsed. | playlist_maker spotify_volume deeds |
| job | group_project | group_projects external | Restore local project state. Cannot retract messages sent to teammates. | group_projects |
| job | ia | ia ia_plan exam_season | Restore the affected plan, deadline or task. | ia ia_plan exam_season |
| job | my_note | my_note note apple_note diary_line | Restore the affected entry. Private text stays in memory. | my_notes notes diary |
| job | orders | orders spending | Reverse local tracking and receipts only. No refund or reinstatement of a sold place. | orders spending |
| job | saved_check watch_page | page_watch screen_watch shown | Revert monitor or demonstrated task definitions. Notifications already seen stay seen. | page_watch screen_help shown |
| job | show_card | temporary | Presentation only. Ticks and edits have their own record. | stage |
| job | track | trackers | Restore the tracking list after checking its current contents. | trackers undo_everything |

## job_target

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| job_target | orders.parcels orders.subscriptions orders.cost track.show track.next group_project.show ia.progress ia.all ia.due my_note.read | read | This worker target only looks up existing state. | threads |
| job_target | track.new track.add track.due track.step track.tick track.done track.status | trackers | Restore the changed entries for that job. | trackers undo_everything |
| job_target | make_playlist.new | forget_playlist | Remove the playlist that this worker made. | playlist_maker |
| job_target | desktop_look.dark desktop_look.light | look | Restore the recorded appearance. | windows_life |

## step

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| step | act jarvis | delegate | Use the selected runner action. | errand_hands |
| step | ask_user board progress | temporary | Pause or display current work. | errands |
| step | calculate find_files list_folder look read_file read_skill search_web | read | Read-only step. | errands |
| step | make_file write_file | files made | Keep the worker receipt for files. | errands |
| step | send | external | Final delivery needs confirmation. | errands |

## desktop

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| desktop | ask talk quick thread hands helpers | delegate | Use the selected command or job. | hud threads |
| desktop | undo | delegate | Ask about the exact receipt. | deeds |
| desktop | leaving | temporary | Acknowledge the visible Undo button for this warning. The full stop period still has to run unless the user says to send immediately. | send_warning guest |
| desktop | always-allow black-out guard known remote room | protected | Permission, privacy or device settings retain their original checks. | hud guard known |
| desktop | centre | centre | Restore checked panel positions and visibility. | centre undo_roundtrips |
| desktop | banner entrance missed pictures replay stage subtitles week window | temporary | Transient view, player or navigation. | hud |
| desktop | card | trip mission school_bag ia trackers | Track the state changed by a tick separately from the last voice request. | undo_everything |
| desktop | easy settings mute | easy settings party own_sound protected | Revert presentation changes. Access controls stay local. | easy settings |
| desktop | gadget | gadget_job gadgets gadget_data | Revert a build or local edit. | gadgets |
| desktop | needs | dismissed | Restore a dismissed request. | needs |
| desktop | paper | paper_topics print_queue files external | Restore a subscription or cancel a waiting print. | paper print_jobs |
| desktop | photo-review file-review | delegate | Apply only reviewed operations. | double_files double_photos |
| desktop | place | place held_place | Restore a recorded place. | held_place phone_places |
| desktop | rewind stop-recording video-captions | files edit_media protected | Withdraw recorded exports. Stop or forget cannot recover discarded footage. | rewind recording video_captions |
| desktop | walkie | external | Delivered voice cannot be recalled. | walkie |

## phone

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| phone | button press say | delegate | Run only an authorised command. Preserve the device binding on yes. | phone_button phone |
| phone | buttons | phone_buttons | Check the button list and the unlocked computer. | phone_buttons undo_everything |
| phone | alerts pair remote away arrived place | protected place | Keep device authorisation and location permission outside undo. | phone_alerts phone_remote phone_places |
| phone | again episode lesson look piece skip stop table/back table/throw | temporary | Navigate, listen or interact. No automatic input replay. | phone_lessons holo_table |
| phone | share scan | files external | Withdraw local output only. No remote recall. | phone_share scan |
| phone | outbox | external | Queued or delivered communication. Never replay a send. | phone_outbox |
| phone | signature | signed_copy | Use the protected signed-copy flow only. | sign_it |

## setting

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| setting | council.on_decisions debate.level guide.tips headsup.event_minutes headsup.quiet_from headsup.quiet_until hud.city hud.colour hud.entrance hud.form hud.fullscreen hud.home hud.music hud.now_playing hud.orb hud.orb_corner hud.show_work hud.sounds hud.stars hud.start_in hud.units hud.wallpaper mood.quiet_at_night morning_check.at personality.humour phone.car_voice presenting.level quiz.level voice.barge_in_mode voice.conversation_seconds voice.kokoro_voice voice.silence_seconds voice.speech_speed | settings | Compare effective value and local override. Restore the original default when applicable. | settings undo_everything undo_roundtrips |
| setting | hud.easy.captions hud.easy.contrast hud.easy.movement hud.easy.text_size | easy | Restore readability settings. | easy |
| setting | own_character.calls own_character.colour own_character.delete own_character.effect own_character.look own_character.make own_character.manner own_character.name own_character.pace own_character.pitch own_character.trait own_character.voice | character | Restore the affected character entry. | own_character |
| setting | guide known phone recorded_voice restart setup update | delegate | Open an existing protected flow or view. | settings |
| setting | hud.top_bar always.come_back always.window always.with_computer arabic.enabled backups.enabled backups.limit_gb backups.remind_days claude.enabled codex.enabled copied.enabled debug_log.enabled diary.write discord_calls.enabled fixes.nights game_mode.enabled guard.photo habits.enabled headsup.events headsup.schoolwork health.warnings interpreting.enabled known_as languages mac_notifications.show mac_notifications.words marks.enabled memory.learn messages.discord messages.second_look messages.undo_seconds messages.whatsapp mood.enabled morning_check.enabled my_voice.enabled past_conversations.enabled phone.alert_text quick.key quick.speak_typed quick.windows_key reusable_texts.enabled rewind.on room_ears.bell room_ears.name self_test.enabled sound.music_to_speaker speaking_partner.enabled starts_as subtitles.model suggestions.enabled toddle.enabled toddle.hand_in updates.remind updates.remind_days user_name user_real_name versions.enabled versions.limit_mb voice.barge_in voice.input_mode voice.listen_while_thinking voice.microphone voice.notice_the_end voice.speaker voice.wake_on_name voice.wake_on_name_last voice.whisper_model welcome_back.enabled whats_open.enabled wifi_devices.tell | protected | Use Settings again for service, identity, access, automation, device, listening or retention choices. No automatic re-enabling. | settings |

## button/black_out

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/black_out | add page seen toggle | protected | Privacy controls and status. | black_out |

## button/gadgets

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/gadgets | broke cancel list make save | gadget_job gadgets gadget_data | Cancel work or restore checked local data. | gadgets |

## button/guard

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/guard | close set try | protected | Never replay security controls. | guard |

## button/hands_free

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/hands_free | open pause resume stop | delegate | Manage worker execution. Each completed step has its own effect. | hands_free |

## button/hud/__init__

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/hud/__init__ | close focus hide open show turn | temporary | Transient display. | hud |
| button/hud/__init__ | forget | protected | Keep forgotten information out of history. | known |
| button/hud/__init__ | stop_party tick | party trip mission trackers | Check changed mode or list. | party undo_everything |

## button/hud/window

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/hud/window | full leave minimise | temporary | Window presentation. | app_window |

## button/palace

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/palace | cancel close list make open status test walk | palace_job palace temporary | Cancel build or leave the current walk. | palace |
| button/palace | delete | palace | Restore the retained palace after checking its version. | palace |

## button/phone

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/phone | allow make open start | protected | Require original device access. | phone |

## button/phone_buttons

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/phone_buttons | add move rename | phone_buttons | Restore original order or label after checking the whole list. | phone_buttons |

## button/phone_remote

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/phone_remote | allow away close code hands look make open without | protected | Device and session permissions stay outside undo. | phone_remote |
| button/phone_remote | click down key media move scroll text up | external | Live manual input. Never replay it. | phone_remote |

## button/pictures

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/pictures | again all bigger close failed loading next off on over pause pick play rate ready rewind seek | temporary | Media navigation and status. | pictures |

## button/replays

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/replays | again all arrived close failed kind next normal nth off on pause pick play reload slow | temporary | Playback only. | replays |

## button/rewind

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/rewind | find forget number off on status | protected | Never recover discarded history or re-enable capture. | rewind |

## button/thread_page

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/thread_page | open pause resume say show stop | delegate | Control work. Undo by job id. | threads |

## button/video_captions

| Entry | Actions | Undo | Effect and limits | Related tests |
| --- | --- | --- | --- | --- |
| button/video_captions | back burn edit next srt translate | captions files edit_media | Restore checked caption edits or withdraw exports. | video_captions |

## Tests by undo handler

Each suite below exercised the listed handlers through the journal with local fixtures or stand-ins. A handler can serve more than one command. The tables above also include actions without an inverse and actions with a separate confirmation flow.

* [test_backups.py](../tests/test_backups.py) — `backups`
* [test_changed.py](../tests/test_changed.py) — `pc_change`
* [test_clean_recording.py](../tests/test_clean_recording.py) — `edit_media`
* [test_clean_slate.py](../tests/test_clean_slate.py) — `clean_slate`
* [test_copied.py](../tests/test_copied.py) — `copied`
* [test_deeds.py](../tests/test_deeds.py) — `calendar_add`, `calendar_change`, `calendar_delete`, `desktop`, `draft`, `email_restore`, `memory`, `shuffle`, `unlike`, `windows`
* [test_diary.py](../tests/test_diary.py) — `diary_line`
* [test_double_files.py](../tests/test_double_files.py) — `double_files`
* [test_double_photos.py](../tests/test_double_photos.py) — `double_photos`
* [test_downloads.py](../tests/test_downloads.py) — `downloads`
* [test_exam_season.py](../tests/test_exam_season.py) — `exam_season`
* [test_file_jobs.py](../tests/test_file_jobs.py) — `renamed`
* [test_file_moves.py](../tests/test_file_moves.py) — `look`, `moved`
* [test_finish_this.py](../tests/test_finish_this.py) — `finish_form`
* [test_fix_pc.py](../tests/test_fix_pc.py) — `repair`
* [test_gadget_apps.py](../tests/test_gadget_apps.py) — `gadget_apps`
* [test_gadgets.py](../tests/test_gadgets.py) — `gadgets`
* [test_held_place.py](../tests/test_held_place.py) — `held_place`
* [test_helpers.py](../tests/test_helpers.py) — `helpers`
* [test_inbox.py](../tests/test_inbox.py) — `inbox`
* [test_later.py](../tests/test_later.py) — `later`
* [test_leaving.py](../tests/test_leaving.py) — `leave`
* [test_lights.py](../tests/test_lights.py) — `lights`
* [test_mac_apple_apps.py](../tests/test_mac_apple_apps.py) — `apple_note`
* [test_match_day.py](../tests/test_match_day.py) — `match`
* [test_mock_exam.py](../tests/test_mock_exam.py) — `mock_exam`
* [test_orders.py](../tests/test_orders.py) — `orders`
* [test_own_character.py](../tests/test_own_character.py) — `character`
* [test_own_sound.py](../tests/test_own_sound.py) — `own_sound`
* [test_pdf_marks.py](../tests/test_pdf_marks.py) — `pdf_marks`
* [test_phone_files.py](../tests/test_phone_files.py) — `phone_file`
* [test_playlist_maker.py](../tests/test_playlist_maker.py) — `playlist_songs`
* [test_privacy_sweep.py](../tests/test_privacy_sweep.py) — `privacy`
* [test_recording.py](../tests/test_recording.py) — `restore_recording`
* [test_screenshot_brain.py](../tests/test_screenshot_brain.py) — `screenshots`
* [test_selection.py](../tests/test_selection.py) — `selection`
* [test_self_backup.py](../tests/test_self_backup.py) — `self_backup`
* [test_shown.py](../tests/test_shown.py) — `shown`
* [test_spending.py](../tests/test_spending.py) — `spending`
* [test_tab_cleaner.py](../tests/test_tab_cleaner.py) — `tabs`
* [test_table_from_picture.py](../tests/test_table_from_picture.py) — `spreadsheet`
* [test_the_rest.py](../tests/test_the_rest.py) — `the_rest`
* [test_undo_dispatch.py](../tests/test_undo_dispatch.py) — `correction`, `ctrl_z`, `errand_job`, `essay`, `forget_playlist`, `game_tuner`, `legion_job`, `mode_off`, `mods`, `new_pc`, `open`, `reaction`, `screenshot`
* [test_undo_everything.py](../tests/test_undo_everything.py) — `awake`, `clipboard`, `dismissed`, `files`, `palace`, `paper_topics`, `phone_buttons`, `print_queue`, `settings`, `trackers`, `trip`, `volume`
* [test_undo_exports.py](../tests/test_undo_exports.py) — `captions`, `flashcards`, `made`
* [test_undo_roundtrips.py](../tests/test_undo_roundtrips.py) — `bills`, `centre`, `deals_job`, `design_job`, `designs`, `easy`, `explanation`, `gadget_data`, `gadget_job`, `group_projects`, `headsup`, `house_party`, `ia`, `ia_plan`, `layout`, `mail_alerts`, `making_job`, `mission`, `my_note`, `note`, `one_job`, `page_watch`, `palace_job`, `party`, `place`, `plugin_job`, `podcast_job`, `reminders`, `repeat`, `research`, `routine`, `run_out`, `saved_text`, `scam_job`, `school_bag`, `screen_watch`, `session`, `skill_job`, `skill_phrase`, `sound`, `spotify_volume`, `taught_skill`, `vault_job`, `welcome_back`, `whatsapp_alerts`
* [test_version_requests.py](../tests/test_version_requests.py) — `versions`
* [test_walk.py](../tests/test_walk.py) — `walk`
* [test_wifi_devices.py](../tests/test_wifi_devices.py) — `wifi_name`
* [test_word_edit.py](../tests/test_word_edit.py) — `word_edit`
* [test_wrong_keyboard.py](../tests/test_wrong_keyboard.py) — `wrong_keyboard`
