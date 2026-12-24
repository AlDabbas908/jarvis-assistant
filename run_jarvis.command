#!/bin/bash
# Starts Jarvis on a Mac. On Windows it is run_jarvis.bat.
cd "$(dirname "$0")" || exit 1
printf '\033]0;Jarvis at work\007'
export PATH="$PWD/workspace/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ ! -x .venv/bin/python ]; then echo "Jarvis isn't set up yet. Open install_mac.command first."; exit 1; fi
.venv/bin/python -m jarvis "$@"
code=$?
# The window closes with him, unless he stopped because of an error: then it stays, so it can be read.
if [ "$code" = 0 ] && [ "$TERM_PROGRAM" = Apple_Terminal ]; then
  nohup osascript -e 'delay 1' -e "tell application \"Terminal\" to close (every window whose (count of tabs) is 1 and tty of tab 1 is \"$(tty)\") saving no" >/dev/null 2>&1 &
fi
exit "$code"
