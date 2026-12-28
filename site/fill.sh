#!/bin/sh
# Build the five examples from the same HUD as the app, then copy the shared artwork and fonts.
# To preview locally with Node and Python: sh site/fill.sh, then python -m http.server -b 127.0.0.1 -d site
set -eu
cd "$(dirname "$0")/.." || exit 1
node site/screens.cjs
cp jarvis/hud/static/holo.js jarvis/hud/static/saira.woff2 jarvis/hud/static/saira-LICENSE.txt jarvis/newsprint/masthead.woff2 jarvis/newsprint/newsreader.woff2 jarvis/newsprint/LICENSE-fonts.txt site/
