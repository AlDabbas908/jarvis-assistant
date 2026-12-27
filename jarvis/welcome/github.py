"""Signing in to GitHub in the first-run setup (../github.py does it). It may be skipped, and he offers it again later."""
from __future__ import annotations

from ..github import DEVICE, GitHub, GitHubError, make_github
from .accounts import Account


class GitHubAccount(Account):
    key, name, made_by = "github", "GitHub", "GitHub"
    needs = ("It's where I came from, and where problems with me are reported. A free account is enough, and you can make one on the page that opens. GitHub will say I may "
             "write to your public repositories, as it has no smaller permission for this. I show you anything first and post it only when you say yes.")
    asks = "Next is GitHub, so that you can report a problem with me, or offer a change to me. A free account will do."
    thanks = "GitHub is connected. Nothing goes there without your yes."
    show_code = ""

    def __init__(self, github: GitHub, **kw):
        super().__init__(**kw)
        self.github = github

    def _look(self, turn: int):
        self._now(turn, "ready" if self.github.login else "out")

    def _connect(self, turn: int):
        if self.github.login:
            self._now(turn, "ready")
            return
        try:
            code = self.github.begin()
            with self._lock:
                if turn != self._turn:
                    return
                self.state, self.note, self.link, self.show_code = "waiting", "GitHub shows what I would be allowed to do. Press Authorize there if that is all right.", DEVICE, code.shown
            try:
                self.github.opener(DEVICE)
            except Exception as e:  # the page has the link too
                print(f"[setup] GitHub's page couldn't be opened: {e.__class__.__name__}")
            self.github.wait(code, lambda: turn != self._turn)
        except GitHubError as e:
            print(f"[setup] GitHub: {e.kind}: {e}")
            self._now(turn, *_TROUBLE.get(e.kind, _TROUBLE["other"]))
            return
        self._now(turn, "ready")

    def _now(self, turn: int, state: str, note: str = "") -> bool:
        with self._lock:
            if turn == self._turn and state != "waiting":
                self.show_code = ""
            return super()._now(turn, state, note)

    def _stop_login(self):
        self.show_code = ""  # whoever waits for the old code sees that the turn has passed


_LATER = "You can skip this and say \"sign in to GitHub\" to me later."
_TROUBLE = {
    "refused": ("out", "The sign-in wasn't finished. You can start it again, or skip it."),
    "late": ("out", "That code has run out. Start again for a new one, or skip it."),
    "offline": ("failed", f"GitHub can't be reached just now. {_LATER}"),
    "off": ("failed", f"GitHub isn't taking sign-ins for this version of me. {_LATER}"),
    "unsafe": ("failed", "This computer has nowhere safe to keep the sign-in, so I haven't kept it. Reports still work through your browser."),
    "other": ("failed", f"GitHub gave an answer I didn't expect. {_LATER}"),
}


def account(cfg) -> GitHubAccount | None:
    """None when this copy can't sign anyone in, so that the setup leaves the step out."""
    github = make_github(cfg)
    return GitHubAccount(github) if github.available else None
