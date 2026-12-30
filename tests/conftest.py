import ctypes
import functools
import gc
import itertools
import re
import sys
import threading
import time

import pytest


def pytest_configure(config):
    # The all-features desk uses more than CPython's 512 cached patterns in one
    # conversation. Keep the compiled patterns between conversations, per worker.
    if hasattr(re, "_MAXCACHE") and re._MAXCACHE < 8192:
        patch = pytest.MonkeyPatch()
        patch.setattr(re, "_MAXCACHE", 8192)
        config.add_cleanup(patch.undo)


@pytest.fixture(scope="session", autouse=True)
def collected_tests():
    """Don't rescan thousands of long-lived pytest items on every full garbage collection.
    Each worker still collects objects made by tests, including reference cycles in a Brain."""
    if not hasattr(gc, "freeze") or gc.get_freeze_count():
        yield
        return
    gc.collect()
    gc.freeze()
    try:
        yield
    finally:
        gc.unfreeze()


@pytest.fixture(scope="session", autouse=True)
def prompt_hud_shutdown():
    """HTTPServer.shutdown waits up to half a second for the next poll by default."""
    from jarvis.hud import Server

    serve = Server.serve_forever
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Server, "serve_forever", lambda self, poll_interval=0.02: serve(self, poll_interval))
        yield


@pytest.fixture(scope="session", autouse=True)
def hands_free_is_there():
    """It is off in the public copy (tools/public/make.py), and its tests go on there all the same."""
    from jarvis import hands_free

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(hands_free, "READY", True)
        yield


def in_the_readme(heading):
    """What README.md says under that heading. In the public copy the long README is split into the pages of docs/."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    pages = "\n".join(p.read_text(encoding="utf-8") for p in [root / "README.md", *sorted((root / "docs").glob("*.md"))])
    return pages.split(f"# {heading}\n", 1)[1].split("\n#", 1)[0]


def on_a_busy_computer(test):
    """For a test that measures how fast something is: another test beside it can hold it up, so it may try three times."""
    @functools.wraps(test)
    def tried(*a, **k):
        for left in (2, 1, 0):
            try:
                return test(*a, **k)
            except AssertionError:
                if not left:
                    raise
                time.sleep(0.5)
    return tried


@pytest.fixture(autouse=True)
def no_real_vaults(monkeypatch, tmp_path_factory):
    """He finds a Vaults folder in the home folder by himself, and whoever runs the tests may have one."""
    monkeypatch.setattr("jarvis.vault_index.USUAL", tmp_path_factory.getbasetemp() / "no vaults")


@pytest.fixture(autouse=True)
def no_real_settings(monkeypatch, tmp_path_factory):
    """A setting changed in a test, by a Jarvis with the real config.yaml, isn't one for whoever runs the tests."""
    import jarvis.settings as settings

    # Exercising every switch on the settings page mustn't touch the real Startup folder.
    startup = {}

    def with_computer(do, root):
        if do != "look":
            startup[root] = do == "on"
        return startup.get(root, False)

    monkeypatch.setattr(settings.with_computer, "_do", with_computer)

    for name in ("save_settings", "drop_settings"):
        real = getattr(settings, name)
        monkeypatch.setattr(settings, name, lambda what, folder, real=real: real(what, tmp_path_factory.mktemp("settings") if folder == settings.ROOT else folder))


@pytest.fixture(autouse=True)
def nothing_corrected():
    """The parts that make their own lists ask the Jarvis that is running what was corrected, and the last test's still would be."""
    from jarvis import corrections

    corrections.use(None)
    yield
    corrections.use(None)


@pytest.fixture(autouse=True)
def himself_again():
    """Friday's or Ultron's lines, where a test ends while one of them is there, aren't Jarvis's in the next."""
    from jarvis import personality

    yield
    personality._instead.clear()


@pytest.fixture(autouse=True)
def the_internet_is_there(monkeypatch):
    """Whether there is internet mustn't depend on where the tests run, nor cost them a second to find out."""
    monkeypatch.setattr("jarvis.online.reachable", lambda seconds=2.0: True)
    monkeypatch.setattr("jarvis.online.slow", lambda seconds=2.0: False)
    monkeypatch.setattr("jarvis.slow_internet._said_at", None)


