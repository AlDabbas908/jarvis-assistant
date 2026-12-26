"""The user's own sign-in to GitHub, for a copy of Jarvis that came from the public page: with it he can post a report there
himself (reports.py) and offer a change he made (changes.py), under their name and only after a yes each time.

It is GitHub's device flow: he shows a short code, they type it on GitHub's own page and press Authorize. He never sees the
password. What it takes from the maker is an app registered with GitHub, whose public number is `github: client_id:` in
config.yaml. That number isn't a key and lets nobody in, so no key of anyone's is in Jarvis.

- GitHub has no smaller permission that covers a report and a pull request from a copy of their own than `public_repo`: writing to their
  public repositories. It leaves out the private ones, and files that GitHub runs by itself.
- What GitHub gives back (a token) is kept in Windows Credential Manager or the Mac's keychain, never in a file, a log or a prompt. It is only ever
  sent to GitHub. It lasts eight hours, and with it comes the means to get the next one (GitHub's "expiring tokens"), unless the app is registered otherwise. Signing out, and removing Jarvis, deletes it and has GitHub cancel it.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

API, SITE = "https://api.github.com", "https://github.com"
DEVICE = f"{SITE}/login/device"          # where the code is typed
JOIN = f"{SITE}/signup"
SCOPE = "public_repo"
NAME = "Jarvis GitHub sign-in"           # what it is called in the keychain
WAIT = 20                                # seconds for GitHub to answer
LONGEST = 16_000_000
_CLIENT = re.compile(r"[A-Za-z0-9._-]{8,60}")
_KEPT = re.compile(r"(?P<login>[A-Za-z0-9][A-Za-z0-9-]{0,60}):(?P<token>[A-Za-z0-9_.-]{20,400})(?::(?P<until>\d+):(?P<next>[A-Za-z0-9_.-]{20,400}))?")
SIGNED_OUT = ("", "", 0, "")
_CODE = re.compile(r"[A-Z0-9]{4}-?[A-Z0-9]{4}")


class GitHubError(Exception):
    """kind: offline, out (not signed in, or no longer), refused, late, off (the app isn't set up for this), unsafe (nowhere to
    keep it) or other. status: GitHub's own number for it, or 0."""

    def __init__(self, kind: str, why: str = "", status: int = 0):
        super().__init__(why or kind)
        self.kind, self.status = kind, status


