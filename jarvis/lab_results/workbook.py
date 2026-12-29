"""Only locally constructed formulas. The graph and worked examples record the original run."""
from __future__ import annotations

from io import BytesIO

from ..making.common import BODY
from ..making.sheet import _letters
from ..making.write import free
from .display import summary, worked
from .maths import figures
from .readings import ratio


def _formula(sheet, address, expression, value=None, style=None):
    sheet.write_formula(address, "=" + expression, style, "" if value is None else value)


def _derived(c, refs):
    a, u = refs[0]
    if c.op == "square":
        n, e = f"{a}^2", f"2*ABS({a})*{u}"
    elif c.op == "inverse":
        n, e = f"1/{a}", f"{u}/{a}^2"
    elif c.op in ("log", "ln"):
        base = "*LN(10)" if c.op == "log" else ""
        n, e = f"{c.op.upper()}({a})", f"{u}/({a}{base})"
    else:
        b, v = refs[1]
        n = a+c.op+b
        e = f"{u}+{v}" if c.op in ("+", "-") else f"(ABS({b})*{u}+ABS({a})*{v})" + (f"/{b}^2" if c.op == "/" else "")
    out = []
    for args, expr in (([v for v, _ in refs], n), ([x for pair in refs for x in pair], e)):
        out.append(f'IFERROR(IF(COUNT({",".join(args)})={len(args)},{expr},""),"")')
    return out


def _measured(c, row):
    args = ",".join(_letters(i+1)+str(row) for i in c.raw)
    instrument = _letters(c.errors+1)+str(row) if c.errors is not None else _letters(c.raw[0]+1) + "$3"
    half = f'IF(COUNT({args})>1,(MAX({args})-MIN({args}))/2,"")'
    if c.method == "instrument":
        error = f'IF(ISNUMBER({instrument}),{instrument},"")'
    elif c.method == "spread":
        error = half
    else:
        error = f'IF(ISNUMBER({instrument}),MAX({instrument},IF(COUNT({args})>1,(MAX({args})-MIN({args}))/2,0)),{half})'
    return f'IF(COUNT({args}),AVERAGE({args}),"")', f'IF(COUNT({args}),{error},"")'


def _bounds(sheet, n):
    """A:D are complete X,Y,ΔX,ΔY. Each ordered pair constrains +k and -k as in maths.bounds.
    1E200 means no upper bound. All references and sheet names here are ours.
    """
    sheet.write_row(0, 0, ["X", "Y", "ΔX", "ΔY", "Rise", "+ run", "+ min", "+ max", "− run", "− min", "− max",
                           "Min k", "Max k", "Allowed", "Lower m", "Upper m", "Low c", "High c"])
    last = n*n + 1
    for i in range(2, n+2):
        for j in range(2, n+2):
            row = (i-2)*n + j
            _formula(sheet, f"E{row}", f'IF(COUNT(A{i},A{j})=2,B{i}-B{j}-SUM(D{i},D{j}),"")')
            for sign, run, low, high in (("", "F", "G", "H"), ("-", "I", "J", "K")):
                d, r = f"{run}{row}", f"E{row}"
                _formula(sheet, d, f'IF(ISNUMBER({r}),{sign}(A{i}-A{j})+SUM(C{i},C{j}),"")')
                _formula(sheet, f"{low}{row}", f'IF(ISNUMBER({d}),IF({d}>0,{r}/{d},0),0)')
                _formula(sheet, f"{high}{row}", f'IF(ISNUMBER({d}),IF({d}<0,{r}/{d},IF(AND({d}=0,{r}>0),-1,1E200)),1E200)')
        for col, ref in (("Q", "Results!B7"), ("R", "Results!B8")):
            _formula(sheet, f"{col}{i}", f'IF(COUNT(A{i},{ref})=2,B{i}-SUM(D{i})-{ref}*A{i}-ABS({ref})*SUM(C{i}),"")')
    for i, low, high, a, b in ((2, "G", "H", "L2", "M2"), (3, "J", "K", "-M3", "-L3")):
        _formula(sheet, f"L{i}", f"MAX({low}2:{low}{last})")
        _formula(sheet, f"M{i}", f"MIN({high}2:{high}{last})")
        _formula(sheet, f"N{i}", f"OR(L{i}<=M{i},ABS(L{i}-M{i})<=ABS(L{i})*1E-12)")
        _formula(sheet, f"O{i}", f'IF(N{i},{a},"")')
        _formula(sheet, f"P{i}", f'IF(N{i},{b},"")')
    _formula(sheet, "N4", f"AND(ISNUMBER(Results!B4),COUNT(C2:D{n+1})>0,COUNT(O2:O3)>0,MAX(P2:P3)<1E200,MIN(O2:O3)>-1E200)")
    sheet.hide()


