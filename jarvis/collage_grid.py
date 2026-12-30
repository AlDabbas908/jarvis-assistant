"""Make a JPEG from upright photos in the isolated file worker. Only pixels go on the canvas."""
from __future__ import annotations

import math

from PIL import Image, ImageColor

from . import collage_faces, media_photo
from .file_work import CantDo, PICTURES, _flat
from .media_edits import check_size

SIZES = {"square": (2160, 2160), "phone": (1080, 1920), "a4": (2480, 3508)}
GOOD = Image.Resampling.LANCZOS
_STILLS = {".tif": "TIFF", ".tiff": "TIFF", ".bmp": "BMP", ".gif": "GIF"}


def _strips(ratios, width, height, gap):
    """Try every row count. For each, find the cheapest breaks in selection order.

    A row has a natural height at which its photos fill the width without cropping.
    Score departures from equal row height, then give taller rows more room so all
    rows need the same small adjustment to fill the page.
    """
    n = len(ratios)
    sums = [0.]
    for ratio in ratios:
        sums.append(sums[-1] + ratio)
    for count in range(1, min(n, 10) + 1):
        available = height - (count + 1) * gap
        target = available / count
        best = {0: (0., [])}
        for row in range(count):
            following = {}
            for start, (cost, rows) in best.items():
                for end in range(start + 1, n - (count - row - 1) + 1):
                    length = end - start
                    h = (width - (length + 1) * gap) / (sums[end] - sums[start])
                    loss = cost + length * math.log(h / target) ** 2
                    if end not in following or loss < following[end][0]:
                        following[end] = loss, rows + [(start, end, h)]
            best = following
        cost, rows = best[n]
        scale = available / sum(h for _, _, h in rows)
        boxes = []
        y = gap
        for start, end, h in rows:
            x = gap
            for ratio in ratios[start:end]:
                boxes.append((round(x), round(y), round(x + ratio * h), round(y + h * scale)))
                x += ratio * h + gap
            y += h * scale + gap
        yield cost, boxes


def grid(sizes, size, gap):
    """Compare rows with columns. Limit the space a single panorama can claim."""
    ratios = [min(3., max(1 / 3, w / h)) for w, h in sizes]
    across = min(_strips(ratios, *size, gap), key=lambda item: item[0])
    down = min(_strips([1 / r for r in ratios], *size[::-1], gap), key=lambda item: item[0])
    if across[0] <= down[0]:
        return across[1]
    return [(y, x, b, a) for x, y, a, b in down[1]]


def tile(im, size, faces):
    """Keep every detected face, including those near opposite edges, or fit the whole photo."""
    w, h = size
    ratio = w * im.height / (h * im.width)
    dx, dy = min(1., ratio), min(1., 1 / ratio)
    left, top = (1 - dx) / 2, (1 - dy) / 3
    if faces:
        x0 = max(0., min(box[0] for box in faces) - .025)
        y0 = max(0., min(box[1] for box in faces) - .025)
        x1 = min(1., max(box[2] for box in faces) + .025)
        y1 = min(1., max(box[3] for box in faces) + .025)
        if x1 - x0 > dx or y1 - y0 > dy:
            return media_photo.fitted(im, size)
        left = max(x1 - dx, min(left, x0))
        top = max(y1 - dy, min(top, y0))
    if min(dx, dy) < .6:  # also keep a panorama or a very tall picture whole
        return media_photo.fitted(im, size)
    box = (left * im.width, top * im.height, (left + dx) * im.width, (top + dy) * im.height)
    return im.resize(size, GOOD, box=box)


def make(paths, dst, options, progress):
    shape, colour, variant = options
    if (shape not in SIZES or colour not in ImageColor.colormap or type(variant) is not int or variant < 0
            or not 2 <= len(set(paths)) == len(paths) <= 30 or dst.suffix.lower() != ".jpg"):
        raise CantDo("Choose 2 to 30 photos for a square, phone or A4 collage.")
    size = SIZES[shape]
    # Bound the total pixels held between decoding and placement, even for 30 camera originals.
    edge = round(2 * max(size) / math.sqrt(len(paths)))
    photos, skipped = [], []
    for i, path in enumerate(paths):
        progress("Reading the photos", .5 * i / len(paths))
        try:
            suffix = path.suffix.lower()
            if suffix not in PICTURES:
                raise CantDo("Unsupported photo")
            check_size([path])
            im = media_photo._read(path, _STILLS[suffix]) if suffix in _STILLS else media_photo.photo(path)
            im.thumbnail((edge, edge), GOOD)
            photos.append(_flat(im))
        except (CantDo, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            skipped.append(i)
    if len(photos) < 2:
        return {"skipped": skipped}
    shift = variant % len(photos)
    photos = photos[shift:] + photos[:shift]
    gap = round(min(size) / 180)
    boxes = grid([im.size for im in photos], size, gap)
    progress("Fitting the photos", .5)
    faces = collage_faces.find(photos)
    canvas = Image.new("RGB", size, colour)
    for i, (im, (x, y, right, bottom)) in enumerate(zip(photos, boxes)):
        progress("Arranging the photos", .6 + .35 * i / len(photos))
        canvas.paste(tile(im, (right - x, bottom - y), faces.get(i, [])), (x, y))
    progress("Saving the collage", .95)
    canvas.save(dst, "JPEG", quality=94, subsampling=0, dpi=(300, 300))
    return {"width": size[0], "height": size[1], "preview": media_photo.thumbnail(canvas), "skipped": skipped}
