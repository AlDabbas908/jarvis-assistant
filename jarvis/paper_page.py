"""The newspaper as a page: one sheet of A4 to print, or an open spread for Jarvis's window.

The page is whole in itself (its fonts are in it) and can load nothing. Everything from outside is escaped, and the only
script in it is the one below, which takes stories out, least important first, until what is left fits.
"""
from __future__ import annotations

import base64
import html
import math
import secrets
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent / "newsprint"

_STYLE = """
*{box-sizing:border-box;margin:0;padding:0}[hidden]{display:none!important}
html{--ink:#1a1712;--soft:#5d5546;--gold:#a9761a;--hair:#1a171255;--page:#fff;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{color:var(--ink);background:var(--page);font:400 1.27rem/1.36 Newsreader,Georgia,serif;font-optical-sizing:auto;font-variant-numeric:oldstyle-nums;hyphens:manual;overflow:hidden}
.paper{display:flex;flex-direction:column;overflow:hidden;background:var(--page)}
.sheet{font-size:10px}.sheet .paper{width:79.37rem;height:112.2rem;padding:4rem 4.4rem 3.2rem}
@page{size:210mm 297mm;margin:0}
.spread{--page:#f6eedd;font-size:min(calc(100vw/144),calc(100vh/90))}.spread .paper{width:144rem;height:90rem;margin:auto;padding:2.6rem 4rem 2rem;
background:linear-gradient(90deg,transparent 47%,#1a171212 49.6%,#1a171226 49.95%,#fff7 50.1%,transparent 52%),var(--page)}
.plate{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center;gap:0 2rem}
.plate h1{display:flex;align-items:center;gap:1.1rem;font:400 6.3rem/1 Masthead,"Old English Text MT",serif;white-space:nowrap}
.plate svg{width:5.6rem;height:5.6rem;color:var(--gold)}
.ear{font-size:1.2rem;line-height:1.3}.ear b{display:block;font-size:1.55rem;line-height:1.15;font-weight:600}.ear.right{text-align:right;font-style:italic}
.line{display:flex;justify-content:space-between;gap:2rem;margin-top:1rem;padding:.45rem 0 .35rem;border-top:.3rem double var(--ink);border-bottom:.1rem solid var(--ink);font-size:1.2rem}
h2{font-weight:600;letter-spacing:-.018em;line-height:1;text-wrap:balance}
.lead h2{font-size:5.4rem;margin-bottom:1.2rem}
.lead.long h2{font-size:4.2rem}
.lead p{font-size:1.45rem;line-height:1.4;break-inside:avoid}.lead p+p{text-indent:1.4em;clear:left}
.lead .body>p:first-child::first-letter{float:left;font:400 6.4rem/.78 Masthead,serif;padding:.55rem .8rem .1rem 0;color:var(--gold)}
h3{font-size:1.5rem;line-height:1.1;font-weight:700;border-top:.25rem solid var(--ink);padding:.45rem 0 .55rem;break-after:avoid}
.box{break-inside:avoid}.box+.box{margin-top:1.5rem}
.row{display:grid;grid-template-columns:7rem minmax(0,1fr);gap:0 .8rem;padding:.32rem 0;border-top:.1rem solid var(--hair);line-height:1.25}
h3+.row{border-top:0}.row b{font-weight:600}.row i{color:var(--soft)}.row time{font-variant-numeric:lining-nums tabular-nums}
.news{flex:1;min-height:0;column-gap:2.6rem;column-rule:.1rem solid var(--hair)}
.story{break-inside:avoid;padding:0 0 .95rem}.story+.story{border-top:.1rem solid var(--hair);padding-top:.75rem}
.story h4{font-size:1.72rem;line-height:1.1;font-weight:600;letter-spacing:-.008em;text-wrap:pretty}
.story.top h4{font-size:2.05rem;line-height:1.06}.section:first-child>.top h4{font-size:2.7rem;line-height:1.03}
.story a{color:inherit;text-decoration:none}.story a:hover{color:var(--gold)}a:focus-visible{outline:.2rem solid var(--gold)}
.story p{margin-top:.35rem}.story .by{font-style:italic;color:var(--soft);font-size:1.16rem;margin-top:.3rem}
.section+.section{margin-top:.6rem}.quiet+.box{margin-top:1.5rem}
.quiet h4{font-size:2.5rem;line-height:1.05;font-weight:600}
.puzzle table{border-collapse:collapse;width:100%;border:.22rem solid var(--ink);table-layout:fixed}
.puzzle td{border:.08rem solid var(--soft);text-align:center;font-size:1.5rem;line-height:1;height:2.2rem;padding-top:.15rem;font-variant-numeric:lining-nums}
.puzzle td:nth-child(3n):not(:last-child){border-right:.18rem solid var(--ink)}.puzzle tr:nth-child(3n):not(:last-child) td{border-bottom:.18rem solid var(--ink)}
.foot{display:flex;justify-content:space-between;gap:3rem;border-top:.1rem solid var(--ink);padding-top:.5rem;margin-top:1.1rem;font-size:1.1rem;line-height:1.3;color:var(--soft)}
.foot b{color:var(--ink);font-weight:600}
/* one sheet: his day down the side, the world under the headline */
.sheet .open{flex:1;min-height:0;display:grid;grid-template:auto minmax(0,1fr)/minmax(0,2fr) minmax(0,1fr);gap:1.8rem 2.6rem;padding-top:1.7rem}
.sheet .lead{grid-area:1/1}.sheet .news{grid-area:2/1;columns:2}
.sheet .rail{grid-area:1/2/3/3;border-left:.1rem solid var(--hair);padding-left:2.6rem;margin-left:-1.3rem;display:flex;flex-direction:column}.sheet .rail .puzzle{margin-top:auto;padding-top:1.5rem}
.sheet .day{display:contents}
/* open: his day on the left page, the world on the right */
.spread .open{flex:1;min-height:0;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:7rem;padding-top:1.8rem}
.spread .day{display:flex;flex-direction:column;min-height:0;overflow:hidden}
.spread .lead h2{font-size:6.4rem}.spread .lead.long h2{font-size:5rem}.spread .lead p{font-size:1.6rem}
.spread .rail{flex:1;min-height:0;columns:2;column-gap:2.6rem;margin-top:2.4rem;font-size:1.36rem}
.spread .news{columns:3}
.news{column-fill:auto}.news.short{column-fill:balance}
"""

