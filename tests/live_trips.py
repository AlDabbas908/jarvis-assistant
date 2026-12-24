"""Trips against the real weather service: is each place found where it should be, and does its forecast come back?

    python tests/live_trips.py            (needs the internet; nothing is saved)
"""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.config import load_config  # noqa: E402
from jarvis.trips import Trips  # noqa: E402
from jarvis.weather import WeatherService, locate  # noqa: E402

EXPECTED = {"Petra": "JO", "Wadi Rum": "JO", "the Dead Sea": "JO", "Aqaba": "JO", "Jerash": "JO", "Dubai": "AE", "Istanbul": "TR", "London": "GB", "Petra, Spain": "ES"}

weather = WeatherService(str((load_config().raw.get("hud") or {}).get("city", "") or ""))
home = weather.home()
print("Home:", home)
wrong = 0
for place, country in EXPECTED.items():
    try:
        found = locate(place, near=(home or {}).get("code", ""))
    except (OSError, ValueError) as e:
        found = {"name": f"failed: {e}", "code": ""}
    ok = found["code"] == country
    wrong += not ok
    print("ok   " if ok else "WRONG", place, "->", found)

trips = Trips(weather)
today = trips.now().date()
print("\nJarvis:", trips.plan("Petra", today + timedelta(days=12), today + timedelta(days=15)))  # runs past the last day forecast
print("Jarvis:", trips.handle("what's the weather for my trip?"))
print(trips.card["text"])
wrong += not trips.forecast(trips.trips[0])
print("\nAll right." if not wrong else f"\n{wrong} wrong.")
sys.exit(bool(wrong))
