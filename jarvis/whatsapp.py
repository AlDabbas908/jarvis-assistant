"""Finding someone in WhatsApp by name, sending them one message, and reading what is new, through WhatsApp Web in
Jarvis's own Chrome.

He types the name in WhatsApp's own search box and reads the names it lists, as you would. To send, he opens
that chat (or, with a number, WhatsApp's "click to chat" link), checks whose chat it is and that the box holds
exactly the message, and presses Enter. Sending is only ever called after the user's yes (see messages.py).
He links it once by scanning WhatsApp's code with his phone, and it stays linked, like any browser.
All of it happens with no window. Reading (`unread`, `look`, `read`) is only when the user asks (see chats.py), and nothing
read is kept here. The list of chats can be read without anyone noticing; opening a chat marks it as read.
Loading WhatsApp is most of the wait, so its page stays open for a few minutes for the next request, and `get_ready` starts
on it early. It is left at the list with no chat open (`_leave`), or what came in there would be marked as read.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from collections import deque
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from urllib.parse import quote

from . import file_io, online, slow_internet
from .own_chrome import ChromeError, PageError, or_offline, visit
from .whatsapp_audio import VOICE, outgoing, sound, tick
from .whatsapp_files import attach

SITE = "https://web.whatsapp.com"
LOAD_SECONDS = 75   # the first time after linking, it fetches the chats
GONE_SECONDS = 25   # for the message to leave the PC
LAST_FEW = 5        # for just the latest message, in either direction
READ_SECONDS = 25   # for going back through a chat
DRAFT_DAYS = 14     # for his own words left in a box to be known again
UNFOLD = 6          # looks at a long message that shows no more of itself, before it is taken as it is
FILE_SECONDS = 20   # for WhatsApp to show a file before it is sent
FILE_GONE_SECONDS = 150  # and for that to be uploaded
KEPT = "whatsapp"   # its page, left open in Jarvis's own Chrome
ARRIVE_SECONDS = 5  # more, for it to reach their phone: the second tick

# WhatsApp Web's page has no fixed names to go by, so each thing is looked for in a couple of ways.
# How far a message got, from the words WhatsApp gives screen readers, or failing that from the picture: a clock,
# one tick or two. (Seen on the real page, 2026-12-22: <span aria-label=" Delivered "><svg><title>wds-ic-read</title>.)
_STATUS = r"""
  const icons = e => [...e.querySelectorAll('[data-icon], svg title')].map(i => i.dataset.icon || i.textContent);
  const status = e => {
    const said = [...e.querySelectorAll('[aria-label]')].map(i => i.getAttribute('aria-label').trim().toLowerCase()).reverse();
    const word = said.find(s => /^(pending|sent|delivered|read|played|failed|not sent)$/.test(s));
    if (word) return {pending: 'waiting', played: 'read', 'not sent': 'failed'}[word] || word;
    const mark = icons(e).reverse().find(i => /^(msg|status|wds-ic|ic)-(.*-)?(time|clock|schedule|pending|dblcheck|read|delivered|check|sent|error|failed)/i.test(i)) || '';
    return /time|clock|schedule|pending/i.test(mark) ? 'waiting' : /dblcheck|read|delivered/i.test(mark) ? 'delivered' : /check|sent/i.test(mark) ? 'sent' : /error|failed/i.test(mark) ? 'failed' : '';
  };
  const words = e => { const c = e.cloneNode(true); c.querySelectorAll('img[alt]').forEach(i => i.replaceWith(i.alt)); return c.textContent; };
"""
# The chat a message is in, like 1234@lid: from its id (true_1234@lid_3EB0...), or, where the page only has the end of that, from the message
# WhatsApp's page keeps on its bubble: on the real page (2026-12-30) data-id is only the end, and eight parents up is a msg with id.id and id.remote. "" if neither says so, and then nothing pinned to one chat goes.
_PEER = r"""
  // The message behind a bubble, as the page keeps it, or null.
  const kept = e => {
    const id = e.dataset.id;
    let f = e[Object.keys(e).find(k => k.startsWith('__reactFiber'))];
    for (let i = 0; f && i < 25; i++, f = f.return) {
      const p = f.memoizedProps || {};
      for (const m of [p.msg, p.message, p.data && p.data.msg])
        if (m && m.id && m.id.remote && (m.id.id === id || m.id._serialized === id)) return m;
    }
    return null;
  };
  const peer = e => {
    const id = e.dataset.id, said = id.match(/^(?:true|false)_([^_]+)_/);
    if (said) return said[1];
    const m = kept(e), of = m && m.id.remote;
    if (!of) return '';
    const whole = typeof of === 'string' ? of : of._serialized || (of.user && of.server ? `${of.user}@${of.server}` : String(of));
    return /^[\w.:-]+@[a-z.]+$/.test(whole) ? whole : '';
  };
