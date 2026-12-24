"""How Outlook on the web is built, as Jarvis's own Chrome sees it, with every private word masked. For when its page changes.

Run on the computer he is signed in on: python tests/live_mail_page.py. It opens one email that was already read, and changes nothing.
"""
import json, sys, time
from pathlib import Path
home = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[1])
sys.path.insert(0, str(home))
from jarvis.own_chrome import OwnChrome
KEEP = "unread read flagged pinned has attachments attachment replied forwarded important high importance low inbox mail message messages list search sent items drafts deleted junk archive subject from to cc sender date received reading pane document focused other filter all more reply forward delete new open navigation folders folder today yesterday this last week older results top conversation collapsed expanded mark as the and of on at am pm mon tue wed thu fri sat sun sign in select an item no content body region main group option listbox tree treeitem button dialog show hide external draft".split()
JS = r"""(() => { const keep = new Set(%s);
 const mask = s => (s || '').replace(/\p{L}+/gu, w => keep.has(w.toLowerCase()) ? w : 'x'.repeat(Math.min(w.length, 12))).replace(/\d/g, '9').slice(0, 260);
 const one = (e, d) => '  '.repeat(d) + e.tagName.toLowerCase() + [...e.attributes].filter(a => !/^(class|style|d|src|srcset|href)$/.test(a.name)).map(a => ` ${a.name}=${/^(role|tabindex|type|contenteditable|aria-(selected|expanded|level|haspopup|multiselectable|setsize|hidden))$/.test(a.name) ? a.value : JSON.stringify(mask(a.value))}`).join('')
   + ([...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()) ? ' TEXT ' + JSON.stringify(mask([...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join('|'))) : '');
 const tree = (e, d, left) => { if (!e || left.n-- <= 0) return ''; return one(e, d) + '\n' + [...e.children].map(c => tree(c, d + 1, left)).join(''); };
 const lists = [...document.querySelectorAll('[role=listbox]')], opts = [...document.querySelectorAll('[role=option]')];
 const un = opts.find(o => /unread/i.test(o.getAttribute('aria-label') || '')), rd = opts.find(o => o !== un && o.hasAttribute('data-convid'));
 const T = (e, n) => tree(e, 0, {n});
 return {host: location.host, path: mask(location.pathname), title: mask(document.title), lang: document.documentElement.lang, lists: lists.map(l => one(l, 0)), options: opts.length,
  labels: opts.slice(0, 12).map(o => mask(o.getAttribute('aria-label'))), unread: T(un, 60), read: T(rd, 60),
  folders: [...document.querySelectorAll('[role=treeitem]')].slice(0, 12).map(e => one(e, 0)), search: [...document.querySelectorAll('input, [role=searchbox], [role=combobox]')].slice(0, 8).map(e => one(e, 0)),
  headings: [...document.querySelectorAll('[role=heading], h1, h2, h3')].slice(0, 25).map(e => one(e, 0)), pane: T(document.querySelector('#ReadingPaneContainerId, [role=main] [role=document], [aria-label*="Reading Pane" i]'), PANE),
  buttons: [...document.querySelectorAll('button[aria-label], [role=menuitem], [role=tab]')].slice(0, 60).map(e => mask(e.getAttribute('aria-label') || e.textContent)),
  storage: Object.keys(localStorage).length }; })()""" % json.dumps(KEEP)
with OwnChrome(home / "workspace/chrome").page() as p:
    p.call("Emulation.setDeviceMetricsOverride", width=1400, height=1400, deviceScaleFactor=1, mobile=False)
    t = time.time(); p.go("https://outlook.office.com/mail/")
    for _ in range(90):
        if p.eval("document.querySelectorAll('[role=option]').length"): break
        time.sleep(.5)
    print("seconds", round(time.time() - t, 1)); time.sleep(3)
    print("== LIST"); print(json.dumps(p.eval(JS.replace("PANE", "5")), indent=1).replace("\\n", "\n"))
    where = p.eval("""(() => { const o = [...document.querySelectorAll('[role=option][data-convid]')].find(e => !/unread/i.test(e.getAttribute('aria-label') || '')); if (!o) return null;
      o.scrollIntoView({block: 'nearest'}); const b = o.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; })()""")
    if where:  # one that was already read, so nothing changes
        for kind in ("mousePressed", "mouseReleased"):
            p.call("Input.dispatchMouseEvent", type=kind, x=where[0], y=where[1], button="left", clickCount=1)
        time.sleep(5); got = p.eval(JS.replace("PANE", "220"))
        print("== OPENED"); print(json.dumps({k: got[k] for k in ("path", "headings", "pane", "buttons")}, indent=1).replace("\\n", "\n"))
