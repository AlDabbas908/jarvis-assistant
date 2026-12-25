"""A photograph for a slide: found where Jarvis finds pictures to show (Wikipedia, then Openverse), all of them free to use with their maker's
name, and looked at by a model first, as a search for a mountain may well come back with its map."""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

LOOKED_AT = 4
_WHICH = {"type": "object", "properties": {"best": {"type": "integer", "description": "The number of the best one, or 0 if none will do"}}, "required": ["best"], "additionalProperties": False}


def make_finder(pictures, ask):
    """picture(words) -> (JPEG, whose it is) or None. pictures: pictures.Pictures. ask: the model."""
    used = set()

    def find(words: str):
        found = [p for p in pictures.look(words, LOOKED_AT) if p.data and min(p.size) >= 500 and p.url not in used]
        if not found:
            return None
        with tempfile.TemporaryDirectory(prefix="jarvis-pictures-") as folder:
            paths = []
            for n, p in enumerate(found, 1):
                paths.append(Path(folder) / f"{n}.jpg")
                paths[-1].write_bytes(p.data)
            got = json.loads(re.search(r"\{.*\}", ask(
                f"A slide needs a photograph that shows this: {words}. Of these {len(found)} pictures, numbered from 1 in the order they come, which is best? It has to really show it, be a photograph and not a map, "
                "a logo, a diagram, a document or a collage, be clear and good to look at in front of a class, and lose nothing if its edges are trimmed.", output_schema=_WHICH, images=paths), re.S).group(0))["best"]
        if not 1 <= got <= len(found):
            return None
        best = found[got - 1]
        used.add(best.url)
        whose = re.sub(r"\s+", " ", best.by or "").strip()
        return best.data, " | ".join(x for x in (f"Photo: {whose}" if whose else "", best.site or "") if x)
    return find
