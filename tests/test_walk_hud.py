"""Exercise the demo entry points and the actual panel renderer, without a browser or a connection."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test_walk import ready

STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")

RENDER = """
const vm = require('vm'), fs = require('fs'), input = JSON.parse(fs.readFileSync(0, 'utf8'));
const sandbox = {
  URLSearchParams, location: {search: '?demo=' + input.scene}, core: {host: 'jarvis'}, hud: {stage: {colour: 'gold'}},
  tick() {}, setMuted() {}, gotWeather() {}, setMic(m) { sandbox.mic = m; },
  handle(e) { if (e.event === 'stage') sandbox.hud.stage = e; }
};
vm.createContext(sandbox);
for (const file of ['markdown','walk','panels','demo'])
  vm.runInContext(fs.readFileSync(file+'.js', 'utf8'), sandbox, {filename:file+'.js'});
(async () => {
  if (input.scene) await vm.runInContext('runDemo()', sandbox);
  else sandbox.hud.stage.card = input.card;
  const p = vm.runInContext('PANEL.card(hud.stage)', sandbox);
  console.log(JSON.stringify({p, form:sandbox.hud.stage.form, mic:sandbox.mic, up:sandbox.core.up}));
})();
"""


def render(**kw):
    return json.loads(subprocess.run(["node", "-e", RENDER], cwd=STATIC, check=True, capture_output=True,
                                     input=json.dumps(kw), text=True, encoding="utf-8", timeout=15).stdout)


@pytest.mark.parametrize("scene", ["walk", "walk-timer", "walk-standing"])
def test_walk_demos(scene):
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "walk.css" in index and index.index("walk.js") < index.index("panels.js")
    r = render(scene=scene)
    html = r["p"]["html"]
    assert r["mic"] == {"mode": "open", "why": "walk"}
    assert r["form"] == ("figure" if scene == "walk-standing" else "sphere")
    if scene == "walk-standing":
        assert r["up"] == 1
    assert "Orchard cloud cakes" in r["p"]["title"]
    assert html.index("Before") < html.index("instruction") < html.index("Next")
    assert " of 6" in html and 'href="https://example.com/orchard-cloud-cakes"' in html
    assert ('data-due="' in html) == (scene == "walk-timer")
    assert "The Copper Apron (example.com)" in html and "data-say" not in html


def test_unavailable_timers_show_the_wait_without_an_offer():
    w = ready()
    w.reminders = None
    w.handle("ready")
    assert "start the timer" not in w.handle("next")
    html = render(card=w._card())["p"]["html"]
    assert "Timers unavailable" in html and "2 minutes" in html and "start the timer" not in html


def test_real_card_and_untrusted_fields():
    w = ready()
    intro = render(card=w._card())["p"]["html"]
    assert "ready" in intro and "25 g butter" in intro
    w.handle("ready")
    w.handle("next")
    w.handle("start the timer")
    w.handle("next")
    card = w._card()
    html = render(card=card)["p"]["html"]
    assert html.index("hot handle") < html.index("Pour the batter")
    assert "butter" in html and "data-due" in html and "4 minutes" in html
    assert "Whisk" not in html
    card.update(say="<script>bad()</script>", photo={"what": "Whisk", "jpeg": 'x" onerror="bad()', "site": "", "by": ""},
                sources=[{"title": "Bad", "url": "javascript:bad()"}, {"title": "<input>", "url": "https://example.com/"}])
    html = render(card=card)["p"]["html"]
    assert "javascript:" not in html and "<script>" not in html and "onerror" not in html and "&lt;input&gt;" in html
