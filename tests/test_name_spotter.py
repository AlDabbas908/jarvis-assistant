"""What hears "Hey Nova" (name_spotter.py), with the model itself left out. tests/live_names.py tries the real one."""
import struct
import types

import numpy as np

from jarvis.name_spotter import BLANK, UNKNOWN, Spotter, _Path, features, pieces, read_pieces
from jarvis.voice_in import WakeWord


def model_file(rows) -> bytes:
    out = b""
    for text, score in rows:
        t = text.encode()
        inside = b"\x0a" + bytes([len(t)]) + t + b"\x15" + struct.pack("<f", score)
        out += b"\x0a" + bytes([len(inside)]) + inside
    return out + b"\x12\x02\x08\x01"  # and how it was trained


ROWS = [("<blk>", 0), ("<sos/eos>", 0), ("<unk>", 0), ("▁NO", -6.3), ("▁", -3.5), ("N", -5), ("O", -5), ("V", -6), ("A", -4.7), ("▁HE", -6), ("Y", -5)]


def test_a_word_is_cut_up_the_likeliest_way():
    known = read_pieces(model_file(ROWS))
    assert known["▁NO"][0] == 3 and abs(known["▁NO"][1] + 6.3) < 1e-5
    assert pieces("Hey Nova!", known) == [9, 10, 3, 7, 8] and pieces("Nova", known) == [3, 7, 8]
    assert pieces("zebra", known) == [UNKNOWN]


def test_features_have_a_row_for_every_hundredth_of_a_second():
    assert features(np.zeros(16000, np.float32)).shape == (98, 80)


def spotter(name=(3, 7, 8), threshold=0.3):
    """One whose model says, with certainty, whatever number it is handed."""
    s = Spotter.__new__(Spotter)
    s.names, s.threshold, s._states, s._after = [tuple(name)], threshold, [], {}
    s._decoder = types.SimpleNamespace(run=lambda _, x: [np.zeros((1, 4), np.float32)])

    def joined(_, x):
        out = np.zeros((len(x["encoder_out"]), 11), np.float32)
        out[:, int(x["encoder_out"][0][0])] = x["encoder_out"][0][1]
        return [out]
    s._joiner = types.SimpleNamespace(run=joined)
    s.reset()
    return s


def said(s, tokens, sure=9.0):
    return [s._hear(np.array([t, sure], np.float32)) for t in tokens]


def test_it_hears_the_name_once_it_has_been_said():
    assert said(spotter(), [BLANK, 3, BLANK, 7, 8, BLANK]) == [False] * 5 + [True]
    assert not any(said(spotter(), [BLANK, 3, 7, 5, BLANK, 8, BLANK]))  # something else that begins like it
    assert not any(said(spotter(threshold=0.9), [3, 7, 8, BLANK], sure=2.0))  # not sure enough


def test_the_wake_word_uses_it_for_any_other_name(monkeypatch, tmp_path):
    class Fake:
        def __init__(self, phrases, folder):
            made.append((phrases, folder))

        def twin(self):
            return Fake("twin", None)

        def reset(self):
            pass

        def predict(self, frame):
            return {"name": 1.0}
    made = []
    monkeypatch.setattr("jarvis.name_spotter.Spotter", Fake)
    wake = WakeWord(0.5, "Nova", tmp_path)
    assert made == [(["hey Nova"], tmp_path)] and wake.heard(np.zeros(1280, np.int16)) and wake.call_frames > WakeWord.call_frames
    assert wake.twin().model is not wake.model


def test_a_path_starts_empty():
    assert _Path().sure == () and _Path().quiet == 0