# Runs in the page. Each thing is numbered by how much it matters (0 first), and is let in, in that order, if it still fits.
_FIT = """(async()=>{
await document.fonts.ready;
addEventListener('keydown',(e)=>{if(e.key==='Escape')parent.postMessage('fold','*');});
const over=(e)=>e.scrollWidth>e.clientWidth+1||e.scrollHeight>e.clientHeight+1;
const fit=(box,what)=>{const all=[...box.querySelectorAll(what)].sort((a,b)=>a.dataset.n-b.dataset.n),group=(e)=>e.closest('.section,.box');let left=0;
for(const e of all){e.hidden=true;group(e).hidden=true;}
for(const e of all){const g=group(e),was=g.hidden;e.hidden=g.hidden=false;if(over(box)){e.hidden=true;g.hidden=was;left++;}}
return left;};
fit(document.querySelector('.rail'),'.row');
const news=document.querySelector('.news');
if(!fit(news,'.story'))news.classList.add('short');
document.documentElement.dataset.ready='1';
})()"""


@lru_cache(1)
def _fonts() -> str:
    def face(name: str, file: str, more: str) -> str:
        data = base64.b64encode((HERE / file).read_bytes()).decode()
        return f"@font-face{{font-family:{name};src:url(data:font/woff2;base64,{data}) format('woff2');{more}}}"
    return face("Masthead", "masthead.woff2", "") + face("Newsreader", "newsreader.woff2", "font-weight:200 800") + \
        face("Newsreader", "newsreader-italic.woff2", "font-weight:200 800;font-style:italic")


@lru_cache(1)
def _emblem() -> str:
    """Jarvis as an engraver would cut him: a turning sphere in fine lines, inside his two rings."""
    lines, tilt = [], math.radians(24)

    def line(points, width):
        path, pen = [], False
        for x, y, z in points:
            y, z = y * math.cos(tilt) - z * math.sin(tilt), y * math.sin(tilt) + z * math.cos(tilt)
            if z < -0.02:
                pen = False
                continue
            path.append(f"{'L' if pen else 'M'}{50 + 34 * x:.1f} {50 + 34 * y:.1f}")
            pen = True
        if path:
            lines.append(f'<path d="{"".join(path)}" stroke-width="{width}"/>')
    around = [math.radians(a) for a in range(0, 361, 6)]
    for lat in range(-75, 76, 15):
        a = math.radians(lat)
        line([(math.cos(a) * math.cos(t), math.sin(a), math.cos(a) * math.sin(t)) for t in around], 1.7 if lat % 30 else 1)
    for lon in range(0, 180, 20):
        a = math.radians(lon)
        line([(math.cos(t) * math.cos(a), math.sin(t), math.cos(t) * math.sin(a)) for t in around], 1)
    lines.append('<circle cx="50" cy="50" r="40" stroke-width="2.4" stroke-dasharray="52 7 9 7"/><circle cx="50" cy="50" r="46.5" stroke-width="1.6" stroke-dasharray="2 3.2"/>')
    return f'<svg viewBox="0 0 100 100" fill="none" stroke="currentColor" aria-hidden="true">{"".join(lines)}</svg>'


