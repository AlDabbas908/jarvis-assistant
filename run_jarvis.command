#!/bin/bash
# Starts Jarvis on a Mac. On Windows it is run_jarvis.bat.
cd "$(dirname "$0")" || exit 1
printf '\033]0;Jarvis at work\007'
export PATH="$PWD/workspace/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ ! -x .venv/bin/python ]; then echo "Jarvis isn't set up yet. Open install_mac.command first."; exit 1; fi
# The number of the window this runs in. Its tty isn't enough to know it by: one that was left open after an error may have had the same.
in_terminal() { osascript -e 'tell application "Terminal"' "${@/#/-e}" -e 'end tell' 2>/dev/null; }
window=
if [ "$TERM_PROGRAM" = Apple_Terminal ]; then
  window="$(in_terminal 'repeat with w in windows' 'try' "if (count of tabs of w) is 1 and tty of tab 1 of w is \"$(tty)\" and busy of tab 1 of w then return id of w" 'end try' 'end repeat')"
fi
# Started by his icon, it is put out of sight once he is up (jarvis/mac/terminal.py).
if [ $# = 0 ]; then export JARVIS_TERMINAL="$window"; fi
.venv/bin/python -m jarvis "$@"
code=$?
# It closes with him, unless he stopped because of an error: then it stays, or comes back, so it can be read.
if [ -n "$window" ]; then
  if [ "$code" = 0 ]; then
    (trap '' HUP; sleep 1; in_terminal "if (count of tabs of window id $window) is 1 then close window id $window saving no") >/dev/null 2>&1 &
  elif [ $# = 0 ]; then
    in_terminal "set visible of window id $window to true" activate >/dev/null
  fi
fi
exit "$code"