"""
STATE = "(() => {" + _STATUS + _PEER + r"""
  const flat = s => (s || '').replace(/[\s\u200b\ufeff]+/g, '');
  const box = document.querySelector('#main footer [contenteditable="true"]') || document.querySelector('footer [contenteditable="true"]');
  const dialog = [...document.querySelectorAll('[role=dialog], [data-animate-modal-popup]')].map(e => e.innerText).join(' ');
  return {
    linked: !(document.querySelector('[data-testid^="link_device"], [data-testid^="link-device"], canvas[aria-label*="scan" i]')
              || /log in with phone number|scan to log in|scan the qr code/i.test(document.body.innerText.slice(0, 1500))),
    nobody: /(phone number|number).{0,60}(invalid|isn.t on whatsapp|not on whatsapp)/i.test(dialog),
    box: box ? box.innerText : null, flat: box ? flat(box.innerText) : '', focused: !!box && box.contains(document.activeElement),
    messages: [...document.querySelectorAll('#main [data-id]')].slice(-40).map(e => ({id: e.dataset.id, chat: peer(e), text: flat(words(e)), status: status(e)})),
  };
})()"""
FOCUS = r"""(() => { const b = document.querySelector('#main footer [contenteditable="true"]') || document.querySelector('footer [contenteditable="true"]');
  if (b) b.focus(); return !!b; })()"""

# Paste into the box, without the clipboard. False when the page has taken it, as an event that is dealt with says.
PASTE = r"""(text => { const b = document.querySelector('#main footer [contenteditable="true"]') || document.querySelector('footer [contenteditable="true"]');
  const d = new DataTransfer(); d.setData('text/plain', text);
  return b.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true})); })"""

# All that is written in the box, selected.
ALL_OF_IT = r"""(() => { const b = document.querySelector('#main footer [contenteditable="true"]'); if (!b) return false;
  b.focus(); const r = document.createRange(), s = getSelection(); r.selectNodeContents(b); s.removeAllRanges(); s.addRange(r); return b.contains(document.activeElement); })()"""

# The list on the left: its search box, and the people in it. Found by role and place, not by WhatsApp's class names.
_LEFT = r"""
  const side = document.querySelector('#side') || (document.querySelector('#pane-side') || {}).parentElement;
  const search = side && ['[data-tab="3"]', 'input[type="text"], input[role="textbox"], input:not([type])', '[contenteditable="true"]']
    .map(q => [...side.querySelectorAll(q)].find(e => e.matches('input, [contenteditable="true"]'))).find(Boolean);
  const text = e => { const c = e.cloneNode(true); c.querySelectorAll('img[alt]').forEach(i => i.replaceWith(i.alt)); return c.textContent.trim(); };
  // The chat a row is for, like 1234@lid or 1234@g.us for a group, which WhatsApp keeps as the row's key.
  const chat = row => { let f = row[Object.keys(row).find(k => k.startsWith('__reactFiber'))];
    for (let i = 0; f && i < 12; i++, f = f.return) { const m = String(f.key || '').match(/[\w.:-]+@(?:g\.us|c\.us|lid|newsletter|broadcast)\b/); if (m) return m[0]; } return ''; };
  const isGroup = row => /@g\.us$/.test(chat(row)) || !!row.querySelector('[data-icon*="group" i]') || [...row.querySelectorAll('svg title')].some(i => /group/i.test(i.textContent));
  const SURE = 560;  // letters: the longest seen whole there (2026-12-30). It isn't known whether the list has all of a longer one
  // What the list shows of a chat: "Name, 5:44 PM", then its last message, whole in the title, and how many are new.
  const about = ({row, name, id}) => {
    const clean = s => s.replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, '').trim();
    const titled = [...row.querySelectorAll('span[title]')], last = titled[1] && !/^loading/i.test(clean(titled[1].title)) ? titled[1] : null, cells = [...row.querySelectorAll('[role="gridcell"]')];
    const marks = [...row.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label').trim());
    const badge = marks.map(s => s.match(/(\d+)\+? .*unread|^unread/i)).find(Boolean), end = cells[cells.length - 1];
    const rest = end && end.cloneNode(true);
    if (rest) rest.querySelectorAll('span[title]').forEach(e => e.remove());
    const digits = rest && end !== cells[0] ? clean(rest.textContent).match(/^(\d+)\+?$/) : null;
    const top = titled[0].closest('[role="gridcell"]'), inTop = top ? clean(text(top)) : '', called = clean(text(titled[0]));
    const at = clean(inTop.slice(inTop.lastIndexOf(called) + called.length));  // a new one has "1 unread message" before the name
    const said = last ? clean(last.innerText || last.textContent).match(/^~?\s?([^\n:]{1,60})\n?\s*:\s/) : null;
    const other = !titled[1] && badge && end !== cells[0] ? end.cloneNode(true) : null;  // new, with no title of its own, such as a file
    if (other) other.querySelectorAll('[aria-label], svg').forEach(e => e.remove());
    const preview = last ? clean(last.title) : other ? clean(text(other)) : '', note = voice(row, preview);
    return {name, id, group: isGroup(row), at, last: note.voice ? 'a voice message' : preview, ...(preview.length > SURE ? {long: true} : {}), ...note, who: said ? said[1].trim() : '',
      unread: badge ? +(badge[1] || 1) : digits ? +digits[1] : 0, mine: !!status(row), muted: marks.some(s => /^muted/i.test(s)) || icons(row).includes('ic-notifications-off')};
  };
  const rows = (groups = false) => {
    if (!side) return [];
    const ROW = '[role="listitem"], [role="row"]', top = e => e.getBoundingClientRect().top;
    const all = [...side.querySelectorAll(ROW)].filter(r => !r.parentElement.closest(ROW) && r.getBoundingClientRect().height > 0);
    // Under "Messages" are chats that only mention the name, and under "Groups in common" groups the person is in.
    const heads = [...side.querySelectorAll('div, span, h2, h3')].filter(e => !e.children.length && !e.closest('button, [role="tab"]')
        && /^(chats|contacts|messages|groups|groups in common|other contacts|الدردشات|جهات الاتصال|الرسائل|المجموعات|المجموعات المشتركة)$/i.test(e.textContent.trim())
        && !(e.closest(ROW) && e.closest(ROW).querySelector('span[title]')))
      .map(e => [top(e), /messages|groups|الرسائل|المجموعات/i.test(e.textContent)]).sort((a, b) => a[0] - b[0]);
    return all.map(r => ({row: r, name: r.querySelector('span[title]')})).filter(({row, name}) => {
      if (!name || !name.title.trim()) return false;
      if (groups ? /@(newsletter|broadcast)$/.test(chat(row)) : isGroup(row) || /@(newsletter|broadcast)$/.test(chat(row))) return false;
      if (!groups && [...row.querySelectorAll('[data-icon], svg title')].some(i => /group|community|newsletter/i.test(i.dataset.icon || i.textContent))) return false;
      const above = heads.filter(h => h[0] <= top(row)).pop();
      return !(above && above[1]);
    }).map(({row, name}) => ({row, name: name.title.trim(), id: chat(row)})).filter((r, i, all) => !r.id || all.findIndex(o => o.id === r.id) === i);
  };
