"""Email through Outlook on the web, in Jarvis's own Chrome: for a computer without classic Outlook: a Mac, or a
Windows PC that came with only the new one.

The user signs in there once, by hand, so Jarvis never sees a password. Everything happens with no window. The
methods are the ones of actions/outlook.py that have to do with email, and what he says is the same.

Things on the page are found by role, by the ends of their ids, and by the order of the words in a row, as seen on
the real page on 2026-12-23 (tests/live_mail_page.py shows it again, with every word masked). The page must be in
English. Reading an email marks it as read, as it does on Windows. Nothing is written to the mailbox until the user
has said yes to sending: an email he writes is kept here, and goes into Outlook only when it is sent.
"""
from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import arabic_names, file_io
from .actions.outlook import NEW_OUTLOOK, NO_CLASSIC, _TITLE, NO_REPLY, PLACES, Outlook, Sending, _setup_problem, _clean_body, _downloads, _file_name, _free, _gist, _plural, _when
from .actions.pc import ActionError, NotSent, WhichOne
from .mail_thread import Sent, automatic
from . import slow_internet
from .own_chrome import ChromeError, PageError, visit, or_offline

SITE = "https://outlook.office.com"
PERSONAL = "https://outlook.live.com"  # where a personal account's email is: Outlook.com, Hotmail and Live
FOLDERS = {"inbox": "/mail/", "sent": "/mail/sentitems", "drafts": "/mail/drafts", "archive": "/mail/archive"}
LOAD_SECONDS = 40
SEND_SECONDS = 20
KEPT = 150       # seconds that a look at what is unread stays good: the heads-ups ask every minute
FAR = 60         # rows looked through by scrolling
SIGN_IN = ("I'm not signed in to your email in my own Chrome. I've opened it for you: sign in there once, say yes to staying signed in, "
           "then close that window and ask me again. If it won't take a personal account there, go to outlook.com in that window instead.")
NOT_ENGLISH = ("Your Outlook on the web isn't in English, and I can only find my way around it in English. Open it in your browser, then Settings, General, "
               "Language and time, choose English, and ask me again.")
LOST = "Your email's page didn't open properly just now. Try again in a minute."
CHANGED = "Outlook's page isn't built the way I know it, so I've stopped."

_JS = r"""
  const shown = e => !!e && e.getClientRects().length > 0;
  // "Wed 2026-12-23 5:44 PM", "Wed 12/23/2026 5:44 PM" or "Wed 23/12/2026 17:44", as the mailbox is set. The day's name tells 5/1 from 1/5.
  const STAMP = /(?:(\d{4})-(\d\d)-(\d\d)|(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{4})),?\s+(\d{1,2}):(\d\d)\s*([AP]M)?/i;
  const stamp = s => { const m = (s || '').match(STAMP); if (!m) return ''; let h = +m[7]; if (m[9]) h = h % 12 + (/p/i.test(m[9]) ? 12 : 0);
    const two = n => String(n).padStart(2, '0'), on = (s.match(/\b(sun|mon|tue|wed|thu|fri|sat)/i) || [''])[0].toLowerCase();
    const is = (month, day) => month < 13 && (!on || ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'][new Date(m[6], month - 1, day).getDay()] === on);
    const date = m[1] ? m.slice(1, 4) : is(m[4], m[5]) ? [m[6], m[4], m[5]] : [m[6], m[5], m[4]];
    return `${date.map(two).join('-')}T${two(h)}:${m[8]}`; };
  const mails = () => [...document.querySelectorAll('[role=option][data-convid]')].filter(shown);
  // A row's words in order: who, what about, when, then the start of it. Buttons say what they do, so they are left out.
  const about = row => {
    // In search results every word that was looked for has a span of its own, inside the name's or the subject's.
    const marked = e => STAMP.test(e.title) || /@/.test(e.title), whole = e => { while (!marked(e) && e.tagName === 'SPAN' && e.parentElement !== row && e.parentElement.tagName === 'SPAN'
      && (marked(e.parentElement) || ![...e.parentElement.querySelectorAll('[title]')].some(marked))) e = e.parentElement; return e; };
    const parts = [...row.querySelectorAll('span, div')].filter(e => !e.closest('button, [role=button]') && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())).map(whole);
    const words = [...new Set(parts)].filter((e, i, all) => !all.some(o => o !== e && o.contains(e) && o.tagName === 'SPAN'))
      .map(e => ({text: e.textContent.replace(/\s+/g, ' ').trim(), title: e.title || (e.closest('[title]') && row.contains(e.closest('[title]')) ? e.closest('[title]').title : '')}));
    const when = words.findIndex(w => STAMP.test(w.title)), before = when < 0 ? words : words.slice(0, when), label = row.getAttribute('aria-label') || '';
    const can = [...row.querySelectorAll('button[title], button[aria-label]')].map(b => b.title || b.getAttribute('aria-label')).join('|');
    const who = before.find(w => /@/.test(w.title)) || before[0] || {text: '', title: ''}, rest = before.slice(before.indexOf(who) + 1);
    return {id: row.dataset.convid, who: who.text, address: /@/.test(who.title) ? who.title : '', subject: rest.length ? rest[rest.length - 1].text : '',
      at: when < 0 ? '' : stamp(words[when].title), unread: /mark as read/i.test(can) || (!/mark as unread/i.test(can) && /^(collapsed |expanded |external sender |important |high importance )*unread\b/i.test(label)),
      important: /\b(high importance|important)\b/i.test(label.slice(0, 80)), attached: /\bhas attachments?\b/i.test(label.slice(0, 80)),
      start: when < 0 ? '' : words.slice(when + 1).map(w => w.text).join(' ')};
  };
"""
STATE = "(() => {" + _JS + r"""
  const list = document.querySelector('[role=listbox][aria-label*="message list" i]');
  const box = [...document.querySelectorAll('[role=treeitem][data-folder-name="inbox"]')].pop();
  const count = box && (box.title || '').match(/\(([\d,.\s]+) unread\)/i);
  return {host: location.host, lang: document.documentElement.lang || '', rows: mails().map(about), list: !!list, ready: !!list || !!box, unread: count ? +count[1].replace(/\D/g, '') : 0, known: !!box,
    empty: /nothing (?:in|to)|all done|we didn.t find anything|no results|folder is empty|inbox is empty|on top of everything/i.test((document.querySelector('[role=main], #MainModule') || document.body).innerText.slice(0, 4000)),
    password: !!document.querySelector('input[type=password], input[name=loginfmt], input[type=email]')};
})()"""
DOWN = "(() => {" + _JS + "const r = mails().pop(); if (r) r.scrollIntoView({block: 'start'}); return !!r; })()"
# Presses something by its name: exactly it, shown and not greyed out.
PRESS = r"""((like, within) => { const is = new RegExp(like, 'i');
  const e = [...document.querySelectorAll('button, [role=button], [role^=menuitem], [role=option]:not([data-convid])')]
    .find(e => (!within || e.closest(within)) && e.getClientRects().length && e.getAttribute('aria-disabled') !== 'true' && !e.disabled && [e.getAttribute('aria-label'), e.title, e.textContent].some(s => s && is.test(s.trim())));
  if (!e) return false; e.scrollIntoView({block: 'nearest'}); e.click(); return true; })"""
ROW = "((id) => {" + _JS + r"""
  const row = mails().find(r => r.dataset.convid === id); if (!row) return null;
  row.scrollIntoView({block: 'nearest'}); const b = row.getBoundingClientRect(); const x = b.left + b.width * 0.6, y = b.top + b.height / 2;
  return row.contains(document.elementFromPoint(x, y)) ? {x, y} : null; })"""
# Where that row is, whatever lies over it.
WHERE = "((id) => {" + _JS + r"""
  const row = mails().find(r => r.dataset.convid === id); if (!row) return null; const b = row.getBoundingClientRect(); return {x: b.left + b.width * 0.6, y: b.top + b.height / 2}; })"""
