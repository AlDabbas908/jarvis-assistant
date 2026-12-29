"""One graph and one set of worked examples for the private card and Excel."""
from __future__ import annotations

import base64
import math
from io import BytesIO
from statistics import fmean

from ..conversation import unkept
from ..whiteboard.graphs import _nice
from .maths import fmt, shown
from .readings import ratio


def scale(values, zero):
    low, high = min(values), max(values)
    if zero:
        low, high = min(low, 0), max(high, 0)
    step = _nice(high-low or abs(low) or 1)
    start = 0 if zero and low == 0 else math.floor(low/step - .2)
    end = 0 if zero and high == 0 else math.ceil(high/step + .2)
    if start == end:
        end += 1
    return [i*step for i in range(start, end+1)]


def graph(t, result):
    from PIL import Image, ImageDraw, ImageFont
    from ..making.common import BODY, _font

    points = t.points()
    if not points:
        return b""
    x, y = t.columns[t.x], t.columns[t.y]
    xs = scale([p.x + s*p.dx for p in points for s in (-1, 1)], t.zero)
    ys = scale([p.y + s*p.dy for p in points for s in (-1, 1)], t.zero)
    left, top, right, bottom = 175, 130, 1230, 690
    X = lambda a: left + (a-xs[0])/(xs[-1]-xs[0])*(right-left)
    Y = lambda a: bottom - (a-ys[0])/(ys[-1]-ys[0])*(bottom-top)
    img = Image.new("RGB", (1300, 800), "white")
    draw = ImageDraw.Draw(img)
    ink, grid, best, low, high = "#152f43", "#deeaed", "#006c80", "#964da0", "#b8500c"

    def font(size, bold=False):
        face = _font(BODY, bold)
        if face:
            return face.font_variant(size=size)
        try:
            return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
        except OSError:
            return ImageFont.load_default(size=size)

    small, label = font(20), font(24, True)
    draw.text((left, 32), y.label, fill=ink, font=label, anchor="lm")
    draw.text(((left+right)/2, 765), x.label, fill=ink, font=label, anchor="mm")
    for a in xs:
        draw.line((X(a), top, X(a), bottom), fill=grid, width=2)
        draw.text((X(a), bottom+13), fmt(a), fill=ink, font=small, anchor="mt")
    for b in ys:
        draw.line((left, Y(b), right, Y(b)), fill=grid, width=2)
        draw.text((left-14, Y(b)), fmt(b), fill=ink, font=small, anchor="rm")
    draw.line((left, top, left, bottom, right, bottom), fill=ink, width=3)

    def stroke(x0, y0, x1, y1, colour, dash):
        if not dash:
            draw.line((x0, y0, x1, y1), fill=colour, width=4)
            return
        distance = math.hypot(x1-x0, y1-y0) or 1
        for start in range(0, int(distance), dash+8):
            at = lambda n: (x0 + (x1-x0)*n/distance, y0 + (y1-y0)*n/distance)
            draw.line((at(start), at(min(distance, start+dash))), fill=colour, width=4)

    for i, (name, line, colour, dash) in enumerate((("Best fit", result.line, best, 0), ("Lower gradient", result.low, low, 18),
                                                  ("Upper gradient", result.high, high, 5))):
        if not line:
            continue
        a = left + i*340
        stroke(a, 85, a+62, 85, colour, dash)
        draw.text((a+74, 85), f"{name}  {line.m:.4g}", font=small, fill=colour, anchor="lm")
        # Clip in data coordinates, including after "start at zero".
        l, r = xs[0], xs[-1]
        if line.m:
            ends = [(v-line.c)/line.m for v in (ys[0], ys[-1])]
            l, r = max(l, min(ends)), min(r, max(ends))
        if r >= l:
            stroke(X(l), Y(line.at(l)), X(r), Y(line.at(r)), colour, dash)
    for p in points:
        a, b = X(p.x), Y(p.y)
        for s in (-1, 1):
            if p.dy:
                h = Y(p.y+s*p.dy)
                draw.line((a, b, a, h), fill=ink, width=3)
                draw.line((a-8, h, a+8, h), fill=ink, width=3)
            if p.dx:
                w = X(p.x+s*p.dx)
                draw.line((a, b, w, b), fill=ink, width=3)
                draw.line((w, b-8, w, b+8), fill=ink, width=3)
        draw.ellipse((a-7, b-7, a+7, b+7), fill=ink, outline="white", width=2)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def rule(c):
    instrument = f"the Δ{c.name} column" if c.errors is not None else f"instrument ±{fmt(c.instrument)}"
    if c.method == "instrument":
        return instrument
    if (c.instrument is None and c.errors is None) or c.method == "spread":
        return "half range" if len(c.raw) > 1 else "uncertainty unspecified"
    return f"larger of half range and {instrument}" if len(c.raw) > 1 else instrument


