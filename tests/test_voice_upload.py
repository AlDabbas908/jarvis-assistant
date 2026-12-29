"""Only a loopback page, an isolated browser profile and made-up Ogg audio."""
import pytest
from test_messages import CHROME, browser, site  # noqa: F401
from test_voice_audio import opus

from jarvis import whatsapp
from jarvis.own_chrome import ChromeError
from jarvis.whatsapp_audio import tick
from jarvis.whatsapp_files import send_recording


@pytest.mark.parametrize("wrong", [
    {"id": "old", "own": True, "matches": True, "status": "sent"},
    {"id": "other", "own": True, "matches": False, "status": "read"},
    {"id": "in", "own": False, "matches": True, "status": "delivered"},
])
def test_no_tick_from_an_old_or_incoming_message_or_a_text(wrong):
    assert not tick([{"id": "old"}], [{"id": "old"}, wrong])


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page", ["usual", "moved", "unrelated", "number"])
def test_a_recording_on_the_stand_in_page(tmp_path, site, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(whatsapp, "FILE_GONE_SECONDS", 2)
    w = browser(tmp_path, site[0] + "/" + page)
    person = dict(whatsapp="Mum", phone="962795550177" if page == "number" else "")
    data = opus()
    folder = tmp_path / "pending"
    folder.mkdir()
    if page == "moved":
        with pytest.raises(ChromeError, match="verify"):
            send_recording(w, person, folder, data)
        assert not site[1]
    else:
        assert send_recording(w, person, folder, data) == ("" if page == "unrelated" else "sent")
        [(to, what)] = site[1]
        assert to == (person["phone"] or "Mum") and what.endswith(f".ogg {len(data)}")
    assert not list(folder.iterdir())
