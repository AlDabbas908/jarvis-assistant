# Changing Jarvis

Problems and ideas are welcome as [issues](../../issues/new/choose). Look through what you paste first: logs can hold names and messages.

## Start here

1. Set him up [from the code](docs/install.md#running-him-from-the-code).
2. Try him without a microphone: `python -m jarvis --mode text`.
3. Run the tests: `pip install -r requirements-dev.txt`, then `python -m pytest -q`. They need no sign-in and no microphone.

| Where | What |
|---|---|
| `jarvis/main.py`, `jarvis/brain.py` | Hearing a request, and deciding what to do with it |
| `jarvis/actions/` | What he does on the computer |
| `jarvis/hud/` | His screen |
| `jarvis/mac/` | What is different on a Mac |
| `jarvis/guide.py` | The list of what he can do. A new feature needs a line here, and a test checks that |
| `config.yaml` | Every setting, explained |
| `docs/` | The guide, one page a subject |

## For a pull request

1. Say what changes for the person using him, and how you tried it.
2. Run the tests.
3. Use made-up names, example.com addresses and 079 123 4567 in tests. `tests/test_nothing_private.py` finds the usual slips, not all.
4. Your own settings belong in files git leaves out, never in `config.yaml`.
5. Only add code, sounds, pictures and fonts that you made or that may be shared, and list them in NOTICE.md. Nothing from the films.

By sending one you agree that your change is under this project's licence, the GPL, version 3 or later.

The code here is a copy of the one the owner works in, renewed with each release. So an accepted change is added there, and
arrives here with the next release.