@pytest.fixture(autouse=True)
def no_settings_of_the_user(monkeypatch):
    """"Learn Spanish" writes to settings.yaml beside config.yaml, which would be there for whatever starts next."""
    from jarvis import config

    real = config.save_settings
    monkeypatch.setattr(config, "save_settings", lambda more, folder=config.ROOT: None if folder == config.ROOT else real(more, folder))


@pytest.fixture(autouse=True)
def nothing_to_download(monkeypatch):
    """What hears Arabic and other languages is 300 MB, and he would fetch it as soon as the voice loop starts."""
    monkeypatch.setattr("jarvis.main._other_ears", lambda brain: None)


@pytest.fixture(autouse=True)
def no_real_voice_messages(monkeypatch):
    """Voice notes in the browser tests can only come from our loopback WhatsApp page."""
    from urllib.parse import urlsplit
    from jarvis.whatsapp import WhatsApp

    real = WhatsApp.voices

    def voices(app, *args, **kwargs):
        if urlsplit(app.site).hostname != "127.0.0.1":
            pytest.fail("only the test page may supply WhatsApp audio")
        return real(app, *args, **kwargs)
    monkeypatch.setattr(WhatsApp, "voices", voices)


@pytest.fixture(autouse=True)
def no_real_media(monkeypatch, tmp_path_factory):
    """No background-model downloads, OS photo converters, or access to installed model files."""
    from jarvis import file_work, media_preview, u2net

    def test_video(path):
        if not path.resolve().is_relative_to(tmp_path_factory.getbasetemp().resolve()):
            pytest.fail("only test videos may be previewed")
        return path.open("rb")

    monkeypatch.setattr(media_preview, "_open", test_video)
    monkeypatch.setattr(u2net, "_open", lambda: pytest.fail("no model download"))
    monkeypatch.setattr(u2net, "_session", lambda path: pytest.fail("only a test model"))
    monkeypatch.setattr(file_work, "_as_jpeg", lambda path: pytest.fail("no system photo converter"))


@pytest.fixture(autouse=True)
def no_real_mail_plugin(monkeypatch):
    """A receipt request can start its look right away. Tests that exercise the protocol supply a stand-in."""
    from jarvis import codex_server
    from jarvis.codex_plugins import JobServer

    start, popen = JobServer.__init__, codex_server.subprocess.Popen

    def only_a_stand_in(self, *args, **kwargs):
        if codex_server.subprocess.Popen is popen:
            pytest.fail("only a stand-in may start a plugin job")
        start(self, *args, **kwargs)
    monkeypatch.setattr(JobServer, "__init__", only_a_stand_in)


@pytest.fixture(autouse=True)
def no_real_clips(monkeypatch):
    """ "Clip that" to the NVIDIA app on the computer of whoever runs the tests would save what is on their screen."""
    monkeypatch.setattr("jarvis.actions.nvidia.BRIDGE", r"no NVIDIA app\none.exe")


@pytest.fixture(autouse=True)
def no_real_scoreboard(monkeypatch):
    """Only a made-up fixture may reach a test, including one resuming a match."""
    monkeypatch.setattr("jarvis.scoreboard._fetch", lambda day: pytest.fail("supply a football scoreboard"))


@pytest.fixture(autouse=True)
def no_real_walk(monkeypatch):
    """A recipe in a test never looks at the owner's screen, calls Claude or fetches pictures."""
    monkeypatch.setattr("jarvis.walk._equipment", lambda brain: (None, lambda: None, None))


@pytest.fixture(autouse=True)
def no_real_return(monkeypatch):
    """Tests supply the session and call state. Never check the owner's desktop or audio processes."""
    monkeypatch.setattr("jarvis.presence.session", lambda: (False, False))
    monkeypatch.setattr("jarvis.welcome_back.on_call", lambda: False)
    monkeypatch.setattr("jarvis.mac.native.session_state", lambda: (False, False))
    monkeypatch.setattr("jarvis.mac.sound.on_a_call", lambda: False)