"""
_LEFT = _STATUS + VOICE + _LEFT
LIST = "(() => {" + _LEFT + "return rows(true).sort((a, b) => a.row.getBoundingClientRect().top - b.row.getBoundingClientRect().top).map(about); })()"
LEFT = "(() => {" + _LEFT + r"""
  return {box: !!search, query: search ? (search.value ?? search.innerText).trim() : '', focused: !!search && (search === document.activeElement || search.contains(document.activeElement)),
          names: rows().map(r => r.name), ids: rows().map(r => r.id), all: rows(true).map(r => r.id + r.name).join('\n'), dialog: !!document.querySelector('[role="dialog"]'), chat: !!document.querySelector('#main')}; })()"""
# Only use a broad search in place of a narrower one if the entire result list is on screen.
COMPLETE = r"""(() => {
  const pane = document.querySelector('#pane-side'), grid = pane && pane.querySelector('[role="grid"]');
  const clipped = e => getComputedStyle(e).overflowY !== 'visible' && e.scrollHeight > e.clientHeight;
  if (!grid || clipped(pane) || clipped(grid) || grid.getBoundingClientRect().bottom > innerHeight) return false;
  const rows = grid.querySelectorAll('[role="row"], [role="listitem"]');
  const count = grid.getAttribute('aria-rowcount');
  return rows.length > 0 && rows.length <= 12 && (!count || +count === rows.length);
})()"""
SEARCH = "(() => {" + _LEFT + r"""
  if (!search) return; search.focus();
  if (search.select) search.select(); else document.execCommand('selectAll'); })()"""
# Where to click to open someone's chat: null unless exactly one row has that name and nothing covers it.
WHERE = "((title, id, reading) => {" + _LEFT + r"""
  const found = rows(!!id).filter(r => id ? r.id === id : r.name === title); if (found.length !== 1) return {count: found.length};
  const {row, name} = found[0];
  if (name !== title) return {count: 0};
  row.scrollIntoView({block: 'nearest'});
  // In the unfiltered list a badge from the preceding row can overlap the middle. Aim at the name itself for a read.
  const b = (reading && id ? row.querySelector('span[title]') : row).getBoundingClientRect();
  const x = b.left + b.width / 2, y = b.top + b.height / 2, at = document.elementFromPoint(x, y);
  return {count: 1, x, y, clear: b.width > 0 && b.height > 0 && row.contains(at)}; })"""
# Whose chat is open. A picture in a name may be missing from the heading, so it doesn't count there.
OPEN = "(title => {" + _LEFT + r"""
  const bare = s => s.replace(/[\u200b-\u200f\ufe0f\u{1f3fb}-\u{1f3ff}]|\p{Extended_Pictographic}/gu, '').replace(/\s+/g, ' ').trim() || s.trim();
  const head = document.querySelector('#main header');
  const titles = head ? [...head.querySelectorAll('span')].map(e => e.title || text(e)).filter(Boolean).slice(0, 6) : [];
  const numbers = [...document.querySelectorAll('#main [data-id]')].map(e =>
    (e.dataset.id.match(/^(?:true|false)_(\d+)@c\.us_/) || [])[1]).filter(Boolean);
  return {open: !!head, right: bare(titles[0] || "") === bare(title), exact: titles[0] === title, heading: bare(titles[0] || ""), numbers: [...new Set(numbers)],
          box: !!document.querySelector('footer [contenteditable="true"]'),
          group: !!document.querySelector('#main [data-id*="@g.us"], #main header [data-icon*="group" i]') || /group info/i.test(head ? head.innerText : '')}; })"""
# The messages of the open chat. The page keeps only what is near the screen filled in, so the rest come as null
# (see _messages). label: who wrote it, which only the first of a run says.
_CHAT = "((limit) => {" + _STATUS + VOICE + _PEER + r"""
  // All of a folded one, without unfolding it: what the page keeps of it, if that begins as the bubble does. "" if not, and then "Read more" is pressed.
  // Somebody named in it is only a number there, so such a one is unfolded too.
  const letters = s => (s || '').replace(/[^\p{L}\p{N}]+/gu, '');
  const LINE = /^\s*(?:\d{1,3}[.)]|[-*\u2022])\s+/gm;  // of a list: the page draws one without its numbers, and with its lines run together
  const unmarked = s => s.replace(/(^|[\s("'])([*_~])(\S(?:[^\n]*?\S)?)\2(?=$|[\s.,;:!?)"'])/gm, '$1$3').trim();
  const all = (m, shown) => {
    const msg = kept(m), body = msg && [msg.caption, msg.body].find(s => typeof s === 'string' && [s, s.replace(LINE, '')].some(s => letters(s).startsWith(letters(shown).slice(0, 200))));
    return body && letters(shown).length >= 40 && letters(body).length >= letters(shown).length && !/@\d{6,}/.test(body) ? unmarked(body) : '';
  };
  // A list that isn't folded, as it was written, if that and nothing else is what the bubble shows.
  const listed = (m, shown) => {
    const msg = kept(m), digits = s => (s.match(/\p{N}/gu) || []).join(''), bare = s => letters(s).replace(/\p{N}/gu, '');
    const body = msg && [msg.caption, msg.body].find(s => typeof s === 'string' && s.match(LINE) && bare(s) === bare(shown) && [digits(s), digits(s.replace(LINE, ''))].includes(digits(shown)));
    return body && !/@\d{6,}/.test(body) ? unmarked(body) : shown;
  };
  const parts = new Intl.DateTimeFormat(navigator.language).formatToParts(new Date(2020, 10, 22));
  const day_first = parts.find(p => p.type === 'day' || p.type === 'month').type === 'day';
  const KINDS = [[/document/, 'a document'], [/video|gif/, 'a video'], [/sticker/, 'a sticker'], [/image|media|album/, 'a photo'],
                 [/location/, 'a location'], [/vcard|contact/, 'a contact'], [/poll/, 'a poll'], [/revoked|recalled/, 'a deleted message']];
  return [...document.querySelectorAll('#main [data-id]')].filter(m => !quoted(m)).slice(-limit).map(m => {
    if (!m.innerText.trim() && !m.querySelector('[data-testid], [data-icon], svg, audio')) return [m.dataset.id, null];
    const more = m.querySelector('.read-more-button') || [...m.querySelectorAll('[role="button"], button')].find(e => /^read more$/i.test(e.textContent.trim()));
    const label = [...m.querySelectorAll('[aria-label]')].filter(e => !quoted(e)).map(e => e.getAttribute('aria-label').trim()).find(s => /^[^:]{1,60}:$/.test(s));
    const pre = ownParts(m, '[data-pre-plain-text]')[0], sent = pre && pre.dataset.prePlainText.match(/^\[(.+?)\]\s*(.+?):\s*$/);
    const body = [...m.querySelectorAll('.selectable-text.copyable-text, [data-testid~="selectable-text"]')].filter(e => !quoted(e))
      .filter((e, i, all) => !all.some(o => o !== e && o.contains(e)));
    const ids = ownParts(m, '[data-testid], [data-icon], svg title').map(e => e.dataset.testid || e.dataset.icon || e.textContent).join(' ');
    const clock = /^\d{1,2}:\d\d(\s?[AP]M)?$/i, own = status(m);
    const note = voice(m);
    const file = {};  // whatsapp_files.py takes these
    let kind = note.voice ? 'a voice message' : (KINDS.find(k => k[0].test(ids)) || [])[1] || '', said = body.map(words).join(' ').trim();
    if (!more && said) said = listed(m, said);
    const full = more ? all(m, said) : '';
    if (full) said = full;
    else if (more) more.click();  // more of a long one, there the next time this is asked: a very long one takes a few
    if (kind === 'a document') {  // its name comes after a letter for its icon
      const parts = ((m.querySelector('[data-testid="document-thumb-details"]') || {}).innerText || '').split('\n').map(s => s.trim());
      file.file = parts.find(s => /\.\w{2,5}$/.test(s)) || parts.find(s => s.length > 2) || 'document';
      said = [file.file === 'document' ? '' : file.file, said].filter(Boolean).join(', ');
    }
    if (kind === 'a photo') file.photo = true;
    if (!said && !kind) said = m.innerText.split('\n').map(s => s.trim()).filter(s => s && !clock.test(s)).join(' ').slice(0, 200);  // "Missed voice call"
    return [m.dataset.id, {label: label ? label.slice(0, -1).replace(/^~\s?/, '') : sent && !own ? sent[2] : '', own, long: !!more && !full, ...note, ...file,
      outgoing: m.dataset.id.startsWith('true_') || !!m.closest('.message-out') || !!m.querySelector('.message-out'),
      incoming: m.dataset.id.startsWith('false_') || !!m.closest('.message-in') || !!m.querySelector('.message-in'),
      day_first, at: sent ? sent[1] : (m.innerText.split('\n').map(s => s.trim()).filter(s => clock.test(s)).pop() || ''),
      text: said && kind ? `${kind}: ${said}` : said || kind || "a message I can't read here"}];
  });
})"""
CHAT = f"{_CHAT}(0)"  # slice(-0) takes all
TAIL = f"{_CHAT}({LAST_FEW})"
UP = r"""(() => { let s = document.querySelector('#main [data-id]');
  while (s && !(/auto|scroll|overlay/.test(getComputedStyle(s).overflowY) && s.scrollHeight > s.clientHeight)) s = s.parentElement;
  if (s) s.scrollTop = 0; return !!s; })()"""
SHOW = "(id => { const m = [...document.querySelectorAll('#main [data-id]')].find(e => e.dataset.id === id); if (m) m.scrollIntoView({block: 'end'}); })"
# What the page is made of, with no words from it: for the log, when it isn't as expected.
SHAPE = r"""(() => [...document.querySelectorAll('#side, #pane-side, #main, header, footer, input, [contenteditable], [role], [data-testid]')].slice(0, 80)
  .map(e => e.tagName.toLowerCase() + ['id', 'role', 'data-tab', 'data-testid', 'type'].map(a => /^[\w-]{1,40}$/.test(e.getAttribute(a) || '') ? `[${a}=${e.getAttribute(a)}]` : '').join('')).join(' '))()"""


# With a file dropped on a chat, WhatsApp shows it with a send button. An empty chat has none, only a microphone.
PREVIEW = r"""(() => {
  const seen = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const all = [...document.querySelectorAll('button, [role="button"]')].filter(e => seen(e) && (/^send( \d+ selected)?$/i.test((e.getAttribute('aria-label') || '').trim())
    || [...e.querySelectorAll('[data-icon], svg title')].some(i => /^(wds-ic-send|send)/i.test(i.dataset.icon || i.textContent))));
  const found = all.filter(e => !all.some(o => o !== e && e.contains(o)));
  if (!found.length) return null;
  const b = found[0].getBoundingClientRect();
  return {count: found.length, x: b.left + b.width / 2, y: b.top + b.height / 2}; })()"""
MIDDLE = "(() => { const b = document.querySelector('#main').getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()"


class NotLinked(ChromeError):
    """WhatsApp is waiting for its code to be scanned."""


class NotThere(ChromeError):
    """Nobody, or more than one, by exactly that name."""


class HalfWritten(ChromeError):
    """Something is in the message box of that chat already. `words`: just as the page shows it."""

    def __init__(self, name: str, words: str):
        super().__init__(f"There's a half-written message in your WhatsApp chat with {name}, so I've sent nothing.")
        self.name, self.words = name, words


def _flat(s: str) -> str:
    return "".join(s.replace("\u200b", "").replace("\ufeff", "").split())


def _draft(s: str) -> list[str]:
    """Ignore browser spacing, but keep word boundaries when checking what Enter would send."""
    return s.replace("\u200b", "").replace("\ufeff", "").split()


# What the box draws at the start of a line in place of "- ", "* " and "> " (seen on the real page, 2026-12-30). Numbers stay as they are.
_BULLET, _QUOTE = re.compile(r"^\s*[-*\u2022]\s+"), re.compile(r"^[^\S\u3000]*[>\u3000]\s*")

_ANY_MARKS = re.compile(r"^(?:\s*(?:[-*\u2022>\u3000]|\d{1,3}[.)])(?=\s|$))*\s*")


def _lines(s: str) -> list[str]:
    """The words of each line that has any, with the marks of lists and quotes the same however they are written."""
    out = []
    for line in s.replace("\u200b", "").replace("\ufeff", "").splitlines():
        mark = "\u2022 " if _BULLET.match(line) else "> " if _QUOTE.match(line) else ""
        if words := " ".join((_QUOTE if mark == "> " else _BULLET).sub("", line).split()) if mark else " ".join(line.split()):
            out.append(mark + words)
    return out


def _no_bullets(s: str) -> str:
    return _plain(s).replace("\u2022", "")


def _bare(s: str) -> str:
    return _flat("\n".join(_ANY_MARKS.sub("", line) for line in s.splitlines()))


def _print_of(name: str, text: str) -> str:
    """A fingerprint of a message to somebody, the same however WhatsApp draws its lists."""
    return hashlib.sha256(f"{name}\0{_bare(text)}".encode()).hexdigest()


def _his(box: str, text: str) -> bool:
    """Whether all there is in the box comes from that text: as far as it got, whatever marks WhatsApp put in front of its lines, or in there twice."""
    box, text = _bare(box), _bare(text)
    return bool(text) and (text + text).startswith(box)


def _begins(s: str, letters: int | None = 300) -> set[str]:
    """How a message begins in the chat, as _plain: with the marks of its lists, without the bullets, or without the numbers too, as it may only draw
    those. Not the end: that of a long one is behind "Read more"."""
    ways = [s, *("".join(re.sub(rf"^(?:{marks}) ", "", line) for line in _lines(s)) for marks in ("\u2022|>", r"\u2022|>|\d{1,3}[.)]"))]
    return {_no_bullets(w)[:letters] for w in ways} - {""} or {""}


def _in_box(box: str, text: str) -> bool:
    """Whether the box holds that text and nothing else."""
    return _draft(box) == _draft(text) or _lines(box) == _lines(text)


def _plain(s: str) -> str:
    """Without the marks the chat shows another way, as *bold*."""
    return "".join(c for c in _flat(s) if c not in "*_~`\ufe0f")


def _peers(messages) -> set[str]:
    """Whose chat these messages of STATE are in."""
    return {c for m in messages if (c := m.get("chat") or (m["id"].split("_")[1] if m["id"].startswith(("true_", "false_")) else ""))}


def _only(messages, direct: str) -> bool:
    """Whether they are all in that one chat. The list's rows have "chat-" in front of its id, and the messages haven't."""
    return _peers(messages) == {direct.removeprefix("chat-")}


def last_few(ids) -> bool:
    """A read that only needs the tail, even when a chat is shorter than this."""
    return len(ids) >= LAST_FEW


@contextmanager
def _timed(part: str):
    start = time.monotonic()
    try:
        yield
    finally:
        print(f"[whatsapp] {part} {time.monotonic() - start:.3f}s")


class ChatName(str):
    """A search result can carry a chat ID without putting it in the spoken name."""
    def __new__(cls, name: str, chat_id: str = ""):
        result = super().__new__(cls, name)
        result.chat_id = chat_id
        return result


class WhatsApp:
    def __init__(self, chrome, site: str = SITE, sleep=time.sleep, load_seconds: float = LOAD_SECONDS, gone_seconds: float = GONE_SECONDS,
                 arrive_seconds: float = ARRIVE_SECONDS, drafts: Path | None = None):
        """drafts: where a fingerprint of what he types is kept until it has gone, so that he knows his own words again if they were left in a box."""
        self.drafts = drafts
        self.chrome, self.site, self.sleep = chrome, site, sleep
        self.load_seconds, self.gone_seconds, self.arrive_seconds = load_seconds, gone_seconds, arrive_seconds
        self._throw_away = "", "", 0.0     # what the user let him clear out of a chat's box, and when
        self.wrote: deque[str] = deque(maxlen=20)  # what was sent for the user lately, to tell it from what they typed themselves (hands_free.py). In memory only
        self._readying = threading.Lock()  # held while get_ready starts on the page

    def link(self):
        """Show WhatsApp's code, for the user to scan with their phone."""
        self.chrome.open(self.site, sign_in=True)

    def check(self):
        """Load the list of chats and nothing more: raises NotLinked, or another ChromeError where it doesn't come. A sign-in window is left alone."""
        with self._list_page(spare=True):
            pass

    def find(self, queries: list[str], fits) -> tuple[int, list[str]]:
        """Search WhatsApp's chats and contacts for each of `queries` until one finds somebody. Returns which one
        did, and the names just as WhatsApp shows them: twice if two people have the same one. fits(name, query)
        says whether a result is one, as WhatsApp also lists near misses."""
        with self._list_page() as page:
            return self._matches(page, queries, fits)

    def _matches(self, page, queries, fits, chats=False):
        """A full name, then its first word: one search can cover both, still preferring the full name.
        On a long or virtual list the fuller name can bring up rows we couldn't see. Search it separately."""
        def search(query):
            names = self._search(page, query)
            return page.eval(LIST) if chats else names

        def matching(rows, query):
            return [r for r in rows if fits(r["name"] if chats else r, query)]

        if len(queries) == 2 and queries[0].startswith(queries[1] + " "):
            rows = search(queries[1])
            if not rows or not page.eval(COMPLETE):
                full = search(queries[0])
                if found := matching(full, queries[0]):
                    return 0, found
                if chats and matching(rows, queries[1]):  # opens() needs the matching rows still on screen
                    rows = search(queries[1])
            for i, query in enumerate(queries):
                if found := matching(rows, query):
                    return i, found
        else:
            for i, query in enumerate(queries):
                if found := matching(search(query), query):
                    return i, found
        return 0, []

    def unread(self) -> list[dict]:
        """The chats with something new, newest first, without opening them: {name, id, group, at, last, who, unread,
        mine, muted}. who: who wrote `last`, in a group. mine: the user did."""
        with self._list_page() as page:
            now = self._settled(page)
            new = [r for r in now if r["unread"]]
            # The tab's title counts them too: "(3) WhatsApp". Never say there is nothing when that disagrees.
            if not new and page.eval(r"/^\(\d+\)/.test(document.title)"):
                raise self._odd(page, "WhatsApp says you have new messages, but I couldn't make out who from.")
            return new

    def _settled(self, page) -> list[dict]:
        """The list of chats, once what came while he was away has come in."""
        was = now = None
        for _ in range(20):
            self.sleep(0.5)
            now = page.eval(LIST)
            if now and now == was:
                break
            was = now
        return now

    def watch(self, tell, stop):
        """Keep the list of chats open, with no window, and call tell(the chats) at first and on every change, until
        stop() or until something else needs Jarvis's Chrome. Nothing is opened, so nobody sees that it was read,
        and the user doesn't show as online."""
        with self._list_page(patient=True) as page:
            was, looks = self._settled(page), 0
            tell(was)
            while not stop() and not self.chrome.wanted:
                self.sleep(0.25)  # so that whoever waits for Chrome gets it soon
                looks += 1
                if looks % 6:
                    continue
                if not page.eval(STATE)["linked"]:
                    raise NotLinked("WhatsApp isn't linked to me yet.")
                now = page.eval(LIST)
                if now and now != was:  # none while the page loads itself again
                    was = now
                    tell(now)

    def look(self, queries: list[str], fits, opens=lambda found: None, enough=lambda ids: len(ids) >= 25) -> tuple[int, list[dict], list[dict] | None]:
        """The chats whose name fits, as `unread` gives them, groups too: which query found them, and them. See `find`.
        opens(them) may name one to open there and then, which marks it as read; its messages come third. See `read`."""
        with self._list_page() as page:
            i, found = self._matches(page, queries, fits, chats=True)
            chat = opens(found) if found else None
            return i, found, self._messages(page, chat, enough) if chat else None

    def recent(self, wanted, opens: int = 4, enough=lambda ids: len(ids) >= 12) -> list[tuple[dict, list[dict] | None]]:
        """The chats of the list, newest first, that wanted(row), each with its last messages, as `read` gives them. That is only for
        the first `opens` of them with nothing new in them: opening one of those shows nobody anything. Else None."""
        with self._list_page() as page:
            out = []
            for r in [r for r in self._settled(page) or [] if wanted(r)]:
                messages = None
                if opens > 0 and not r["unread"] and any(n["id"] == r["id"] and not n["unread"] for n in page.eval(LIST)):
                    opens -= 1
                    try:
                        messages = self._messages(page, r, enough)
                    except ChromeError as e:  # its last message will do
                        print(f"[whatsapp] one chat didn't open: {e.__class__.__name__}")
                    if not self._leave(page):  # each is closed before the next, so that none is taken for another
                        opens = 0
                out.append((r, messages))
            return out

    def read(self, chat: dict, enough=lambda ids: len(ids) >= 25) -> list[dict]:
        """Open one of those chats, which marks it as read, and return its last messages, oldest first: {id, mine, who,
        at, text, status}. It goes back until enough(their ids), or as far as WhatsApp Web does."""
        with self._list_page() as page:
            # After "shall I open it?" the same row may still be right there. Only trust a unique, unchanged id and name.
            def matching():
                return [r for r in page.eval(LIST) if r["id"] == chat["id"] and r["name"] == chat["name"]]

            now = matching() if chat["id"] else []
            if len(now) != 1:
                self._search(page, chat["name"])
                now = matching()
            if len(now) != 1 or now[0]["group"] != chat["group"] or now[0]["unread"] > chat["unread"]:
                raise ChromeError("That chat changed before I opened it, so please ask me again.")
            return self._messages(page, chat, enough)

    def voices(self, chat: dict, select, allowed=()) -> list[tuple[dict, bytes | str | None]]:
        """Take just the requested notes while still on screen. select(messages) gives them and whether to stop looking."""
        from .voice_audio import MAX_SECONDS

        with self._list_page() as page:
            self._search(page, chat["name"])
            now = [r for r in page.eval(LIST) if r["id"] == chat["id"] and r["name"] == chat["name"]]
            if len(now) != 1 or now[0]["unread"] > chat["unread"]:
                raise ChromeError("That chat changed before I opened it, so please ask me again.")
            sounds, wanted = {}, []

            def collect(messages):
                nonlocal wanted
                wanted, done = select([m for m in messages if m.get("voice") and not m["mine"]])
                for m in reversed(wanted):
                    key = m["id"]
                    if key not in sounds and (m.get("seconds") or 0) <= MAX_SECONDS:
                        page.eval(f"{SHOW}({json.dumps(key)})")
                        self.sleep(0.2)
                        sounds[key] = sound(page, key, key in allowed)
                return done
            self._messages(page, chat, None, collect)
            return [(m, sounds.get(m["id"])) for m in wanted]

    def files(self, chat: dict, words: str, folder) -> list[tuple[dict, Path | None]]:
        """Open one of those chats, which marks it as read, and save the files meant by `words` (whatsapp_files.choose) in `folder`: (the
        message, where it is now, or None if it couldn't be had)."""
        from . import whatsapp_files

        with self._page() as page:
            self._home(page)
            self._search(page, chat["name"])
            wanted, got = [], {}

            def collect(messages):
                nonlocal wanted
                wanted, done = whatsapp_files.choose(messages, words)
                if done:
                    take()
                return done

            def take():
                for m in wanted:
                    if m["id"] not in got:
                        page.eval(f"{SHOW}({json.dumps(m['id'])})")
                        self.sleep(0.3)
                        got[m["id"]] = whatsapp_files.fetch(page, m, folder)
            self._messages(page, chat, None, collect)
            take()  # the end of the chat came first
            return [(m, got[m["id"]]) for m in wanted]

    def take(self, chat: dict, ids: list[str], folder) -> dict[str, Path | None]:
        """Save the files of just these messages of one chat, found by its id, in `folder`: where each is now, or None if it couldn't be had."""
        from . import whatsapp_files

        with self._list_page() as page:
            self._search(page, chat["name"])
            now = [r for r in page.eval(LIST) if r["id"] == chat["id"] and r["name"] == chat["name"]]
            if not chat["id"] or len(now) != 1 or now[0]["group"]:
                raise NotThere("That chat isn't as it was, so I took nothing.")
            got = {}

            def collect(messages):
                for m in messages:
                    if m["id"] in ids and m["id"] not in got and (m.get("file") or m.get("photo")):
                        page.eval(f"{SHOW}({json.dumps(m['id'])})")
                        self.sleep(0.3)
                        got[m["id"]] = whatsapp_files.fetch(page, m, folder)
                return len(got) == len(set(ids))
            self._messages(page, chat, None, collect)
            return {i: got.get(i) for i in ids}

    def _messages(self, page, chat: dict, enough, collect=None) -> list[dict]:
        self._open(page, chat["name"], chat["id"], chat["group"], reading=True)
        with _timed("read"):
            if enough is last_few and not collect:
                return self._tail(page, chat)
            return self._history(page, chat, enough, collect)

    def _tail(self, page, chat) -> list[dict]:
        """Wait for the newest bubbles, without filling gaps or scrolling up through older history."""
        was, seen, still = None, {}, 0
        for _ in range(40):
            self.sleep(0.1)
            now = page.eval(TAIL)
            self._keep(seen, now)
            now = [(k, seen.get(k)) for k, _ in now]  # one that unfolds pushes others off the screen, where they are emptied
            still = still + 1 if now == was else 0
            if still >= 14 or now and still and all(m and not m["long"] for _, m in now):
                break
            was = now
            # An empty bubble at the bottom may be off screen, e.g. the chat opened at the unread marker.
            show = now and (now[-1][0] if not now[-1][1] else next((k for k, m in reversed(now) if m and m["long"]), None))
            if show:
                page.eval(f"{SHOW}({json.dumps(show)})")
        # Never present an older bubble as the last while a newer one is still missing.
        for i in range(len(now) - 1, -1, -1):
            if not now[i][1]:
                now = now[i + 1:]
                break
        return self._bubbles([k for k, _ in now], dict(now), chat)

    @staticmethod
    def _keep(seen: dict, now: list):
        """What the page shows of each now, unless it is folded and more of it was seen before: one that left the screen is folded again."""
        seen.update({k: m for k, m in now if m and not (k in seen and m.get("long") and len(seen[k]["text"]) > len(m["text"]))})

    def _history(self, page, chat, enough, collect):
        seen, ids, there, filled, oldest, still, stuck = {}, [], [], set(), "", 0, set()

        def take():
            """Add what the page has now. It holds about 100 messages, and lets go of the newest as older ones come in."""
            nonlocal there, filled
            now = page.eval(CHAT)
            self._keep(seen, now)
            was, there, filled = len(ids), [k for k, _ in now], {k for k, m in now if m}
            known = set(ids)
            at = next((ids.index(k) for k in there if k in known), 0)
            for k in there:
                if k in known:
                    at = ids.index(k) + 1
                else:
                    ids.insert(at, k)
                    at += 1
            return len(ids) != was

        def fill():
            """Show what was never on the screen, or was cut short, while the page still has it."""
            nonlocal oldest
            want = there
            oldest = want[0] if want else oldest
            for _ in range(3):
                for k in reversed([k for k in want if k not in stuck and (k not in seen or seen[k]["long"])]):
                    if not show(k):
                        return

        def show(k) -> bool:
            """Show that one, and stay with it until all of it is there: away from the screen it is folded again. False when the time is up."""
            same, size, looks = 0, 0, 0
            while time.time() < until + READ_SECONDS:
                looks += 1
                page.eval(f"{SHOW}({json.dumps(k)})")
                self.sleep(0.15)
                take()
                m = seen.get(k)
                if not m or not m["long"]:
                    return True
                if k in filled:  # while it is empty, there was nothing to press
                    same, size = (0, len(m["text"])) if len(m["text"]) > size else (same + 1, size)
                if same >= (UNFOLD if len(stuck) < 3 else 1) or looks >= 5 * UNFOLD:  # when the button does nothing any more, it does so for all of them
                    stuck.add(k)
                    return True
            return False

        def full():
            return ids[ids.index(oldest):] if oldest else []  # showing the top one brings in more above it, still empty
        until = time.time() + READ_SECONDS
        while time.time() < until:
            self.sleep(0.4)
            still = 0 if take() else still + 1
            if still >= 3:  # nothing more is coming in by itself
                fill()
                done = collect(self._bubbles(full(), seen, chat)) if collect else enough(full())
                if done or still >= 8 or not page.eval(UP):
                    break
        ids = full()
        missing = [k for k in ids if k not in seen]
        if missing:
            print(f"[whatsapp] {len(missing)} of {len(ids)} messages stayed empty{', the newest too' if ids[-1] in missing else ''}.")
        if cut := sum(k in seen and seen[k]["long"] for k in ids):
            print(f"[whatsapp] {cut} long message{'s' if cut > 1 else ''} wouldn't unfold.")
        return self._bubbles(ids, seen, chat)

    @staticmethod
    def _bubbles(ids, seen, chat) -> list[dict]:
        out, who = [], ""
        for k in ids:
            m = seen.get(k)
            if not m:
                who = ""  # the next one may be someone else's
                continue
            if m.get("voice") and m.get("incoming") and not chat["group"]:
                who = chat["name"]  # a voice bubble sometimes has no copyable text or sender label
            else:
                who = "You" if m["own"] or m.get("outgoing") else m["label"] or who
            note = {"voice": True, "seconds": m.get("seconds")} if m.get("voice") else {}
            note.update({key: m[key] for key in ("file", "photo", "long") if m.get(key)})
            if "day_first" in m:
                note["day_first"] = m["day_first"]
            out.append({"id": k, "mine": who == "You", "who": "" if who == "You" else who, "at": m["at"], "text": m["text"], "status": m["own"], **note})
        return [m for m in out if m["mine"] or m["who"]]

    def send(self, phone: str, text: str) -> str:
        """Send `text` to a number like 962791234567. Returns how far it got: "waiting" (still on this PC), "sent" (one
        tick), "delivered" (two), "read", "failed", or "" if it couldn't be found in the chat, so it must not simply
        be tried again. Raises ChromeError if nothing was sent."""
        with self._page() as page:
            page.go(f"{self.site}/send?phone={phone}&text={quote(text)}")
            before = self._ready(page, text)
            return self._enter(page, text, before, self._number_chat(page, phone))

    def _select(self, page, name, still, direct=""):
        chat = ""
        if still or direct:
            if direct and not direct.endswith(("@lid", "@c.us")):
                raise NotThere("I couldn't verify a private WhatsApp chat.")
            now = [r for r in page.eval(LIST) if r["name"] == name and not r["group"] and (not direct or r["id"] == direct)]
            if len(now) != 1 or not now[0]["id"] or still and not still(now[0]):
                raise NotThere(f"{name}'s chat isn't as it was, so nothing was sent.")
            chat = now[0]["id"]
        self._click(page, name, chat)

    def send_to(self, name: str, text: str, still=None, *, direct: str = "") -> str:
        """The same, to someone `find` found, by exactly the name WhatsApp shows. still(row): for one that goes with nobody there, whether it is still to go,
        asked with their chat as the list shows it (see `unread`) just before it is opened. Such a one leaves a window the user has open alone.
        direct: pin this send to an already confirmed individual chat and check the exact draft and new bubble."""
        with self._list_page(spare=still is not None) as page:
            self._search(page, name)
            with _timed("open"):
                self._select(page, name, still, direct)
                self._opened(page, name, again=lambda: self._select(page, name, still, direct))
            now = self._box_free(page, name, text)
            mine = not now["flat"]  # the box was empty, so what is in it from here on is his own
            try:
                if mine:
                    self._writing(name, text)
                    self._type(page, text)
                before = self._ready(page, text)
                if not page.eval(f"{OPEN}({json.dumps(name)})")["right"]:
                    raise ChromeError(f"WhatsApp moved away from {name}'s chat, so nothing was sent.")
                self.wrote.append(text)
                got = self._enter(page, text, before, direct=direct, name=name, still=still)
                if not got and self._unsent(page, name, text):
                    raise ChromeError("WhatsApp didn't take the message, so nothing was sent.")
            except Exception:  # nothing was sent: _enter raises none once it has pressed Enter, and _unsent none at all
                if mine and self._take_back(page, name, text):
                    self._writing(name, text, gone=True)
                raise
            if got or self._is_empty(page, name):
                self._writing(name, text, gone=True)
            return got

    def _is_empty(self, page, name: str) -> bool:
        """Whether nothing is left in that chat's box."""
        try:
            return page.eval(f"{OPEN}({json.dumps(name)})")["right"] and not page.eval(STATE)["flat"]
        except Exception as e:  # it has gone all the same
            print(f"[whatsapp] {e.__class__.__name__}")
            return False

    def _unsent(self, page, name: str, text: str) -> bool:
        """Whether a message that was nowhere in the chat after Enter is still in its box, whole: then it surely hasn't gone."""
        try:
            now, head = page.eval(STATE), page.eval(f"{OPEN}({json.dumps(name)})")
            return bool(now["flat"]) and head["right"] and not head["group"] and _in_box(now["box"] or "", text)
        except Exception as e:  # it may have gone
            print(f"[whatsapp] {e.__class__.__name__}")
            return False

    def _drafts(self) -> dict[str, float]:
        try:
            kept = json.loads(self.drafts.read_text(encoding="utf-8")) if self.drafts else {}
            return {k: at for k, at in kept.items() if isinstance(at, (int, float)) and time.time() - at < DRAFT_DAYS * 86400}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _writing(self, name: str, text: str, gone: bool = False):
        """Before he types it, and once it is out of the box again. If it can't be written down, he only won't know those words again."""
        if not self.drafts:
            return
        try:
            left = {k: at for k, at in self._drafts().items() if k != _print_of(name, text)} | ({} if gone else {_print_of(name, text): time.time()})
            self.drafts.parent.mkdir(parents=True, exist_ok=True)
            file_io.write(self.drafts, json.dumps(dict(list(left.items())[-20:])), replace=True)
        except OSError as e:
            print(f"[whatsapp] {e.__class__.__name__}")

    def _own_leftover(self, page, name: str, box: str) -> bool:
        """Whether the box held just what he had written for that very person before, whole, and is empty now."""
        if _print_of(name, box) not in self._drafts() or not self._take_back(page, name, box):
            return False
        print("[whatsapp] Cleared what I had left in the box myself.")
        self._writing(name, box, gone=True)
        return True

    def may_clear(self, left: HalfWritten | None):
        """The user has agreed that these very words in that chat's box are thrown away, the next time something is sent there. None: no longer."""
        self._throw_away = (left.name, left.words, time.monotonic()) if left else ("", "", 0.0)

    def _box_free(self, page, name: str, text: str = "") -> dict:
        """The page's STATE, with that chat's box empty or holding `text` already. Raises HalfWritten when something else is in it."""
        now = page.eval(STATE)
        if now["flat"] and (not text or not _in_box(now["box"], text)):
            (who, words, at), self._throw_away = self._throw_away, ("", "", 0.0)
            agreed = (who, words) == (name, now["box"]) and time.monotonic() - at <= 120 and self._take_back(page, name, words)
            if not agreed and not self._own_leftover(page, name, now["box"]):
                raise HalfWritten(name, now["box"])
            now = page.eval(STATE)
        return now

    def _take_back(self, page, name: str, words: str) -> bool:
        """Empty the message box of that chat, so that words which didn't go don't stand in the way of the next, or go with them. Whether it is empty.
        Only while there is nothing in it but `words`: the user may have written there meanwhile."""
        try:
            for _ in range(4):
                now = page.eval(f"{OPEN}({json.dumps(name)})")
                if not now["right"] or now["group"]:
                    break
                box = page.eval(STATE)
                if not box["flat"]:
                    return True
                if not _his(box["box"], words) or not page.eval(ALL_OF_IT):
                    break
                self.sleep(0.1)
                self._key(page, "Backspace", 8)
                self.sleep(0.3)
            else:
                if not page.eval(STATE)["flat"]:
                    return True
        except Exception as e:  # why it didn't go matters more
            print(f"[whatsapp] {e.__class__.__name__}")
        print("[whatsapp] What I had written is still in the box.")
        return False

    def send_file(self, phone: str, file, *, recording: float = 0) -> str:
        """Send a video or another file to a number. The same answers as `send`."""
        with self._page(seconds=45 + FILE_SECONDS + FILE_GONE_SECONDS) as page:
            page.go(f"{self.site}/send?phone={phone}")
            before = self._ready(page, "")
            return self._drop_in(page, file, before, self._number_chat(page, phone), recording=recording, phone=phone)

    def send_file_to(self, name: str, file, still=None, *, recording: float = 0, direct: str = "") -> str:
        """The same, to someone `find` found, by exactly the name WhatsApp shows. direct: pin it to that one chat, as in `send_to`."""
        with self._list_page(seconds=45 + FILE_SECONDS + FILE_GONE_SECONDS) as page:
            self._search(page, name)
            with _timed("open"):
                self._select(page, name, still, direct)
                self._opened(page, name, again=lambda: self._select(page, name, still, direct))
            before = self._box_free(page, name)
            if not page.eval(f"{OPEN}({json.dumps(name)})")["right"]:
                raise ChromeError(f"WhatsApp moved away from {name}'s chat, so nothing was sent.")
            return self._drop_in(page, file, before, name, recording=recording, direct=direct, still=still)

    @staticmethod
    def _number_chat(page, phone):
        """A deep link may open a saved name. Reject a different number or a group, and pin the heading."""
        now = page.eval(f'{OPEN}("")')
        name = now.get("heading", "")
        digits = "".join(c for c in name if c.isdecimal())
        if (not name or now["group"] or any(n != phone for n in now["numbers"])
                or digits and not any(c.isalpha() for c in name) and digits != phone):
            raise ChromeError("I couldn't verify the WhatsApp number, so nothing was sent.")
        return name

    @staticmethod
    def _same_chat(page, name):
        if name:
            now = page.eval(f"{OPEN}({json.dumps(name)})")
            if not now["right"] or now["group"]:
                raise ChromeError("The WhatsApp chat changed, so nothing was sent.")

    @staticmethod
    def _pinned(page, name, direct, still=None):
        """Right before something goes to one very chat: that it is that one which is open, by the messages in it, and that it is still to go."""
        if still:
            rows = [r for r in page.eval(LIST) if r["id"] == direct and not r["group"] and r["name"] == name]
            if len(rows) != 1 or not still(rows[0]):
                raise NotThere("The conversation changed. Nothing was sent.")
        head = page.eval(f"{OPEN}({json.dumps(name)})")
        if not head["exact"] or head["group"] or not _only(page.eval(STATE)["messages"], direct):
            raise NotThere("The chat changed. Nothing was sent.")

    def _drop_in(self, page, file, before: dict, name: str = "", *, recording=0, phone="", direct="", still=None) -> str:
        """Choose the file for the open chat, or drop it there where that can't be done, wait for WhatsApp to show it, and press its send button."""
        def audio(button=None):
            return outgoing(page, _STATUS, self.site, phone, name, Path(file).name, recording, button)

        if recording and (before["box"] is None or before["flat"] or audio() is None):
            raise ChromeError("I couldn't verify the WhatsApp chat.")
        if page.eval(PREVIEW):
            raise self._odd(page, "WhatsApp already had something waiting to be sent, so I've sent nothing.")
        if recording or not attach(page, file):
            at = page.eval(MIDDLE)
            for kind in ("dragEnter", "dragOver", "drop"):
                page.call("Input.dispatchDragEvent", type=kind, x=at["x"], y=at["y"], data={"items": [], "files": [os.fspath(file)], "dragOperationsMask": 1})
                self.sleep(0.2)
        until, send, was = time.time() + FILE_SECONDS, None, None
        settled = False
        while time.time() < until:
            self.sleep(0.3)
            send = page.eval(PREVIEW)
            if send and send == was:  # it has stopped moving into place
                settled = True
                break
            was = send
        if not settled or not send or send["count"] != 1:
            raise self._odd(page, "WhatsApp didn't take the file, so nothing was sent.")
        if recording:
            before = audio(send)
            if before is None or not settled or page.eval(PREVIEW) != send:
                raise ChromeError("I couldn't verify the recording and recipient.")
        os.fspath(file)  # chat_files checks the original again after WhatsApp built the preview
        self._same_chat(page, name)
        if direct:
            self._pinned(page, name, direct, still)
        if page.eval(PREVIEW) != send:
            raise ChromeError("The file preview changed, so nothing was sent.")
        try:  # the click itself may have gone through even if its reply never arrived
            for kind in ("mousePressed", "mouseReleased"):
                page.call("Input.dispatchMouseEvent", type=kind, x=send["x"], y=send["y"], button="left", clickCount=1)
            if recording:
                until = time.monotonic() + FILE_GONE_SECONDS
                while time.monotonic() < until:
                    self.sleep(0.3)
                    now = audio()
                    if now is None:
                        return ""
                    got = tick(before, now)
                    if got in ("sent", "read", "delivered", "failed"):
                        return got
                return ""
            return self._gone(page, "", before, FILE_GONE_SECONDS)
        except Exception as e:  # it may have gone, so it mustn't look as if nothing was sent
            print(f"[whatsapp] {e.__class__.__name__}")
            return ""

    @_timed("open")
    def _open(self, page, name: str, chat: str = "", group: bool = False, reading: bool = False):
        self._click(page, name, chat, reading)
        self._opened(page, name, group, again=lambda: self._click(page, name, chat, reading))

    def _click(self, page, name: str, id: str = "", reading: bool = False):
        was = None
        for _ in range(12):  # after a search is cleared, the rows slide past each other to their places for a moment
            at = page.eval(f"{WHERE}({json.dumps(name)}, {json.dumps(id)}, {json.dumps(reading)})")
            if at == was and (at["count"] != 1 or at["clear"]):
                break
            was = at
            self.sleep(0.15)
        else:
            at = {**at, "clear": False}  # it never stood still
        if at["count"] != 1:
            raise NotThere(f"I couldn't find just one {name} on WhatsApp, so nothing was sent.")
        if not at["clear"]:
            raise ChromeError("Something was in the way in WhatsApp, so nothing was sent.")
        for kind in ("mousePressed", "mouseReleased"):
            page.call("Input.dispatchMouseEvent", type=kind, x=at["x"], y=at["y"], button="left", clickCount=1)

    def get_ready(self):
        """Start loading WhatsApp, as it is about to be needed, without waiting for it. It is only the page: nothing is
        looked for or opened."""
        if self.chrome.in_use or not self._readying.acquire(blocking=False):
            return  # when someone is watched for, it is loaded already

        def load():
            try:
                with self.chrome.page(patient=True, keep=KEPT) as page:  # patient: a sign-in window stays as it is
                    if not page.kept:
                        self._size(page)
                        page.go(self.site)
                    page.keep = True
            except Exception as e:  # said when it is really asked for
                print(f"[whatsapp] not loaded ahead: {e.__class__.__name__}")
            finally:
                self._readying.release()
        threading.Thread(target=load, name="whatsapp-ready", daemon=True).start()

    def _home(self, page):
        """The list of chats, with nothing searched for and no chat open."""
        if not page.kept:
            visit(page, self.site)
        self._chats(page)

    def _leave(self, page) -> bool:
        """Go back to the list, for the next request. With a chat left open, what they write next would show as read.
        False if that failed. It never raises, as the message may have been sent by now."""
        try:
            for _ in range(8):
                now = page.eval(LEFT)
                if not now["chat"] and not now["query"] and now["box"]:
                    return True
                if now["query"]:
                    page.eval(SEARCH)
                    self._key(page, "Backspace", 8)
                else:
                    self._key(page, "Escape", 27)
                self.sleep(0.1)
            page.go(self.site)  # it loads again by itself, before anyone needs it
            return True
        except Exception as e:
            print(f"[whatsapp] not kept open: {e.__class__.__name__}")
            return False

    @staticmethod
    def _size(page):
        page.call("Emulation.setDeviceMetricsOverride", width=1300, height=3000, deviceScaleFactor=1, mobile=False)  # a tall page has more of a list or a chat filled in at once

    @contextmanager
    def _list_page(self, **options):
        """Time acquiring Chrome and loading the chat list, excluding the work done on it."""
        with ExitStack() as stack:
            with _timed("page"):
                page = stack.enter_context(self._page(**options))
                self._home(page)
            yield page

    @contextmanager
    def _page(self, patient: bool = False, spare: bool = False, seconds: float = 45):
        """seconds: the longest that somebody at the computer waits for all of it. Nobody waits for what goes on by itself: the list is watched for
        hours, and a long chat or a big file takes minutes. There each step has its own limit, in Page.call and here."""
        limit = slow_internet.application(seconds) if slow_internet.foreground() and not patient else nullcontext()
        try:
            with limit, self.chrome.page(keep=KEPT, **({"patient": True} if patient else {}), **({"spare": True} if spare else {})) as page:
                if not page.kept:
                    self._size(page)
                yield page
                if not patient or self.chrome.wanted:  # what waits for Chrome may well be a question about WhatsApp
                    page.keep = self._leave(page)
        except PageError as e:
            print(f"[whatsapp] {e.__class__.__name__}")
            raise ChromeError("WhatsApp's page didn't work properly just now, so nothing was sent.") from e

    def _odd(self, page, said: str) -> ChromeError:
        """For a page that isn't as expected: what it's made of goes in the log, with no names or messages."""
        print(f"[whatsapp] Unexpected page: {page.eval(SHAPE)}")
        return ChromeError(said)

    def _chats(self, page):
        """Wait for the list of chats. Without internet WhatsApp shows those it had, and nothing that is new."""
        if page.eval("navigator.onLine === false") and not online.reachable():
            raise ChromeError(or_offline("", "I can't look at WhatsApp"))
        until, unlinked = time.time() + self.load_seconds, 0
        while time.time() < until:
            if not page.kept:
                self.sleep(0.4)
            page.kept = False  # one that was left open is most likely there at once
            try:
                linked, now = page.eval(STATE)["linked"], page.eval(LEFT)
            except PageError:  # still loading
                continue
            unlinked = 0 if linked else unlinked + 1
            if unlinked >= 3:
                raise NotLinked("WhatsApp isn't linked to me yet.")
            if linked and now["box"]:
                if now["dialog"]:  # "What's new"
                    self._key(page, "Escape", 27)
                return
        raise self._odd(page, or_offline("WhatsApp didn't show your chats, so nothing was sent.", "nothing was sent"))

    @_timed("search")
    def _search(self, page, query: str) -> list[str]:
        """What WhatsApp lists for `query`, once the list has stopped changing."""
        page.eval(SEARCH)
        if not page.eval(LEFT)["focused"]:
            raise self._odd(page, "I couldn't get into WhatsApp's search box, so nothing was sent.")
        page.call("Input.insertText", text=query)
        names, every, same, until = None, "", 0, time.time() + 15
        while time.time() < until:
            self.sleep(0.3)
            now = page.eval(LEFT)
            if _flat(now["query"]) != _flat(query):
                names, same = None, 0
                continue
            same = same + 1 if (now["names"], now["all"]) == (names, every) else 0
            names = [ChatName(name, key) for name, key in zip(now["names"], now["ids"], strict=True)]
            every = now["all"]
            if same >= (4 if names else 10):  # contacts come in after chats, and later still when there are none yet
                return names
        if names is None:
            raise self._odd(page, "WhatsApp's search didn't work, so nothing was sent.")
        return names

    def _opened(self, page, name: str, group: bool = False, again=None):
        """Returns once the chat they meant is the one that is open. again: chooses it once more, with every check it had the first
        time, as a click just when the list moves under it opens nothing."""
        for n in range(40):
            if n == 12 and again:
                try:
                    again()
                except NotThere:
                    pass  # the list has gone on, perhaps to that very chat: below it is only looked for
            self.sleep(0.25)
            now = page.eval(f"{OPEN}({json.dumps(name)})")
            if now["right"] and now["box"]:
                if now["group"] and not group:
                    raise ChromeError(f"{name} is a group on WhatsApp, and I only message one person at a time. Nothing was sent.")
                return
        raise self._odd(page, f"I couldn't be sure WhatsApp had opened {name}'s chat, so nothing was sent.")

    def _type(self, page, text: str):
        page.eval(FOCUS)
        if not page.eval(STATE)["focused"]:
            raise ChromeError("I couldn't get into WhatsApp's message box, so nothing was sent.")
        # Typed line by line, a list gets each mark twice: WhatsApp adds the next "2." by itself. What is pasted it leaves alone.
        if len(text.splitlines()) > 1 and not page.eval(f"{PASTE}({json.dumps(text)})"):
            return self.sleep(0.3)
        for i, line in enumerate(text.splitlines()):
            if i:
                self._key(page, "Enter", 13, text="\r", modifiers=8)  # with Shift: a new line, not send
            if line:
                page.call("Input.insertText", text=line)

    @staticmethod
    def _key(page, key: str, code: int, text: str = "", modifiers: int = 0):
        k = dict(key=key, code=key, windowsVirtualKeyCode=code, modifiers=modifiers)
        if sys.platform != "darwin":  # a Mac's Chrome passes one with this on to macOS when the page has no use for it, and from then on
            k["nativeVirtualKeyCode"] = code  # takes the page for hidden: it stops drawing, and scrolling loads nothing more
        page.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **k, **({"text": text} if text else {}))
        page.call("Input.dispatchKeyEvent", type="keyUp", **k)

    def _enter(self, page, text: str, before: dict, name: str = "", *, direct: str = "", still=None) -> str:
        page.eval(FOCUS)
        if not page.eval(STATE)["focused"]:
            raise ChromeError("I couldn't get into WhatsApp's message box, so nothing was sent.")
        for _ in range(12):  # the chat's older messages may still be coming in
            self.sleep(0.4)
            before, was = page.eval(STATE), before
            if [m["id"] for m in before["messages"]] == [m["id"] for m in was["messages"]]:
                break
        if not before["focused"] or not _in_box(before["box"] or "", text):
            raise (NotThere if direct else ChromeError)("The message in WhatsApp's box changed, so nothing was sent.")
        if direct:
            # The list can change while the chat opens or the draft is typed. Update the
            # pre-send preview and let a new reply veto a reminder, right up to Enter.
            if still:
                rows = [r for r in page.eval(LIST) if r["id"] == direct and not r["group"] and r["name"] == name]
                if len(rows) != 1 or not still(rows[0]):
                    raise NotThere("The conversation changed. Nothing was sent.")
            head = page.eval(f"{OPEN}({json.dumps(name)})")
            if not head["exact"] or head["group"] or not _only(before["messages"], direct) or not before["focused"]:  # the words were looked at above
                raise NotThere("The chat or the words changed. Nothing was sent.")
        else:
            self._same_chat(page, name)
        try:
            self._key(page, "Enter", 13, text="\r")
            return self._gone(page, text, before, direct=direct)
        except Exception as e:  # from here on it may have been sent, so never say it wasn't
            print(f"[whatsapp] {e.__class__.__name__}")
            return ""

    def _ready(self, page, text: str) -> dict:
        """Wait for the chat to be open with the message, and nothing else, in its box."""
        until, unlinked, wrong = time.time() + self.load_seconds, 0, 0
        while time.time() < until:
            self.sleep(0.4)
            try:
                now = page.eval(STATE)
            except PageError:  # still loading
                continue
            if now["nobody"]:
                raise ChromeError("That number isn't on WhatsApp.")
            unlinked = 0 if now["linked"] else unlinked + 1
            if unlinked >= 3:
                raise NotLinked("WhatsApp isn't linked to me yet.")
            if now["box"] is not None and (now["flat"] == _flat(text) or _lines(now["box"]) == _lines(text)):
                return now
            wrong = wrong + 1 if now["flat"] else 0
            if wrong > 12:
                raise ChromeError("There was something else in that WhatsApp chat's box, so I've sent nothing.")
        raise ChromeError(or_offline("WhatsApp didn't open the chat, so nothing was sent.", "nothing was sent"))

    def _gone(self, page, text: str, before: dict, seconds: float = 0, *, direct: str = "") -> str:
        """Find the message in the chat and watch how far it gets. Closing sooner could lose it."""
        old, got = {m["id"] for m in before["messages"]}, ""
        starts = _begins(text)
        until = time.time() + (seconds or self.gone_seconds)
        while time.time() < until:
            self.sleep(0.3)
            messages = page.eval(STATE)["messages"]
            # Below the ones that were there, as older ones may be added above. Only the user's own have a status.
            last = max((i for i, m in enumerate(messages) if m["id"] in old), default=-1)
            if direct:
                fresh = {m["id"] for m in messages[last + 1:] if last >= 0 and not m["id"].startswith("false_") and _only([m], direct)}
                now = next((m["own"] for k, m in reversed(page.eval(CHAT)) if k in fresh and m and m["own"] and _no_bullets(m["text"]) in _begins(text, None)), got)
            else:
                now = next((m["status"] for m in reversed(messages[last + 1:]) if m["status"] and any(s in _no_bullets(m["text"]) for s in starts)), got)
            if now == "sent" != got:
                until = min(until, time.time() + self.arrive_seconds)
            got = now
            if got in ("delivered", "read", "failed"):
                break
        if got:
            self.sleep(0.5)
        else:
            self._odd(page, "The message wasn't in the chat after Enter.")
        return got
