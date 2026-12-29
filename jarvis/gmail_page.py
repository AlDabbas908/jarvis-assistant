"""The small part of Gmail's desktop page we use. No selectors by class, no commands from email HTML.

Every evaluation, including the final press, checks the origin, the Gmail path and the account again.
Never return field values, page text or even query strings from a sign-in or challenge.
"""
import json

_PAGE = r"""((origin, op, arg) => {
  const path = location.pathname, stopped = why => ({stop: why});
  if (location.origin !== origin || !/^\/mail\/u\/\d+\/$/.test(path)) {
    if (location.hostname === 'accounts.google.com') {
      if (/rejected|denied|unsupported|blocked/i.test(path)) return stopped('refused');
      if (/challenge|verify|recovery|speedbump/i.test(path)) return stopped('security');
      return stopped(/identifier|servicelogin|accountchooser|signin\/?$/i.test(path) ? 'out' : 'security');
    }
    if (['www.google.com','workspace.google.com'].includes(location.hostname) && path.includes('/gmail/')) return stopped('out');
    return stopped('changed');
  }
  const visible = e => e && e.getClientRects().length && getComputedStyle(e).visibility === 'visible';
  const all = (root, css) => root ? [...root.querySelectorAll(css)].filter(visible) : [];
  const one = list => list.length === 1 ? list[0] : null;
  const clean = s => (s || '').replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, '').trim();
  const name = e => clean(e.getAttribute('aria-label') || e.getAttribute('data-tooltip') || e.title || e.placeholder || e.innerText);
  const named = (root, css, re) => all(root, css).filter(e => re.test(name(e)));
  const button = 'button,[role=button]', field = 'input:not([type=hidden]),textarea,[role=textbox],[role=combobox]';
  const messages = '[data-legacy-message-id],[data-message-id],[role=article]';
  const outside = e => !e.closest(messages + ',[role=document],[contenteditable=true]');
  if (document.querySelector('input[type=password],input[autocomplete=one-time-code],input[name=Passwd]')) return stopped('security');
  const warning = named(document, 'h1,[role=alert],[role=alertdialog]', /^(?:couldn.t sign you in|this browser or app may not be secure|تعذّر تسجيل الدخول|impossible de vous connecter)/i).filter(outside);
  if (warning.length) return stopped('refused');
  if (named(document, 'h1,[role=alertdialog]', /^(?:verify it.s you|security check|2.step verification|التحقق من هويتك|confirmez votre identité)/i).filter(outside).length) return stopped('security');
  const accounts = named(document, 'a[aria-label],[role=button][aria-label],button[aria-label]', /^(?:google account|حساب google|compte google|cuenta de google)\s*[:：]/i).filter(outside);
  if (!accounts.length && named(document, 'a,button,[role=button]', /^(?:sign in|تسجيل الدخول|connexion|iniciar sesión)$/i).filter(outside).length) return stopped('out');
  const profile = one(accounts);
  if (!profile) return null;
  const address = one(name(profile).match(/[\w.+-]+@[\w.-]+\.[a-z]{2,}/ig) || []);
  if (!address) return stopped('changed');
  const account = address.toLowerCase(), index = +path.split('/')[3];
  if (arg.account && (arg.account !== account || arg.index !== index)) return stopped('account');
  const main = one(all(document, 'main,[role=main]'));
  if (!main || main.getAttribute('aria-busy') === 'true') return null;
  if (op === 'account') return {account, index};
  const editors = () => all(document, '[role=textbox][contenteditable=true]').filter(e => !e.closest('[role=document]'));
  const busy = () => editors().length || all(document, '[role=dialog],[role=alertdialog]').length;
  if (op === 'closed') return busy() ? null : {closed:true};
  const safe = e => visible(e) && !e.closest('a,[role=link],[download],[role=document],[contenteditable=true],[aria-disabled=true],:disabled');
  const press = e => {
    if (!safe(e)) return stopped('changed');
    e.click();
    return {pressed:true};
  };
  const attr = (e, key) => e.getAttribute(key) || '';
  const email = e => clean(attr(e,'email') || attr(e,'data-hovercard-id') || attr(e,'data-email')).toLowerCase();
  const people = '[email],[data-email],[data-hovercard-id*="@"]';
  const stamp = e => {
    const raw = clean(attr(e,'datetime') || e.title || attr(e,'aria-label'));
    let s = raw.replace(/[٠-٩]/g, n => '٠١٢٣٤٥٦٧٨٩'.indexOf(n)).replace(/،/g, ',').replace(/\sص$/, ' AM').replace(/\sم$/, ' PM');
    for (const loc of ['ar','fr','es']) {
      for (let i=0; i<12; i++) {
        const d = new Date(2020,i,1);
        for (const month of ['long','short']) {
          const word = d.toLocaleString(loc,{month});
          if (s.includes(word)) s = s.replace(word, d.toLocaleString('en',{month:'short'}));
        }
      }
    }
    s = s.replace(/ (?:at|à|في|de|a las) /g, ' ').replace(/^[^\d,]+,\s*/, '');
    if (!/\d{4}/.test(s) || !/\d:\d\d/.test(s)) return '';
    const ms = Date.parse(s);
    return Number.isFinite(ms) ? new Date(ms).toISOString() : '';
  };
  const rows = () => all(main, 'tr,[role=row]').filter(e => !e.closest(messages) && !e.querySelector('[role=columnheader],th'));
  const about = row => {
    const subject = one(all(row, '[data-legacy-thread-id],[data-thread-id]'));
    const senders = all(row, people), who = senders.at(-1);
    const dates = all(row, 'time[datetime],[title],[aria-label]').filter(e => /[0-9٠-٩]:[0-9٠-٩]/.test(e.title || attr(e,'datetime') || attr(e,'aria-label'))).map(stamp).filter(Boolean);
    if (!subject || !who || !dates.length) return null;
    const id = attr(subject,'data-legacy-thread-id') || attr(subject,'data-thread-id');
    return {id, last:attr(subject,'data-legacy-last-message-id'), address:email(who),
      who:(attr(who,'name') || who.innerText || email(who)).trim(), subject:subject.innerText.trim(), at:dates.at(-1),
      important:!!named(row, '[aria-label]', /^(?:important|مهمة|importante)\b/i).length,
      draft:!!named(row, '[aria-label]', /^(draft|مسودة|brouillon|borrador)$/i).length};
  };
  if (op === 'rows' || op === 'open') {
    if (location.hash !== arg.hash) return null;
    if (arg.search && !named(document, 'input', /^(search mail|البحث في البريد|rechercher dans les messages|buscar en el correo)/i)
          .some(e => outside(e) && e.value.trim() === arg.search)) return null;
    if (arg.hash === '#sent' && !named(document, 'a[href$="#sent"],[role=link]', /^(sent|البريد المرسل|المرسلة|messages envoyés|enviados)$/i).filter(outside).length) return null;
    const list = rows(), data = list.map(about);
    if (data.some(r => !r)) return null;
    if (!data.length && !/no (?:conversations|messages|results)|nothing in sent|لا توجد (?:رسائل|محادثات|نتائج)|aucun (?:message|résultat)|no hay (?:mensajes|resultados)/i.test(main.innerText)) return null;
    if (op === 'rows') return {rows:data};
    const row = one(list.filter((e,i) => data[i].id === arg.id && data[i].subject === arg.subject));
    if (busy() || !row) return stopped(busy() ? 'draft' : 'changed');
    return press(one(all(row, '[data-legacy-thread-id],[data-thread-id]')));
  }
  const thread = () => {
    const parts = all(main, messages).filter(e => !e.parentElement.closest(messages));
    const last = parts.at(-1), heading = one(all(main, 'h2,[role=heading][aria-level="2"]').filter(outside));
    if (!last || !heading || heading.innerText.trim() !== arg.subject) return null;
    const body = one(all(last, '[role=document]')) || one(all(last,'div[dir][id]').filter(e => !e.closest('[contenteditable=true]') && !e.querySelector(people)));
    if (!body || body.closest('[contenteditable=true]')) return null;
    const headers = all(last, people).filter(e => !body.contains(e) && (e.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING));
    const from = headers[0], id = attr(last,'data-legacy-message-id') || attr(last,'data-message-id');
    if (!from || !id) return null;
    return {last, body, id, from:email(from), to:headers.slice(1).map(email), text:body.innerText.trim()};
  };
  if (op === 'message' || op === 'reply') {
    const m = thread();
    if (!m) return null;
    if (op === 'message') return {id:m.id, from:m.from, to:m.to, text:m.text.slice(0,16000)};
    if (busy()) return stopped('draft');
    if (m.id !== arg.message || m.from !== arg.to) return stopped('changed');
    const replies = named(m.last,button,/^(reply|رد|الرد|répondre|responder)$/i).filter(e => !m.body.contains(e) && !e.contains(m.body));
    return press(one(replies));
  }
  if (op === 'compose') {
    if (busy()) return stopped('draft');
    const compose = named(document,button,/^(compose|إنشاء|nouveau message|redactar)$/i).filter(e => outside(e) && !main.contains(e));
    return press(one(compose));
  }
  // Only a newly opened editor. In a reply, the original email is outside this form.
  const body = one(editors());
  if (!body || !/^(message body|نص الرسالة|corps du message|cuerpo del mensaje)$/i.test(name(body))) return null;
  const box = arg.message ? body.closest('form,[role=region]') : body.closest('[role=dialog]');
  if (!box || box.querySelector(messages + ',[role=document]') || all(document,'[role=dialog]').length !== +!arg.message) return null;
  if (arg.message) {
    const m = thread();
    if (!main.contains(box) || !m || m.body.contains(box) || m.id !== arg.message || m.from !== arg.to) return stopped('changed');
  }
  const subjects = named(box,'input', /^(subject|الموضوع|objet|asunto)$/i);
  if (subjects.length > 1) return stopped('changed');
  const subject = one(subjects);
  const recipients = named(box,field,/^(to|إلى|à|para)(?:\s+(?:recipients|المستلمون|destinataires|destinatarios))?$/i);
  const addresses = () => {
    const inputs = [...box.querySelectorAll('input[name=to],input[name=cc],input[name=bcc]')].filter(e => e.value.trim());
    const chips = all(box, people).filter(e => !body.contains(e));
    const values = inputs.map(e => clean(e.value).replace(/^[^<>,;@]*<([^<>]+)>$/, '$1').toLowerCase());
    if (values.length > 1 || chips.length > 1 || inputs.some(e => e.name !== 'to')) return [];
    if (chips.length && values.length && email(chips[0]) !== values[0]) return [];
    return chips.length ? chips.map(email) : values;
  };
  const fill = (e, value) => {
    e.focus();
    e.value = value;
    e.dispatchEvent(new Event('input',{bubbles:true}));
    e.dispatchEvent(new Event('change',{bubbles:true}));
    e.blur();
  };
  if (op === 'ready') return arg.message || (one(recipients) && subject) ? {ready:true} : null;
  if (op === 'fill') {
    if (body.innerText.trim() || body.querySelector('a,img,blockquote') || box.querySelector('[name=cc][value]:not([value=""]),[name=bcc][value]:not([value=""])')) return stopped('draft');
    if (!arg.message) {
      const to = one(recipients);
      if (!to || !subject || typeof to.value !== 'string') return null;
      if (to.value || subject.value || addresses().length || box.querySelector(people)) return stopped('draft');
      fill(to, arg.to);
      fill(subject, arg.subject);
    }
    body.focus();
    if (document.activeElement !== body || !document.execCommand('insertText', false, arg.body)) return stopped('changed');
    return {filled:true};
  }
  if (op !== 'send' && op !== 'verify') return stopped('changed');
  const send = one(named(box,button,/^(send|إرسال|envoyer|enviar)(?:\s*\([^()]*\))?$/i).filter(e => !body.contains(e)));
  const copy = named(box,field,/^(cc|bcc|نسخة|نسخة مخفية الوجهة|cci|cco)(?:\s|$)/i);
  if (!send || !safe(send) || one(addresses()) !== arg.to || recipients.concat(copy).some(e => (e.value || '').trim()) ||
      (subject ? subject.value !== arg.subject : !arg.message) || body.innerText.trim() !== arg.body ||
      [...box.querySelectorAll('input[name=subjectbox],input[name=subject]')].some(e => e.value && e.value !== arg.subject) ||
      [...box.querySelectorAll('input[name=from],select[name=from]')].some(e => e.value && e.value.toLowerCase() !== account) ||
      body.querySelector('a,img,blockquote,[contenteditable=false]') || box.querySelector('[role=progressbar],[download]')) return null;
  return op === 'send' ? press(send) : {verified:true};
})"""


def evaluate(page, origin, operation, **arguments):
    return page.eval(f"{_PAGE}({json.dumps(origin)}, {json.dumps(operation)}, {json.dumps(arguments)})")