# ---------- talking to it ----------
class _Stay(urllib.request.HTTPRedirectHandler):
    """Never carry a sign-in to another address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        here, there = urlsplit(req.full_url), urlsplit(newurl)
        if (there.scheme, there.netloc) != (here.scheme, here.netloc):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def send(url: str, data=None, token: str = "", method: str = ""):
    """One request, and the JSON that comes back. data: a dict to send, as a form to the sign-in pages and as JSON to the API."""
    headers = {"User-Agent": "jarvis-voice", "Accept": "application/vnd.github+json" if url.startswith(API) else "application/json"}
    if token:
        if not url.startswith(f"{API}/"):
            raise GitHubError("other", "a sign-in only goes to GitHub's API")
        headers["Authorization"] = f"Bearer {token}"
    body = None
    if data is not None:
        form = not url.startswith(API)
        body = urlencode(data).encode() if form else json.dumps(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    ask = urllib.request.Request(url, data=body, headers=headers, method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.build_opener(_Stay).open(ask, timeout=WAIT) as r:
            got = r.read(LONGEST)
    except urllib.error.HTTPError as e:
        try:
            why = str(json.loads(e.read(100_000)).get("message") or "")
        except (ValueError, AttributeError, OSError):
            why = ""
        raise GitHubError({401: "out", 403: "refused", 404: "refused"}.get(e.code, "other"), f"{e.code} {why}"[:300], e.code) from None
    except OSError as e:  # URLError and timeouts too
        raise GitHubError("offline", str(e)) from None
    try:
        return json.loads(got) if got.strip() else {}
    except ValueError:
        raise GitHubError("other", "the answer wasn't JSON") from None


# ---------- keeping it ----------
class Keychain:
    """The place each system has for secrets. Values are "login:token", or "login:token:when it ends:what gets the next one"."""

    def __init__(self, run=subprocess.run, system: str = sys.platform, name: str = NAME, comment: str = "Lets Jarvis post on GitHub as you, when you say yes."):
        self._run, self.system, self.name, self.comment = run, system, name, comment

    def read(self) -> str:
        try:
            if self.system == "win32":
                import win32cred

                blob = win32cred.CredRead(self.name, win32cred.CRED_TYPE_GENERIC)["CredentialBlob"]
                return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)
            if self.system == "darwin":
                done = self._run(["/usr/bin/security", "find-generic-password", "-s", self.name, "-w"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
                return done.stdout.strip() if done.returncode == 0 else ""
        except Exception as e:  # pywintypes.error when there is none, which isn't an OSError
            if getattr(e, "winerror", None) != 1168:  # not found
                print(f"[sign-ins] {self.name} couldn't be read: {e.__class__.__name__}")
        return ""

    def write(self, value: str):
        try:
            if self.system == "win32":
                import win32cred

                win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": self.name, "UserName": value.split(":")[0], "CredentialBlob": value,
                                     "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE, "Comment": self.comment}, 0)
            elif self.system == "darwin":
                # Told to it rather than put in the command, where other programs could see it.
                self._run(["/usr/bin/security", "-i"], input=f'add-generic-password -U -s "{self.name}" -a "github" -w "{value}"\n', capture_output=True, text=True, timeout=30)
        except Exception as e:
            print(f"[sign-ins] {self.name} couldn't be kept: {e.__class__.__name__}")
        if self.read() != value:
            raise GitHubError("unsafe", "there is nowhere safe to keep the sign-in")

    def clear(self):
        try:
            if self.system == "win32":
                import win32cred

                win32cred.CredDelete(self.name, win32cred.CRED_TYPE_GENERIC, 0)
            elif self.system == "darwin":
                self._run(["/usr/bin/security", "delete-generic-password", "-s", self.name], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        except Exception as e:
            if getattr(e, "winerror", None) != 1168:
                print(f"[sign-ins] {self.name} couldn't be deleted: {e.__class__.__name__}")


# ---------- signing in ----------
@dataclass
class Code:
    shown: str      # what they type, like WDJB-MJHT
    secret: str     # what he asks with
    every: float
    until: float


class GitHub:
    def __init__(self, client_id: str = "", *, keychain=None, send=send, opener=webbrowser.open, sleep=time.sleep):
        self.client_id = client_id if _CLIENT.fullmatch(client_id) else ""
        self.keychain, self._send, self.opener, self._sleep = keychain or Keychain(), send, opener, sleep
        self._lock, self._kept, self._turn = threading.RLock(), None, 0

    @property
    def available(self) -> bool:
        """Whether this copy can sign anyone in at all."""
        return bool(self.client_id)

    def _mine(self) -> tuple[str, str, int, str]:
        """(their name, the token, when it ends or 0, what gets the next one)."""
        with self._lock:
            if self._kept is None:
                m = _KEPT.fullmatch(self.keychain.read())
                self._kept = (m["login"], m["token"], int(m["until"] or 0), m["next"] or "") if m else SIGNED_OUT
            return self._kept

    def _keep(self, login: str, got: dict):
        """What GitHub gave, into the keychain."""
        kept = f"{login}:{got.get('access_token') or ''}"
        if got.get("refresh_token"):
            kept += f":{int(time.time() + _number(got.get('expires_in'), 28800))}:{got['refresh_token']}"
        if not _KEPT.fullmatch(kept):
            raise GitHubError("other", "an account or token I don't know the look of")
        with self._lock:
            self.keychain.write(kept)
            self._kept = None

    def _token(self) -> str:
        """One that still works. Each that gets the next one works once, so nobody else may ask meanwhile."""
        with self._lock:
            login, token, until, following = self._mine()
            if not until or time.time() < until - 300:
                return token
            got = self._send(f"{SITE}/login/oauth/access_token", {"client_id": self.client_id, "grant_type": "refresh_token", "refresh_token": following})
            if not got.get("access_token"):  # not used for six months, or ended on GitHub
                self.forget()
                raise GitHubError("out", str(got.get("error") or "no new token"))
            try:
                self._keep(login, got)
            except GitHubError:
                self.forget()
                self._cancel(got)
                raise GitHubError("out", "the new token couldn't be kept") from None
            return self._mine()[1]

    @property
    def login(self) -> str:
        """Their name on GitHub, "" when signed out."""
        return self._mine()[0]

    def begin(self) -> Code:
        """Ask GitHub for a code to show."""
        if not self.available:
            raise GitHubError("off", "no client_id")
        self._turn += 1
        try:
            got = self._send(f"{SITE}/login/device/code", {"client_id": self.client_id, "scope": SCOPE})
        except GitHubError as e:
            raise GitHubError("offline" if e.kind == "offline" or e.status >= 429 else "off", str(e), e.status) from None
        shown, secret = str(got.get("user_code") or ""), str(got.get("device_code") or "")
        if not _CODE.fullmatch(shown) or not secret:
            raise GitHubError("off" if got.get("error") in ("device_flow_disabled", "incorrect_client_credentials", "unauthorized_client") else "other", str(got.get("error") or "no code"))
        return Code(shown, secret, max(5.0, _number(got.get("interval"), 5)), time.monotonic() + min(1800.0, _number(got.get("expires_in"), 900)))

    def wait(self, code: Code, stopped=lambda: False) -> str:
        """Until they have typed the code and agreed: their name on GitHub. Raises GitHubError if it comes to nothing."""
        turn, every = self._turn, code.every
        while time.monotonic() < code.until:
            for _ in range(max(1, round(every * 2))):  # in small steps, so that it can be stopped
                self._sleep(0.5)
                if stopped() or turn != self._turn:
                    raise GitHubError("refused", "stopped")
            try:
                got = self._send(f"{SITE}/login/oauth/access_token", {"client_id": self.client_id, "device_code": code.secret, "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
            except GitHubError as e:
                if e.kind != "offline":
                    raise
                continue  # the internet comes and goes
            error = got.get("error")
            if error == "slow_down":
                every += 5
            elif error == "access_denied":
                raise GitHubError("refused", "they pressed Cancel")
            elif error and error != "authorization_pending":
                raise GitHubError("late" if error == "expired_token" else "off" if error in ("device_flow_disabled", "incorrect_client_credentials") else "other", str(error))
            elif got.get("access_token"):
                return self._took(got, lambda: stopped() or turn != self._turn)
        raise GitHubError("late", "the code ran out")

    def _took(self, got: dict, stopped) -> str:
        try:
            if stopped():
                raise GitHubError("refused", "stopped")
            if SCOPE not in re.split(r"[\s,]+", str(got.get("scope") or "")):
                raise GitHubError("refused", "the permission wasn't given")
            self._keep(str(self._send(f"{API}/user", token=str(got["access_token"])).get("login") or ""), got)
            return self.login
        except GitHubError:
            self._cancel(got)
            raise

    def stop(self):
        """Whoever is waiting for a code to be typed may stop."""
        self._turn += 1

    def forget(self):
        """Out of this computer, without a word to GitHub."""
        with self._lock:
            self.keychain.clear()
            self._kept = SIGNED_OUT

    def sign_out(self) -> bool:
        """Delete it here and have GitHub cancel it. False if GitHub couldn't be told."""
        self.stop()
        _, token, _, following = self._mine()
        self.forget()
        return not token or self._cancel({"access_token": token, "refresh_token": following})

    def _cancel(self, got: dict) -> bool:
        try:  # GitHub wants this one asked without a sign-in
            self._send(f"{API}/credentials/revoke", {"credentials": [str(got[k]) for k in ("access_token", "refresh_token") if got.get(k)]})
            return True
        except GitHubError as e:
            print(f"[github] the sign-in couldn't be cancelled: {e.kind}")
            return False

    @property
    def settings(self) -> str:
        """Where they can see it, and end it, on GitHub."""
        return f"{SITE}/settings/connections/applications/{self.client_id}"

    # ---------- doing things as them ----------
    def call(self, method: str, path: str, data: dict | None = None):
        """GitHub's API, as the user."""
        token = self._token()
        if not token:
            raise GitHubError("out", "not signed in")
        try:
            return self._send(f"{API}{path}", data, token=token, method=method)
        except GitHubError as e:
            if e.kind == "out":  # they ended it on GitHub
                self.forget()
            raise


def _number(value, usual: float) -> float:
    return float(value) if isinstance(value, (int, float)) else usual


def make_github(cfg, opener=None) -> GitHub:
    """From `github:` in config.yaml. Without a client_id nobody can sign in, and reports go through the browser."""
    return GitHub(str((cfg.raw.get("github") or {}).get("client_id") or "").strip(), opener=opener or webbrowser.open)


def removed():
    """Jarvis is being taken off this computer (removal.py)."""
    GitHub().sign_out()
