"""The assumptions about voice messages on WhatsApp Web. These are guesses, tested against the stand-in page only.

* A chat row or a bubble has a PTT, audio or voice icon, test id or accessibility label. In the list it
  may just say "Voice message (0:40)". A bare clock in a bubble might be the time sent, so a duration
  needs a player, a label, or a separate clock. Quoted bubbles don't count.
* The open chat's data-id identifies one message. Its audio/source may already point to an in-page blob.
  Failing that, React props on the bubble or its player may hold a msg/message with that same serialized
  id and mediaData.mediaBlob (a Blob, a wrapper with _blob or url()), or a local blob URL.
* Reading existing bytes doesn't start the player or ask WhatsApp to fetch anything. Only after separate
  consent for that id may we ask the message's own downloadMedia() to fill that blob. It might report a
  play. Never use the Play button, a page-wide audio player, a remote URL, a browser download or a file.
"""
from __future__ import annotations

import base64
import json

from .own_chrome import PageError

MAX_BYTES = 12 * 1024 * 1024

VOICE = r"""
  const quoted = e => e.closest('[data-testid*="quoted"], [aria-label*="quoted" i]');
  const ownParts = (e, selector) => [...e.querySelectorAll(selector)].filter(p => !quoted(p));
  const voice = (e, preview = '') => {
    const parts = ownParts(e, 'audio, [data-testid], [data-icon], svg title, [aria-label]');
    const player = parts.filter(p => p.matches('audio') || /(?:^|[-_ ])(?:ptt|audio|voice(?![-_ ]call)|mic[-_ ]?ptt)(?:$|[-_ ])/i
      .test([p.dataset.testid, p.dataset.icon, p.getAttribute('aria-label'), p.matches('title') && p.textContent].join(' ')));
    if (!player.length && !/^voice (?:message|note)(?:\s*\(?\d+:\d\d\)?)?$/i.test(preview)) return {};
    const clock = s => (s || '').match(/(?:^|[^\d:])(\d{1,3}):([0-5]\d)(?![\d:]|\s*[ap]m)/i);
    const labels = ownParts(e, '[data-testid*="duration"], [data-icon*="duration"], [aria-label*="duration" i], time[duration]');
    let d = player.find(p => p.matches('audio') && Number.isFinite(p.duration))?.duration;
    const marked = [preview, ...labels.map(p => p.textContent), ...[...labels, ...player].map(p => p.getAttribute('aria-label'))];
    const times = (e.innerText || '').split('\n').map(s => s.trim()).filter(s => /^\d{1,3}:\d\d(\s?[ap]m)?$/i.test(s));
    if (times.length > 1 || times[0]?.startsWith('0:')) marked.push(times[0]);
    const m = marked.map(clock).find(Boolean);
    const seconds = marked.join(' ').match(/(?:(\d+)\s*min(?:ute)?s?[, ]+)?(\d+)\s*sec(?:ond)?s?\b/i);
    return {voice: true, seconds: m ? +m[1]*60 + +m[2] : seconds ? +(seconds[1] || 0)*60 + +seconds[2] : d ? Math.max(1, Math.round(d)) : null};
  };
"""

_SOUND = "(async (id, allowed, limit) => {" + VOICE + r"""
  const matches = [...document.querySelectorAll('#main [data-id]')].filter(e => e.dataset.id === id && !quoted(e));
  if (matches.length !== 1 || id.startsWith('true_')) return null;
  const bubble = matches[0];
  if (!voice(bubble).voice || bubble.closest('.message-out') || ownParts(bubble, '.message-out').length) return null;
  const local = async src => {
    try {
      let b = src;
      if (typeof src === 'string' && (src.startsWith('blob:' + location.origin + '/') || /^data:audio\/(?:ogg|opus)[;,]/i.test(src))) {
        if (src.length > limit*1.4) return null;
        const response = await fetch(src, {cache:'no-store', signal:AbortSignal.timeout(4000)});
        if (!response.ok || +response.headers.get('Content-Length') > limit) return null;
        b = await response.blob();
      }
      if (!(b instanceof Blob) || b.size > limit || await b.slice(0, 4).text() !== 'OggS') return null;
      return await new Promise(resolve => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(',')[1]);
        reader.onerror = () => resolve(null);
        reader.readAsDataURL(b);
      });
    } catch { return null; }
  };
  const media = async msg => {
    const data = msg?.mediaData || msg;
    const blob = data?.mediaBlob;
    for (const b of [blob, blob?._blob, data?.blobURL, data?.blobUrl, data?.url, data]) {
      const got = await local(b);
      if (got) return got;
    }
    if (typeof blob?.url === 'function') return local(blob.url());
  };
  const dom = async () => {
    for (const tag of ownParts(bubble, 'audio, audio source')) {
      const got = await local(tag.currentSrc || tag.src);
      if (got) return got;
    }
  };
  const ready = await dom();
  if (ready) return ready;
  let fetchable;
  const seen = new Set();
  for (const e of [bubble, ...ownParts(bubble, '[data-testid], [data-icon], button, [role="button"]')]) {
    const keys = Object.keys(e);
    let f = e[keys.find(k => k.startsWith('__reactFiber'))];
    const props = [e[keys.find(k => k.startsWith('__reactProps'))]];
    for (let i = 0; f && i < 12; i++, f = f.return) props.push(f.memoizedProps);
    for (const p of props) for (const msg of [p?.msg, p?.message, p?.data?.msg]) {
      if (!msg || seen.has(msg) || (msg.id?._serialized || msg.id) !== id || msg.id?.fromMe || msg.fromMe || msg.isViewOnce) continue;
      seen.add(msg);
      const got = await media(msg);
      if (got) return got;
      if (typeof msg.downloadMedia === 'function') fetchable = msg;
    }
  }
  if (!fetchable) return null;
  if (!allowed) return 'ask';
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  return Promise.race([(async () => {
    const result = await fetchable.downloadMedia();
    const direct = await media(result);
    if (direct) return direct;
    for (let i = 0; i < 15 && bubble.isConnected && bubble.dataset.id === id; ++i) {
      const got = await media(fetchable) || await dom();
      if (got) return got;
      await wait(200);
    }
    return null;
  })(), wait(12000).then(() => null)]);
})"""


