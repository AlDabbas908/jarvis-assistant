"""Listening to a WhatsApp recording in memory with the speech models the microphone already uses."""
from __future__ import annotations

import io
from fractions import Fraction

import numpy as np

from .arabic_ears import RATE, is_arabic, pieces
from .voice_in import _CIRCLES, _unsure, not_noise

MAX_SECONDS = 600
CHUNK = 15  # short turns with Whisper, so the microphone can have it between them


class TooLong(Exception):
    pass


class Unheard(Exception):
    pass


def encode(samples: np.ndarray) -> bytes:
    """16 kHz, signed mono microphone samples. Keep the actual attachment for playback."""
    import av

    data = io.BytesIO()
    with av.open(data, "w", format="ogg") as out:
        stream = out.add_stream("libopus", rate=RATE)
        stream.codec_context.layout = "mono"
        stream.codec_context.bit_rate = 32000
        frame = av.AudioFrame.from_ndarray(samples[None, :], format="s16", layout="mono")
        frame.sample_rate = RATE
        frame.pts, frame.time_base = 0, Fraction(1, RATE)  # let Ogg trim the encoder delay even on very short takes
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return data.getvalue()


def decode(data: bytes) -> np.ndarray:
    """Only an Ogg in memory, never a name or a URL. Count samples even if there is no duration in the file."""
    import av

    if not data.startswith(b"OggS") or b"OpusHead" not in data[:512]:
        raise Unheard
    frames, n = [], 0
    try:
        with av.open(io.BytesIO(data), format="ogg") as sound:
            if len(sound.streams.audio) != 1 or sound.streams.audio[0].codec_context.name not in ("opus", "libopus"):
                raise Unheard
            mono = av.AudioResampler(format="flt", layout="mono", rate=RATE)
            for frame in sound.decode(audio=0):
                for out in mono.resample(frame):
                    n += out.samples
                    if n > MAX_SECONDS * RATE:
                        raise TooLong
                    frames.append(out.to_ndarray().ravel())
            frames.extend(out.to_ndarray().ravel() for out in mono.resample(None))
    except (av.error.FFmpegError, ValueError, OSError, EOFError):
        raise Unheard from None
    if not frames:
        raise Unheard
    audio = np.concatenate(frames)
    if len(audio) > MAX_SECONDS * RATE:
        raise TooLong
    return audio


def _piece(ears, audio: np.ndarray) -> tuple[str, bool]:
    """No command hotwords or previous sentences. Listen for a change of language even within one message."""
    segments, _ = ears.model.transcribe(audio, beam_size=5, temperature=(0.0, 0.2), condition_on_previous_text=False, vad_filter=False)
    segments = list(segments)
    words = [s for s in segments if not _unsure(s)]
    text = not_noise(" ".join(s.text.strip() for s in words).strip())
    sure = min((s.avg_logprob for s in words), default=-9.0)
    poor = len(words) < len(segments) or sure < -0.7 or bool(_CIRCLES.search(text))
    arabic = getattr(ears, "arabic", None)
    if arabic and arabic.ready:
        try:
            chances = ears._chances(audio)
            if is_arabic(text) or arabic.likely(chances) or arabic.wanted(text, sure, lambda: chances):
                other = arabic.transcribe(audio, chances)
                if other:
                    # Whisper's English score says little about the other model's answer.
                    return other, bool(_CIRCLES.search(other)) or (chances is not None and not arabic.likely(chances) and poor)
        except Exception:
            poor = True
    return text, poor


def listen(ears, data: bytes) -> tuple[str, bool, int]:
    """The words, whether to warn about the hearing, and how long it was. Called off the voice loop."""
    return listen_to(ears, decode(data))


def listen_to(ears, audio: np.ndarray) -> tuple[str, bool, int]:
    """The same speech models for a voice message or a shared memo, never the command recogniser."""
    lines, poor = [], False
    for piece in pieces(audio, CHUNK):
        if not piece.any():  # no words for Whisper to invent in digital silence
            continue
        text, doubtful = _piece(ears, piece)
        if text:
            lines.append(text)
        poor |= doubtful or not text
    if not lines:
        raise Unheard
    return " ".join(lines), poor, max(1, round(len(audio) / RATE))
