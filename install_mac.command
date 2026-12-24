#!/bin/bash
# Sets Jarvis up on a Mac, in ~/Jarvis. Double-click it, or run it in Terminal. It is safe to run again: what is there
# already is kept. It changes nothing outside ~/Jarvis except for adding the Jarvis app to ~/Applications, and installing
# the Codex and Claude command line tools if you don't have them.
#   --quiet   only the parts that ask nothing: no sign-ins, no macOS questions
set -eu
quiet=${1:-}
home="${JARVIS_HOME:-$HOME/Jarvis}"
here="$(cd "$(dirname "$0")" && pwd)"
repo="https://github.com/AlDabbas908/jarvis-assistant"
say() { printf '\n\033[1m%s\033[0m\n' "$1"; }
trap 'printf "\nThat step did not work. Nothing is lost: run this again, or look under Troubleshooting in docs/install.md.\n"' ERR

if ! xcode-select -p >/dev/null 2>&1; then
  xcode-select --install || true
  echo "macOS is installing its command line tools, which Jarvis is downloaded with. When it has finished, run this again."
  exit 0
fi
tools="$home/workspace/bin"
export PATH="$tools:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

# ---------- Jarvis himself ----------
if [ ! -d "$home/.git" ]; then
  say "Downloading Jarvis into $home"
  git clone -q --branch "${JARVIS_BRANCH:-main}" "$repo" "$home"
fi
cd "$home"
mkdir -p "$tools"
for old in "$here/notes.md" "$here/config.yaml"; do  # nothing of yours is overwritten
  [ -f "$old" ] && [ ! -f "$home/$(basename "$old")" ] && cp "$old" "$home/" || true
done

# ---------- Python and what he is made of ----------
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$tools" sh >/dev/null
fi
say "Installing what he needs (a few minutes the first time)"
[ -x .venv/bin/python ] || uv venv -q --seed --python 3.12 .venv
uv pip install -q --python .venv/bin/python -r requirements.txt
.venv/bin/python -m jarvis --check

# ---------- an app to open him with ----------
.venv/bin/python -m jarvis.app_icon || true

if [ "$quiet" != --quiet ]; then
  # ---------- ChatGPT and Claude ----------
  if ! command -v codex >/dev/null; then
    say "Installing Codex, which he reaches ChatGPT through"
    if command -v brew >/dev/null; then brew install --cask codex; else curl -fsSL https://chatgpt.com/codex/install.sh | sh; fi
  fi
  if ! codex login status >/dev/null 2>&1; then
    say "Sign in with your ChatGPT account in the browser window that opens"
    codex login || echo "He works with Claude alone until you sign in: run codex login"
  fi
  if ! command -v claude >/dev/null; then
    say "Installing Claude Code, which he reaches Claude through"
    curl -fsSL https://claude.ai/install.sh | bash
  fi
  if ! claude auth status >/dev/null 2>&1; then
    say "Sign in with your Claude account in the browser window that opens"
    claude auth login || echo "He works with ChatGPT alone until you sign in: run claude auth login"
  fi
  # ---------- macOS's questions ----------
  say "Letting him hear, see and type"
  .venv/bin/python -m jarvis.mac.setup || true
fi
say "Jarvis is ready."
echo "Quit Terminal (Command Q) so macOS's settings count, then press Command Space, type Jarvis and press Return."
