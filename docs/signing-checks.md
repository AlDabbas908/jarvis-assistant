# What signing promises

These are the checks for the existing feature on everything-built (0dff1715).
They come from the signing entry in the guide, “Sign a PDF” in the README,
the notes in sign_it and sign_work, and the questions in the app.

* Only the owner's direct request starts signing. A model, schedule, other
  computer, friend, page, message or PDF cannot give it an order. A doubtful
  voice needs a press. A voice known to be someone else's cannot sign.
* “Set up my signature” opens the drawing pad on a paired phone or iPad.
  “Keep as my signature” saves the ink locally. Replacement is deliberate.
  No loose drawing reaches a model, another computer, a log, shared memory,
  a backup or a download. Only the asking page sees the preview.
* “Sign this PDF” means the open or selected file. A name can pick a PDF.
  “Which one?” settles ambiguity. “Where it says parent” and “the other line”
  choose one place at a time. The date, ticks and other pages stay untouched.
  No automatic follow-up sends anything.
* The worker reads a PDF in isolation. Protected, damaged and digitally signed
  documents are left alone. On a turned or cropped page the ink should still
  be visible in the intended clear space. The full page and detail come from
  the actual signed bytes.
* “Shall I save it as a signed copy?” requires a fresh answer from the same
  place after the page is shown. A move or page change gets a fresh preview.
  “Save a signed copy” belongs to that question. A refusal, closed display,
  timeout, change of file or change of drawing leaves no signed copy.
* One yes saves those exact bytes once beside the unchanged original under
  a free name. “Undo that” takes away the copy. “Delete the signature you
  drew?” requires confirmation, removes the reusable drawing and leaves
  previously signed PDFs alone. The inventory offers the same removal.
* The mark is a picture. It supplies no certificate or protection against
  someone editing or copying the signed document afterwards.

## What the checks found

“Got through” means a local regression test accepted an unsafe state before its
fix. Tests use synthetic documents, a scribble, fake speakers and accounts, and
loopback servers. A simulated source, interrupted write or failed callback
demonstrates a missing check in that code path. It does not establish that a
stranger could reach the path through the real network.

| Check | Before the fix | Result to keep |
| --- | --- | --- |
| Form code, document actions, named scripts, automatic form submission and XFA | Got through with inert actions | Reject the PDF before enabling forms, including encoded PDF names. |
| Passwords, protection and a populated digital signature | Ordinary cases already stopped. Incomplete signed values got through. | Leave them alone. Accept empty signature fields. |
| Page content asking to sign, date and send | Already treated as document content | Only locate one place. No follow-up action or send. |
| Swapped PDF or added pages between question and answer | Different bytes already stopped. An identical replacement or redirected directory got through. | Compare file identity, folder, size, timestamps and exact bytes. Reject links. |
| Page or bytes changed after read-back, including publication in progress | Mutated preview and changes during writing got through | Bind the question to the preview. Recheck at publication. Withdraw only the unfinished output we still own. |
| Rotated print, full small page, movement onto text | Got through | Refuse occupied space. Keep ordinary underlines, rotated and cropped pages usable. |
| Multiple lines and changing pages | Initial choice worked. Moving to a page with two places silently picked one. | Ask again. A move replaces the preview. |
| Two matching files, duplicate contacts and hidden direction controls | Identical file names were indistinguishable and controls were read back. Ambiguous contacts already waited. | Require one file. Refuse control characters. Ordinary Arabic and accented names work. |
| A different question, old queued words, stale button, replay and concurrent presses | Some unrelated commands and stale approvals got through. Repeated ordinary yes already stopped. | Accept a narrow answer for the live question and consume the preview once. |
| An old “Save a signed copy” held in the phone outbox | Got through after the phone asked to hand over the old request, signing a different preview | Refuse a replay ticket for signing approvals. Ask for a live answer. |
| Voice, guest, video, message, file, mail, call, page and automated input | Recognised strangers, scheduled jobs and model paraphrases already stopped. Typed requests could vouch for another voice. Unknown source labels were trusted. | Require a direct source and positive voice evidence or a press. Stand-ins exercise labels and speaker decisions. |
| Other computer, wrong account, unpaired key, shortcut or another paired phone | Existing connection checks held. A page label alone was trusted inside signing. | Require the paired page and its active speaker too. No raw image download. |
| Broken display transfer, lost phone stream, sleeping or stale tab | Could count as seen, or could still answer | Require delivery, bind current clients to the displayed preview and drop it on departure. |
| A second tap on Keep, a lost drawing receipt and a lost phone reply after yes | Two overlapping uploads were possible. A lost response could look like a safe retry. | Allow one upload at a time. Report uncertainty on the phone and ask the user to check before retrying. |
| Lock, cover, screen share, guard, remote, expired question | Some were checked only at display time. The preview URL could outlive the question. | Recheck privacy and the pending card on retrieval and save. |
| Conversation, diary, planner caption, logs and phone replay | The raw PNG was absent. File names or questions remained in several places. | Mark external names unkept, use a generic deed, keep undo details in memory only and exclude private replies from replay. |
| Phone drawing pad, backup, inventory, temporary file, aliases | Backup and inventory did not expose ink. The sketch sender could take it. A crash could strand a second PNG. | Separate sketch and signature paths, reject linked ink and clean the dedicated replacement file. |
| Deleting, redrawing and disabling signing | A stale or foreign answer could delete the new drawing. A timer could hold an old copy and rendering could bring it back. Disabled signing hid the drawing. | Recheck consent and drawing, release bytes and let the inventory remove the disabled store too. Existing signed PDFs stay. |
| Undo and same-size replacement | Undo moved a signed PDF into the model workspace | Confirm before using the system bin and check identity and contents. Leave changed copies alone. |
| Worker crash, broken move, lost save response, index failure and restart during yes | A failed move already stopped. Truncated replies, misleading outcomes and replay after restart were possible. | Reject incomplete output. Report successful publication even if indexing fails. If uncertain, ask the user to check and never repeat automatically. |