def summary(t, f):
    y = t.columns[t.y]
    units = ratio(y.unit, t.columns[t.x].unit) if t.x is not None else ""
    lines = [f"{t.title} · {len(t.points())} complete pairs" if t.x is not None else t.title]
    if f.line:
        lines += [f"Gradient {shown(f.line.m, f.uncertainty)} {units} · intercept {fmt(f.line.c)} {y.unit} · R² {fmt(f.r2) if f.r2 is not None else 'undefined'}"]
    if f.low:
        lines.append(f"Lowest gradient {fmt(f.low.m)} · highest {fmt(f.high.m)} {units}")
    if f.note:
        lines.append(f.note)
    if len(t.points()) == 2 and f.line:
        lines.append("Two points determine a line. R² cannot test the fit here.")
    lines += [f"{c.label} uses {rule(c)}." for c in t.columns if c.raw]
    if t.x is not None and any(v.error is None and v.n is not None for pair in t.pairs() for v in pair):
        lines.append("No bar where uncertainty is unspecified. That coordinate stays fixed for the limiting lines.")
    if t.excluded:
        lines.append("Left out of the fit at your request · row " + ", ".join(map(str, sorted(t.excluded))))
    return lines


def contacts(pts, line, sign):
    def lower(p):
        return p.y-p.dy-line.m*(p.x+sign*p.dx)

    def upper(q):
        return q.y+q.dy-line.m*(q.x-sign*q.dx)

    tol = 1e-12*max(abs(p.y) for p in pts)

    def touches(c):
        return math.isclose(c, line.c, abs_tol=tol)

    pairs = ((p, q) for p in pts if touches(lower(p)) for q in pts if touches(upper(q)))
    return max(pairs, key=lambda pair: abs(pair[0].x-pair[1].x+sign*(pair[0].dx+pair[1].dx)),
               default=(max(pts, key=lower), min(pts, key=upper)))