def build(t, f, png):
    import xlsxwriter

    stream = BytesIO()
    with xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}) as book:
        main, sheet, notes, bounds = [book.add_worksheet(s) for s in ("Results", "Readings", "Working", "Bounds")]
        def style(**kwargs):
            return book.add_format(dict(font_name=BODY, font_size=11, valign="vcenter", **kwargs))

        title = style(bold=True, font_color="white", bg_color="#152F43")
        header = style(bold=True, font_color="white", bg_color="#006C80", text_wrap=True)
        entry = style(font_color="#1245A1", bg_color="#EAF3FC")
        note = style(text_wrap=True, font_color="#254657")
        alert = style(font_color="#8A4012", bg_color="#FFF1DF")
        formats = {}

        def display(error):
            places = figures(error)
            if places not in formats:
                code = "General" if places is None or places < 0 or places > 12 else "0" + ("."+"0"*places if places else "")
                formats[places] = style(num_format=code, font_color="#006C80")
            return formats[places]

        for tab in (main, sheet, notes):
            tab.hide_gridlines(2)
            tab.set_default_row(21)
            tab.fit_to_pages(1, 0)
            tab.set_landscape()
        n, start = len(t.rows), len(t.headers)+1
        sheet.freeze_panes(4, 1)
        sheet.set_column(0, start+2*len(t.columns), 18)
        sheet.merge_range("A1:E1", "Readings   /   blue cells are inputs", title)
        sheet.merge_range("A2:E2", "One instrument uncertainty per quantity, under its first reading.", note)
        sheet.write("A3", "Instrument ±", header)
        sheet.set_row(3, 45)
        sheet.write_row("A4", ["Row", *t.headers], header)
        for j, c in enumerate(t.columns):
            if c.raw and c.errors is None:
                sheet.write(2, c.raw[0]+1, c.instrument, entry)
            sheet.write_row(3, start+2*j, [("Mean " if len(c.raw)>1 else "") + c.label, "Δ " + c.label], header)
        end = start + 2*len(t.columns)
        sheet.write(3, end, "Fit", header)
        for i, row in enumerate(t.numbers, 1):
            r = i+4
            sheet.write_number(r-1, 0, i)
            for j, value in enumerate(row):
                original = t.rows[i-1][j]
                if value is None and original:
                    sheet.write_string(r-1, j+1, original, alert)
                else:
                    sheet.write(r-1, j+1, value, entry)
                if original and value is not None:
                    sheet.write_comment(r-1, j+1, "As given · " + original)
            refs = [tuple(_letters(start+2*j+k)+str(r) for k in (0, 1)) for j in range(len(t.columns))]
            for j, c in enumerate(t.columns):
                formulas = _measured(c, r) if c.raw else _derived(c, [refs[k] for k in c.inputs])
                v = c.values[i-1]
                for address, expr, val in zip(refs[j], formulas, (v.n, v.error)):
                    _formula(sheet, address, expr, val, display(v.error))
            if i in t.excluded:
                sheet.write(r-1, end, "Excluded by user", alert)
                continue
            if t.x is None:
                sheet.write(r-1, end, "No X axis")
                continue
            (a, u), (b, v) = refs[t.x], refs[t.y]
            ok = f"COUNT({a},{b})=2"
            p, q = t.columns[t.x].values[i-1], t.columns[t.y].values[i-1]
            pair = p.n is not None and q.n is not None
            _formula(sheet, _letters(end)+str(r), f'IF({ok},"Included","Missing pair")', "Included" if pair else "Missing pair")
            for col, ref, val in zip("ABCD", (a, b, u, v), (p.n, q.n, p.error, q.error)):
                _formula(bounds, col+str(i+1), f'IF(AND(COUNT(Readings!{a},Readings!{b})=2,ISNUMBER(Readings!{ref})),Readings!{ref},"")', val if pair else None)

        _bounds(bounds, n)
        y = t.columns[t.y]
        main.set_column("A:A", 28)
        main.set_column("B:C", 19)
        main.set_column("D:L", 8)
        main.merge_range("A1:L1", t.title, title)
        main.merge_range("A2:L2", "Edit the blue cells on Readings. The graph and worked examples show the original measurements.", note)
        main.write_row("A3", ["Fit", "Value", "Unit"], header)
        xs, ys = f"Bounds!A2:A{n+1}", f"Bounds!B2:B{n+1}"
        unit = ratio(y.unit, t.columns[t.x].unit) if t.x is not None else ""
        for r, (name, expr, value, mark) in enumerate((
            ("Gradient", f"SLOPE({ys},{xs})", f.line.m if f.line else None, unit),
            ("Intercept", f"INTERCEPT({ys},{xs})", f.line.c if f.line else None, y.unit),
            ("R²", f"RSQ({ys},{xs})", f.r2, ""),
            ("Lowest gradient", 'IF(Bounds!N4,MIN(Bounds!O2:O3),"")', f.low.m if f.low else None, unit),
            ("Highest gradient", 'IF(Bounds!N4,MAX(Bounds!P2:P3),"")', f.high.m if f.high else None, unit),
            ("Gradient uncertainty", 'IF(COUNT(B7:B8)=2,(B8-B7)/2,"")', f.uncertainty, unit),
            ("Lower line intercept", f'IF(Bounds!N4,MAX(Bounds!Q2:Q{n+1}),"")', f.low.c if f.low else None, y.unit),
            ("Upper line intercept", f'IF(Bounds!N4,MAX(Bounds!R2:R{n+1}),"")', f.high.c if f.high else None, y.unit),
        ), 4):
            main.write_string(f"A{r}", name)
            _formula(main, f"B{r}", f'IFERROR({expr},"")', value, display(f.uncertainty if r in (4, 9) else None))
            main.write_string(f"C{r}", mark)
        main.merge_range("D3:L11", "\n".join(summary(t, f)[1:4]) + "\nEmpty results are unavailable. See Working for all original values and rules.", note)
        if png:
            main.insert_image("A13", "Lab graph.png", {"image_data": BytesIO(png), "x_scale": .69, "y_scale": .69,
                                                        "description": f"{t.title} with error bars"})
        notes.set_column("A:A", 122)
        notes.write("A1", "Working   /   at export", title)
        for i, line in enumerate([*summary(t, f), *worked(t, f)], 1):
            notes.set_row(i, 25*(1+len(line)//100))
            notes.write_string(i, 0, line, note)
    return stream.getvalue()


def save(folder, t, result, png):
    data = build(t, result, png)
    folder.mkdir(parents=True, exist_ok=True)
    path = free(folder, "Lab results", ".xlsx")
    with path.open("xb") as out:
        out.write(data)
    return path
