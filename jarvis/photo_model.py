"""TinyCLIP 8M/3M, MIT. Only the two pinned public files ever need the network."""
from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

# ONNX Community's quantized export. The revision also fixes the matching tokenizer and crop.
REVISION = "9463a9c508a344c837ffefe9d724f3827bf2dc79"
URL = f"https://huggingface.co/onnx-community/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M-ONNX/resolve/{REVISION}/"
FILES = {
    "model.onnx": ("onnx/model_quantized.onnx", 24281512, "10921310ddef06557ec1598d1260470a0a4db53f70ffe0deb60b946dcad6d27a"),
    "tokenizer.json": ("tokenizer.json", 3642073, "6d9109cc838977f3ca94a379eec36aecc7c807e1785cd729660ca2fc0171fb35"),
}
MB = round(sum(item[1] for item in FILES.values()) / 1_000_000)
ERROR = "I couldn't verify the photo search model. Delete the photo index on my page and ask me again."


def public(url):
    u = urlsplit(url)
    if u.username is not None or u.port not in (None, 443) or "\\" in url:
        return False
    host = u.hostname or ""
    return u.scheme == "https" and not u.fragment and (host == "huggingface.co" or host.endswith(".hf.co"))


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public(newurl):
            raise OSError(ERROR)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url):
    return urllib.request.build_opener(Redirects()).open(url, timeout=25)


def verified(stream, size, sha, wait):
    data = bytearray()
    while len(data) <= size:
        wait()
        chunk = stream.read(min(256 * 1024, size + 1 - len(data)))
        if not chunk:
            break
        data.extend(chunk)
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(ERROR)
    return bytes(data)


def weights(folder: Path, download, wait):
    out = {}
    for name, (source, size, sha) in FILES.items():
        path = folder / name
        if path.is_symlink():
            raise ValueError(ERROR)
        if download and not path.exists():
            wait()
            with _open(URL + source) as response:
                if response.status != 200 or not public(response.geturl()):
                    raise OSError(ERROR)
                data = verified(response, size, sha, wait)
            with path.open("xb") as f:
                f.write(data)
        else:
            with path.open("rb") as f:
                data = verified(f, size, sha, wait)
        out[name] = data
    return out


class Model:
    def __init__(self, folder, download, wait):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        files = weights(folder, download, wait)
        self.tokens = Tokenizer.from_str(files["tokenizer.json"].decode("utf-8"))
        self.tokens.enable_truncation(max_length=77)
        settings = ort.SessionOptions()
        settings.intra_op_num_threads = settings.inter_op_num_threads = 1
        self.net = ort.InferenceSession(files["model.onnx"], sess_options=settings, providers=["CPUExecutionProvider"])

    def vector(self, *, image=None, text=""):
        """The export has both encoders in one graph. Request just the output we need."""
        import numpy as np
        from PIL import Image, ImageOps

        if image is None:
            pixels = np.zeros((1, 3, 224, 224), dtype=np.float32)
        else:
            cropped = ImageOps.fit(image.convert("RGB"), (224, 224), method=Image.Resampling.BICUBIC)
            rgb = np.asarray(cropped, dtype=np.float32) / 255.0
            rgb -= (0.48145466, 0.4578275, 0.40821073)
            rgb /= (0.26862954, 0.26130258, 0.27577711)
            pixels = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
        encoded = self.tokens.encode(text or "a photo")
        inputs = {"input_ids": np.array([encoded.ids], dtype=np.int64),
                  "attention_mask": np.array([encoded.attention_mask], dtype=np.int64), "pixel_values": pixels}
        name = "text_embeds" if image is None else "image_embeds"
        (vectors,) = self.net.run([name], inputs)
        v = np.asarray(vectors[0], dtype="<f4")
        length = np.linalg.norm(v)
        if v.shape != (512,) or not np.isfinite(length) or length < 1e-8:
            raise ValueError("Bad photo vector")
        return v / length

    def query(self, subject):
        """Average three local descriptions once. Images and old vectors stay unchanged."""
        import numpy as np

        core = subject.removeprefix("the ").removeprefix("an ").removeprefix("a ")
        prompts = ("a photo of the " + core, core, "a picture of a " + core)
        if core == "science project":
            prompts = (prompts[0], "a school science fair project", "a science experiment")
        v = sum(self.vector(text=prompt) for prompt in prompts)
        return v / np.linalg.norm(v)
