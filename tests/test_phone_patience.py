"""The phone's page doesn't wait for ever on a connection that has died without a word (patience() in phone.js)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from jarvis.phone import NEAR

PAGE = (Path(__file__).parent.parent / "jarvis/hud/static/phone/phone.js").read_text(encoding="utf-8")
WAITS = re.search(r"^function patience\(ms\) \{\n.*?^\}\n", PAGE, re.S | re.M)[0]


def node(script):
    if not shutil.which("node"):
        pytest.skip("needs Node")
    done = subprocess.run(["node", "-e", WAITS + script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert not done.returncode, done.stderr
    return json.loads(done.stdout)


def test_it_gives_up_when_nothing_comes_and_not_while_something_does():
    assert node("""
const nap = (ms) => new Promise((go) => setTimeout(go, ms));
(async () => {
  const silent = patience(200), alive = patience(600), over = patience(200);
  over.over();
  for (let i = 0; i < 6; i++) { await nap(200); alive.heard(); }
  console.log(JSON.stringify([silent, alive, over].map((it) => it.signal.aborted))); alive.over();
})();""") == [True, False, False]


def test_a_phone_that_was_asleep_first_reads_what_came_meanwhile():
    assert node("""
const it = patience(50), until = Date.now() + 2500;
while (Date.now() < until);  // nothing runs meanwhile, as on a locked phone
setTimeout(() => { console.log(JSON.stringify(it.signal.aborted)); it.over(); }, 300);""") is False


@pytest.mark.parametrize("path", ["/api/say", "/api/state?after=", "/api/near?n="])
def test_whatever_he_is_waited_for_with_has_an_end(path):
    asked = next(row for row in PAGE.splitlines() if "await call(" in row and path in row)
    assert "signal:" in asked


def test_an_open_page_waits_longer_than_he_takes_to_answer():
    near, silent = (float(re.search(rf"\b{name} = ([\de]+)", PAGE)[1]) / 1000 for name in ("NEAR", "SILENT"))
    assert near > NEAR + 5 and silent > 3 * 5  # turn() gives a sign of life every 5 seconds