def _e(text) -> str:
    return html.escape(str(text), quote=True)


def _box(title: str, rows: list[tuple[str, str, str]], first: int = 0) -> str:
    """rows: (when, what, more)."""
    if not rows:
        return ""
    return f'<section class="box"><h3>{_e(title)}</h3>' + "".join(
        f'<div class="row" data-n="{first + n}"><time>{_e(when)}</time><span dir="auto"><b>{_e(what)}</b>{f" <i>{_e(more)}</i>" if more else ""}</span></div>'
        for n, (when, what, more) in enumerate(rows)) + "</section>"


def _news(paper: dict) -> str:
    out = []
    for at, (heading, stories) in enumerate(paper["news"]):
        told = []
        for n, s in enumerate(stories):
            top = " top" if n == 0 and (at == 0 or s.summary) else ""
            when = paper["when"](s.at)
            told.append(f'<article class="story{top}" data-n="{n * 10 + at}" dir="auto"><h4><a href="{_e(s.link)}" target="_blank" rel="noreferrer noopener">{_e(s.title)}</a></h4>'
                        f'{f"<p>{_e(s.summary)}</p>" if s.summary else ""}<p class="by">{_e(s.source)}, {_e(when)}</p></article>')
        out.append(f'<section class="section"><h3 dir="auto">{_e(heading)}</h3>{"".join(told)}</section>')
    if not out:
        out.append(f'<section class="section quiet"><h4>{_e(paper["no_news"][0])}</h4><p>{_e(paper["no_news"][1])}</p></section>')
        out += [_puzzle(g) for g in paper["puzzles"][1:]]  # something for the empty space
    return "".join(out)


def _puzzle(g: list[int]) -> str:
    cells = "".join("<tr>" + "".join(f"<td>{g[r * 9 + c] or ''}</td>" for c in range(9)) + "</tr>" for r in range(9))
    return f'<section class="box puzzle"><h3>Sudoku</h3><table>{cells}</table></section>'


def page(paper: dict, layout: str = "sheet") -> str:
    """layout: "sheet" to print, "spread" for the window. See Paper._write for what is in `paper`."""
    if layout == "spread":
        paper = {**paper, "puzzles": []}  # that is for a pencil
    nonce, w = secrets.token_urlsafe(16), paper["weather"]
    ear = f"<b>{_e(w[0])}</b>{_e(w[1])}" if w else ""
    rail = _box("Lessons", paper["lessons"]) + _box("Diary", paper["diary"]) + _box("To hand in", paper["due"]) + _box("Coming up", paper["tests"], 20) + _box("Weather", paper["forecast"], 40) + "".join(map(_puzzle, paper["puzzles"][:1]))
    lead = f"""<article class="lead{' long' if len(paper['headline']) > 34 else ''}"><h2 dir="auto">{_e(paper['headline'])}</h2>
<div class="body">{''.join(f'<p dir="auto">{_e(p.replace(chr(39), "’"))}</p>' for p in paper['body'])}</div></article>"""
    corrections = f"<span><b>Missing from this edition:</b> {_e(paper['missing'])}</span>" if paper["missing"] else ""
    return f"""<!DOCTYPE html>
<html lang="en" class="{layout}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'">
<title>{_e(paper['name'])}, {_e(paper['date'])}</title><style>{_fonts()}{_STYLE}</style></head>
<body><main class="paper"><header>
<div class="plate"><p class="ear">{ear}</p><h1><span>The Daily</span>{_emblem()}<span>Jarvis</span></h1><p class="ear right">{_e(paper['motto'])}</p></div>
<div class="line"><span>No. {paper['number']}</span><span>{_e(paper['date'])}</span><span>{_e(paper['edition'])}</span></div></header>
<div class="open"><section class="day">{lead}<aside class="rail">{rail}</aside></section><section class="news">{_news(paper)}</section></div>
<footer class="foot"><span>{_e(paper['credit'])}</span>{corrections}</footer></main>
<script nonce="{nonce}">{_FIT}</script></body></html>"""
