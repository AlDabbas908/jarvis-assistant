#!/bin/bash
# Installs Jarvis on a Mac, in ~/Jarvis. Open it, or run it in Terminal. It is safe to run again: it carries on from where it stopped, and
# over an older version it keeps everything of yours. No administrator, no Xcode and no GitHub account are needed. It changes nothing
# outside ~/Jarvis but for adding the Jarvis app to ~/Applications.
#   --quiet   don't start him at the end
set -Eeuo pipefail  # E: the message below also for what goes wrong inside main
version="@VERSION@" repository="@REPOSITORY@" app_sha="@APP_SHA@"
home="${JARVIS_HOME:-$HOME/Jarvis}"
quiet="${1:-}"
say() { printf '\n\033[1m%s\033[0m\n' "$1"; }
stop() { printf '\n%s\n' "$1"; exit 1; }
trap 'printf "\nThat step did not work. Check that you are online and have 5 GB free, then run this again. It carries on from here.\n"' ERR

fetch() {  # address, hash, file
  curl -fL --retry 3 --progress-bar -o "$3" "$1"
  [ "$(shasum -a 256 "$3" | cut -d' ' -f1)" = "$2" ] || stop "A download didn't arrive as it should have. Run this again."
}

main() {
  if [ "$(uname -s)" = Darwin ] && [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 13 ]; then stop "Jarvis needs macOS 13 or newer."; fi
  [ ! -e "$home/.git" ] || stop "$home already has a Jarvis that was downloaded with Git. Move or rename that folder first."
  if [ -d "$home" ] && [ -n "$(ls -A "$home")" ] && [ ! -f "$home/release.json" ] && [ ! -f "$home/.installing" ]; then
    stop "There is already a folder called $home, and it isn't mine. Move or rename it first."
  fi
  local open; open="$(lsof -a -c python -c Python -d cwd -Fn 2>/dev/null || true)"  # it fails when there is no program by one of the two names
  if grep -Fqx "n$home" <<<"$open"; then stop "Jarvis is open. Say goodbye to him and close his window, then run this again."; fi

  say "Installing Jarvis $version. This downloads about 250 MB and takes some minutes."
  mkdir -p "$home/.python"
  touch "$home/.installing"
  staged="$(mktemp -d)"
  trap 'rm -rf "$staged"' EXIT
  # What he is installed with. Only for this folder, whatever else is on this Mac.
  export UV_NO_CONFIG=1 UV_PYTHON_INSTALL_DIR="$home/.python" UV_PYTHON_INSTALL_BIN=0 UV_PYTHON_PREFERENCE=only-managed UV_CACHE_DIR="$home/.python/cache"
  unset PYTHONHOME PYTHONPATH VIRTUAL_ENV

  if [ "$(uname -m)" = arm64 ]; then
    fetch "@UV_ARM@" "@UV_ARM_SHA@" "$staged/uv.zip"; lock=mac.txt
  else
    fetch "@UV_INTEL@" "@UV_INTEL_SHA@" "$staged/uv.zip"; lock=mac-intel.txt
  fi
  unzip -q -j -o "$staged/uv.zip" '*/scripts/uv' -d "$home/.python"
  chmod +x "$home/.python/uv"
  fetch "${JARVIS_ZIP:-https://github.com/$repository/releases/download/v$version/jarvis-app.zip}" "$app_sha" "$staged/app.zip"

  cd "$home"
  python=.venv/bin/python
  # A version that is here already: his settings are kept, and what the new one no longer has is cleared away at the end.
  if [ -f release.json ] && [ -x $python ]; then $python -m jarvis.release keep-edits; fi
  unzip -q -o "$staged/app.zip" -d "$home"
  cp "installer/mac/Remove Jarvis.command" "$home/"
  chmod +x ./*.command

  say "Getting Python (1 of 3)"
  .python/uv python install --quiet 3.12
  [ -x $python ] || .python/uv venv --quiet --seed --python 3.12 .venv
  say "Getting what he is made of. This is the long one (2 of 3)"
  # Without looking at what each needs, as the list is whole.
  .python/uv pip install --python $python --no-deps --require-hashes --only-binary :all: -r "${JARVIS_LOCK:-installer/$lock}"
  say "Trying him out (3 of 3)"
  $python -m jarvis.release finish
  $python -m jarvis --check
  rm -rf .python/cache

  made=
  if [ -f jarvis/app_icon.py ]; then $python -m jarvis.app_icon && made=yes || true; fi
  if [ -z "$made" ] && command -v osacompile >/dev/null; then
    mkdir -p "$HOME/Applications"
    osacompile -o "$HOME/Applications/Jarvis.app" -e "do shell script \"open -a Terminal \" & quoted form of \"$home/run_jarvis.command\""
  fi
  rm -f .installing
  say "Jarvis is installed."
  echo "To open him: press Command Space, type Jarvis, and press Return."
  if [ "$quiet" != --quiet ]; then
    echo "He opens now, and shows you round. You can close this window."
    open -a Terminal "$home/run_jarvis.command"
  fi
}
main  # last, so that nothing runs if only half of this arrived