@pytest.fixture(autouse=True)
def no_real_versions(monkeypatch, tmp_path, tmp_path_factory):
    """Even a stray entry in an index or an undo journal must never watch the owner's files."""
    import tempfile
    from pathlib import Path
    from jarvis import version_fs

    base, local, workspace = tmp_path_factory.getbasetemp(), version_fs.local, version_fs.workspace

    def only_made_up(path):
        local(path)
        if not path.is_relative_to(base):
            pytest.fail("versions may only use made-up files under pytest's temporary folder")

    def test_workspace(cfg):
        path = workspace(cfg)
        return path if path.is_relative_to(base) else tmp_path / "workspace"

    monkeypatch.setattr(version_fs, "local", only_made_up)
    monkeypatch.setattr(version_fs, "workspace", test_workspace)
    monkeypatch.setattr(version_fs, "preview_folder", lambda: Path(tempfile.mkdtemp(dir=tmp_path)))
    monkeypatch.setattr(version_fs, "launch", lambda *a: pytest.fail("no real program may open a file version"))
    monkeypatch.setattr(version_fs, "saving_power", lambda: False)
    monkeypatch.setattr("jarvis.version_watch.Watcher.start", lambda self, say: None)  # tests advance poll() by hand


@pytest.fixture(autouse=True)
def no_real_screenshots(monkeypatch):
    """The owner's own screenshot folder is never listed. Tests give a made-up one."""
    from jarvis.screenshot_brain import Screenshots

    monkeypatch.setitem(Screenshots.__init__.__kwdefaults__, "folders", lambda: [])


@pytest.fixture(autouse=True)
def no_real_backups(monkeypatch):
    """No real disk or cloud drive is looked at, let alone written to."""
    monkeypatch.setattr("jarvis.backup_places.all_places", lambda: [])
    monkeypatch.setattr("jarvis.backup_places.uploaded", lambda path: None)
    monkeypatch.setattr("jarvis.backups.Backups._go", lambda self: None)  # tests call run() by hand


@pytest.fixture(autouse=True)
def no_real_apps(monkeypatch):
    """No icon is put on the desktop of whoever runs this, nor one of theirs looked at (gadget_apps.py)."""
    monkeypatch.setattr("jarvis.gadgets.make_apps", lambda: None)


@pytest.fixture(autouse=True)
def no_real_downloads(monkeypatch, tmp_path):
    """Even the file index refreshed after a tidy-up must stay out of the owner's folders."""
    folder = tmp_path / "Downloads"
    monkeypatch.setattr("jarvis.downloads_fs.downloads", lambda: folder)
    monkeypatch.setattr("jarvis.downloads_log._workspace", lambda cfg: tmp_path)
    monkeypatch.setattr("jarvis.files.usual_folders", lambda: [folder])
    monkeypatch.setattr("jarvis.downloads_bin.location", lambda root: tmp_path / "Bin")
    monkeypatch.setattr("jarvis.downloads_bin.recycle", lambda *a: pytest.fail("no real Recycle Bin or Trash"))


@pytest.fixture(autouse=True)
def no_real_recordings(monkeypatch, tmp_path_factory):
    """No real pixels, microphone, floating window, Videos folder or Recycle Bin, even for a voice-loop test."""
    import sys

    from jarvis import recording_files, windows_capture
    from jarvis.actions.pc import ActionError
    from jarvis.voice_in import Microphone

    def blocked(*args, **kw):
        raise ActionError("Screen recording is blocked in tests.")

    monkeypatch.setitem(sys.modules, "catap", None)
    monkeypatch.setattr("jarvis.mac.silent_film.Sign.__init__", blocked)
    monkeypatch.setattr("jarvis.mac.silent_film.desktop", blocked)
    monkeypatch.setattr(windows_capture, "pin", lambda target: target)
    monkeypatch.setattr("jarvis.mac.film.pin", blocked)
    monkeypatch.setattr(recording_files, "movies", lambda: tmp_path_factory.getbasetemp() / "test movies")
    monkeypatch.setattr("jarvis.mac.film.desktop", blocked)
    monkeypatch.setattr("jarvis.mac.film_sign.Sign.__init__", blocked)
    monkeypatch.setattr("jarvis.mac.film_stream.Stream.__init__", blocked)
    monkeypatch.setattr(windows_capture, "desktop", blocked)
    monkeypatch.setattr(windows_capture, "_user", blocked)
    monkeypatch.setattr(windows_capture, "_automation", blocked)
    monkeypatch.setattr(windows_capture, "_cloaked", blocked)
    monkeypatch.setattr(windows_capture.Capture, "__init__", blocked)
    monkeypatch.setattr(recording_files, "videos", lambda: tmp_path_factory.getbasetemp() / "test videos")
    monkeypatch.setattr(recording_files, "recycle", blocked)
    monkeypatch.setattr(recording_files, "restore", blocked)
    monkeypatch.setattr("jarvis.hud.recording.Sign.__init__", blocked)
    open_mic = Microphone._open

    def only_fake_microphones(self):
        sd = sys.modules.get("sounddevice")
        if sd is None or getattr(sd, "__file__", None):
            return blocked()
        return open_mic(self)

    monkeypatch.setattr(Microphone, "_open", only_fake_microphones)


