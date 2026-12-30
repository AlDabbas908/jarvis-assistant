"""python tests/live_layout.py with Playwright. Local assets only, no Jarvis process or accounts.

The quick pass covers each layout. --all also opens every named demo. --sizes repeats
the checks at the display sizes below (physical pixels and Windows display scale).
"""
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "jarvis/hud/static"
DISPLAYS = [(1280, 720, 1), (1366, 768, 1), (1920, 1080, 1.5), (1920, 1080, 2),
            (2560, 1440, 1), (3440, 1440, 1), (1080, 1920, 1)]
# Exercise the same card renderers as live replies with no files, clipboard or web provider.
PICTURE = '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900"><rect width="100%" height="100%" fill="#495"/></svg>'
CARDS = {
    "colour-card": (".swatch code", dict(kind="what_colour", title="Colour", text="Light sea green\n#20B2AA\nRGB 32, 178, 170")),
    "timeline-card": ('img[alt="Timeline"]', dict(kind="timeline", title="Timeline", figures=["data:image/svg+xml," + PICTURE.replace("#", "%23")])),
    "word-card": (".flashcard .yes", dict(kind="flashcard", back=True, title="Word list", position="15 of 30",
                                          face="Water passing through a membrane. " * 10, source="A chapter about plants · page 12")),
    "shortcuts-card": (".md table", dict(title="Keyboard shortcuts · Windows", text="| Action | Keys |\n| --- | --- |\n" +
                                         "| Reopen a closed window | Ctrl+Shift+T |\n" * 10)),
    "gif-card": (".media-edit img", dict(kind="media", title="GIF", text="640 × 360", name="A long filename " * 8 + ".gif", preview="sample")),
}
SCENES = {
    **{scene: selector for scene, (selector, _) in CARDS.items()},
    "idle": ".home button", "confirm": ".stage .confirm .yes", "table": ".md table", "ticks": ".tick button",
    "settings-waiting": ".set-wait button", "settings-style": ".setting", "guide": "[data-try]",
    "thread-asking": ".thread input", "full": ".flanked .panel", "screen": ".under",
    "centre": ".tile", "centre-asking": ".stage .confirm .yes", "weather": ".days button",
    "leaving": "#leaving-undo", "rewind": ".rw-line input",
    "long": ".answer", "fault": "#again", "quick": "#yes", "phone": "#type", "ipad": ".side",
}

# Scroll the actual containers, then hit-test without pressing anything. A box can
# be inside the window and still be behind a sibling, or clipped by its parent.
CHECK = """([wanted, touch]) => {
  const errors = [], root = document.documentElement;
  if (Math.max(root.scrollWidth, document.body.scrollWidth) > innerWidth + 1) errors.push('page too wide');
  if (wanted && !document.querySelector(wanted)?.getClientRects().length) errors.push('missing ' + wanted);
  for (const e of document.querySelectorAll('.panel .body, .home, .wall, #said, #chat')) {
    if (e.clientWidth && e.scrollHeight > e.clientHeight + 2 && e.clientHeight < 38)
      errors.push('collapsed ' + (e.id || e.className));
  }
  if (!wanted) return errors;
  const alert = document.querySelector('#offer-yes')?.getBoundingClientRect();
  if (alert && alert.bottom > document.querySelector('#offer').getBoundingClientRect().bottom + 1)
    errors.push('alerts button cut off');
  const state = document.querySelector('.state h1')?.getBoundingClientRect();
  for (const e of document.querySelectorAll('.orb span, #using:not(:empty)')) {
    const r = e.getBoundingClientRect();
    if (state && r.width && r.bottom > state.top && r.top < state.bottom && r.left < state.right && r.right > state.left)
      errors.push('label over status');
  }
  for (const b of document.querySelectorAll('.curve-now b'))
    if (b.offsetHeight > 2 * parseFloat(getComputedStyle(b).fontSize)) errors.push('time label wrapped');
  for (const e of document.querySelectorAll('button, input, select, textarea')) {
    if (e.disabled || !e.checkVisibility({opacityProperty:true, visibilityProperty:true}) ||
        getComputedStyle(e).pointerEvents === 'none') continue;
    const label = e.id || e.className || e.textContent.slice(0, 18);
    e.scrollIntoView({block:'center', inline:'center', behavior:'instant'});
    const r = e.getBoundingClientRect();
    if (Math.min(r.width, r.height) < (touch ? 44 : 24) - .5) errors.push('small ' + label);
    if (!e.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2))) errors.push('covered ' + label);
  }
  return errors;
}"""


def serve(route):
    url = urlsplit(route.request.url)
    if url.hostname not in ("hud.test", "phone.test") or route.request.method != "GET":
        return route.abort()
    if url.path == "/api/edited" and url.query == "key=sample":
        return route.fulfill(body=PICTURE, content_type="image/svg+xml")
    name = url.path.lstrip("/") or "index.html"
    path = STATIC / name
    if url.hostname == "phone.test" and (STATIC / "phone" / name).is_file():
        path = STATIC / "phone" / name
    if STATIC in path.resolve().parents and path.is_file():
        return route.fulfill(path=path)
    route.abort()


