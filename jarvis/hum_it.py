"""“I want to hum something”, “add strings”, “undo that”, “play my hummed track”. Keep a WAV and its editable notes in the workspace."""
from __future__ import annotations

import copy
import json
import re
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import file_io, hum_audio, hum_band, hum_melody
from .given_files import find

_START = re.compile(r"(?:i (?:want|would like) to|let me|can i) hum (?:something|a (?:tune|melody|song))|turn my (?:hum|humming|hummed melody) into a (?:song|track)")
_SOURCE = re.compile(r"turn (?:my |the )?(?:hum|humming) (?:in|from) (.+?) into a (?:song|track)|turn (this|the selected) audio file into a (?:song|track)", re.I)
_PART = r"(piano|bass|drums|strings|guitar)"
_EDIT = re.compile(r"(?:(?:make it )?(?:(a lot |a little )?(slower|faster)|higher|lower|happier|sadder|longer|shorter|calm|lofi|rock|dance)|(?:at|set (?:it|the tempo) to) (\d{2,3}) (?:bpm|beats (?:a|per) minute)|"
                   rf"(?:add|remove|no|mute|only|just) (?:the )?{_PART}|(?:make )?(?:the )?{_PART} (?:louder|quieter)|(?:louder|quieter) {_PART}|"
                   r"(?:make it )?(?:louder|quieter)|undo that|start again|play it|stop|where is it|save it as .{1,64})")
_SAVED = re.compile(r"(play|edit) my hummed track (?:called|named) (.+)", re.I)
_NAME = re.compile(r"[\w][\w '-]{0,63}")
_PROMPT = "Hum it now, sir, then pause when you're done."


def _valid_name(name):
    return _NAME.fullmatch(name) and name.upper() not in {"CON", "NUL", "AUX", "PRN", *(f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10))}


def _change(settings, words):
    """Edit a copy of the settings. Notes and their beat positions stay in the source score."""
    s = copy.deepcopy(settings)
    words = words.removeprefix("make it ").removeprefix("make ").replace("the ", "")
    last = words.split()[-1]
    if last in ("slower", "faster"):
        factor = 1.45 if "a lot" in words else 1.07 if "a little" in words else 1.18
        s["bpm"] = max(45, min(220, round(s["bpm"]*(factor if last == "faster" else 1/factor))))
    elif match := re.search(r"\b(\d+)\b", words):
        bpm = int(match[1])
        if not 45 <= bpm <= 220:
            raise ValueError("Choose a tempo between 45 and 220 beats a minute, sir.")
        s["bpm"] = bpm
    elif words in hum_band.STYLES_USED:
        s["style"] = words
    elif words in ("higher", "lower"):
        s["shift"] = max(-12, min(12, s["shift"] + (2 if words == "higher" else -2)))
    elif words in ("happier", "sadder"):
        s["mode"] = "major" if words == "happier" else "minor"
    elif words in ("longer", "shorter"):
        s["length"] = max(.25, min(4, s["length"]*(2 if words == "longer" else .5)))
    elif words in ("louder", "quieter"):
        s["volume"] = max(.15, min(1.08, s["volume"]*(1.25 if words == "louder" else .8)))
    else:
        part = next(p for p in hum_band.PARTS if p in words.split())
        if words.startswith(("just ", "only ")):
            s["parts"] = {p: float(p == part) for p in hum_band.PARTS}
        elif "louder" in words or "quieter" in words:
            s["parts"][part] = min(2, max(.15, s["parts"][part])*(1.4 if "louder" in words else .7))
        else:
            s["parts"][part] = float(words.startswith("add "))
    return s


