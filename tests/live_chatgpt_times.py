"""Time read-only ChatGPT replies, including two through the phone's photo path.

    python tests/live_chatgpt_times.py

Uses the shipped configuration, an empty workspace and a silent phone, without opening a network listener.
No microphone, speech, phone upload, or personal notes. Only ChatGPT is live.
Times routing separately before each answer, without the overlap used during a conversation.
The sentence time is when text can go to speech synthesis. Token counts include cached input.
"""
import random
import shutil
import sys
import tempfile
from pathlib import Path
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from live_photo_times import page

from jarvis.brain import Brain
from jarvis.codex_server import CodexServer
from jarvis.config import load_config
from jarvis.hud import EventBus
from jarvis.hud.stage import Stage
from jarvis.phone import Phone, PhoneSpeaker
from jarvis.stream import SpeechStream
from jarvis.voice_out import SilentSpeaker

QUESTIONS = ("Why is the sky blue?", "What is the capital of Peru?", "Why does bread rise when it is warm?",
             "Explain the difference between a comet and an asteroid in two sentences.",
             "Think carefully. A bat and ball cost 110 cents. The bat costs 100 cents more. How much is the ball?")
PHOTOS = ("What does this say?", "Did I get this right?")


def measure(folder):
    shutil.copyfile(Path(__file__).resolve().parents[1] / "config.yaml", folder / "config.yaml")
    cfg = load_config(folder / "config.yaml")
    cfg.codex.update(workspace=str(folder), enabled=True)
    ask = CodexServer(workdir=folder)
    brain = Brain(cfg, ask=ask, claude=None, actions=None)
    brain.show_on(Stage(EventBus()))
    phone = Phone(folder / "phone.json")
    phone.photos, phone.speaker = brain.photos, PhoneSpeaker(SilentSpeaker())
    jpeg = page()
    start = monotonic()
    server = ask._get()
    if not server:
        raise RuntimeError("No app server")
    print(f"Starting Codex {monotonic() - start:.3f}s")
    rpc = server.call

    def call(method, params, **kw):
        begin = monotonic()
        try:
            return rpc(method, params, **kw)
        finally:
            print(f"  {method} {monotonic() - begin:.3f}s")
    server.call = call

    subscribe = server.subscribe

    def watching(tid):
        box = subscribe(tid)
        put = box.put

        def watch(msg):
            if msg and msg.get("method") == "thread/tokenUsage/updated":
                used = msg.get("params", {}).get("tokenUsage", {}).get("last") or {}
                print(f"  input {used.get('inputTokens')}, cached {used.get('cachedInputTokens')}, output {used.get('outputTokens')}")
            put(msg)
        box.put = watch
        return box
    server.subscribe = watching

    def answer(text, sound=None):
        stream = SpeechStream()

        def feed(piece):
            times.setdefault("first", monotonic() - start)
            stream.feed(piece)
            if stream.started.is_set():
                times.setdefault("sentence", monotonic() - start)

        if photo:
            print(f"  phone preparation {monotonic() - start:.3f}s")
        decision = brain.route(text)
        if decision.route not in ("chat", "reasoning", "writing", "photo"):
            raise RuntimeError(f"Unexpected route: {decision.route}")
        print(f"  {decision.route} chosen at {monotonic() - start:.3f}s")
        got = brain.answer(text, decision, on_text=feed)
        stream.close()
        times.setdefault("sentence", monotonic() - start)
        print(f"  {got.model} first {times.get('first', 0):.3f}s, sentence {times['sentence']:.3f}s, answer {monotonic() - start:.3f}s  {got.raw!r}")

    phone.answer = answer
    try:
        for question in QUESTIONS + PHOTOS:
            print(question)
            random.seed(42)
            brain.history.clear()
            photo = question in PHOTOS
            brain.away_speaker = phone.speaker if photo else None
            times, start = {}, monotonic()
            if photo:
                list(phone.turn(question, None, False, photos=[jpeg], page=True))
                if "sentence" not in times:
                    raise RuntimeError("The phone got no answer")
            else:
                answer(question)
            print(f"  total {monotonic() - start:.3f}s")
    finally:
        ask.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp))
