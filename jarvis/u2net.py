"""U²-Net (Apache 2.0). Only the model comes down. The photograph never leaves the computer."""
from __future__ import annotations

import hashlib
import re
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .file_work import CantDo

# Size from the rembg GitHub release, SHA-256 from two matching copies of that size on Hugging Face.
URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx"
SIZE = 175997641
SHA256 = "8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491"
HOSTS = ("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com", "github-releases.githubusercontent.com")
NAME = "u2net.onnx"
CHUNK = 256 * 1024
SIDE = 320
FAILED = "I couldn't verify the background model, so I didn't use it."


def _allowed(url):
    """Match the whole authority. No credentials, IP literals, local names or other destinations."""
    try:
        address = urlsplit(url)
    except ValueError:
        return False
    host = address.netloc.lower().removesuffix(":443")
    return address.scheme == "https" and host in HOSTS and not address.fragment and not re.search(r"[\s\\]", url)


def configured():
    return bool(_allowed(URL) and 0 < SIZE <= 256_000_000 and re.fullmatch("[a-f0-9]{64}", SHA256))


class _Redirects(urllib.request.HTTPRedirectHandler):
    remaining = 3  # a fresh opener for each download, including repeat hops through one host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.remaining or not _allowed(newurl):
            raise CantDo(FAILED)
        self.remaining -= 1
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open():
    return urllib.request.build_opener(_Redirects()).open(URL, timeout=15)


def _check(source, out, progress):
    digest = hashlib.sha256()
    count = 0
    while data := source.read(min(CHUNK, SIZE + 1 - count)):
        count += len(data)
        if count > SIZE:
            raise CantDo(FAILED)
        digest.update(data)
        out.write(data)
        progress("Downloading the background model", count / SIZE)
    if count != SIZE or digest.hexdigest() != SHA256:
        raise CantDo(FAILED)


def fetch(path: Path, progress):
    """Only after a yes. A partial or substituted model must never be loaded."""
    if not configured():
        raise CantDo(FAILED)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".background-") as folder:
            part = Path(folder) / NAME
            with _open() as response, part.open("xb") as out:
                if not _allowed(response.geturl()) or response.status != 200:
                    raise CantDo(FAILED)
                _check(response, out, progress)
            part.replace(path)
    except (OSError, ValueError) as e:
        raise CantDo("I couldn't download the background model. Try again when you're online.") from e


def _verified(path):
    if not configured() or path.is_symlink() or not path.is_file() or path.stat().st_size != SIZE:
        raise CantDo(FAILED)
    with path.open("rb") as model:
        data = model.read(SIZE + 1)
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != SHA256:
        raise CantDo(FAILED)
    return data  # load exactly what was checked, even if the file is replaced now


def _session(path):
    try:
        import onnxruntime as ort
    except (ImportError, OSError) as e:
        raise CantDo("I need ONNX Runtime on this computer to remove backgrounds.") from e
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = 2
    return ort.InferenceSession(_verified(path), sess_options=settings, providers=["CPUExecutionProvider"])


def _mask(session, im):
    """How surely each point of a picture is its subject, 0 to 1, SIDE by SIDE."""
    import numpy as np
    from PIL import Image

    small = im.convert("RGB").resize((SIDE, SIDE), Image.Resampling.BILINEAR)
    rgb = np.asarray(small, dtype=np.float32)
    rgb /= max(float(rgb.max()), 1)
    rgb -= (0.485, 0.456, 0.406)
    rgb /= (0.229, 0.224, 0.225)
    inputs = {session.get_inputs()[0].name: np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])}
    mask = session.run([session.get_outputs()[0].name], inputs)[0].squeeze()
    if mask.ndim != 2 or not np.isfinite(mask).all() or np.ptp(mask) < 1e-6:
        raise CantDo("I couldn't tell the subject from the background in that photo.")
    return (mask - mask.min()) / np.ptp(mask)


class Outliner:
    """The same for many pictures of one thing (scan_shape.py): the model is loaded once."""

    def __init__(self, path):
        self.session = _session(path)

    def __call__(self, im):
        return _mask(self.session, im)


def foreground(im, path):
    """Find the subject before any colour adjustments or a new background."""
    import numpy as np
    from PIL import Image, ImageChops

    try:
        mask = (_mask(_session(path), im) * 255).round().astype(np.uint8)
        alpha = Image.fromarray(mask).resize(im.size, Image.Resampling.BILINEAR)
        if "A" in im.getbands():
            alpha = ImageChops.multiply(alpha, im.getchannel("A"))
        return alpha
    except CantDo:
        raise
    except Exception as e:
        raise CantDo("I couldn't use the background model on this computer.") from e
