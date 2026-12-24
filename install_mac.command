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
trap 'printf "\nThat step did not work. Nothing is lost: run this again, or send Claude the lines above.\n"' ERR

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
  gh="$(command -v gh || true)"
  [ -n "$gh" ] || { [ -x "$HOME/Jarvis-test/bin/gh" ] && gh="$HOME/Jarvis-test/bin/gh"; } || true
  staged="$(mktemp -d)"
  if [ -z "$gh" ]; then  # GitHub's own tool, for signing in: the repository is private
    arch=$([ "$(uname -m)" = arm64 ] && echo arm64 || echo amd64)
    v="$(curl -fsSLI -o /dev/null -w '%{url_effective}' https://github.com/cli/cli/releases/latest | sed 's|.*/v||')"
    curl -fsSL -o "$staged/gh.zip" "https://github.com/cli/cli/releases/download/v$v/gh_${v}_macOS_$arch.zip"
    curl -fsSL "https://github.com/cli/cli/releases/download/v$v/gh_${v}_checksums.txt" | grep "macOS_$arch.zip" | awk -v f="$staged/gh.zip" '{print $1 "  " f}' | shasum -a 256 -c - >/dev/null
    unzip -q "$staged/gh.zip" -d "$staged"
    gh="$(ls "$staged"/gh_*/bin/gh)"
  fi
  if ! "$gh" auth status --hostname github.com >/dev/null 2>&1; then
    [ "$quiet" = --quiet ] && { echo "GitHub isn't signed in on this Mac."; exit 1; }
    "$gh" auth login --hostname github.com --git-protocol https --web
  fi
  git -c credential.helper= -c "credential.helper=!'$gh' auth git-credential" clone -q --branch "${JARVIS_BRANCH:-main}" "$repo" "$home"
  mkdir -p "$tools"
  cp "$gh" "$tools/gh"
  # Only for this folder, so that "Jarvis, update yourself" can download the next version.
  git -C "$home" config --local --add credential.helper ""
  git -C "$home" config --local --add credential.helper "!'$tools/gh' auth git-credential"
  rm -rf "$staged"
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
    codex login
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
