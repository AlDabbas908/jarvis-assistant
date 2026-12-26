"""Arrange the supplied notes for a small band. The stereo mix contains only synthesised instruments."""
from __future__ import annotations

import math
import wave
from functools import lru_cache

import numpy as np

from .hum_melody import SCALES
from .reel_music import RATE, STYLES, _Tape, _bright, _note, _time

PARTS = ("piano", "bass", "drums", "strings", "guitar")
STYLES_USED = {"calm": "calm", "lofi": "calm", "rock": "heavy", "dance": "fast"}


def arrangement(score):
    return {"bpm": score["bpm"], "mode": score["mode"], "shift": 0, "style": "calm", "length": 1,
            "parts": {p: float(p in ("piano", "bass", "drums")) for p in PARTS}, "volume": 1.0}


def _chord(bar, notes, scale, root):
    """Score diatonic triads by the time their notes sound, including notes held across a bar."""
    best, chosen = -math.inf, None
    for degree in range(7):
        chord = [(root+scale[i%7])%12 for i in (degree, degree+2, degree+4)]
        fit = .01 * (degree == 0)
        for start, length, midi, velocity in notes:
            overlap = max(0, min(start+length, bar+4) - max(start, bar))
            distances = [min((midi-p)%12, (p-midi)%12) for p in chord]
            fit += overlap * velocity * (2*(0 in distances) - .3*(1 in distances))
        if fit > best:
            best, chosen = fit, chord
    return chosen


def render(score, settings):
    beat = 60 / settings["bpm"]
    root = score["root"] + settings["shift"]
    scale, original = SCALES[settings["mode"]], SCALES[score["mode"]]
    notes = []
    # A low voice would sit among the chords and a whistle far above them, so the tune goes to the octave around A4.
    octave = 12 * round((69 - float(np.median([n[2] for n in score["notes"]]))) / 12)
    for start, length, midi, velocity in score["notes"]:
        pc = (midi-score["root"]) % 12
        midi += octave
        midi += settings["shift"]
        if pc in original:
            midi += scale[original.index(pc)] - pc
        notes.append((start, length, midi, velocity))
    bars = max(1, math.ceil((notes[-1][0]+notes[-1][1])/4))
    span = bars*4
    body = max(1, min(round(span*settings["length"]), int(150/beat)))
    tape = _Tape((2+body+2)*beat+1)
    parts, style = settings["parts"], settings["style"]
    rhythm = STYLES[STYLES_USED[style]]
    rng = np.random.default_rng(42)
    t = _time(.29)
    kick = np.sin(2*np.pi*(47*t+3.8*(1-np.exp(-34*t))))*np.exp(-13*t)
    t = _time(.18)
    snare = (_bright(rng.standard_normal(len(t))) + .25*np.sin(2*np.pi*177*t))*np.exp(-24*t)
    t = _time(.07)
    hat = _bright(rng.standard_normal(len(t)), 2)*np.exp(-70*t)
    timbres = {"piano": ((1,.43,.17,.09), 2.7, .006), "bass": ((1,.24,.06), 2, .008),
               "guitar": ((1,.35,.10,.27,.08), 5, .003), "strings": ((1,.42,.29,.14,.1), .45, .14)}

    @lru_cache(maxsize=96)
    def tone(part, midi, seconds):
        overtones, decay, attack = timbres[part]
        return _note(440*2**((midi-69)/12), seconds, overtones, decay, attack)

    def put(part, midi, at, length, gain, pan):
        if parts[part]:
            sample = tone(part, midi, round(length*beat+.07, 3))
            tape.put(sample, at*beat, gain*parts[part], pan)

    chords = [_chord(i, notes, scale, root) for i in range(0, span, 4)]
    def harmony(chord, at, length, strength):
        # Bass has the root. Keep the inner voices close together and below the lead.
        bottom = 48 + chord[0]
        for i, pc in enumerate(chord):
            midi = bottom + (pc-bottom)%12
            put("piano", midi, at+i*.018, length-.05, strength, -.27)
            put("strings", midi, at, length, strength*.68, .38)
        put("bass", 36+chord[0], at, min(length, 1.7), strength*2.2, 0)
    harmony(chords[0], 0, 1.85, .105)
    for bar in range(0, body, 4):
        chord = chords[(bar//4)%bars]
        length = min(4, body-bar)
        at = 2+bar
        harmony(chord, at, min(length, 2), .13)
        if length > 2:
            harmony(chord, at+2, length-2, .10)
        for i in range(length*4):
            when = at + i/4 + (rhythm.swing if i%4 == 2 else 0)
            if i % 2 == 0:
                put("guitar", 60+chord[(i//2)%3], when, .43, .17, .45)
            if parts["drums"]:
                for hits, sample, gain, pan in ((rhythm.kick, kick, .58, 0), (rhythm.clap, snare, .29, -.12), (rhythm.hat, hat, .12, .28)):
                    if hits[i] == "x":
                        tape.put(sample, when*beat, gain*parts["drums"]*rhythm.drums*rng.uniform(.84, 1), pan)
    for offset in range(0, body, span):
        for start, length, midi, velocity in notes:
            at = offset+start
            if at < body:
                put("piano", midi, at+2, min(body-at, length)*.94, .52*velocity, .08)
    harmony([(root+scale[i])%12 for i in (0, 2, 4)], body+2, 1.85, .19)
    # Two early reflections give a little room without a second full-length tape.
    for side, delay in enumerate((.033, .049)):
        n = int(RATE*delay)
        tape.sound[n:, side] += .13*tape.sound[:-n, 1-side]
    # Fixed headroom keeps a quieter solo instrument quieter as well.
    mixed = tape.sound
    mixed *= 1.45
    np.tanh(mixed, out=mixed)
    mixed *= .92
    if style == "lofi":
        for lag in (1, 2, 4, 8):
            mixed[lag:] = .5*(mixed[lag:] + mixed[:-lag])
    mixed *= settings["volume"]
    return mixed


def write_wav(path, score, settings):
    sound = render(score, settings)
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for start in range(0, len(sound), RATE):
            f.writeframesraw((sound[start:start+RATE]*32767).astype("<i2").tobytes())
