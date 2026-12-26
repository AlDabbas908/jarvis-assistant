"""Makes jarvis/planes.json: what airlines and kinds of aircraft are called, by the short codes that planes send.

    git clone --depth 1 https://github.com/vradarserver/standing-data <folder>
    python tools/planes.py <folder>

The data is Virtual Radar Server's, which is in the public domain (CC0).
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

# Where the list's shortest name isn't the one people use.
KINDS = {"B37M": "Boeing 737 MAX 7", "B38M": "Boeing 737 MAX 8", "B39M": "Boeing 737 MAX 9", "B3XM": "Boeing 737 MAX 10", "B788": "Boeing 787-8 Dreamliner", "B789": "Boeing 787-9 Dreamliner", "B78X": "Boeing 787-10 Dreamliner",
         "B77W": "Boeing 777-300ER", "B77L": "Boeing 777-200LR", "A20N": "Airbus A320neo", "A21N": "Airbus A321neo", "A19N": "Airbus A319neo", "A388": "Airbus A380", "A359": "Airbus A350-900", "A35K": "Airbus A350-1000", "C130": "Lockheed C-130 Hercules",
         "C30J": "Lockheed C-130J Hercules", "C17": "Boeing C-17 Globemaster", "K35R": "Boeing KC-135 tanker", "H60": "Black Hawk", "AS50": "Airbus AS350", "C172": "Cessna 172", "GLF5": "Gulfstream G550", "GLF6": "Gulfstream G650",
         "E170": "Embraer 170", "E75L": "Embraer 175", "E75S": "Embraer 175", "E190": "Embraer 190", "E195": "Embraer 195", "E290": "Embraer E190-E2", "E295": "Embraer E195-E2", "BCS1": "Airbus A220-100", "BCS3": "Airbus A220-300",
         "AT76": "ATR 72", "AT75": "ATR 72", "DH8D": "Dash 8", "CRJ9": "Bombardier CRJ900", "A124": "Antonov An-124", "IL76": "Ilyushin Il-76",
         "B744": "Boeing 747-400", "B748": "Boeing 747-8", "A332": "Airbus A330-200", "PC12": "Pilatus PC-12", "CRJ2": "Bombardier CRJ200", "CRJ7": "Bombardier CRJ700", "EC35": "Airbus H135", "EC45": "Airbus H145", "F16": "F-16 fighter",
         "DA42": "Diamond DA42", "GLF4": "Gulfstream G400", "E35L": "Embraer Legacy 600"}


def rows(file: Path):
    with file.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def main(folder: Path):
    airlines = {r["ICAO"]: r["Name"].strip() for r in rows(folder / "airlines" / "schema-01" / "airlines.csv") if re.fullmatch(r"[A-Z]{3}", r["ICAO"]) and r["Name"].strip()}
    seen: dict[str, list] = {}
    for file in sorted((folder / "model-type" / "schema-01").glob("*.csv")):
        for r in rows(file):
            seen.setdefault(r["ICAO"], []).append(r)
    kinds, helicopters = {}, []
    for code, all_ in sorted(seen.items()):
        maker = Counter(r["Manufacturer"] for r in all_).most_common(1)[0][0]
        models = [r["Model"] for r in all_ if r["Manufacturer"] == maker]
        plain = [m for m in models if re.search(r"\d", m) and not re.search(r"\(|BBJ|ACJ", m)] or models
        name = min(plain, key=len)
        kinds[code] = KINDS.get(code) or (name if name.startswith(maker) else f"{maker} {name}")
        if all_[0]["SpeciesCode"] == "H":
            helicopters.append(code)
    out = Path(__file__).resolve().parent.parent / "jarvis" / "planes.json"
    out.write_text(json.dumps({"airlines": dict(sorted(airlines.items())), "kinds": kinds, "helicopters": helicopters}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(airlines)} airlines, {len(kinds)} kinds, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
