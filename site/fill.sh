#!/bin/sh
# Puts what the website borrows from Jarvis himself beside it: how he is drawn, and his fonts. site.yml runs this.
# To see the page on your own computer: sh site/fill.sh, then python -m http.server -d site
cd "$(dirname "$0")/.." || exit 1
cp jarvis/hud/static/holo.js jarvis/hud/static/saira.woff2 jarvis/hud/static/saira-LICENSE.txt jarvis/newsprint/masthead.woff2 jarvis/newsprint/newsreader.woff2 jarvis/newsprint/LICENSE-fonts.txt site/
