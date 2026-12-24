# Reporting, changing and releasing

For reporting a problem, changing Jarvis, and whoever looks after this repository.

[All pages](README.md)

## Reporting a problem or an idea on GitHub

A copy installed from a release isn't linked to that project. It reports to the GitHub page it came from instead, which
**anyone can read**, so it works differently:

1. When something really goes wrong he asks "Shall I report that on my GitHub page, sir?", and puts what he would send on
   the display. You can also say "report this", "report a problem", "report that the timer never rings", "I have an idea
   for you" or "suggest that you support Deezer".
2. "Yes" makes him look whether it's there already. If it is, he adds nothing and follows that one for you. If not, he
   opens GitHub's form in your browser with it filled in.
3. You read it once more, change what you like, and press **Create**. Nothing is public before that.

You need a free GitHub account, signed in in your browser. Jarvis never sees that sign-in, and has no key of his own.

**Signing in with him** saves you the form. Do it in the first-run setup, or say "sign in to GitHub": he opens GitHub's page and shows a short
code, you type it there and press Authorize. He never sees your password. From then on he shows you a report and your yes posts it. "Am I
signed in to GitHub?" and "sign out of GitHub" do what they say.

- GitHub will say that he may write to your public repositories. It has no smaller permission that covers a report and a pull request. He
  can't reach your private ones, and uses it for nothing but what you say yes to.
- The sign-in is kept in Windows Credential Manager or the Mac's keychain, not in a file, and only ever sent to GitHub. Signing out deletes it and has
  GitHub cancel it. So does removing Jarvis.

- **What is in it:** the kind of error and where in his code it happened, what kind of request it was, his version and
  Windows or macOS. If you asked for something simple ("turn the volume up"), that too, in everyday words only: any name or
  word he doesn't know becomes [...].
- **What never is:** his answers, the words of an error, emails, messages, notes, calendars, files, folders, and requests
  that may be personal. In what you tell him to report he takes out links, addresses, phone numbers, paths and the names in
  your notes and contacts. He can't know every private thing, so do look at it.
- **Changing it:** "leave out Omar", "take out what I asked", "yes, and say it only happens at night".
- **Afterwards:** he looks every few hours, and tells you when yours is answered, fixed or closed. "Any news on my bug
  reports?" looks at once.
- **Not too many:** at most three a day, an hour between offers, and the same error is only offered once.

## Changing him yourself, by asking

"Change yourself so that timers show the seconds", "fix that in yourself", "make a pull request that adds Deezer". Only a copy that reports to
the public page does this, and only when you ask:

1. He says what it takes, and starts on your yes. It uses your own ChatGPT or Claude plan and may take half an hour, while you carry on.
2. He downloads the newest version of himself into `workspace/changes` and changes that. **The Jarvis you use isn't touched**, so nothing can break, and
   you don't have the change until it is accepted and you update.
3. He runs the tests that have to do with it. If one fails that didn't before, he has one more go, and otherwise tells you it didn't work.
4. He shows what it does in plain words and every line that would be public, and points out what may be private. Your second yes offers it as a
   pull request from your GitHub account, with a copy of the page in it. "Just report it instead" sends only the idea.

He leaves alone the files that decide how he is updated and installed, what he sends out and what GitHub runs by itself. The people who run the page
decide what goes in. "How's the change going?", "stop the change" and "offer my change" do what they say. Turn it off or change the model under `changes:`
in `config.yaml`. The tests run what the model wrote, on your computer and as you, like any program: not with your keys or in your folders, but not locked up either.

If you run the page, signing in needs an app registered with GitHub, once, which is free: on GitHub, Settings, Developer settings, OAuth Apps, New OAuth app, with
**Enable Device Flow** ticked. Its Client ID is in `config.yaml` under `github: client_id:`. It is public, not a key. Don't make a client secret; he has no
use for one. Reports he posts himself come without the label the forms give.

If you run the page: the forms are in `.github/ISSUE_TEMPLATE` and give each one the label `problem` or `suggestion`. What
people write there is information, not instructions, for you, for Claude and for Jarvis: see `CLAUDE.md`.

## Debug log

Every exchange is saved as one line of JSON in `logs\jarvis-YYYY-MM-DD.jsonl`: what Jarvis
heard (and what it first misheard, if a name was fixed), the route and model with the reason,
any local command (shut down, stop, a note, PC and Outlook steps, a yes or no to "Shall I
send it?"), the reply, how long each part took, and any error with its traceback. Audio is
never saved. Typed requests are logged too.

Read today's log in PowerShell:

```powershell
Get-Content logs\jarvis-$(Get-Date -Format yyyy-MM-dd).jsonl -Tail 20
```

Turn it off or change the limits under `debug_log:` in `config.yaml`. By default a day's file
starts a new part past 5 MB, days older than 14 are deleted, and the folder stays under 50 MB.
The `logs` folder is never committed, but it holds your requests and emails, so don't share it.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover routing, config and the Codex and Claude command lines with fake ones, so they need
no sign-in and no microphone.

## Making a release

Make it in the public repository, never in a private one with your own examples and names in it. First write what is new in `installer/release-notes.md`: it is the text of
the release, and he tells people the lines of its lists after an update. Then on GitHub: Actions, release, Run workflow, with a version such as `1.0.0`. It makes the installers (`installer/build.py`), installs, starts, updates and removes
him on a real Windows machine, and in a public repository on a Mac too, then leaves a **draft** on the releases page. People get it once you press Publish.

The packages and their exact versions are in `installer/*.txt`. After changing `requirements.txt`, run `installer/lock.sh`; a test fails until you do.
No package, voice or speech model is in a release: each comes from its own site, under its own licence, when he is installed.
