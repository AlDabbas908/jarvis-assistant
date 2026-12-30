"""A new file with just the reviewed pixels. Fail closed before publishing a copy."""
from __future__ import annotations

import io
import os
import secrets
import zlib

from . import downloads_fs as fs, screenshot_reader, version_fs
from .black_out_pages import LIMIT, png, read_pixels
from .black_out_words import detected, key


def _require(ok):
    if not ok:
        raise ValueError("Copy failed verification")


def _paint(page, boxes):
    from PIL import ImageDraw

    image = page.image()
    draw = ImageDraw.Draw(image)
    for x, y, r, b in boxes:
        draw.rectangle((x, y, r-1, b-1), fill="black")
    return image


def _commands(paper):
    w, h = paper
    return f"q {w:.6f} 0 0 {h:.6f} 0 0 cm /P Do Q\n".encode("ascii")


def _pdf(pages, boxes):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject as Name, NumberObject

    writer = PdfWriter()
    writer.metadata = None
    total = 0
    for page, areas in zip(pages, boxes, strict=True):
        w, h = page.size
        new = writer.add_blank_page(width=page.paper[0], height=page.paper[1])
        image = DecodedStreamObject()
        image.update({Name("/Type"): Name("/XObject"), Name("/Subtype"): Name("/Image"), Name("/ColorSpace"): Name("/DeviceRGB"),
                      Name("/Width"): NumberObject(w), Name("/Height"): NumberObject(h), Name("/BitsPerComponent"): NumberObject(8)})
        image.set_data(_paint(page, areas).tobytes())
        compressed = image.flate_encode(2)
        total += len(compressed._data)
        _require(total <= LIMIT)
        new["/Resources"][Name("/XObject")] = DictionaryObject({Name("/P"): writer._add_object(compressed)})
        draw = DecodedStreamObject()
        draw.set_data(_commands(page.paper))
        new[Name("/Contents")] = writer._add_object(draw)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _streams(data, pages):
    """Reject anything outside the writer's small vocabulary, including unreferenced objects.
    Each page accounts for exactly three objects and two streams. Unpack both independently of rendering.
    """
    from PIL import Image
    from pypdf import PdfReader

    _require(data.count(b"%%EOF") == 1 and data.rstrip().endswith(b"%%EOF"))
    reader = PdfReader(io.BytesIO(data), strict=True)
    _require(set(reader.trailer) == {"/Size", "/Root"} and set(reader.root_object) == {"/Type", "/Pages"})
    tree = reader.root_object["/Pages"]
    _require(set(tree) == {"/Type", "/Count", "/Kids"} and len(reader.pages) == len(pages))
    seen = {tree.indirect_reference.idnum, reader.root_object.indirect_reference.idnum}
    for page, expected in zip(reader.pages, pages, strict=True):
        _require(set(page) == {"/Type", "/Parent", "/Resources", "/MediaBox", "/Contents"} and not page.extract_text())
        res = page["/Resources"]
        _require(set(res) == {"/XObject"} and set(res["/XObject"]) == {"/P"})
        picture, draw = res["/XObject"]["/P"], page["/Contents"]
        seen.update(obj.indirect_reference.idnum for obj in (page, picture, draw))
        _require(not draw and draw.get_data() == _commands(expected.paper))
        _require(set(picture) == {"/Type", "/Subtype", "/Width", "/Height", "/BitsPerComponent", "/ColorSpace", "/Filter"})
        _require(picture["/Filter"] == "/FlateDecode" and picture["/ColorSpace"] == "/DeviceRGB" and picture["/BitsPerComponent"] == 8)
        _require((picture["/Width"], picture["/Height"]) == expected.size and picture["/Subtype"] == "/Image")
        raw = picture.get_data()
        picture.decoded_self = None  # don't retain hundreds of decoded images in the reader's cache
        _require(len(raw) == 3 * expected.size[0] * expected.size[1])
        yield Image.frombytes("RGB", expected.size, raw), (draw.get_data(), raw)
    _require(seen == set(reader.xref[0]) and len(seen) == 2 + 3*len(pages) and not reader.xref_objStm)
    _require(all(not objects for gen, objects in reader.xref.items() if gen))


def _picture(data):
    from PIL import Image

    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        _require(image.mode == "RGB" and not image.info and image.n_frames == 1)
        image.load()
        at, compressed = 8, bytearray()
        while at < len(data):
            n = int.from_bytes(data[at:at+4], "big")
            kind = data[at+4:at+8]
            _require(kind in (b"IHDR", b"IDAT", b"IEND"))
            if kind == b"IDAT":
                compressed.extend(data[at+8:at+8+n])
            at += 12+n
            if kind == b"IEND":
                break
        _require(at == len(data) and kind == b"IEND")
        decoder = zlib.decompressobj()
        raw = decoder.decompress(compressed)
        _require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail)
        yield image, (raw, image.tobytes())


def _encoded(words):
    for word in words:
        for spelling in {word, word.casefold(), word.upper()}:
            for encoding in ("utf-8", "utf-16-le", "utf-16-be", "latin-1"):
                try:
                    yield spelling.encode(encoding)
                except UnicodeEncodeError:
                    pass


def verify(data, pages, boxes, words, kinds, kept):
    """Read the finished file, not the source or the preview. Check whole pages, including unmarked regions."""
    needles = set(_encoded(words))
    wanted = {key(w) for w in words}
    wanted |= {w[::-1] for w in wanted if any("\u0600" <= c <= "\u06ff" for c in w)}
    decoded = _streams(data, pages) if pages[0].paper else _picture(data)
    for (image, streams), page, areas in zip(decoded, pages, boxes, strict=True):
        for stream in streams:
            _require(not any(n in stream for n in needles))
        _require(image.size == page.size and image.tobytes() == _paint(page, areas).tobytes())
        for area in areas:
            _require(image.crop(area).getbbox() is None)
        read = read_pixels(image)
        _require(not any(w in read.flat for w in wanted))
        _require(all(key(w) in kept for w in detected(read.text, kinds)))


def checked(pages, boxes, words, kinds, kept):
    _require(any(boxes))
    data = _pdf(pages, boxes) if pages[0].paper else png(_paint(pages[0], boxes[0]))
    verify(data, pages, boxes, words, kinds, kept)
    return data


def publish(path, stamp, folder, data, suffix):
    """Only a verified file reaches disk. Re-read it byte for byte before the exclusive rename."""
    part = version_fs.part_name(path.parent)
    target = path.with_name("Blackout-" + secrets.token_hex(4) + suffix)
    identity = None
    try:
        with fs.guard(path.parent, folder) as fd:
            def create(name, flags):
                return os.open(name if fd is None else part.name, flags, 0o600, dir_fd=fd)

            with open(part, "xb", opener=create) as out:
                st = os.fstat(out.fileno())
                identity = st.st_dev, st.st_ino
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
        copied = version_fs.mark(part, inside=True)
        _require(copied[:2] == identity and copied.size == len(data) and screenshot_reader.pixels(part, copied) == data)
        _require(version_fs.mark(path, inside=True) == stamp)
        fs.rename(part, target, copied, folder, folder)
        identity = None
        return target
    finally:
        if identity:
            version_fs.remove_part(part, identity)