# The email in the reading pane, without the older ones quoted under it. In a conversation, the newest that is open.
OPENED = "(() => {" + _JS + r"""
  const pane = document.querySelector('[role=main][aria-label="Reading Pane" i], #ReadingPaneContainerId'); if (!pane) return null;
  const bodies = [...pane.querySelectorAll('[role=document][aria-label*="message body" i]')].filter(shown); if (!bodies.length) return null;
  const of = (e, end) => { for (let p = e; p && pane.contains(p); p = p.parentElement) { const f = p.querySelector(`[id$="${end}"]`); if (f) return f; } return null; };
  const all = bodies.map(b => { const from = of(b, '_FROM'), time = (of(b, '_FROM') || b).closest('[data-app-section]') || b.parentElement;
    let holder = b; while (holder.parentElement && pane.contains(holder.parentElement) && !STAMP.test([...holder.querySelectorAll('[role=heading]')].map(h => h.textContent).join(' '))) holder = holder.parentElement;
    const at = [...holder.querySelectorAll('[role=heading]')].map(h => stamp(h.textContent)).filter(Boolean).pop() || '';
    return {b, at, from: from ? ((from.querySelector('[aria-label^="From:" i]') || {getAttribute: () => ''}).getAttribute('aria-label') || from.textContent).replace(/^from:\s*/i, '').trim() : '', holder}; });
  const m = all.reduce((a, c) => c.at > a.at ? c : a), subject = pane.querySelector('[role=heading][id$="_SUBJECT"]');
  const old = m.b.querySelector('[id*="reference-message"], [id$="divRplyFwdMsg"], [id$="appendonsend"], .gmail_quote, blockquote[type=cite]');
  let text = m.b.innerText;
  if (old) { const r = document.createRange(); r.selectNodeContents(m.b); r.setEndBefore(old); const d = document.createElement('div'); d.style.cssText = 'position:fixed;left:0;top:0;width:600px';
    d.append(r.cloneContents()); document.body.append(d); text = d.innerText; d.remove(); }
  const files = [...m.holder.querySelectorAll('[id$="_ATTACHMENTS"] [role=option]')].map(o => (o.querySelector('[title]') || {title: ''}).title).filter(Boolean);
  return {subject: subject ? subject.title || subject.textContent.trim() : '', from: m.from, at: m.at, text: text.trim(), files};
})()"""
# The email being written: who it is to, its subject, its text, and whether it could go.
_EDITOR = r"""((follow, checked, id) => {
  const shown = e => e.getClientRects().length > 0;
  const body = [...document.querySelectorAll('[role=textbox][contenteditable=true]')].find(e => shown(e) && /message body/i.test(e.getAttribute('aria-label') || ''));
  const subject = [...document.querySelectorAll('input')].find(e => shown(e) && /subject/i.test(e.getAttribute('aria-label') || e.placeholder || ''));
  const buttons = [...document.querySelectorAll('button')].filter(e => shown(e) && /^send$/i.test((e.getAttribute('aria-label') || e.title || e.textContent).trim().replace(/\s*\(.*\)$/, '')));
  const send = buttons[0];
  // The boxes with the people have only the buttons To, Cc and Bcc beside them to go by. The email being answered names people too,
  // so only what is in the same part of the page as the text being written counts.
  const to = [];
  for (const b of body ? document.querySelectorAll('button, [role=button]') : []) {
    if (!shown(b) || !/^(to|cc|bcc)$/i.test((b.getAttribute('aria-label') || b.textContent).trim())) continue;
    let e = b;
    while (e.parentElement && ![body, subject, send].some(x => x && e.parentElement.contains(x))) e = e.parentElement;
    if (e.parentElement && !e.parentElement.querySelector('[role=document]') && !to.some(x => x.contains(e))) to.push(e);
  }
  // Each person in those boxes is a piece of its own that can't be typed in: a name, or an address if Outlook knows no name.
  const people = to.flatMap(e => [...e.querySelectorAll('[contenteditable=true] [contenteditable=false]')]).filter(e => shown(e) && !e.parentElement.closest('[contenteditable=false]'))
    .map(e => [e.getAttribute('aria-label') || '', e.innerText || '', ...(follow ? [e.title] : [])]);
  const writing = {body: body ? body.innerText : null, people, to: to.map(e => e.innerText + ' ' + [...e.querySelectorAll('[title], [aria-label]')].map(x => (x.title || '') + ' ' + (x.getAttribute('aria-label') || '')).join(' ')).join(' '),
    subject: subject ? subject.value : null, send: !!send && !send.disabled};
  if (!checked) return writing;
  // Compare and click in one browser turn. Never search the page again for another Send button.
  if (!body || buttons.length !== 1 || !writing.send || send.closest('[role=document]') ||
      Object.keys(writing).some(k => JSON.stringify(writing[k]) !== JSON.stringify(checked[k]))) return false;
  const rows = [...document.querySelectorAll('[role=option][data-convid]')].filter(shown);
  if (rows.filter(r => r.dataset.convid === id).length !== 1 ||
      rows.some(r => r.getAttribute('aria-selected') === 'true' && r.dataset.convid !== id)) return false;
  let editor = body;
  while (editor && !editor.contains(send)) editor = editor.parentElement;
  if (!editor || editor.querySelector('[role=document], [role=option], [id$="_ATTACHMENTS"]') ||
      body.querySelector('a, img, iframe, [hidden], [contenteditable=false]')) return false;
  send.click();
  return true;
})"""
WRITING = _EDITOR + "()"
FOLLOW_UP = _EDITOR + "(true)"
INTO_BODY = r"""(() => { const b = [...document.querySelectorAll('[role=textbox][contenteditable=true]')].find(e => e.getClientRects().length && /message body/i.test(e.getAttribute('aria-label') || ''));
  if (!b) return false; b.focus(); const r = document.createRange(); r.selectNodeContents(b); r.collapse(true); const s = getSelection(); s.removeAllRanges(); s.addRange(r); return true; })()"""
# Select the entire new reply, including any automatic signature. Only the words read back should go.
REPLACE_BODY = INTO_BODY.replace("r.collapse(true);", "")
ONLINE = r"""navigator.onLine && ![...document.querySelectorAll('[role=alert], [role=status]')].some(
  e => /offline|disconnected|trying to connect|not connected/i.test(e.innerText))"""
SWITCH_INBOX = r"""(() => {
  const tabs = [...document.querySelectorAll('[role=tab]')].filter(t => t.getClientRects().length && /^(Focused|Other)$/.test(t.innerText.trim()));
  if (!tabs.length) return '';
  const next = tabs.find(t => t.getAttribute('aria-selected') !== 'true');
  if (tabs.length !== 2 || !next || !tabs.some(t => t.getAttribute('aria-selected') === 'true')) return null;
  next.click(); return next.innerText.trim();
})()"""
INBOX_TAB = """[...document.querySelectorAll('[role=tab][aria-selected=true]')].find(t => /^(Focused|Other)$/.test(t.innerText.trim()))?.innerText.trim()"""
SEARCH = r"""(() => { const b = document.querySelector('#topSearchInput, input[role=combobox][aria-label^="Search" i], input[placeholder="Search"]'); if (!b) return false; b.focus(); b.select(); return true; })()"""


def _flat(s: str) -> str:
    return re.sub(r"[\s\u200b-\u200f\ufeff]+", "", s or "")


def _spelled(address: str, name: str) -> bool:
    """Whether an address is plainly this name's, as sara.haddad@school.edu is Sara Haddad's."""
    words = re.findall(r"[^\W\d_]+", name.lower())
    parts = [p for p in re.split(r"[._\-]+", address.lower().partition("@")[0]) if p]
    return len(parts) > 1 and all(p in words for p in parts)


def goes_to(shown: list[list[str]], people: list[tuple[str, str]], more: bool = False) -> bool:
    """Whether the people in Outlook's boxes are exactly these (address, name), each by their whole address or whole name.
    more: others may be there too, as in a reply to everyone. False when it can't be told."""
    left = []
    for one in shown:  # the name has a line of its own, between little pictures that are letters of Outlook's own font
        lines = [re.sub(r"[\ue000-\uf8ff]", "", line) for said in one for line in said.splitlines()]
        addresses = {x.lower() for line in lines for x in re.findall(r"[^\s<>;,()\[\]\"']+@[^\s<>;,()\[\]\"']+", line)}
        left.append((lines, addresses, {_flat(line).lower() for line in lines} - {""}))
    for address, name in people:
        # Two people can share a name. Use it only when Outlook hides the address.
        one = next((x for x in left if x[1] == {_flat(address).lower()}), None)
        if one is None:
            matches = [x for x in left if _flat(name).lower() in x[2]]
            if len(matches) > 1:
                return False
            one = next((x for x in matches if not any("@" in line for line in x[0])), None)
        if one is None and "@" in (name or address):  # only an address was given, and Outlook shows the name it knows for it
            one = next((x for x in left if not any("@" in line for line in x[0]) and any(_spelled(address, line) for line in x[0])), None)
        if one is None:
            return False
        left.remove(one)
    return bool(people) and (more or not left)


def _at(row: dict) -> datetime:
    try:
        return datetime.fromisoformat(row["at"])
    except ValueError:
        return datetime.now()


def newest(rows: list[dict]) -> list[dict]:
    """In order of time: pinned emails come first on the page, however old."""
    return sorted(rows, key=lambda r: r["at"], reverse=True)


def fits(row: dict, query: str, whole: bool = False) -> bool:
    """Whether every word asked for is in who an email is from (or to) or in its subject. Arabic letters are compared whole.
    whole: as a word of its own, not inside another, as Ali is in Khalil."""
    from .messages import _fold, _lookup

    if "@" in (query or ""):
        return query.strip().lower() in row["address"].lower()
    words = _lookup(_TITLE.sub("", (query or "").strip()))
    if not words:
        return _fold(query or "") in _fold(f"{row['who']} {row['subject']}")
    there = _lookup(f"{row['who']} {row['address'].replace('.', ' ').replace('@', ' ')} {row['subject']}")
    there = there if whole or arabic_names.arabic(" ".join(words)) else " ".join(there)
    return all(w in there for w in words)


