"""An invented Opus recording. Neither a microphone nor a real Whisper is needed."""
import io
from types import SimpleNamespace

import av
import numpy as np
import pytest

from jarvis import voice_audio as audio
from jarvis.arabic_ears import ArabicEars


def opus(seconds=1, frequency=330):
    file = io.BytesIO()
    with av.open(file, "w", format="ogg") as out:
        stream = out.add_stream("libopus", rate=48000)
        stream.codec_context.layout = "mono"
        for i in range(0, int(seconds * 48000), 960):
            samples = (5000 * np.sin(2 * np.pi * frequency * np.arange(i, i + 960) / 48000)).astype(np.int16)
            frame = av.AudioFrame.from_ndarray(samples[None, :], format="s16", layout="mono")
            frame.sample_rate = 48000
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return file.getvalue()


class Whisper:
    def __init__(self, *words, score=-0.1):
        self.words, self.score, self.heard = iter(words), score, []
        self.model = self

    def transcribe(self, wave, **settings):
        assert wave.ndim == 1 and wave.dtype == np.float32 and len(wave) <= 15 * 16000
        assert "max_new_tokens" not in settings and settings["beam_size"] > 1 and not settings["condition_on_previous_text"]
        self.heard.append(len(wave))
        return iter([SimpleNamespace(text=next(self.words), avg_logprob=self.score, no_speech_prob=0.0)]), None


def test_an_ogg_entirely_in_memory():
    ears = Whisper("Meet at six.")
    assert audio.listen(ears, opus()) == ("Meet at six.", False, 1)
    assert ears.heard == [16000]


def test_all_the_pieces_cut_in_a_pause_and_mixed_language(tmp_path, monkeypatch):
    wave = np.ones(24 * 16000, np.float32)
    wave[12 * 16000:13 * 16000] = 0
    monkeypatch.setattr(audio, "decode", lambda _: wave)
    ears = Whisper("First.", "Wrong language.")
    ears.arabic = ArabicEars(tmp_path)
    ears.arabic._model = lambda wave: "الساعة ستة at the mall"
    chance = iter([{"ar": 0}, {"ar": 0.6}])
    ears._chances = lambda _: next(chance)
    assert audio.listen(ears, b"") == ("First. الساعة ستة at the mall", False, 24)
    assert 12 * 16000 < ears.heard[0] < 13 * 16000 and sum(ears.heard) == len(wave)
    assert not ears.arabic.lately()


def test_no_words_poor_hearing_and_a_length_limit(monkeypatch):
    for data in (b"not audio", b"OggS OpusHead", opus(frequency=0)):
        with pytest.raises(audio.Unheard):
            audio.listen(Whisper(""), data)
    assert audio.listen(Whisper("Perhaps", score=-0.95), opus())[1]
    monkeypatch.setattr(audio, "MAX_SECONDS", 1)
    with pytest.raises(audio.TooLong):
        audio.listen(Whisper(), opus(2))