class HumTracks:
    def __init__(self, folder, enabled=True):
        self.folder, self.enabled = folder, enabled
        self.mic, self.off = None, lambda: True
        self.tell = lambda text, card=None: None
        self.resolve = lambda src: ([], None)
        self.other = lambda: False
        self.play_file = hum_audio.play_file
        self.lock = threading.RLock()
        self.worker = self.take = self.playing = None
        self.working = False
        self.generation = 0
        self.current = self.said = self.news = ""
        self.touched = -float("inf")

    def records(self):
        with self.lock:
            found = []
            for path in self.folder.glob("*/score.json"):
                if not re.fullmatch("[a-f0-9]{32}", path.parent.name) or path.parent.is_symlink() or path.is_symlink():
                    continue
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(data.get("changed"), (int, float)) and _valid_name(data["name"]) and data["wav"] in (data["name"]+".wav", data["name"]+" (2).wav"):
                        found.append((path.parent.name, data))
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue
            return sorted(found, key=lambda item: item[1]["changed"], reverse=True)

    def forget(self, ids=None):
        with self.lock:
            for key, data in self.records():
                if ids is None or key in ids:
                    if key == self.current:
                        self.stop()
                        self.current = ""
                        self.generation += 1
                    folder = self.folder/key
                    (folder/data["wav"]).unlink(missing_ok=True)
                    (folder/"score.json").unlink()
                    if not any(folder.iterdir()):
                        folder.rmdir()
            if ids is None:
                self.stop()
                self.generation += 1

    def stop(self):
        with self.lock:
            if self.playing:
                self.playing.set()
                self.playing = None
            if self.take:
                self.take.finished.set()
                self.take.ready.set()

    def prompted(self):
        if self.take:
            self.take.ready.set()

    def _play(self, path):
        self.stop()
        ended = self.playing = threading.Event()

        def run():
            try:
                self.play_file(path, ended)
            except Exception:
                if not ended.is_set():
                    self.tell("I couldn't play the track on this speaker, sir.")
            finally:
                with self.lock:
                    if self.playing is ended:
                        self.playing = None
        threading.Thread(target=run, daemon=True).start()

    def handle(self, text, last=""):
        with self.lock:
            said = self._handle(text, last)
            if said is not None:
                self.said, self.touched = said, time.monotonic()
            return said

    def _handle(self, text, last):
        if not self.enabled:
            return None
        raw = text.strip().rstrip(".?!").strip()
        words = " ".join(raw.casefold().split())
        start, source = _START.fullmatch(words), _SOURCE.fullmatch(raw)
        saved = _SAVED.fullmatch(raw)
        explicit = bool(saved and _valid_name(saved[2])) or words in ("play my hummed track", "edit my hummed track", "where is my hummed track")
        if not (start or source or explicit or _EDIT.fullmatch(words)):
            return None
        active = self.playing is not None
        if not (start or source or explicit):
            if last and last not in (self.said, self.news):
                return None
            if not active and (time.monotonic()-self.touched > 180 or not last):
                return None
            if self.other() or not active and words in ("louder", "quieter", "make it louder", "make it quieter", "stop"):
                return None
        if words == "stop":
            self.stop()
            said = "Stopped, sir."
        elif self.working:
            said = "I'm still working on that track, sir."
        elif start:
            if self.mic is None or self.off() or getattr(self.mic, "aside", None):
                return "The microphone is off or in use, sir."
            self.stop()
            self.current = ""
            self.take = hum_audio.Take(self.mic, self.off)
            self._job(take=self.take)
            said = _PROMPT
        elif source:
            files, why = self.resolve(source[1] or "this file")
            if len(files) != 1 or not files[0].is_file() or files[0].suffix.lower() not in hum_audio.FORMATS:
                return why or "Give me one local audio file with your hum, sir."
            self.stop()
            self.current = ""
            self._job(source=files[0])
            said = "I'll pick out the tune, sir."
        else:
            rows = self.records()
            if saved:
                key, data = next(((k, d) for k, d in rows if d["name"].casefold() == saved[2].casefold()), ("", None))
                if not data:
                    return "I couldn't find a hummed track by that name, sir."
                words = saved[1].lower()+" my hummed track"
            else:
                key, data = next(((k, d) for k, d in rows if k == self.current), rows[0] if explicit and rows else ("", None))
            if data is None:
                return "There's no hummed track here yet, sir." if explicit else None
            self.current = key
            path = self.folder/key/data["wav"]
            if words in ("play it", "play my hummed track"):
                self._play(path)
                said = "Playing your track, sir."
            elif words.startswith("where is"):
                said = f"It's at {path}, sir."
            elif words == "edit my hummed track":
                said = f"Ready to change {data['name']}, sir."
            elif words == "start again":
                return self.handle("I want to hum something")
            else:
                if words == "undo that":
                    if not data["undo"]:
                        return "There isn't a track change to undo, sir."
                    settings, name = data["undo"].pop()
                else:
                    name = raw[len("save it as "):].strip() if words.startswith("save it as ") else data["name"]
                    if not _valid_name(name):
                        return "Use a short track name with letters, spaces or numbers, sir."
                    try:
                        settings = data["settings"] if words.startswith("save it as ") else _change(data["settings"], words)
                    except ValueError as e:
                        return str(e)
                    data["undo"] = (data["undo"]+[[data["settings"], data["name"]]])[-12:]
                data.update(settings=settings, name=name)
                self._job(key, data)
                said = "I'll put it back, sir." if words == "undo that" else "I'll save that version, sir."
        return said

    def _save(self, key, track, generation):
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            staged = Path(tmp)/"mix.wav"
            hum_band.write_wav(staged, track["score"], track["settings"])
            with self.lock:
                if self.generation != generation:
                    return "", None  # deleted while the band was rendering
                folder = self.folder/key
                folder.mkdir(exist_ok=True)
                old = track.get("wav", "")
                name = track["name"]+".wav"
                if old.casefold() == name.casefold():
                    name = track["name"]+" (2).wav"
                # Publish a new mix before changing the score that points to it.
                # Until that last rename succeeds, the previous pair is usable.
                if (folder/name).exists():
                    raise FileExistsError(name)
                track.update(wav=name, changed=time.time())
                index = Path(tmp)/"score.json"
                index.write_text(json.dumps(track), encoding="utf-8")
                file_io.publish(staged, folder/name)
                try:
                    file_io.copy(index, folder/"score.json", replace=True)
                except OSError:
                    (folder/name).unlink()
                    raise
                self.current = key
                if self.playing:
                    self._play(folder/name)
                if old:
                    (folder/old).unlink(missing_ok=True)
                card = {"title": track["name"], "text": f"{track['settings']['bpm']} beats a minute\n{folder/name}"}
                return f"{track['name']} is ready, sir.", card

    def _job(self, key=None, data=None, take=None, source=None):
        self.working = True
        generation = self.generation

        def run():
            message, card = "", None
            try:
                if data is None:
                    audio = take.collect() if take else hum_audio.read_file(file_io.ready(source))
                    if audio is None:
                        raise ValueError("I couldn't hear a clear tune, sir.")
                    score = hum_melody.score(audio)
                    del audio
                    track = {"name": "Hummed tune", "score": score, "settings": hum_band.arrangement(score), "undo": []}
                else:
                    track = data
                message, card = self._save(key or uuid.uuid4().hex, track, generation)
            except Exception as e:
                message = str(e) if str(e) in ("I couldn't hear a clear tune, sir.", "The microphone is off or in use, sir.", "The microphone is off, sir.") else file_io.message(e, "I couldn't read or save that track, sir.")
            finally:
                with self.lock:
                    self.take, self.working = None, False
                    if generation == self.generation:
                        self.news, self.touched = message, time.monotonic()
                if message and generation == self.generation:
                    self.tell(message, card)
        self.worker = threading.Thread(target=run, name="hum-it", daemon=True)
        self.worker.start()


def make_hum_tracks(cfg, brain):
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))/"Hum tracks"
    tracks = HumTracks(folder, (cfg.raw.get("hum_it") or {}).get("enabled", True))
    tracks.resolve = lambda src: find(src, True, files=brain.files, selected=brain._picked, user="sir", now=datetime.now,
                                      kinds=hum_audio.FORMATS, again=lambda _: "ask me to use this audio file")
    def other_audio():
        if brain.aloud and brain.aloud.on or any(player and player.loud() for player in (brain.pictures, brain.replays)):
            return True
        sound = getattr(brain.actions, "sound", None)
        if sound and sound.noisy():
            return True
        return getattr(getattr(brain.actions, "pc", None), "spotify_playing", lambda: False)()
    tracks.other = other_audio
    return tracks
