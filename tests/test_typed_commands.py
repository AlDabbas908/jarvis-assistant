"""Typed requests on the HUD obey the same commands as spoken ones."""
import queue
import threading
import time

import pytest

from jarvis.commands import classify
from jarvis import main as jmain
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import EventBus

from test_actions import runner
from test_convlog import Ask, Speaker

CFG = load_config()


class CountingAsk(Ask):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def __call__(self, prompt, **kw):
        self.calls += 1
        return super().__call__(prompt, **kw)


class FakeHud:
    def __init__(self):
        self.requests: queue.Queue[str] = queue.Queue()
        self.bus = EventBus()


class TalkingSpeaker(Speaker):
    """Says things slowly, and can be cut off like the real voice."""
    def __init__(self):
        super().__init__()
        self.speaking = threading.Event()
        self.cut = threading.Event()
        self.interrupted = 0

    def say(self, text):
        self.said.append(text)
        self.speaking.set()
        self.cut.wait(0.5 if text.startswith("long") else 0)
        self.speaking.clear()

    def interrupt(self):
        self.interrupted += 1
        self.cut.set()

    def resume(self):
        self.cut.clear()


@pytest.fixture(autouse=True)
def clear_flags():
    jmain._shutdown.clear(); jmain._end_conversation.clear()
    yield
    jmain._shutdown.clear(); jmain._end_conversation.clear()


@pytest.mark.parametrize("typed,command", [("goodbye", "quit"), ("Shut down", "quit"), ("that's all", "end"),
                                           ("stop", "stop"), ("never mind", "stop")])
def test_typed_commands_never_reach_a_model(typed, command):
    ask = CountingAsk()
    brain, sp, bus = Brain(CFG, ask=ask, actions=None), Speaker(), EventBus()
    assert jmain.handle_command(classify(typed), typed, brain, sp, bus, source="typed")
    assert ask.calls == 0
    if command == "quit":
        assert bus.state == "offline" and sp.said
    if command == "end":
        assert jmain._end_conversation.is_set() and sp.said


def test_ordinary_text_is_not_a_command():
    brain = Brain(CFG, ask=CountingAsk(), actions=None)
    assert not jmain.handle_command(classify("how do I say goodbye in French"), "x", brain, Speaker())


def test_typed_cancel_drops_a_waiting_question():
    brain, sp = Brain(CFG, ask=CountingAsk(), actions=runner()), Speaker()
    brain.instant("close spotify")
    assert brain.actions.awaiting()
    assert jmain.handle_command("stop", "cancel", brain, sp, source="typed")
    assert not brain.actions.awaiting() and "cancelled" in sp.said[-1].lower()


def test_hud_goodbye_shuts_down_and_stop_cuts_speech(monkeypatch):
    stopped = []
    monkeypatch.setattr(jmain, "_stop_main", lambda log=None: stopped.append(True))
    hud, sp = FakeHud(), TalkingSpeaker()
    brain = Brain(CFG, ask=CountingAsk(), actions=None)
    t = threading.Thread(target=jmain._serve_typed_requests, args=(hud, brain, sp), daemon=True)
    t.start()
    # "stop" typed while Jarvis is in the middle of a long answer cuts it off at once.
    talker = threading.Thread(target=sp.say, args=("long answer",))
    talker.start()
    time.sleep(0.05)
    hud.requests.put("stop")
    talker.join(0.3)
    assert not talker.is_alive() and sp.interrupted == 1
    hud.requests.put("Goodbye Jarvis")
    t.join(2)
    assert stopped and not t.is_alive() and hud.bus.state == "offline"
    assert brain.ask.calls == 0


def test_typed_text_mode_goodbye_quits(monkeypatch):
    typed = iter(["that's all", "goodbye", "never reached"])
    monkeypatch.setattr("builtins.input", lambda *_: next(typed))
    ask = CountingAsk()
    brain, sp = Brain(CFG, ask=ask, actions=None), Speaker()
    jmain.run_text(brain, sp)
    assert ask.calls == 0 and len(sp.said) == 2


def test_forced_exit_still_ends_the_log(tmp_path, monkeypatch):
    import _thread
    import os
    from jarvis.convlog import ConversationLog
    from test_convlog import lines

    exited = threading.Event()
    monkeypatch.setattr(_thread, "interrupt_main", lambda *a: None)
    monkeypatch.setattr(os, "_exit", lambda code: exited.set())
    jmain._stop_main(ConversationLog(tmp_path), grace=0.01)
    assert exited.wait(2)
    assert lines(tmp_path)[-1]["event"] == "session_end"


@pytest.mark.parametrize("crashed, code", [(False, 0), (True, 1)])
def test_a_download_that_hangs_doesnt_keep_him_open(crashed, code):
    """Python waits for threads like those of a download: he went on for minutes after "shut down", and even spoke."""
    import subprocess
    import sys

    done = subprocess.run([sys.executable, "-c", f"""
import threading, time
from jarvis import main, supervisor, updates
supervisor.kept, updates.mark = True, lambda what: print("marked", what, flush=True)
main.own_chrome.let_go = lambda: None
threading.Thread(target=time.sleep, args=(60,)).start()
try:
    if {crashed}:
        raise RuntimeError("the reason")
finally:
    main._gone_in(0.5)
"""], capture_output=True, text=True, timeout=30)
    assert done.returncode == code and ("marked left" in done.stdout) is not crashed and ("the reason" in done.stderr) is crashed


def test_nothing_is_said_once_he_has_been_shut_down(monkeypatch):
    brain, sp = Brain(CFG, ask=CountingAsk(), actions=None), Speaker()
    monkeypatch.setattr(jmain, "_shutdown", threading.Event())
    tell = jmain.announcer(brain, sp)
    tell("Your tea is ready.")
    jmain._shutdown.set()
    tell("The Jarvis project has answered.")
    assert len(sp.said) == 1