@pytest.fixture(autouse=True)
def no_real_party_covers(monkeypatch):
    """Never ask a real music player or Spotify's image server for artwork."""
    def blocked(*args, **kwargs):
        pytest.fail("Use a stand-in for album covers.")

    monkeypatch.setattr("jarvis.mac.cover.osa", blocked)
    monkeypatch.setattr("jarvis.mac.cover.HTTPSConnection", blocked)


@pytest.fixture(autouse=True)
def no_real_outlook(monkeypatch):
    """Never connect to a real Outlook, Excel, Word or PowerPoint window."""
    try:
        import pywintypes
        try:
            import win32com.client
        except EOFError:  # the tests beside this one were just writing its list of programs
            time.sleep(1)
            import win32com.client
    except ImportError:
        return
    for name in ("Dispatch", "GetActiveObject"):
        real = getattr(win32com.client, name)

        def reach(program, *a, real=real, **k):
            if str(program).lower().startswith(("outlook", "excel", "word.application", "powerpoint.application")):
                raise pywintypes.com_error(-2147221005, "Invalid class string", None, None)
            return real(program, *a, **k)
        monkeypatch.setattr(win32com.client, name, reach)


@pytest.fixture(autouse=True)
def no_real_keychain(monkeypatch):
    """Whoever runs the tests may be signed in to GitHub with their own Jarvis."""
    monkeypatch.setattr("jarvis.github.Keychain.read", lambda self: "")
    monkeypatch.setattr("jarvis.github.Keychain.write", lambda self, value: None)
    monkeypatch.setattr("jarvis.github.Keychain.clear", lambda self: None)


@pytest.fixture
def on_a_pc(monkeypatch):
    """For tests of what he says or does on a Windows PC, so that they mean the same when they're run on a Mac."""
    import inspect
    import sys

    import jarvis.main  # noqa: F401  so that what uses it is there

    for name, module in list(sys.modules.items()):
        if name.startswith("jarvis") and getattr(module, "IS_MAC", None) is not None:
            monkeypatch.setattr(module, "IS_MAC", False)
            for _, thing in inspect.getmembers(module, inspect.isclass):
                usual = getattr(thing.__init__, "__kwdefaults__", None)
                if usual and "mac" in usual:
                    monkeypatch.setitem(usual, "mac", False)


@pytest.fixture(autouse=True)
def his_look_isnt_kept(monkeypatch):
    """"Bigger text" in a test mustn't be written to the settings of whoever runs it."""
    monkeypatch.setattr("jarvis.hud.easy.save_settings", lambda more: None)


@pytest.fixture(autouse=True)
def no_timer_outlives_its_test():
    """A timer still waiting (a photo put away after ten minutes) keeps that test's whole Jarvis in memory. Hundreds of them
    are more than GitHub's smaller machines have."""
    before = set(threading.enumerate())
    yield
    for t in threading.enumerate():
        if isinstance(t, threading.Timer) and t not in before:
            t.cancel()


ended = itertools.count(1)


@pytest.fixture(autouse=True)
def memory_goes_back():
    """Linux keeps what a finished test used for itself, up to a gigabyte for each of the processes that run them."""
    yield
    if sys.platform == "linux" and next(ended) % 200 == 0:
        gc.collect()
        getattr(ctypes.CDLL(None), "malloc_trim", int)(0)
