"""The only player we touch is on the stand-in page, in a temporary headless browser."""
import base64

import pytest
from test_messages import CHROME, browser, site  # noqa: F401
from test_voice_audio import Whisper, opus

from jarvis.own_chrome import ChromeError
from jarvis.voice_audio import listen


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_local_bytes_only_from_the_right_bubbles(tmp_path, site):  # noqa: F811
    data = opus()
    w = browser(tmp_path, site[0] + "/voices#" + base64.b64encode(data).decode())
    omar, group = w.unread()
    assert omar["voice"] and omar["seconds"] == 40 and group["seconds"] == 72 and group["who"] == "Zaid"
    got = w.voices(omar, lambda notes: (notes, True))
    assert [(m["id"], m["seconds"], m["at"]) for m, _ in got] == [("a", 1, "5:41 PM, 12/22/2026"), ("b", 1, "5:41 PM")]
    assert got[1][0]["who"] == "Omar"
    assert [b for _, b in got] == [data, data]
    assert listen(Whisper("At six."), got[-1][1]) == ("At six.", False, 1)
    with w._page() as page:
        assert page.eval("[played, fetched, !!document.querySelector('#main')]") == [0, 0, False]
    assert not site[1]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_fetch_is_separate_and_consent_belongs_to_one_id(tmp_path, site):  # noqa: F811
    data = opus()
    w = browser(tmp_path, site[0] + "/voices#" + base64.b64encode(data).decode())
    _, group = w.unread()
    pick = lambda notes: (notes[-2:], True)
    with pytest.raises(ChromeError, match="changed"):
        w.voices({**group, "unread": 0}, pick)
    got = w.voices(group, pick, allowed=("a",))
    assert [(m["who"], b) for m, b in got] == [("Zaid", "ask"), ("Omar", None)]
    with w._page() as page:
        assert page.eval("[played, fetched]") == [0, 0]
    got = w.voices({**group, "unread": 0}, pick, allowed=("c",))
    assert [b for _, b in got] == [data, None]
    with w._page() as page:
        assert page.eval("[played, fetched, !!document.querySelector('#main')]") == [0, 1, False]
    assert not site[1]