class _NoAddress(ActionError):
    """A successful search with no match, unlike a sign-in, a failure or several matches."""


class BrowserMail:
    """The waiting and reporting common to Outlook and Gmail. Each site owns its page and its send checks."""

    def __init__(self, chrome, site, sleep, load_seconds, send_seconds, settle):
        self.chrome, self.site, self.sleep = chrome, site, sleep
        self.load_seconds, self.send_seconds, self.settle = load_seconds, send_seconds, settle

    def _until(self, look, seconds: float):
        """look() until it gives something. The page can be between two addresses, which is an error of its own."""
        stop = time.monotonic() + seconds
        while True:
            try:
                got = look()
            except PageError:
                got = None
            if got or time.monotonic() > stop:
                return got
            self.sleep(0.2)

    def _said(self, r: dict) -> str:
        return f"{r['who'] or 'someone'}, about {r['subject'] or 'nothing in particular'}, {_when(_at(r))}"

    def _summary(self, total, rows, count, lead="You have"):
        head = f"{lead} {_plural(total, 'unread email')}."
        lines = [self._said(r) for r in rows[:count]]
        if not lines:
            return head
        lead = "The latest is from " if len(lines) == 1 else f"The latest {len(lines)}: from "
        return f"{head} {lead}" + "; from ".join(lines) + "."

    @staticmethod
    def _since(rows, since, most):
        return [{"id": f"{r['id']} {r['at']}", "sender": r["who"], "address": r["address"], "subject": r["subject"], "at": _at(r),
                 "important": r["important"], "bulk": bool(re.search(r"no-?reply|newsletter|notifications?@", r["address"], re.I))}
                for r in rows if _at(r) >= since][:most]


