# Opening an older copy

Run `python -m pytest -q tests/test_old_copies.py` from the repository root. Each case starts
with an independent folder. It goes straight to the current code and starts again after a save.
It needs no Git history, account, web service, sound or desktop control.

## The release inventory

The clone had no tags. The revisions below are the release commits on the first-parent history
of `main` through `d1c552a1`. [versions.json](versions.json) gives the exact filenames and
[defaults.json](defaults.json) gives the shipped values, including lists, empty mappings, false
and zero. Read them in order. Each entry adds to or changes the previous one. `removed` lists
settings that disappeared from the distributed file. The version numbers are kept even when
two releases wrote the same things.

**Workspace** counts the distinct literal `.jarvis_` names in the Python sources at that revision.
The list includes markers, folders, databases and temporary names. Prefix each name in
`workspace` with `.jarvis_`. **Folders** counts the extra working folders listed in `folders`,
without that prefix. **Settings** counts the leaves of the shipped config. **Lists** counts
the categories whose record counts the test checks on the privacy page. All columns are cumulative.

| Release | Commit | Workspace | Folders | Settings | Lists | What changed in the saved copy |
|---|---|---:|---:|---:|---:|---|
| 1.0.0 | `c6ec44f7` | 74 | 11 | 442 | 32 | Notes, memory, alarms, repeats, contacts, later messages, phone page and button, study, lists, vault index and the other stores in the first entry. |
| 1.0.1 | `9e062699` | 74 | 11 | 447 | 32 | Five GTA options retired. Existing GTA routine steps still load through the game reader. The plan switch moved from 80 to 97 percent and PC and reasoning preferences changed from balanced to Claude. |
| 1.0.2 | `e57e3997` | 84 | 12 | 488 | 36 | Corrections, errands and their receipts, answers, tasks, screen and morning state. Repeats gained the original words in `theirs`. Screen limits rose from 25 to 150 steps and 300 to 1,800 seconds. |
| 1.0.3 | `14c5e476` | 104 | 14 | 543 | 43 | Earlier file versions and their index, designs, gadgets, reactions, friends, spending, PC fixes and replays. |
| 1.1.0 | `5ff6ed97` | 110 | 16 | 605 | 47 | Character, diary, past papers, podcasts, talks and self-tests. Reading lines gained two fields. Phone alerts gained per-device choices and a preferred device. |
| 1.1.1 | `4d6704c8` | 118 | 19 | 657 | 48 | Deals, exams, plans, house party, Legion, speaking practice, reels and subtitles. Car and watch shortcuts have separate keys. |
| 1.2.0 | `568777dd` | 129 | 19 | 698 | 55 | Guard and photos, screenshots index, rewind, scans, tab lists, dreams, memory palaces and saved explanations. |
| 1.2.1 | `2bc5e1c6` | 137 | 20 | 721 | 59 | Backups, PC setup, gaming and PC changes, scam checks, friend help and the frame-rate program. |
| 1.2.2 | `cc12e231` | 149 | 21 | 745 | 67 | Busy replies, group projects, Wi-Fi, room sound, friends, game servers, mods, recorded voice, screen sharing and the remote-control setting. |
| 1.2.3 | `24845182` | 149 | 21 | 745 | 67 | Same named stores and config values. |
| 1.2.4 | `ec24a020` | 149 | 21 | 747 | 67 | Added microphone and speaker selections. |
| 1.3.0 | `6fa21c89` | 149 | 21 | 747 | 67 | Same named stores and config values. The tests cover each single-account setting. |
| 1.4.0 | `fae5f174` | 155 | 22 | 747 | 70 | Document index and its permission marker, flashcards, mock exams, photo index and sources. |
| 1.4.1 | `dcf23b4e` | 161 | 23 | 784 | 75 | Bills, last place, place reminders, share and place shortcuts, mind maps, supplies, Messages attempts, saved work and a signature under voices. |
| 1.5.0 | `ead791e8` | 173 | 23 | 833 | 81 | Follow-ups, group questions, word and name corrections, newsletters, pacing, photo review, recording notes, reusable text, shortcuts, captions and the pending voice marker. The Mac window file gained a per-run key. |

## Files beside the workspace