def sound(page, key: str, allowed: bool) -> bytes | str | None:
    """A local Ogg, 'ask' for a possible played receipt, or nothing. Never print a page exception with media in it."""
    try:
        data = page.eval(f"{_SOUND}({json.dumps(key)}, {json.dumps(allowed)}, {MAX_BYTES})")
        if data == "ask" and not allowed:
            return data
        if data and len(data) <= 4 * ((MAX_BYTES + 2) // 3):
            return base64.b64decode(data, validate=True)
    except (PageError, ValueError, TypeError):
        pass
    return None


# Only metadata from this chat, never the words. A file may appear as a document
# (match its unique filename) or an audio player (match the duration).
_OUTGOING = r"""
  const main = document.querySelector('#main'), head = main?.querySelector('header');
  const title = head?.querySelector('span[dir=auto], span[title]');
  const clean = s => s.replace(/[\u200b-\u200f\ufe0f]/g, '').trim();
  const name = title && clean(title.title || words(title));
  const rows = [...document.querySelectorAll('#main [data-id]')].filter(e => !quoted(e));
  const right = name && (phone ? name.replace(/\D/g, '') === phone && /^[+()\d -]+$/.test(name)
                               : name === clean(person));
  if (!navigator.onLine || location.origin !== origin || !right ||
      rows.some(e => e.dataset.id.includes('@g.us')) || head.querySelector('[data-icon*="group" i]') ||
      /group info/i.test(head.innerText)) return null;
  const named = el => el.innerText.includes(file) || [...el.querySelectorAll('[title]')].some(e => e.title === file);
  if (button) {
    const at = document.elementFromPoint(button.x, button.y)?.closest('button,[role="button"]');
    if (!at || at.closest('footer, [data-id]') || !at.querySelector('[data-icon*="send"], svg title') &&
        !/^send$/i.test(at.getAttribute('aria-label') || '')) return null;
    const preview = at.closest('[role="dialog"]') || main;
    if ([...preview.querySelectorAll('[contenteditable=true]')].some(e => clean(e.innerText))) return null;
    const audio = [...preview.querySelectorAll('audio')].filter(e => !e.closest('[data-id]'));
    if (!named(preview) && !(audio.length === 1 && Math.abs(audio[0].duration - seconds) < 1)) return null;
  }
  return rows.slice(-40).map(e => {
    const id = e.dataset.id, out = id.startsWith('true_') || e.closest('.message-out') || e.querySelector('.message-out, [aria-label="You:"]');
    const own = !!out && !id.startsWith('false_') && !e.closest('.message-in') && !e.querySelector('.message-in');
    if (!own || [...e.querySelectorAll('[data-testid], [aria-label]')].some(quoted)) return {id, own, matches: false};
    const note = voice(e);
    return {id, own, matches: named(e) || !!note.seconds && Math.abs(note.seconds - seconds) < 1, status: status(e)};
  });
"""


def outgoing(page, status_js, site, phone, name, file, seconds, button=None):
    """Also recheck the open person and preview immediately before pressing Send."""
    from urllib.parse import urlsplit

    url = urlsplit(site)
    args = json.dumps([f"{url.scheme}://{url.netloc}", phone, name, file, seconds, button])
    code = "(([origin, phone, person, file, seconds, button]) => {" + status_js + VOICE + _OUTGOING + "})"
    return page.eval(f"{code}({args})")


def tick(before, rows):
    """Only a new outgoing attachment below the previous messages. No guess between two."""
    old = {m["id"] for m in before}
    last = max((i for i, m in enumerate(rows) if m["id"] in old), default=-1)
    if old and last < 0:
        return ""
    new = [m for m in rows[last + 1:] if m["own"]]
    return new[0]["status"] if len(new) == 1 and new[0]["id"] and new[0]["matches"] else ""
