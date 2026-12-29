"""Small PDFs to sign, written by hand: words, lines and boxes where a test wants them."""


def paper(*pages, rotate=0, crop=None, media=(0, 0, 595, 842), fields=(), signed=False, extra="") -> bytes:
    """pages: for each, a list of ("text", x, y, size, words), ("line", x0, y, x1) or ("box", x, y, w, h), from the bottom left as PDFs count.
    fields: (x0, y0, x1, y1, name) of boxes for a signature on the first page."""
    things = ["<< /Type /Catalog /Pages 2 0 R %s >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    marks = []
    for x0, y0, x1, y1, name in fields:
        value = "/V << /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /ByteRange [0 1 2 3] /Contents <3082000A> >>" if signed else ""
        things.append(f"<< /Type /Annot /Subtype /Widget /FT /Sig /T ({name}) /Rect [{x0} {y0} {x1} {y1}] /F 4 {value} >>")
        marks.append(f"{len(things)} 0 R")
    things[0] %= f"/AcroForm << /Fields [{' '.join(marks)}] /SigFlags 1 >>" if marks else extra
    for n, page in enumerate(pages):
        out = []
        for kind, *at in page:
            if kind == "text":
                x, y, size, words = at
                out.append(f"BT /F1 {size} Tf {x} {y} Td ({words.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj ET")
            elif kind == "line":
                out.append(f"0.8 w {at[0]} {at[1]} m {at[2]} {at[1]} l S")
            elif kind == "box":
                out.append("0.8 w {} {} {} {} re S".format(*at))
            else:
                out.append(at[0])
        body = "\n".join(out)
        things.append(f"<< /Length {len(body)} >>\nstream\n{body}\nendstream")
        things.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [{' '.join(map(str, media))}] {f'/CropBox [{chr(32).join(map(str, crop))}]' if crop else ''} /Rotate {rotate} "
                      f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(things)} 0 R {f'/Annots [{chr(32).join(marks)}]' if marks and not n else ''} >>")
        kids.append(f"{len(things)} 0 R")
    things[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    data, at = b"%PDF-1.7\n", []
    for n, thing in enumerate(things, 1):
        at.append(len(data))
        data += f"{n} 0 obj\n{thing}\nendobj\n".encode("latin-1")
    table = len(data)
    data += f"xref\n0 {len(things) + 1}\n0000000000 65535 f \n".encode() + b"".join(b"%010d 00000 n \n" % o for o in at)
    return data + f"trailer\n<< /Size {len(things) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n".encode()


def prose(y=780, lines=14):
    return [("text", 60, y - 18 * i, 11, "The school will take all reasonable care of the students during the visit and the travel") for i in range(lines)]


CONSENT = [("text", 60, 800, 18, "Trip consent form"), *prose(770, 10), ("text", 60, 560, 11, "My signature below says that I have read this and that I agree to every part of it."),
           ("text", 60, 300, 11, "Parent signature:"), ("line", 160, 298, 340), ("text", 360, 300, 11, "Date:"), ("line", 395, 298, 520),
           ("text", 60, 230, 11, "Student signature: ______________________"), ("text", 360, 230, 11, "Date: ______________")]


def scribble(wide=600, high=200):
    """A made-up signature, dark on nothing."""
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (wide, high), (0, 0, 0, 0))
    ImageDraw.Draw(im).line([(20, high - 40), (90, 30), (120, high - 30), (190, 60), (240, high - 50), (330, 80), (380, high - 60), (wide - 20, 50)], fill=(20, 24, 40, 255), width=9, joint="curve")
    return im