All cases include an edited `config.yaml`, its unedited `.release/config.yaml`, a small
`release.json` manifest, and personal overrides in `settings.yaml`. The tests compare every
old setting before opening, every personal override afterwards and the new stock values for
untouched settings. A change to an obsolete key stays in the overrides even if its old feature
has retired. The examples include a disabled permission, a read-only sandbox, voice and name
choices, a country code and an explicit routing choice.

The other files are `notes.md`, `contacts.md`, `pipelines.json`, a dated log under `logs/`,
a sample vault note and inert voice files. The optional development file `project_links.yaml`
contains one invented local entry. The public build excludes that file. The fixture puts the
separate Documents file `Jarvis notes/My notes.txt` under `own/` inside the temporary folder.
It includes two notes written in the same second and text in two scripts.

## Files in the workspace

[workspace.json](workspace.json) holds the shared sample records. [The builder](__init__.py)
adds the fields that depend on the release, temporary paths, device keys made from invented
strings, small SQLite databases and a zero-filled voice array. The file-history schema is
[frozen separately](versions.sql). The extra files include the following.

- Every copy has `setup.json`, `app_window.json`, `reading/places.json`, the reading text,
  a Downloads journal at `.jarvis_deeds.downloads.sqlite3` and a `.jarvis_later_sent/` receipt.
- Starting in 1.0.2, `.jarvis_errands_sent/` also records a delivery. A receipt already claimed
  must stay claimed. Starting in 1.0.3, `versions/index.sqlite3` points to an earlier draft
  under `versions/objects/`. The test opens that draft through the current store.
- Browser preferences, media, executable files and output folders use inert stand-ins.
  Working directories contain a small file so a lost directory is visible. The tests use
  the original envelopes for the selected historical variants and share larger example
  payloads with existing tests. They do not install historical binaries or reconstruct a
  user's browser session, every possible queue state or every combination of preferences.

The test opens the current Brain through the existing privacy-page test harness. It checks
the displayed counts, reads selected records back by value and compares the existing files
byte for byte across startup. It checks the answer cache before startup because corrections
invalidate it. A simulated clock exercises overdue and future reminders, an alarm, a timer,
a trip, an arrival, a paused repeat and a skipped day. Another case uses the linked-computer
journal. Separate damaged-file cases check that backups survive another failure, readable
bells still ring and uncertain permissions stay closed. A file whose contents cannot be
decoded can only be preserved for repair. Its unreadable reminders cannot be scheduled.

## Where an installed update can still lose a setting

Both installers call the existing copy's `jarvis.release keep-edits` when its release marker
and Python are available. The installed updater also uses `release.keep_edits`. The tests use
that helper and replace the distributed config in a temporary directory. They do not install
or download a release. The Git checkout updater has its own merge path.

The release manifest excludes the workspace, personal settings, notes, contacts, routines,
vaults, voices and logs. The config handoff happens before the new reader starts. It has limits.

- The helper overlays hand edits on top of settings. In a reproduced conflict the active
  `settings.yaml` speed of 1.25 became the hand-edited `config.yaml` speed of 1.32.
  The same precedence risk applies to a permission. The upgrade cases keep the two sets
  of edits disjoint. Keep personal edits in `settings.yaml` and back up both files.
- Without the original `.release/config.yaml` the helper cannot identify hand edits.
  It also cannot infer that an omitted key was deleted deliberately. A non-mapping YAML
  document yields no edits. An older helper saves invalid YAML to a fixed `config.yaml.bad`
  name, so another failure can replace that spare. The new reader cannot recover bytes
  already replaced before it starts.

The installers and updater are unchanged. A real-device check should upgrade an installed
1.0 copy on Windows and macOS, compare both settings files, try a local alarm across a restart,
check the phone page and each signed shortcut separately and verify that an unapproved
WhatsApp sender still has no access. Try each account alone.

## Adding a release

Append its commit, new paths, removed keys and expected count changes to `versions.json`.
Compare that revision's parsed `config.yaml` with the preceding one and add only changed
or new leaves to `defaults.json`. Add a small example of each new store and branch on the
release number in the builder if its shape changed. Keep earlier samples independent of the
current writer. The parameterized test picks up every entry, even when the deltas are empty.
