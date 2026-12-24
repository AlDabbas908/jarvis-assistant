"""A stand-in for the NVIDIA app's local server, as it answered on a real PC on 2026-12-23. Run with a folder for its state."""
import json
import sys
from pathlib import Path

home = Path(sys.argv[1])
state = home / "state.json"


def look():
    return json.loads(state.read_text()) if state.exists() else {}


for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    now, result = look(), {}
    if m["method"] == "initialize":
        result = {"protocolVersion": "2025-11-25", "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "nvidia-app"}}
    elif now.get("overlay") is False:
        result = {"content": [{"type": "text", "text": "NVIDIA In-Game Overlay is not enabled or not running."}], "isError": True,
                  "_meta": {"error_code": "overlay_not_available", "retriable": True}}
    elif now.get("limited"):
        state.write_text(json.dumps({**now, "limited": now["limited"] - 1}))
        result = {"content": [{"type": "text", "text": "Rate limited: nvapp_overlay_capture exceeded its call limit. Try again in 1s."}], "isError": True}
    elif now.get("nogame") and m["params"]["arguments"].get("action") == "save_instant_replay":
        result = {"content": [{"type": "text", "text": "I couldn't start recording. Launch a supported game."}]}
    else:
        name, a = m["params"]["name"], m["params"]["arguments"]
        if name == "nvapp_overlay_get_status":
            result = {"content": [], "structuredContent": {"recordingActive": False, "instantReplayEnabled": bool(now.get("on"))}}
        else:
            if a["action"] == "toggle_instant_replay":
                state.write_text(json.dumps({**now, "on": a["enable"]}))
            elif a["action"] == "save_instant_replay" and not now.get("lost"):
                (home / "videos" / "Rocket League").mkdir(parents=True, exist_ok=True)
                (home / "videos" / "Rocket League" / "Rocket League 2026.12.23 - 18.33.08.02.DVR.mp4").write_bytes((home / "raw.mp4").read_bytes())
            result = {"content": [{"type": "text", "text": "Done."}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