def render(page, scene):
    if scene in CARDS:
        page.goto("https://hud.test/?demo=idle")
        page.evaluate("card => demoStage({panels:['card'], card})", CARDS[scene][1])
        page.evaluate("() => Promise.all([...document.querySelectorAll('.panel img')].map(img => img.decode()))")
    elif scene == "quick":
        page.goto("https://hud.test/quick/index.html")
        page.evaluate("""() => {
          document.body.classList.add('pinned');
          eventFromJarvis({event:'ready', easy:{text_size:200}, log:[{event:'reply', quick:'q', text:'Notes. '.repeat(200)}],
            pending:{quick:'q', question:'Is that right?', detail:'Draft for Mira Quill. '.repeat(40), expires:Date.now()/1000+60}});
        }""")
    elif scene in ("phone", "ipad"):
        page.goto("https://phone.test/")
        page.evaluate("""() => {
          $('pair').hidden = true; $('talk').hidden = false;
          for (const id of ['camera','eye','pencil','offer','remote-go']) $(id).hidden = false;
          $('left').hidden = false; $('left').textContent = '2 to set up';
          $('lay').hidden = $('awake').hidden = !wide.matches;
          $('state').textContent = 'Tap him and talk';
          add({who:'him', text:'A longer answer. '.repeat(90)});
          day.draw({next:{title:'Next', when:'18:20', text:'Study group'}, jobs:[{title:'Look up trains',detail:'Checking'}]});
        }""")
    else:
        page.goto("https://hud.test/?demo=" + ("idle" if scene in ("long", "guide") else scene))
        page.evaluate("""scene => {
          OwnWindow.told({can:true});
          if (scene === 'leaving') {  // keep the demo banner visible through the resizes
            setLeaving({on:true, page:true, who:'Mira Quill', words:'Running ten minutes late', seconds:90});
          }
          if (scene === 'long') {
            heard('What is on my list? '.repeat(20));
            handle({event:'partial', text:'Here are the details. '.repeat(100)});
            demoStage({panels:['card'], card:{title:'Notes', kind:'note', text:'Details. '.repeat(300)+'x'.repeat(120)}});
          }
          if (scene === 'guide') {
            data.guide = {topics:[{key:'a', title:'Display', items:[{say:['Make your text bigger']}]}]};
            demoStage({panels:['guide'], guide:{}});
          }
        }""", scene)
        if scene == "centre-asking":
            page.wait_for_selector(SCENES[scene])  # the question follows the opening scene
    page.evaluate("() => document.fonts.ready")


def check(browser):
    page = browser.new_page(reduced_motion="reduce", service_workers="block")
    page.route("**/*", serve)
    page.add_init_script("window.EventSource = class {}; window.webkit = {messageHandlers:{quick:{postMessage(){}}}}")
    cdp = page.context.new_cdp_session(page)
    errors = []
    page.on("pageerror", lambda error: errors.append((page.url, str(error))))
    scenes = list(SCENES)
    if "--all" in sys.argv:
        render(page, "idle")
        scenes += [s for s in page.evaluate("Object.keys(SCENES)") if s not in scenes]
    count = 0
    sizes = {"phone": [(640, 1136, 2), (1136, 640, 2)], "ipad": [(2048, 1536, 2), (1536, 2048, 2)], "quick": [(920, 842, 2)]}
    for scene in scenes:
        displays = sizes.get(scene, DISPLAYS if "--sizes" in sys.argv else [DISPLAYS[3]])
        for i, (w, h, scale) in enumerate(displays):
            cdp.send("Emulation.setDeviceMetricsOverride", dict(width=round(w / scale), height=round(h / scale),
                                                               deviceScaleFactor=scale, mobile=False))
            if not i:
                render(page, scene)
            for size in ([100, 200] if scene not in sizes else [None]):
                if size:
                    page.evaluate("""k => {
                      Easy.set({text_size:k});
                      for (const e of document.querySelectorAll('.scene, .self')) e.scrollTop = 0;
                    }""", size)
                # With reduced motion his lights are drawn only four times a second.
                if scene in ("thread-asking", "centre", "centre-asking"):
                    page.wait_for_function("since => core.last > since", arg=page.evaluate("performance.now()"))
                page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                issues = page.evaluate(CHECK, [SCENES.get(scene), scene in ("phone", "ipad")])
                if scene in CARDS:
                    if page.evaluate("() => [...document.querySelectorAll('.panel .body')].some(b => b.scrollWidth > b.clientWidth + 2)"):
                        issues.append("card too wide")
                if issues:
                    errors.append((scene, w, h, scale, size, issues))
                count += 1
    assert not errors, errors
    print(f"{count} layouts passed")


if __name__ == "__main__":
    with sync_playwright() as pw:
        check(pw.chromium.launch(executable_path=shutil.which("chromium"), args=["--mute-audio", "--disable-webgl"]))
