"""Jarvis's hands: things it can do on the PC and in Outlook."""
from __future__ import annotations

from ..mac import IS_MAC
from .pc import IS_WINDOWS, ActionError, WindowsPC
from .profiles import Profiles
from .runner import PLAN_SCHEMA, Action, ActionRunner, Plan, parse_plan, planner_prompt, quick_actions, sign

__all__ = ["ActionError", "ActionRunner", "Action", "Plan", "PLAN_SCHEMA", "WindowsPC", "make_runner",
           "parse_plan", "planner_prompt", "quick_actions", "sign"]


def make_runner(cfg, codex=None, services=None) -> ActionRunner | None:
    """Build the runner from config.yaml's `actions:` section (None when switched off).
    codex: the running CodexServer, if there is one, to send screenshots through.
    services: ChatGPT and Claude together, if Claude is set up; then `screen: claude:` can take the screen."""
    a = cfg.raw.get("actions") or {}
    if not a.get("enabled", True):
        return None
    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    profiles = Profiles.from_config(a.get("profiles"), workspace / ".jarvis_profiles.json")
    if IS_MAC:
        from ..mac.pc import MacPC as PC
    else:
        PC = WindowsPC
    pc = PC(cache_file=workspace / ".jarvis_apps.json", profiles=profiles)
    outlook = None
    if a.get("outlook", True):
        show = bool(a.get("show_drafts", False))
        if IS_MAC:
            from ..mac.calendar import MacCalendar
            from ..mac.mail import AppleMail
            from ..own_chrome import own_chrome
            from ..web_mail import WebMail

            web = WebMail(own_chrome(cfg)) if a.get("email", True) else None
            apple = AppleMail(a.get("mail_from") or "") if web and a.get("apple_mail", True) else None
            outlook = MacCalendar(show=show, mail=web, apple=apple)
        else:
            from ..own_chrome import own_chrome
            from ..web_mail import WebMail, WebOutlook, needed
            from .outlook import Outlook

            chrome = own_chrome(cfg)
            on_the_web = a.get("email", True) and IS_WINDOWS and needed(chrome)
            outlook = WebOutlook(show=show, mail=WebMail(chrome)) if on_the_web else Outlook(show=show)
    screen = _make_screen(cfg, a, pc, codex, services)
    runner = ActionRunner(pc, outlook, user=cfg.raw.get("user_name", "sir"),
                        confirm_seconds=float(a.get("confirm_seconds", 120)),
                        real_name=str(cfg.raw.get("user_real_name", "") or "").strip(),
                        screen=screen, profiles=profiles)
    if a.get("gmail", True) and a.get("email", True):
        from ..gmail_web import Gmail
        from ..mailboxes import Mailboxes
        from ..own_chrome import own_chrome

        runner.mailboxes = Mailboxes(runner, Gmail(own_chrome(cfg)))
    return runner


def _make_screen(cfg, a, pc, codex=None, services=None):
    """The ScreenUser from `actions: screen:` in config.yaml (None when switched off or missing)."""
    s = a.get("screen") or {}
    if not s.get("enabled", False):
        return None
    import functools

    from ..codex_backend import run_codex
    from .screen import ScreenUser

    route = cfg.routes.get(str(a.get("route", "pc")))
    fast = bool(s.get("fast", route.fast if route else False)) and cfg.codex.get("fast_mode", True)
    if services and s.get("claude"):  # Claude, with ChatGPT stepping in only if Claude can't answer
        ask = services.ask_fn(s, "screen", stay=True)
        how = {}
    else:
        # Without a warm Codex, each look is a fresh `codex exec` with the screenshot as --image.
        ask = codex or run_codex
        how = {} if codex else dict(workdir=cfg.path(cfg.codex.get("workspace", "./workspace")),
                                    command=cfg.codex.get("command", "codex"), timeout=90)
    ask = functools.partial(
        ask, model=s.get("model") or (route.model if route else "gpt-6.2-sol"),
        effort=str(s.get("effort", "low")), sandbox="read-only", **how,
        **({"service_tier": "fast"} if fast else {}))
    real = str(cfg.raw.get("user_real_name", "") or "").strip()
    about = " ".join(x for x in (f"The user is {real}." if real else "", pc.profiles.about()) if x)
    eyes = None
    if IS_MAC:
        from ..mac.screen import MacScreen

        eyes = MacScreen()
    user = ScreenUser(pc, ask, eyes, user=cfg.raw.get("user_name", "sir"), about=about, max_steps=int(s.get("max_steps", 150)),
                      max_seconds=float(s.get("max_seconds", 1800)), patience=int(s.get("patience", 8)), wait_seconds=float(s.get("wait_seconds", 600)))
    if IS_MAC:
        from ..mac.watching import called_at

        user.called_at = called_at
    elif IS_WINDOWS:
        from .watching import called_at

        user.called_at = called_at
    return user