## Limits and checks on real equipment

* An image is reproducible. Someone with access to the local account, a
  screenshot, an already delivered preview or a signed PDF may retain it.
  Deleting the drawing does not erase user files, OS snapshots, backups of
  signed documents, the bin or copies elsewhere. It is not secure erasure.
* The checks reduce the time in which files can change. They cannot prevent
  a same-account process editing a finished file. A power cut can leave a
  staging file or a finished copy before the acknowledgment. Check the folder.
  Old random temporary files from older versions cannot be identified safely.
* The server can verify delivery, never attention. Current phone code checks
  image decoding and the preview key. Older paired clients have only the
  same-page and delivery checks. A paired phone, unlocked desktop and
  matching voice are trusted. A recording that passes speaker recognition
  remains a risk. Neither presence nor speaker liveness is proven.
* PDF readers can differ. Placement uses rendered pixels and the user still
  needs to review the page. Complex or unusual PDFs can be refused. No
  certificate is issued or checked for validity.
* Verify a real Windows and Mac save, locking, ACLs, sharing, sleep, recovery
  and the Recycle Bin or Trash. Try an iPhone and iPad over the private
  network, pencil input, tab changes, disconnection, account revocation and
  audio with guests or playback. Check the resulting PDF in native readers.
  Check signed-in ChatGPT-only and Claude-only sessions with a throwaway
  document. No real account, sound, physical controls or external send was used.

## Test results

Python 3.13.5 on Linux with the test dependencies from check.yml.
The 97 existing signing cases and 88 new safety cases passed. Three
late phone cases ran separately after suite collection. Their failing
versions saved a later preview from the outbox, gave no warning for
a lost reply after yes, or tried to upload the drawing twice. All
four changed scripts passed Node syntax checks.

All 820 examples returned the same results from understood() on
everything-built and this branch for routing, local handling,
visibility and tools. The signing examples also ran with each model
as the only available provider, using stand-ins. Neither needed a
model call.

I started the full suite once. Its process stopped at 45% without a
final report after 12,105 results, including one unnamed failure and
ten skips. I used the test folders and file scheduling order to
identify 60 completed files covering 10,757 cases. I ran the other
306 files, including the partial files and an overlap around the
failure. The incomplete run cannot supply a verified single pass
total. I did not weaken any checks or add exceptions to the suite.

The continuation reported 15,578 passes, 37 existing skips and 13
failures. Skips included native platform checks and optional tools
or packages absent here. Ten failures passed on focused rechecks.

* The lesson cleanup and plan timing checks passed separately.
  The HUD message timer failed again alongside the plan check
  and passed when run alone.
* Seven installer marker checks required pip's vendored packaging
  module. I exposed the machine's existing pip package only to that
  test command. The Python 3.13 environment was made without pip
  and the CI dependencies were installed with uv.

Three failures reproduced with the original everything-built code.
Chromium blocked local file navigation with ERR_BLOCKED_BY_ADMINISTRATOR
in test_gadgets.test_trying_one_out and
test_gadget_apps.test_nothing_gets_out_of_an_app. The unrelated
test_paper.test_a_real_page_of_a4 timed out after 60 seconds printing
a local HTML page in Chromium. Its cause is unconfirmed. No browser
policy, workflows, installer or updater were changed.

The failure simulations cover specific boundaries. They do not
simulate a physical power loss at every instruction, test all PDF
readers or prove that a person reviewed the screen. Verify these
conditions on real equipment before relying on a signature.
