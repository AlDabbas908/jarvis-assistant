#!/bin/bash
# Removes Jarvis from this Mac. It asks what to keep first. In one function, as it deletes the folder it is in.
main() {
  home="$(cd "$(dirname "$0")" && pwd)"
  cd "$home" || exit 1
  # The only folder this may ever delete is his.
  if [ ! -f release.json ] || [ -e .git ] || [ "$home" = "$HOME" ]; then echo "This isn't Jarvis's folder, so nothing has been removed."; exit 1; fi
  if lsof -a -c python -c Python -d cwd -Fn 2>/dev/null | grep -qx "n$home"; then echo "Jarvis is open. Say goodbye to him and close his window, then open this again."; exit 1; fi
  ask() {  # question, the button that does it, the other one. JARVIS_REMOVE answers for the tests
    if [ -n "${JARVIS_REMOVE:-}" ]; then [[ " $JARVIS_REMOVE " == *" $4 "* ]] && echo "$2" || echo "$3"; return; fi
    osascript -e 'on run a' -e 'button returned of (display dialog (item 1 of a) buttons {"Cancel", item 3 of a, item 2 of a} default button 3 cancel button 1 with title "Remove Jarvis")' -e 'end run' "$1" "$2" "$3" 2>/dev/null || echo Cancel
  }
  what=()
  if ! there="$(.venv/bin/python -m jarvis.removal --look 2>/dev/null)"; then  # his folder was moved, or he was never fully installed
    for mine in vaults workspace notes.md contacts.md pipelines.json settings.yaml; do
      if [ -e "$mine" ]; then
        echo "I can't tell what in here is yours, so nothing has been removed. Copy what you want to keep from $home, and delete the folder yourself."
        exit 1
      fi
    done
  fi
  if grep -q '^theirs ' <<<"$there"; then
    case "$(ask "Keep your vaults, notes and routines? They move to a folder called From Jarvis in your Documents, with anything he made for you." "Keep them" "Delete them" keep)" in
      "Keep them") what+=(--keep);;
      Cancel) echo "Nothing has been removed."; exit 0;;
    esac
  fi
  if grep -q '^tool ' <<<"$there"; then
    case "$(ask "His setup installed Codex or Claude Code, which he reaches ChatGPT and Claude through. Remove those too, with their sign-ins? Leave them if you use them yourself." "Leave them" "Remove them" leave)" in
      "Remove them") what+=(--tools);;
      Cancel) echo "Nothing has been removed."; exit 0;;
    esac
  fi
  if [ "$(ask "Remove Jarvis from this Mac?" "Remove him" "Not now" remove)" != "Remove him" ]; then echo "Nothing has been removed."; exit 0; fi
  if ! .venv/bin/python -m jarvis.removal ${what[@]+"${what[@]}"}; then
    if [[ " ${what[*]-} " == *" --keep "* ]] || grep -q '^theirs ' <<<"$there"; then
      echo "Your notes couldn't be moved, so nothing has been removed. Copy what you want to keep from $home, and delete the folder yourself."
      exit 1
    fi
  fi
  rm -rf "$HOME/Applications/Jarvis.app"
  cd "$HOME" && rm -rf "$home"
  echo "Jarvis is gone. Terminal keeps the permissions you gave it. System Settings, Privacy & Security is where to take them back."
  exit 0
}
main "$@"