class WebMail(BrowserMail):
    def __init__(self, chrome, site: str = SITE, sleep=time.sleep, load_seconds: float = LOAD_SECONDS, send_seconds: float = SEND_SECONDS, settle: float = 0.4):
        super().__init__(chrome, site, sleep, load_seconds, send_seconds, settle)
        self._draft: dict | None = None  # {to, name, subject, body, reply: a row or None, everyone}, waiting for "send it"
        self._shown: dict | None = None  # the same, kept after a "no" so that a change can go into it
        self._last: Sending | None = None
        self._unread: tuple[float, datetime, list[dict]] | None = None
        self._last_read: dict | None = None
        self.read_at = 0.0  # when that was read out
        self._rows: dict[str, dict] = {}  # emails given to others by an id, to reply to
        self._mine = False  # see _write
        self.which: WhichOne | None = None  # the people a name in the email just written fits, when it fits several
        self._asked_to_sign_in = False  # a window to sign in in was opened, and they may have used another account there

    # ---------- the page ----------
    @contextmanager
    def _page(self, folder: str = "inbox", patient: bool = False, path: str = "", ask: bool = True):
        """The page, with the list of emails there. ask: open a window to sign in in, if that is needed."""
        if self.site == SITE and self._kind() == PERSONAL:
            self.site = PERSONAL
        try:
            with slow_internet.application(), self.chrome.page(patient=patient, **({} if ask else {"spare": True})) as page:
                page.call("Emulation.setDeviceMetricsOverride", width=1400, height=1600, deviceScaleFactor=1, mobile=False)
                if path:
                    page.go(self.site + path)
                else:
                    visit(page, self.site + FOLDERS[folder])
                    try:
                        self._ready(page)
                    except _SignedOut:  # of the site for schools and companies. A personal account's email is at another
                        # Someone whose email was at the first is only signed out: the personal account in that browser isn't what they ask about.
                        if self.site != SITE or self._kind() == SITE and not self._asked_to_sign_in:
                            raise
                        visit(page, PERSONAL + FOLDERS[folder])
                        self._ready(page)
                yield page
        except _SignedOut:
            if not ask:
                raise
            opened, self._asked_to_sign_in = self.site, not patient
            if self.site == PERSONAL:  # they may sign in with a school's this time, so the next look begins at the first again
                self.site = SITE
                self._kind_file.unlink(missing_ok=True)
            if not patient:
                self.chrome.open(opened + "/mail/", sign_in=True)
            raise ActionError(SIGN_IN) from None
        except ChromeError as e:
            raise ActionError(str(e)) from e
        except PageError as e:
            print(f"[mail] {e}")
            raise ActionError(or_offline(LOST)) from e

    def front(self) -> str:
        """The address of their inbox."""
        return (PERSONAL if self.site == SITE and self._kind() == PERSONAL else self.site) + FOLDERS["inbox"]

    def window_opened(self, url: str):
        """They asked for a window at `url`. If that is Outlook's, they may sign in to another account there."""
        if re.search(r"(?:^|\.)(?:outlook|hotmail)\.", urlsplit(url).hostname or ""):
            self._asked_to_sign_in = True

    @property
    def _kind_file(self) -> Path:
        """Says which of the two sites their email is at, once that has been seen."""
        return Path(self.chrome.folder) / "jarvis-personal-mail.txt"

    def _kind(self) -> str:
        try:
            return self._kind_file.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""

    def _found_at(self, site: str):
        self.site, self._asked_to_sign_in = site, False
        if self._kind() != site:
            try:
                self._kind_file.parent.mkdir(parents=True, exist_ok=True)
                self._kind_file.write_text(site, encoding="utf-8")
            except OSError as e:
                print(f"[mail] couldn't note where their email is: {e.__class__.__name__}")

    def _signed_out(self, state: dict) -> bool:
        return bool(re.search(r"(?:^|\.)(?:login|account)\.|microsoftonline|^(?!outlook\.)(?:.+\.)?live\.com$|^(?:www\.)?microsoft\.com$", state["host"])) or (state["password"] and not state["ready"])

    def _ready(self, page):
        def look():
            s = page.eval(STATE)
            return s if s["rows"] or (s["ready"] and s["empty"]) else None
        signed_out = 0
        stop = time.monotonic() + self.load_seconds
        while time.monotonic() < stop:
            here = self._until(look, 1)
            if here:
                if not here["list"] and here["lang"] and not here["lang"].lower().startswith("en"):
                    raise ActionError(NOT_ENGLISH)
                if self.site in (SITE, PERSONAL):
                    self._found_at(PERSONAL if here["host"] == urlsplit(PERSONAL).netloc else SITE)
                return
            try:
                signed_out = signed_out + 1 if self._signed_out(page.eval(STATE)) else 0
            except PageError:
                continue
            if signed_out >= 4:  # it passes through there on its way in, too
                raise _SignedOut
        raise ActionError(or_offline(LOST))

    def _settled(self, page, changed=lambda rows: True, seconds: float = 10) -> dict:
        """The list, once it has stopped changing."""
        seen, same, stop = None, 0, time.monotonic() + seconds
        while time.monotonic() < stop:
            self.sleep(self.settle)
            try:
                s = page.eval(STATE)
            except PageError:
                continue
            ids = [(r["id"], r["subject"]) for r in s["rows"]]
            same = same + 1 if ids == seen else 0
            seen = ids
            if same >= 2 and (s["rows"] or s["empty"]) and changed(s["rows"]):
                return s
        return page.eval(STATE)

    def _more(self, page, rows: list[dict], enough) -> list[dict]:
        """Scroll down the list until enough(rows), its end, or FAR rows. It only keeps what is near the screen."""
        found = {r["id"]: r for r in rows}
        while found and not enough(list(found.values())) and len(found) < FAR:
            before = len(found)
            page.eval(DOWN)
            for r in self._settled(page, seconds=4)["rows"]:
                found.setdefault(r["id"], r)
            if len(found) == before:
                break
        return list(found.values())

    def _press(self, page, like: str, within: str = "", seconds: float = 5) -> bool:
        return bool(self._until(lambda: page.eval(f"{PRESS}({json.dumps(like)}, {json.dumps(within)})"), seconds))

    @staticmethod
    def _send_once(page):
        # _press polls through PageError. A lost reply to Send must never lead to a second click.
        like = r"^send(?: \(.*\))?$"
        result = page.eval(f'{PRESS}({json.dumps(like)}, "")')
        if not isinstance(result, bool):
            raise PageError("No receipt for Send")
        return result

    def _only_unread(self, page) -> dict:
        """The list showing only what is unread. As it was if that can't be done."""
        if self._press(page, "^filter$") and self._press(page, "^unread$"):
            return self._settled(page, lambda rows: all(r["unread"] for r in rows))
        return page.eval(STATE)

    def _find(self, page, query: str, count: int, folder: str = "inbox") -> list[dict]:
        """The newest emails that fit, from the list as it is and then from Outlook's own search."""
        rows = page.eval(STATE)["rows"]
        found = [r for r in rows if fits(r, query)]
        if not (query or "").strip():
            return newest(self._more(page, rows, lambda all_: len(all_) >= count + 3))[:count]
        if folder != "inbox":
            found = [r for r in self._more(page, rows, lambda all_: sum(fits(r, query) for r in all_) >= count) if fits(r, query)]
        elif len(found) < count or (count == 1 and not fits(newest(found)[0], query, whole=True)):
            words = _TITLE.sub("", query.strip()).replace('"', " ")
            self._ask_outlook(page, words)
            before = [r["id"] for r in rows]
            looked = self._settled(page, lambda now: [r["id"] for r in now] != before)["rows"]
            known = {(r["id"], r["at"]) for r in found}
            found += [r for r in looked if fits(r, query) and (r["id"], r["at"]) not in known]
        found = newest(found)
        if count == 1 and found and not fits(found[0], query, whole=True):  # someone of just that name comes before Khalil for Ali
            found = [r for r in found if fits({**r, "subject": ""}, query, whole=True)] or found
        return found[:count]

    def _ask_outlook(self, page, words: str):
        """Search for this in Outlook's own box. For a moment after the page opens, what is typed there is lost."""
        def typed():
            if not page.eval(SEARCH):
                return False
            page.call("Input.insertText", text=words)
            self.sleep(0.15)
            return page.eval(SEARCH + " && document.activeElement.value") == words
        if not self._until(typed, 6):
            raise ActionError("I couldn't type in Outlook's search box just now. Try again in a minute.")
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r" if kind == "keyDown" else "")

    def _open(self, page, row: dict) -> dict:
        """Open an email in the reading pane, and what it says."""
        bare = lambda s: re.sub(r"^(?:(?:re|fw|fwd)[:\s]+)+", "", (s or "").strip().lower())

        def look():
            m = page.eval(OPENED)
            return m if m and bare(m["subject"]) == bare(row["subject"]) else None  # not the one that was open before
        m = None
        for _ in range(3):  # a layer covers the list for a moment as it loads, and the rows still move after that
            where = self._until(lambda: page.eval(f"{ROW}({json.dumps(row['id'])})"), 5)
            if where:
                for kind in ("mousePressed", "mouseReleased"):
                    page.call("Input.dispatchMouseEvent", type=kind, x=where["x"], y=where["y"], button="left", clickCount=1)
            if (m := self._until(look, 5)):
                break
        if not m:
            raise ActionError(f"I found the email from {row['who']}, but it wouldn't open.")
        def whole():  # who it is from and what is attached come a moment after the text
            now = page.eval(OPENED)
            return now if now and now["from"] and (now["files"] or not row["attached"]) else None
        return self._until(whole, 2.5) or page.eval(OPENED) or m

    # ---------- reading ----------
    @property
    def set_up(self) -> bool:
        """Whether the user has ever used his Chrome, so that there may be a sign-in."""
        return Path(self.chrome.folder).is_dir()

    def check(self) -> bool:
        """Whether he is still signed in, with no window opened for it. Raises where there is no telling."""
        try:
            with self._page(ask=False):
                return True
        except _SignedOut:
            return False

    def unread(self, count: int = 5) -> str:
        count = max(1, min(count or 5, 10))
        with self._page() as page:
            state = page.eval(STATE)
            total, rows = state["unread"], [r for r in state["rows"] if r["unread"]]
            if total > len(rows) and len(rows) < count:
                rows = [r for r in self._only_unread(page)["rows"] if r["unread"]] or rows
        rows = newest(rows)
        total = max(total, len(rows))
        if not total:
            if not state["known"]:
                raise ActionError(CHANGED)
            return "Your inbox is clear. No unread emails."
        return self._summary(total, rows, count)

    def unread_since(self, since: datetime, most: int = 40, launch: bool = True) -> list[dict] | None:
        """As in outlook.py. None when he isn't signed in or his Chrome is in use: this is for the briefing and the
        heads-ups, which must not open a window by themselves."""
        if not self.set_up:
            return None
        if not (self._unread and time.monotonic() - self._unread[0] < KEPT and self._unread[1] <= since):
            try:
                with self._page(patient=True) as page:
                    state = page.eval(STATE)
                    if state["unread"] > sum(r["unread"] for r in state["rows"]):
                        state = self._only_unread(page)
                    old = lambda rows: len(rows) > 3 and all(_at(r) < since for r in rows[-3:])  # not a pinned one at the top
                    rows = self._more(page, state["rows"], lambda all_: old(all_) or len(all_) >= most) if state["rows"] else []
            except ActionError as e:
                print(f"[mail] {e}")
                return None
            self._unread = (time.monotonic(), since, newest([r for r in rows if r["unread"]]))
        return self._since(self._unread[2], since, most)

    def search(self, query: str, count: int = 5, where: str = "") -> str:
        where, count = (where or "").strip().lower(), max(1, min(count or 5, 10))
        if where == "outbox":
            raise ActionError("Outlook on the web has no Outbox I can look in. I can look in your inbox, Sent Items or Drafts.")
        places = [where] if where in FOLDERS else ["inbox", "sent"]
        parts = []
        with self._page(places[0]) as page:
            for place in places:
                if place != places[0]:
                    self._go(page, place)
                found = self._find(page, query, count, place)
                if found:
                    to = "from" if place == "inbox" else "to"
                    parts.append(f"In {PLACES[place][1]}: " + "; ".join(f"{to} {r['who'] or 'nobody yet'}, about {r['subject'] or 'nothing'}, {_when(_at(r))}" for r in found) + ".")
        looked = " or ".join(PLACES[p][1] for p in places)
        return " ".join(parts) or f"I found no emails{f' matching {query}' if query else ''} in {looked}."

    def _go(self, page, folder: str):
        visit(page, self.site + FOLDERS[folder])
        self._ready(page)
        self._settled(page, seconds=4)

    def read(self, query: str = "") -> str:
        with self._page() as page:
            found = self._find(page, query, 1)
            if not found:
                return f"I found no email matching {query}." if query else "Your inbox is empty."
            m = self._open(page, found[0])
            if found[0]["unread"]:
                self._mark_read(page, found[0])
        self._last_read, self._unread, self.read_at = {**found[0], "start": m["text"], "unread": False}, None, time.time()
        files = f" {_plural(len(m['files']), 'file')} attached." if m["files"] else ""
        body = _clean_body(m["text"])
        return (f"From {m['from'] or found[0]['who']}, {_when(_at(found[0]))}, subject {m['subject'] or 'none'}. "
                f"It says: {body or 'nothing, apart from attachments.'}{files if body else ''}")

    def _whole(self, r: dict) -> dict:
        id = f"{r['id']} {r['at']}"
        self._rows[id] = r
        return {"id": id, "sender": r["who"] or "someone", "address": r["address"], "subject": r["subject"], "at": _at(r), "body": _clean_body(r["start"], 1500)}

    def newest_email(self, query: str = "") -> dict | None:
        """As in outlook.py. Of one not read yet, only the start that the list shows, as opening it could mark it as read."""
        if not query and self._last_read:
            return self._whole(self._last_read)
        with self._page() as page:
            found = self._find(page, query, 1)
            if found and not found[0]["unread"]:
                found[0]["start"] = self._open(page, found[0])["text"] or found[0]["start"]
        return self._whole(found[0]) if found else None

    def between(self, name: str, most: int = 4) -> list[dict]:
        """As in outlook.py, with only the start of each email, which the list shows. None is opened."""
        from .messages import named

        out = []
        with self._page() as page:
            for folder in ("inbox", "sent"):
                if folder != "inbox":
                    self._go(page, folder)
                found = [(r, [n for n in (n.strip() for n in r["who"].split(";")) if named(n, name)]) for r in self._find(page, name, 3 * most, folder)]
                out += [{"mine": folder == "sent", "who": who, "subject": r["subject"], "at": _at(r), "body": _clean_body(r["start"], 1500)} for r, who in found if who and r["at"]][:most]
        return out

    @staticmethod
    def _talk(r: dict) -> str:
        return re.sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", r["subject"].strip().lower())

    def _recent(self, page, since: datetime) -> list[dict]:
        """The rows of the open folder that came after `since`, newest first."""
        old = lambda rows: len(rows) > 3 and all(_at(r) < since for r in rows[-3:])  # noqa: E731  not a pinned one at the top
        rows = page.eval(STATE)["rows"]
        return newest([r for r in self._more(page, rows, old) if r["at"] and _at(r) >= since])

    # ---------- waiting for a reply (chase_emails.py) ----------
    @staticmethod
    def _sent_row(r: dict) -> Sent | None:
        # A Sent Items row with several names but only one visible address isn't a safe target.
        address = r["address"].strip()
        if (r["id"] and r["at"] and r["who"] and ";" not in r["who"]
                and re.fullmatch(r"[^\s<>;,@]+@[^\s<>;,@]+", address) and not NO_REPLY.search(address)):
            return Sent(r["id"], r["who"], address, r["subject"], datetime.fromisoformat(r["at"]).isoformat())

    def sent_mail(self) -> list[Sent]:
        with self._page("sent", ask=False) as page:
            rows = self._watch_rows(page, lambda rows: len(rows) >= 50)
            return [s for r in newest(rows)[:50] if (s := self._sent_row(r))]

    def _watch_rows(self, page, enough):
        state = self._settled(page)
        if not state["rows"] and not state["empty"]:
            raise ActionError(LOST)
        rows = self._more(page, state["rows"], enough)
        if not page.eval(ONLINE) or any(not r["id"] or not r["at"] for r in rows):
            raise ActionError(LOST)
        for row in rows:
            datetime.fromisoformat(row["at"])  # _at's fallback to "now" cannot prove a reply
        return rows

    def mail_responses(self, sent: list[Sent]) -> list[str]:
        """A fresh page, never the unread cache. Verify Sent Items too, in case the account changed."""
        ids = {s.conversation for s in sent}
        since = min(s.at for s in sent)

        def enough(rows):
            return len(rows) >= 3 and all(_at(r) < since for r in rows[-3:])

        with self._page("sent", patient=True, ask=False) as page:
            originals = self._watch_rows(page, lambda rows: ids <= {r["id"] for r in rows})
            self._go(page, "inbox")
            lists = [self._watch_rows(page, enough)]
            # Outlook remembers which tab was selected. Either list can be the second one.
            tab = page.eval(SWITCH_INBOX)
            if tab is None:
                raise ActionError(LOST)
            if tab:
                # _settled can time out with the old rows still visible under the new tab.
                changed = lambda rows: rows != lists[0][:len(rows)] if rows else bool(lists[0])
                other = self._settled(page, changed)
                if page.eval(INBOX_TAB) != tab or not changed(other["rows"]):
                    raise ActionError(LOST)
                lists.append(self._watch_rows(page, enough))
        rows = [r for group in lists for r in group]

        def response(s):
            original = next((r for r in originals if r["id"] == s.conversation), None)
            if not original or not (current := self._sent_row(original)) or current.address.lower() != s.address.lower():
                return "unknown"
            if current != s:
                return "another" if current.at > s.at else "unknown"
            covered = all(len(group) < FAR or all(_at(r) < s.at for r in group[-3:]) for group in lists)
            result = "waiting" if covered else "unknown"
            for r in rows:
                if r["id"] != s.conversation or _at(r) < s.at:
                    continue
                if r["address"].lower() != s.address.lower():
                    result = "unknown"
                elif automatic(r["subject"], r["start"]):
                    if result == "waiting":
                        result = "automatic"
                else:
                    return "reply"
            return result
        return [response(s) for s in sent]

    def follow_up(self, sent: Sent, body: str) -> str:
        """Only after the read-back and yes. Keep any unrelated draft out of this."""
        with self._page("sent", ask=False) as page:
            rows = self._watch_rows(page, lambda rows: any(r["id"] == sent.conversation for r in rows))
            row = next((r for r in rows if self._sent_row(r) == sent), None)
            if not row:
                raise NotSent(LOST)
            d = {"people": [(sent.address, sent.who)], "subject": sent.reply_subject, "body": body,
                 "reply": row, "everyone": False, "follow_up": True}
            try:
                checked = self._write(page, d)
            except ActionError as e:
                raise NotSent(LOST) from e
            sending = self._last = Sending(sent.who, sent.reply_subject, follow_up=sent)
            # _press retries on a lost response. The first click may already have sent it.
            if not page.eval(f"{_EDITOR}(true, {json.dumps(checked)}, {json.dumps(sent.conversation)})"):
                raise NotSent(LOST)
            self._until(lambda: page.eval(WRITING)["body"] is None, self.send_seconds)
            return self._look(page, sending)

    def unanswered(self, since: datetime, most: int = 20) -> list[dict]:
        """As in outlook.py, with only the start of each email, which the list shows. None is opened."""
        talk = self._talk
        with self._page() as page:
            came = self._recent(page, since)
            self._go(page, "sent")
            sent = self._recent(page, since)
        found, seen = [], set()
        for r in came:
            if talk(r) in seen:
                continue
            seen.add(talk(r))
            if any((s["id"] == r["id"] or talk(s) == talk(r)) and s["at"] >= r["at"] for s in sent) or NO_REPLY.search(r["address"]):
                continue
            found.append(self._whole(r))
        return found[:most]

    # ---------- the whole inbox in one go (inbox.py) ----------
    def newsletter_pages(self, since, most, go_on):
        """Read only visible rows, including Sent Items. Don't open mail or bring up a sign-in window."""
        def pages(page):
            seen = set()
            rows = page.eval(STATE)["rows"]
            while rows and go_on():
                fresh = []
                for r in rows:
                    if r["id"] not in seen:
                        seen.add(r["id"])
                        if r["at"] and _at(r) >= since:
                            fresh.append(r)
                    if len(seen) >= most:
                        break
                yield fresh
                if (not go_on() or len(seen) >= most or
                        len(rows) >= 3 and all(r["at"] and _at(r) < since for r in rows[-3:])):
                    break
                page.eval(DOWN)
                rows = self._settled(page, seconds=4)["rows"]
                if all(r["id"] in seen for r in rows):
                    break

        with self._page("sent", ask=False) as page:
            written, topics = set(), set()
            for rows in pages(page):
                written.update(r["id"] for r in rows)
                topics.update(self._talk(r) for r in rows)
            if not go_on():
                return
            self._go(page, "inbox")
            for rows in pages(page):
                yield [{"id": r["id"], "sender": r["who"] or r["address"], "address": r["address"],
                        "at": _at(r), "subject": r["subject"], "body": r["start"], "unread": r["unread"],
                        "web": True, "bulk": False, "important": r["important"] or r.get("attached"),
                        "mine": r["id"] in written or self._talk(r) in topics, "answered": False}
                       for r in rows]

    def whole_inbox(self, since: datetime, most: int = 40) -> list[dict]:
        """As in outlook.py, with only the start of each email, which the list shows. None is opened. The list doesn't say what is from a mailing list."""
        with self._page() as page:
            came = self._recent(page, since)
            self._go(page, "sent")
            sent = self._recent(page, since)
        found, seen = [], []
        for r in came[:most]:
            same = lambda x: x["id"] == r["id"] or (self._talk(x) == self._talk(r) and (x["address"] or x["who"]).lower() == (r["address"] or r["who"]).lower())  # noqa: E731,B023
            mine = [s["at"] for s in sent if same(s)]
            found.append({**self._whole(r), "bulk": False, "important": r["important"], "unread": r["unread"], "answered": any(at >= r["at"] for at in mine),
                          "mine": bool(mine), "newest": not any(same(x) for x in seen), "elsewhere": ""})
            seen.append(r)
        return found

    def answer(self, mail: dict, body: str) -> str:
        """As in outlook.py. send_kept makes sure that it goes to the sender alone."""
        row = self._rows.get(mail["id"])
        if row is None:
            raise ActionError("I can't find it any more")
        return self.send_kept({"people": [(row["address"], row["who"])], "subject": row["subject"], "body": body, "reply": row, "everyone": False})

    def _menu(self, page, row: dict, *names: str) -> bool:
        """Right click on that email, and press these in the menu, one after the other. The email isn't opened."""
        rows = page.eval(STATE)["rows"]
        same = lambda all_: next((r for r in all_ if (r["id"], r["subject"], r["at"]) == (row["id"], row["subject"], row["at"])), None)  # noqa: E731
        if not same(rows) and not same(self._more(page, rows, same)):
            raise ActionError("it isn't there any more")
        where = self._until(lambda: page.eval(f"{ROW}({json.dumps(row['id'])})"), 5)
        if not where:
            raise ActionError("I couldn't reach it on the page")
        for kind in ("mousePressed", "mouseReleased"):
            page.call("Input.dispatchMouseEvent", type=kind, x=where["x"], y=where["y"], button="right", clickCount=1)
        self.sleep(0.2)
        still = page.eval(f"{WHERE}({json.dumps(row['id'])})")  # the list moves when an email comes in, and the menu may be another one's
        if still and max(abs(still["x"] - where["x"]), abs(still["y"] - where["y"])) < 3 and all(self._press(page, name, "[role=menu]") for name in names):
            return bool(self._until(lambda: not same(page.eval(STATE)["rows"]), 8))
        for kind in ("keyDown", "keyUp"):  # close the menu again
            page.call("Input.dispatchKeyEvent", type=kind, key="Escape", code="Escape", windowsVirtualKeyCode=27)
        return False

    def put_away(self, mails: list[dict], folder: str, go_on=lambda: True) -> tuple[list[dict], list[tuple[dict, str]], str]:
        """As in outlook.py, but into Outlook's own Archive, which is one press there and needs no folder to be made."""
        gone, left, there = [], [], None
        try:
            there = self._to_archive(mails, go_on, gone, left)
        except (ActionError, ChromeError, OSError) as e:
            if not gone:
                raise
            print(f"[mail] couldn't look in the Archive: {e}")
        except Exception as e:
            if not gone:
                raise ActionError("Outlook didn't answer") from e
            print(f"[mail] couldn't look in the Archive: {e.__class__.__name__}")
        self._unread = None
        done = [m for m, _ in [*gone, *left]]
        left += [(m, "Outlook stopped answering") for m in mails if not any(m is x for x in done)]
        # All that left the inbox can be looked for again, also what wasn't seen there.
        sure = there is not None and all(r["id"] in there for _, r in gone)
        return [{**{k: r[k] for k in ("id", "subject", "at")}, "sender": m["sender"]} for m, r in gone], left, "your Archive" if sure else "your Archive, though I couldn't see all of it there"

    def _to_archive(self, mails: list[dict], go_on, gone: list, left: list) -> set:
        """Archive these, filling in `gone` and `left` on the way. The ids then seen in the Archive."""
        with self._page() as page:
            for mail in mails:
                row = self._rows.get(mail["id"])
                why = "you stopped me" if not go_on() else "I can't find it any more" if row is None else ""
                try:
                    if not why and not self._menu(page, row, "^archive$"):
                        why = "Outlook wouldn't move it"
                except (ActionError, PageError) as e:
                    why = str(e) if isinstance(e, ActionError) else "Outlook wouldn't move it"
                left.append((mail, why)) if why else gone.append((mail, row))
            if not gone:
                return set()
            self.sleep(1)
            self._go(page, "archive")
            want = {r["id"] for _, r in gone}
            return {r["id"] for r in self._more(page, page.eval(STATE)["rows"], lambda all_: want <= {r["id"] for r in all_})}

    def put_back(self, moved: list[dict], folder: str) -> list[dict]:
        left = []
        with self._page("archive") as page:
            for e in moved:
                try:
                    if self._menu(page, e, "^move( to)?$", "^inbox$"):
                        continue
                except (ActionError, PageError) as x:
                    print(f"[mail] {x}")
                left.append(e)
        self._unread = None
        return left

    def _mark_read(self, page, row: dict):
        """Opening an email isn't enough. Every unread row has this button, and closing the page before Outlook has saved it undoes it."""
        before = page.eval(STATE)["unread"]
        if self._press(page, "^mark as read$", f'[data-convid="{row["id"]}"]', seconds=1):
            self._until(lambda: page.eval(STATE)["unread"] < before, 3)
            self.sleep(0.5)

    def save_attachments(self, query: str, where: str = "", only: str = "", folder: Path | None = None) -> tuple[str, list[Path]]:
        folder = folder or _downloads()
        folder.mkdir(parents=True, exist_ok=True)
        where = where if where in FOLDERS else "inbox"
        want = re.findall(r"\w+", (only or "").lower())
        with self._page(where) as page:
            rows = [r for r in self._find(page, query, 10, where) if r["attached"]]
            if not rows:
                raise ActionError(f"I found no email{f' matching {query}' if query else ''} with anything attached.")
            m = self._open(page, rows[0])
            names = [n for n in m["files"] if all(w in n.lower() for w in want)]
            if not names:
                raise ActionError(f"The email {'from' if where == 'inbox' else 'to'} {rows[0]['who']} has nothing called {only} attached." if m["files"] else
                                  "I can see that email has something attached, but not what.")
            import tempfile

            saved = []
            with tempfile.TemporaryDirectory(prefix="jarvis_mail") as here:
                page.call("Browser.setDownloadBehavior", behavior="allow", downloadPath=here)
                for name in names:
                    saved.append(self._download(page, name, Path(here), folder))
        whose = f"{'from' if where == 'inbox' else 'to'} {rows[0]['who']}"
        return f"{whose}, {_when(_at(rows[0]))}", saved

    def _download(self, page, name: str, here: Path, folder: Path) -> Path:
        more = page.eval(r"""(name => { const o = [...document.querySelectorAll('[id$="_ATTACHMENTS"] [role=option]')].find(o => [...o.querySelectorAll('[title]')].some(t => t.title === name));
          const b = o && (o.querySelector('button[aria-haspopup]') || (o.parentElement && o.parentElement.querySelector('button[aria-haspopup]'))); if (b) b.click(); return !!b; })""" + f"({json.dumps(name)})")
        before = set(here.iterdir())
        if not more or not self._press(page, "^download$"):
            raise ActionError("I found the email, but couldn't download what's attached.")
        done = self._until(lambda: next((p for p in here.iterdir() if p not in before and p.suffix not in (".crdownload", ".tmp") and p.stat().st_size), None), 60)
        if not done:
            raise ActionError(f"{name} didn't finish downloading.")
        path = _free(folder / _file_name(name))
        try:
            file_io.copy(done, path)
        except OSError as e:
            raise ActionError(file_io.message(e)) from e
        return path

    # ---------- writing ----------
    def _address(self, name: str) -> tuple[str, str]:
        """(address, name) of someone, from the emails the user has had from them."""
        name = name.strip()
        if "@" in name:  # Outlook may show it as a name, so the name is looked up to check that by, in emails from exactly that address
            with self._page() as page:
                try:
                    found = self._find(page, name, 5)
                except ActionError as e:
                    print(f"[mail] {e}")
                    found = []
            return name, next((r["who"] for r in found if r["address"].lower() == name.lower() and r["who"]), name)
        with self._page() as page:
            rows = [r for r in self._find(page, name, 10) if r["address"] and not re.match(r"(?i)no-?_?reply", r["address"]) and fits({**r, "subject": ""}, name)]
        people = {r["address"].lower(): r["who"] for r in reversed(rows)}
        if not people:
            raise _NoAddress(f"I couldn't find {name} in your emails. What is their address?")
        if len(people) > 1 or arabic_names.different(name, next(iter(people.values()))):
            raise WhichOne(name, list(people.items()))
        return next(iter(people.items()))

    def draft(self, to: str, subject: str, body: str, again: bool = False, show: bool = False) -> str:
        """Kept here, read back, and sent only by send_draft."""
        asked = [p.strip() for p in re.split(r"[;,]| and ", to or "") if p.strip()]
        old = self._shown if again and self._shown and not self._shown["reply"] else None
        people = old["people"] if old and not old.get("contact") and old["asked"] == asked else []
        unknown = False
        missing, self.which = "", None
        if not people:
            try:
                people = [self._address(p) for p in asked]
            except ActionError as e:
                unknown = isinstance(e, _NoAddress) and len(asked) == 1
                missing = str(e)
                self.which = e if isinstance(e, WhichOne) else None
        self._draft = self._shown = {"asked": asked, "people": people, "subject": subject or "", "body": body or "", "reply": None, "everyone": False}
        if missing or not people:
            self._draft = None  # nothing to say yes to yet
        if missing:
            if unknown:
                self._shown["unknown"] = True
            return f"The email is written. {missing}"
        if not people:
            return "The email is written, but it needs someone to send it to. Who is it for?"
        if show:
            self.show_draft()
            return "The draft is open in my Chrome. Shall I send it?"
        to = self._to({"people": [(a, f"{n}, at {a}" if "@" in q and n != a else n) for q, (a, n) in zip(asked, people)]})  # an address is read back as one
        return f"It's to {to}{f', about {subject}' if subject else ''}. {_gist(body)} Shall I send it?"

    @property
    def uses_contacts(self):
        return bool(self._draft and self._draft.get("contact"))

    def try_contacts(self, runner, book):
        """Only an immediate draft for one missing name. Never a lookup for a background job."""
        draft = self._shown
        if not draft or not draft.get("unknown"):
            return None
        who = draft["asked"][0]

        def offer(recipient, label):
            if self._shown is not draft:
                raise ActionError("The draft has changed. Please ask again.")
            # The draft and the planner know the name the user gave. Resolve the
            # actual address again only when sending through Outlook.
            self._draft = self._shown = {**draft, "unknown": False, "people": [("", who)], "contact": recipient}
            address = "address" if label == "email" else f"{label} address"
            subject = draft["subject"]
            msg = f"I found the {address} in Mac Contacts. It's to {who}{f', about {subject}' if subject else ''}. {_gist(draft['body'])} Shall I send it?"
            asked = runner._maybe_send(msg, show=True)
            if asked[0] == "ask":
                runner.bind_message()
            return asked

        return book.lookup(who, "email", offer)

    @staticmethod
    def _to(d: dict) -> str:
        names = [n for _, n in d["people"]]
        return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if names else ""

    def reply(self, query: str, body: str, everyone: bool = False, again: bool = False, show: bool = False, id: str = "") -> str:
        """id: the very email to answer, from unanswered() or newest_email(), rather than the newest that fits `query`."""
        old = self._shown if again and self._shown and self._shown["reply"] else None
        if id:
            if id not in self._rows:
                raise ActionError("I can't find that email any more.")
            row = self._rows[id]
        elif old:
            row = old["reply"]
        else:
            with self._page() as page:
                found = self._find(page, query, 1)
            if not found:
                raise ActionError(f"I couldn't find an email matching {query} to reply to.")
            row = found[0]
        self._draft = self._shown = {"asked": [], "people": [(row["address"], row["who"])], "subject": row["subject"], "body": body or "", "reply": row, "everyone": everyone}
        return f"Your reply{' to everyone' if everyone else ''} to {row['who']}{f', about ' + row['subject'] if row['subject'] else ''}. {_gist(body)} Shall I send it?"

    @property
    def has_draft(self) -> bool:
        return self._draft is not None

    @property
    def out_of_sight(self) -> bool:
        return self._shown is not None

    def discard_draft(self):
        self._draft = None

    def bin_draft(self) -> bool:
        there, self._draft, self._shown = self._shown is not None, None, None
        return there

    @staticmethod
    def _resolved(d):
        if contact := d.get("contact"):
            return {**d, "people": [(contact.value(), d["asked"][0])]}
        return d

    def _compose(self, d: dict) -> str:
        return (f"/mail/deeplink/compose?to={quote(';'.join(a for a, _ in d['people']), safe='')}&subject={quote(d['subject'], safe='')}"
                f"&body={quote(d['body'], safe='')}")

    def show_draft(self) -> bool:
        d = self._shown
        if d is None:
            return False
        if d["reply"]:
            raise ActionError("I can't open a reply in a window before it's sent, but I can read all of it to you or change it.")
        self.chrome.open(self.site + self._compose(self._resolved(d)), sign_in=True)
        return True

    def shown_draft(self) -> dict | None:
        return self._as_told(self._shown) if self._shown and not self._shown["reply"] else None

    def addressed(self) -> dict | None:
        return self._as_told(self._draft) if self._draft else None

    def open_draft(self) -> dict | None:
        self._draft = self._draft or self._shown
        return self._as_told(self._draft) if self._draft else None

    def _as_told(self, d: dict) -> dict:
        return {"to": self._to(d), "subject": d["subject"], "body": d["body"]}

    # ---------- sending ----------
    def send_draft(self) -> str:
        d = self._draft
        if d is None:
            raise ActionError("There's no draft waiting to be sent.")
        if not d["people"]:
            raise ActionError("That email needs someone to send it to. Tell me their address.")
        d = self._resolved(d)
        with self._page(path="" if d["reply"] else self._compose(d)) as page:
            try:
                self._write(page, d)
            except ActionError:
                self._throw_away(page)
                raise
            sending = Sending(self._to(d), d["subject"])
            earlier, self._last = self._last, sending  # known about before it goes, so it isn't offered twice
            try:
                pressed = self._send_once(page)
            except Exception:
                self._draft = self._shown = None
                return self._report(sending)
            if not pressed:
                self._last = earlier
                self._throw_away(page)
                raise ActionError("Outlook wouldn't let me press Send, so it hasn't gone. Say send it to try again.")
            self._draft = self._shown = None
            try:
                gone = self._until(lambda: page.eval(WRITING)["body"] is None or not page.eval(WRITING)["send"], self.send_seconds)
                self._look(page, sending)
            except Exception:
                return self._report(sending)
        return self._report(sending) if gone or sending.state == "sent" else \
            f"I pressed Send on the email to {sending.to}, but Outlook still had it open. Check Sent Items before sending it again."

    # ---------- to go later (later.py) ----------
    def keep_for_later(self) -> dict:
        """The email that is waiting for "send it", with the very addresses it goes to."""
        d = self._draft
        if d is None or not d["people"]:
            raise ActionError("That email needs someone to send it to first.")
        if d.get("contact"):
            raise ActionError("I can't save an address from Mac Contacts for later.")
        self._draft = self._shown = None
        return json.loads(json.dumps({**d, "to": self._to(d)}))

    def send_kept(self, kept: dict) -> str:
        """Send it, leaving any other email being written alone: "sent", or "" when that can't be told. Raises NotSent when nothing has gone."""
        d = {**kept, "people": [tuple(p) for p in kept["people"]]}
        sending, pressed = Sending(self._to(d), d["subject"]), False
        try:
            with self._page(path="" if d["reply"] else self._compose(d)) as page:
                try:
                    self._write(page, d)
                except ActionError:
                    self._throw_away(page)
                    raise
                pressed = True
                if not self._send_once(page):
                    pressed = False
                    self._throw_away(page)
                    raise ActionError("Outlook wouldn't let me press Send.")
                self._until(lambda: page.eval(WRITING)["body"] is None or not page.eval(WRITING)["send"], self.send_seconds)
                self._look(page, sending)
        except Exception as e:
            if not pressed:
                raise NotSent(str(e) if isinstance(e, ActionError) else LOST, again=str(e) != SIGN_IN) from e
            print(f"[mail] {e.__class__.__name__}")
        # Closing the compose window alone isn't a delivery receipt.
        return "sent" if sending.state == "sent" else ""

    # ---------- written and sent by himself (errand_post.py) ----------
    def whose(self, name: str) -> tuple[str, str]:
        """(address, name) of someone, from the emails they have sent. Raises an ActionError that asks when nobody or several fit."""
        if name.strip().lower() in ("me", "myself"):
            raise ActionError("What is your own address?")
        return self._address(name)

    def compose(self, to: tuple[str, str], subject: str, body: str, files=(), reply_to: str = "") -> dict:
        """An email for send_kept, that leaves the one being written with the user alone. reply_to: the id of the email it answers."""
        if files:
            raise ActionError("I can't attach a file from here.")
        if reply_to and reply_to not in self._rows:
            raise ActionError("I can't find that email any more.")
        row = self._rows[reply_to] if reply_to else None
        return {"asked": [], "people": [(row["address"], row["who"]) if row else tuple(to)], "subject": row["subject"] if row else subject, "body": body, "reply": row, "everyone": False}

    def take_back(self, kept: dict):
        """Make it the email being written again, to be changed."""
        self._shown = {k: v for k, v in kept.items() if k != "to"} | {"people": [tuple(p) for p in kept["people"]]}
        self._draft = None

    def _write(self, page, d: dict):
        """Have the email there, ready to go, and check that it is the right one. Nothing is sent here."""
        self._mine = not d["reply"]  # whether what is being written on the page is his, so that he may throw it away
        if d["reply"]:
            here = lambda rows: next((r for r in rows if r["id"] == d["reply"]["id"]), None)
            visible = page.eval(STATE)["rows"]
            row = here(visible)
            if d.get("follow_up") and row and self._sent_row(row) != self._sent_row(d["reply"]):
                raise ActionError(LOST)
            if not row and not d.get("follow_up"):
                row = here(self._find(page, f"{d['reply']['who']} {d['reply']['subject']}", 10))
            if row is None:
                raise ActionError("I can't find the email you're replying to any more, so I haven't sent anything.")
            opened = self._open(page, row)
            if d.get("follow_up") and opened["at"] != row["at"]:
                raise ActionError(LOST)
            if page.eval(WRITING)["body"] is not None:
                raise ActionError("There's a half-written reply in that conversation already, so I've left it alone. Send it or throw it away in Outlook, then ask me again.")
            self._mine = True
            if not self._press(page, "^reply all$" if d["everyone"] else "^reply$", '[role=main][aria-label="Reading Pane"]'):
                raise ActionError("I couldn't open a reply in Outlook, so I haven't sent anything.")
            if not self._until(lambda: page.eval(REPLACE_BODY if d.get("follow_up") else INTO_BODY), 12):
                raise ActionError("I couldn't open a reply in Outlook, so I haven't sent anything.")
            self.sleep(0.5)
            page.call("Input.insertText", text=d["body"])
        else:
            state = self._until(lambda: (lambda w: w if w["body"] is not None else None)(page.eval(WRITING)), self.load_seconds)
            if state is None:
                if self._signed_out(page.eval(STATE)):
                    raise _SignedOut
                raise ActionError(or_offline(LOST))

        def right():
            w = page.eval(FOLLOW_UP if d.get("follow_up") else WRITING)
            mine = w["body"] is not None and _flat(w["body"]).startswith(_flat(d["body"]))
            if d.get("offline"):
                mine = w["body"] is not None and w["body"].replace("\r\n", "\n").strip() == d["body"].replace("\r\n", "\n").strip()
                return mine and goes_to(w["people"], d["people"]) and (d["reply"] or w["subject"] == d["subject"]) and w["send"]
            about = d["reply"] or _flat(w["subject"]) == _flat(d["subject"])
            if d.get("follow_up"):
                mine = w["body"] is not None and w["body"].strip().replace("\r\n", "\n") == d["body"].strip()
                about = w["subject"] == d["subject"]
                # A name-only chip is ambiguous when two addresses share that name.
                lines = [line for chip in w["people"] for field in chip for line in field.splitlines() if "@" in line]
                if any(re.search(r"[\ue000-\uf8ff]", line) for line in lines):
                    return None
                if not lines and any(_flat(r["who"]).casefold() == _flat(row["who"]).casefold()
                                     and r["address"].lower() != row["address"].lower() for r in visible):
                    return None
            if goes_to(w["people"], d["people"], more=d["everyone"]) and mine and about and w["send"]:
                return w
        if not (checked := self._until(right, 12)):
            raise ActionError("The email in Outlook didn't come out as I wrote it, so I haven't sent it.")
        return checked

    def _throw_away(self, page):
        """Outlook keeps a draft from the moment a reply is opened. One of his left there would look half-written by the user."""
        try:
            if self._mine and page.eval(WRITING)["body"] is not None and self._press(page, "^discard$", seconds=3):
                self._press(page, "^(ok|discard|yes)$", "[role=dialog], [role=alertdialog]", seconds=1)
                self._until(lambda: page.eval(WRITING)["body"] is None, 5)
                self.sleep(1)  # so that Outlook has it too
        except PageError as e:
            print(f"[mail] {e}")

    def _look(self, page, s: Sending) -> str:
        """Whether it is in Sent Items: a new one with that subject, from now."""
        self.sleep(1)
        bare = lambda t: re.sub(r"^(?:(?:re|fw|fwd)[:\s]+)+", "", (t or "").strip().lower())
        for _ in range(3):
            self._go(page, "sent")
            rows = page.eval(STATE)["rows"]
            if any(bare(r["subject"]) == bare(s.subject) and _at(r) >= s.at.replace(second=0, microsecond=0) - timedelta(minutes=1)
                   and (not s.follow_up or r["id"] == s.follow_up.conversation and _at(r) > s.follow_up.at
                        and r["address"].strip().lower() == s.follow_up.address.lower())
                   for r in rows if r["at"]):
                s.state = "sent"
                break
            self.sleep(2)
        return s.state

    @staticmethod
    def _report(s: Sending, again: bool = False) -> str:
        if s.follow_up:
            return "That follow-up is in Sent Items." if s.state == "sent" else "I can't confirm it went. Check Sent Items before sending again."
        if s.state == "sent":
            return f"That email to {s.to} has already gone. It's in Sent Items, sent {_when(s.at)}." if again else f"Sent to {s.to}."
        return f"I pressed Send on the email to {s.to}, but I can't see it in Sent Items yet, so I can't confirm it went. Check there before sending it again."

    def last_sent(self) -> Sending | None:
        return self._last

    def sent_since(self, seconds: float) -> bool:
        return self._last is not None and (datetime.now() - self._last.at).total_seconds() < seconds

    def email_status(self) -> str:
        if self._last is None:
            raise ActionError("I haven't sent an email since I started. I can search Sent Items if you tell me who it was to.")
        if self._last.state != "sent":
            with self._page("sent") as page:
                self._look(page, self._last)
        return self._report(self._last, again=True)

    def about_last(self) -> str:
        s = self._last
        if s is None or s.follow_up:
            return ""
        state = "It was seen in Sent Items, so it did go." if s.state == "sent" else "Send was pressed, but it was not seen in Sent Items, so it isn't confirmed."
        return f"The last email you sent was to {s.to or 'someone'}, subject \"{s.subject}\", {_when(s.at)}. {state}"