def worked(t, result):
    lines = ["Full precision for calculations. Two significant figures in uncertainties, values rounded to match."]
    for col in t.columns:
        if col.raw:
            if len(col.raw) > 1:
                for i, r in enumerate(t.numbers):
                    vals = [r[j] for j in col.raw if r[j] is not None]
                    if len(vals) >= 2:
                        v = col.values[i]
                        lines += [f"{col.name} mean = sum / count = ({' + '.join(map(fmt, vals))}) / {len(vals)} = {fmt(v.n)}",
                                  f"Half range = (max − min) / 2 = ({fmt(max(vals))} − {fmt(min(vals))}) / 2 = {fmt((max(vals)-min(vals))/2)}. Used {v.why} ±{fmt(v.error)}."]
                        break
            continue
        for i, value in enumerate(col.values):
            if value.n is None:
                continue
            args = [t.columns[j].values[i] for j in col.inputs]
            a, u = fmt(args[0].n), fmt(args[0].error)
            b, v = (fmt(args[1].n), fmt(args[1].error)) if len(args) == 2 else ("", "")
            op = col.op
            if op == "square":
                formula, err = f"a² = ({a})²", f"2 × |a| × Δa = 2 × |{a}| × {u}"
            elif op == "inverse":
                formula, err = f"1/a = 1/({a})", f"Δa/a² = {u}/({a})²"
            elif op in ("log", "ln"):
                base = " × ln(10)" if op == "log" else ""
                formula, err = f"{op}(a) = {op}({a})", f"Δa/(a{base}) = {u}/({a}{base})"
            else:
                formula = f"a {op} b = ({a}) {op} ({b})"
                if op in ("+", "-"):
                    err = f"Δa + Δb = {u} + {v}"
                else:
                    divisor = f" / ({b})²" if op == "/" else ""
                    err = f"(|b| Δa + |a| Δb){' / b²' if divisor else ''} = (|{b}| × {u} + |{a}| × {v}){divisor}"
            lines.append(f"{col.name} = {formula} = {fmt(value.n)}")
            if value.error is not None:
                lines.append(f"Δ({col.name}) = {err} = {fmt(value.error)}")
            else:
                lines.append("Uncertainty unavailable without the input uncertainties.")
            break
        if col.op in ("square", "inverse", "*", "/"):
            lines.append("Add percentage uncertainties for products and quotients. Multiply by the absolute power for powers. At zero the percentage is undefined, so I use the absolute form.")
        if col.op in ("ln", "log"):
            lines.append("Log of the numerical value in the stated unit. ln uses base e and log uses base 10.")
        for reason in sorted({v.why for v in col.values if v.why and v.why != "missing"}):
            lines.append(f"{col.name} left blank where undefined · {reason}.")
    if not result.line:
        return lines
    pts = t.points()
    x, y = fmean(p.x for p in pts), fmean(p.y for p in pts)
    xx = math.fsum((p.x-x)**2 for p in pts)
    xy = math.fsum((p.x-x)*(p.y-y) for p in pts)
    yy = math.fsum((p.y-y)**2 for p in pts)
    residual = math.fsum((p.y-result.line.at(p.x))**2 for p in pts)
    m, c = result.line.m, result.line.c
    lines += [f"m = Σ((x − x̄)(y − ȳ)) / Σ(x − x̄)² = {fmt(xy)} / {fmt(xx)} = {fmt(m)}",
              f"c = ȳ − m x̄ = {fmt(y)} − ({fmt(m)}) × {fmt(x)} = {fmt(c)}",
              f"y fit = mx + c = {fmt(m)} × {fmt(pts[0].x)} + ({fmt(c)}) = {fmt(result.line.at(pts[0].x))}",
              f"R² = 1 − Σ(y − y fit)² / Σ(y − ȳ)² = 1 − {fmt(residual)} / {fmt(yy)} = {fmt(result.r2) if result.r2 is not None else 'undefined'}"]
    if result.low:
        lines.append("Keep slopes where every bar allows the same intercept. For each point |y − mx − c| ≤ Δy + |m| Δx.")
        for title, line in (("Lower", result.low), ("Upper", result.high)):
            sign = -1 if line.m < 0 else 1
            # Several bars can touch the line. Choose two distinct contact points.
            p, q = contacts(pts, line, sign)
            a, b = p.x+sign*p.dx, q.x-sign*q.dx
            rise = f"({fmt(p.y-p.dy)} − {fmt(q.y+q.dy)}) / ({fmt(a)} − {fmt(b)})" if a != b else "zero at the sign boundary"
            lines.append(f"{title} m = rise / run = {rise} = {fmt(line.m)}. c = {fmt(p.y-p.dy)} − ({fmt(line.m)}) × {fmt(a)} = {fmt(line.c)}")
        lines.append(f"Δm = (highest m − lowest m) / 2 = ({fmt(result.high.m)} − ({fmt(result.low.m)})) / 2 = {fmt(result.uncertainty)}")
    return lines


def grid(headers, rows):
    return "\n".join(" | ".join(r) for r in [headers, ["---"]*len(headers), *rows])


def card(title, body, image=b""):
    figures = ["data:image/png;base64," + base64.b64encode(image).decode()] if image else []
    return dict(title=title, text=unkept(body), figures=figures, kind="lab_results", private=True, key="lab_results")


def report(t, result, image, note):
    rows = [[str(i), *[shown(c.values[i-1].n, c.values[i-1].error) for c in t.columns],
             "Excluded" if i in t.excluded else "Missing pair" if any(v.n is None for v in pair) else "Included"]
            for i, pair in enumerate(t.pairs(), 1)]
    parts = [note, *summary(t, result), grid(["#", *(c.label for c in t.columns), "Fit"], rows),
             "**Raw readings**", grid(t.headers, t.rows), "**Working**", *worked(t, result)]
    return card("Lab results", "\n\n".join(parts), image)
