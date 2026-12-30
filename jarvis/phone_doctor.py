"""Find the first thing keeping a phone from reaching Jarvis, and check again after each fix."""
import http.client

from . import failures
from .phone import CODE_SECONDS, PhoneError, is_pad
from .qr import qr


def _answers(port):
    # Check the actual listener without a phone key or an identity header. It should turn us away.
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        c.request("GET", "/")
        r = c.getresponse()
        return r.status == 403 and r.read(100) == b'{"error": "not for you"}'
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


class Check:
    def __init__(self, phone, what, confirm, trouble):
        self.phone, self.what = phone, what
        self.confirm, self.trouble = confirm, trouble
        self.steps = ("Tailscale installed", "Signed in on this computer", "Tailscale running",
                      "Jarvis reachable on this computer", "Phone or tablet seen in Tailscale", f"Page open on your {what}")

    def show(self, said, note="", *, code="", link="", done=False):
        p = self.phone
        if not p.stage:
            if code:
                print(f"Phone: open {link}/?pair={code}")
                return f"With Tailscale on your {self.what}, open the link in my window."
            return said
        lines = [f"- {step} — {result}" for step, result in zip(self.steps, self.results)]
        more = {}
        if code:
            more = dict(kind="phone", qr=qr(f"{link}/?pair={code}"))
            note += f"\n\nOr open {link} and type **{code[:5]} {code[5:]}**. It works once, for ten minutes."
        elif not done and not said.endswith("?"):
            lines.append('\nWhen ready, say “check again”.')
        p._checking = None if done else (self.what, p.clock() + CODE_SECONDS)
        p.stage.put_up(f"Your {self.what}", (note or said) + "\n\n" + "\n".join(lines), key="phone", private=True, **more)
        return said

    def ask(self, question, fix):
        answer = self.confirm(question, lambda: self.run(fix))
        return self.show(answer)

    def run(self, allowed=None):
        p, what = self.phone, self.what
        self.results = ["Not checked"] * len(self.steps)
        try:
            status = p.net.status()
            if allowed == "start" and status.get("BackendState") == "Stopped":
                p.net.turn_on()
                status = p.net.status()
        except PhoneError as e:
            if e.app:
                self.results[0] = "Missing"
                why = "For that I need Tailscale on this computer. It's free, and keeps me private to you."
                after = f'Sign in with the account you use on your {what} too. Then say “connect my {what}”.'
                offer = p.install and p.install(e.app, why, after)
                if offer:
                    card = p.stage and p.stage.card
                    return self.show(offer, card["text"] if card and card.get("title") == "To install: Tailscale" else "")
                return self.show("I need Tailscale on this computer. Get it from tailscale.com/download.")
            self.results[:3] = ["Ready", "Unknown", "No response"]
            return self.show(str(e))

        state = status.get("BackendState")
        _, login = p.net.identity(status)
        signed = "Signed out" if state == "NeedsLogin" else "Ready" if "@" in login else "Unknown"
        running = {"Running": "Ready", "Stopped": "Off", "NeedsMachineAuth": "Waiting for approval"}
        self.results[:3] = ["Ready", signed, running.get(state, "Not ready")]
        if state == "Stopped" and self.confirm and allowed != "start":
            return self.ask("Tailscale is off on this computer. Shall I turn it on?", "start")
        try:
            host, login = p.net.me(status)
        except PhoneError as e:
            return self.show(str(e).replace("your phone", f"your {what}"), e.steps)

        return self.page(status, host, login, allowed)

    def page(self, status, host, login, allowed):
        p, what = self.phone, self.what
        self.results[3] = "Not ready"
        if p.answer is None:
            return self.show(f"I can't take calls from your {what} the way I was started. Open the desktop app.")
        if not p.net.names_on(status):
            return self.show("MagicDNS is off. Enable it on the Tailscale page on my display.",
                             "Enable MagicDNS at https://login.tailscale.com/admin/dns")
        try:
            with p._setting:
                previous = p.port
                if (self.confirm or self.trouble) and p.phones and (p.host, p.login) != (host, login):
                    return self.show("This computer's Tailscale account or name has changed. Switch back to the one you paired with, or say disconnect my phone and then connect it again.")
                ready = p.server and p.port and p.net._free(host, p.local) == (p.port, True) and (host, login) == (p.host, p.login)
                if not ready:
                    # A direct connect() sets up the line. In conversation a yes covers only this account and this repair.
                    if allowed == (host, login) or (not self.confirm and not self.trouble):
                        p._set_up(host, login)
                    elif self.confirm:
                        return self.ask("My private page isn't available. Shall I set it up over Tailscale on this computer?", (host, login))
                    else:
                        return self.show(f'My private page is off. Say “connect my {what}” at this computer.')
                if not _answers(p.local):
                    return self.show("My phone page isn't answering here. Reopen Jarvis on this computer.")
        except PhoneError as e:
            return self.show(str(e), e.steps)
        except OSError as e:
            return self.show("I couldn't save the phone setup. " + failures.caught(e))
        self.results[3] = "Ready"
        return self.device(status, moved=bool(previous and previous != p.port))

    def device(self, status, moved):
        p, what = self.phone, self.what
        seen = p.net.phones_on(status)
        with p._lock:
            paired = [d for d in p.phones if not d.get("button") and is_pad(d) == (what != "phone") and d.get("name") not in (None, "browser")]
            opened = not moved and any(p.is_open(d["key"]) for d in paired)
        self.results[4] = "Ready" if seen else "Unknown" if seen is None else "Not seen"
        if seen is False and not opened:
            why = f"I can't see your {what} in Tailscale yet."
            if p.net.mobiles(status):
                return self.show(f"{why} Turn on Tailscale on your {what}.", f"{why} Turn on Tailscale on it under {p.login}.")
            return self.show(f"{why} Sign in to Tailscale on your {what} with the same account as here.",
                             f"{why} Sign in to Tailscale on it as {p.login}.\n\nTailscale is free in the app store.")
        self.results[5] = "Open" if opened else "Not open" if paired else "Not paired"
        link = f"https://{p.host}:{p.port}"
        # The browser keeps its key under the old address, which includes the port.
        if moved and paired:
            said = f"Your {what} was paired at my old address. Point its camera at the new code."
            return self.show(said, said, code=p.new_code(), link=link)
        if self.trouble and opened:
            return self.show(f"Your {what} has my page open and can reach me.", done=True)
        if self.trouble and paired:
            return self.show(f"Your {what} is paired. Open the address on my display in its browser.",
                             f"On your {what}, open {link} in the browser you paired with.")
        note = f"Point the camera on your {what} at this code."
        if seen:
            note = f"1. Turn on Tailscale on your {what} — done.\n2. {note}"
        else:
            note = f"With Tailscale on your {what} signed in as {p.login}, point its camera at this code."
        return self.show(f"With Tailscale on your {what}, point its camera at the code on my display.", note,
                         code=p.new_code(), link=link)