class _SignedOut(Exception):
    """Outlook is asking for a sign-in."""


class OnTheWeb:
    """For an Outlook (actions/outlook.py) whose email is a WebMail, in `mail`: put before it, so that these take the place of its own."""

    mail: WebMail | None = None
    no_mail = no_delete = ""  # what he says with no Chrome to read it in, and when asked to delete one

    def _mail(self):
        if self.mail is None or not self.mail.chrome.chrome:
            raise ActionError(self.no_mail)
        return self.mail

    def unread(self, count: int = 5) -> str:
        return self._mail().unread(count)

    def unread_since(self, since: datetime, most: int = 40, launch: bool = True):
        return self.mail.unread_since(since, most, launch) if self.mail and self.mail.chrome.chrome else None

    def search(self, query: str, count: int = 5, where: str = "") -> str:
        return self._mail().search(query, count, where)

    def read(self, query: str = "") -> str:
        return self._mail().read(query)

    def find_email(self, query: str = "") -> str:
        raise ActionError(self.no_delete)

    def delete_email(self) -> str:
        raise ActionError(self.no_delete)

    attach = detach = files_on = look_into = property()  # not there, which is how he knows to say so before he writes the email

    def save_attachments(self, query: str, where: str = "", only: str = "", folder=None):
        return self._mail().save_attachments(query, where, only, folder)

    def draft(self, to: str, subject: str, body: str, again: bool = False, show: bool = False) -> str:
        said = self._mail().draft(to, subject, body, again, show or self.show)
        self.which = getattr(self.mail, "which", None)
        return said

    def reply(self, query: str, body: str, everyone: bool = False, again: bool = False, show: bool = False, id: str = "") -> str:
        return self._mail().reply(query, body, everyone, again, show, id)

    def sent_mail(self) -> list[Sent]:
        return self._mail().sent_mail()

    def mail_responses(self, sent: list[Sent]) -> list[str]:
        return self._mail().mail_responses(sent)

    def follow_up(self, sent: Sent, body: str) -> str:
        return self._mail().follow_up(sent, body)

    def unanswered(self, since: datetime, most: int = 20) -> list[dict]:
        return self._mail().unanswered(since, most)

    def between(self, name: str, most: int = 4) -> list[dict]:
        return self._mail().between(name, most)

    def whole_inbox(self, since: datetime, most: int = 40) -> list[dict]:
        return self._mail().whole_inbox(since, most)

    def newsletter_pages(self, since, most, go_on):
        return self._mail().newsletter_pages(since, most, go_on)

    # Neither the receiving address nor the signed headers can be proved from a web row.
    unsubscribe_email = move_newsletter = property()

    def newsletter_label(self, mail: dict) -> dict:
        return {}  # the list in the browser shows no transport headers. Leave this one to the user.

    def answer(self, mail: dict, body: str) -> str:
        return self._mail().answer(mail, body)

    def put_away(self, mails: list[dict], folder: str, go_on=lambda: True):
        return self._mail().put_away(mails, folder, go_on)

    def put_back(self, moved: list[dict], folder: str) -> list[dict]:
        return self._mail().put_back(moved, folder)

    def newest_email(self, query: str = "") -> dict | None:
        return self._mail().newest_email(query)

    @property
    def read_at(self) -> float:
        return self.mail.read_at if self.mail else 0.0

    @read_at.setter
    def read_at(self, _):
        pass  # the web mail keeps that itself

    @property
    def has_draft(self) -> bool:
        return bool(self.mail and self.mail.has_draft)

    @has_draft.setter
    def has_draft(self, _):
        pass  # the email itself says

    @property
    def out_of_sight(self) -> bool:
        return bool(self.mail and self.mail.out_of_sight)

    def show_draft(self) -> bool:
        return bool(self.mail and self.mail.show_draft())

    def bin_draft(self) -> bool:
        return bool(self.mail and self.mail.bin_draft())

    def shown_draft(self) -> dict | None:
        return self.mail.shown_draft() if self.mail else None

    def addressed(self) -> dict | None:
        return self.mail.addressed() if self.mail else None

    def open_draft(self) -> dict | None:
        return self.mail.open_draft() if self.mail else None

    def send_draft(self) -> str:
        return self._mail().send_draft()

    def keep_for_later(self) -> dict:
        return self._mail().keep_for_later()

    def keep_offline(self) -> dict:
        kept = self.keep_for_later()  # MacCalendar also inherits the classic Outlook method
        if kept.get("everyone"):
            raise NotSent("Please check the recipients before replying to everyone.", again=False)
        if row := kept.get("reply"):
            kept["reply"] = {k: row[k] for k in ("id", "who", "subject")}
        return {**kept, "offline": True}

    def send_kept(self, kept: dict) -> str:
        if self.mail is None:
            raise NotSent(self.no_mail, again=False)
        return self.mail.send_kept(kept)

    def whose(self, name: str) -> tuple[str, str]:
        return self._mail().whose(name)

    def compose(self, to, subject: str, body: str, files=(), reply_to: str = "") -> dict:
        return self._mail().compose(to, subject, body, files, reply_to)

    def take_back(self, kept: dict):
        self._mail().take_back(kept)

    def discard_draft(self):
        if self.mail:
            self.mail.discard_draft()

    def last_sent(self):
        return self.mail.last_sent() if self.mail else None

    def sent_since(self, seconds: float) -> bool:
        return bool(self.mail and self.mail.sent_since(seconds))

    def email_status(self) -> str:
        return self._mail().email_status()

    def about_last(self) -> str:
        return self.mail.about_last() if self.mail else ""


CALENDAR = {NO_CLASSIC: "Your email works here, but your calendar needs the classic Outlook app, and it isn't on this PC. If you have Microsoft 365 or Office, install it and add your account.",
            NEW_OUTLOOK: "I can't read your calendar while Outlook is switched to New Outlook. Open Outlook, turn off the New Outlook switch at the top right, then ask me again."}


class WebOutlook(OnTheWeb, Outlook):
    """Windows without a classic Outlook that he can use: email on the web, and the calendar as soon as there is one."""

    no_mail = "I need Google Chrome on this PC to read or send your email."
    no_delete = "I can't delete that one: Outlook on the web would delete the whole conversation. You can delete it there."

    def __init__(self, timeout: float = 25, show: bool = False, mail: WebMail | None = None):
        self.mail = mail
        super().__init__(timeout, show)

    def _outlook(self):
        try:
            return super()._outlook()
        except ActionError as e:
            raise ActionError(CALENDAR.get(str(e), str(e))) from e

    @property
    def has_calendar(self) -> bool:
        return _setup_problem() is None

    def get_ready(self):
        pass  # nothing to start for an email


def needed(chrome) -> bool:
    """Whether email has to go through the web on this PC, and can."""
    return bool(chrome.chrome) and _setup_problem() in CALENDAR
