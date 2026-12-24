"""Is a game running on this PC, and which one?

running_game(): any game that is running, in front or not.
front_game():   the game filling the screen right now.

Both give a name fit to say ("Rocket League") or None. They never raise, and give None off Windows.
A game is a program in a game library's folder (Steam, Epic, Riot, Xbox...), one Windows' own Game
Bar has recognised, or one named in the config. A browser or video player filling the screen isn't.
"""
from __future__ import annotations

import re
import sys

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

# The folder a game sits in, just under its library's: ...\steamapps\common\<Game>\...
_LIBRARY = re.compile(r"\\(?:steamapps\\common|epic games|riot games|xboxgames|gog games|gog galaxy\\games|"
                      r"ubisoft game launcher\\games|ea games|origin games|battlestate games|rockstar games)\\([^\\]+)\\",
                      re.IGNORECASE)
# Known by file name, wherever they are installed. None: say the window's title or the folder's name.
KNOWN = {
    "robloxplayerbeta.exe": "Roblox", "minecraft.windows.exe": "Minecraft", "valorant-win64-shipping.exe": "Valorant",
    "league of legends.exe": "League of Legends", "fortniteclient-win64-shipping.exe": "Fortnite",
    "rocketleague.exe": "Rocket League", "cs2.exe": "Counter-Strike 2", "dota2.exe": "Dota 2", "gta5.exe": "GTA V",
    "gta5_enhanced.exe": "GTA V", "r5apex.exe": "Apex Legends", "r5apex_dx12.exe": "Apex Legends", "overwatch.exe": "Overwatch",
    "cod.exe": "Call of Duty", "rdr2.exe": "Red Dead Redemption 2", "eldenring.exe": "Elden Ring",
    "rainbowsix.exe": "Rainbow Six Siege", "genshinimpact.exe": "Genshin Impact", "tslgame.exe": "PUBG",
    "wow.exe": "World of Warcraft", "diablo iv.exe": "Diablo 4",
}
# Java that belongs to Minecraft or one of its launchers.
_MINECRAFT = re.compile(r"minecraft|prismlauncher|multimc|modrinth|curseforge|lunarclient|atlauncher", re.IGNORECASE)
_BUILD = re.compile(r"\\(?:target|bin|build|x64)\\(?:release|debug)\\", re.IGNORECASE)  # a program someone is writing
# In a game's folder, or full screen, but not the game itself.
_HELPER = re.compile(r"launcher|crash|report|anti-?cheat|easyanti|battleye|beservice|vanguard|vgtray|vgc|setup|install|unins|"
                     r"redist|update|patcher|helper|overlay|webhelper|cefprocess|cef_|service|bootstrap|riotclient|leagueclient|"
                     r"epicwebhelper|^eos|steamvr|vrserver|vrcompositor|vrmonitor|wallpaper|benchmark|server\.exe", re.IGNORECASE)
_NOT_GAME_FOLDERS = {"launcher", "riot client", "steamvr", "wallpaper_engine", "steamworks shared", "epic online services",
                     "directxredist", "vanguard", "soundpad", "obs studio", "blender", "lossless scaling", "crosshair x", "aseprite", "rtss",
                     "borderless gaming", "displayfusion", "sharex", "3dmark", "steamworks common redistributables"}
NOT_GAMES = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe", "vivaldi.exe", "arc.exe", "explorer.exe",
    "vlc.exe", "mpc-hc64.exe", "wmplayer.exe", "video.ui.exe", "microsoft.media.player.exe", "powerpnt.exe", "winword.exe",
    "excel.exe", "outlook.exe", "acrobat.exe", "applicationframehost.exe", "spotify.exe", "discord.exe", "obs64.exe", "mstsc.exe",
    "rustdesk.exe", "teams.exe", "ms-teams.exe", "zoom.exe", "code.exe", "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe",
    "python.exe", "pythonw.exe", "robloxstudiobeta.exe", "losslessscaling.exe", "msedgewebview2.exe", "lockapp.exe", "photos.exe", "netflix.exe", "claude.exe", "chatgpt.exe",
}


def _exe(name: str) -> str:
    name = name.strip().lower().replace("/", "\\").rsplit("\\", 1)[-1]
    return name if name.endswith(".exe") else f"{name}.exe"


def _spoken(folder: str) -> str:
    """A folder or file name as words: "RocketLeague" -> "Rocket League", "PCBuilding Simulator2" -> "PC Building Simulator 2"."""
    name = re.sub(r"[_™®©]+", " ", folder)
    name = re.sub(r"-(win|wingdk)(64|32).*$|\.exe$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[A-Z]{2})(?=[A-Z][a-z])", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def game_name(path: str, title: str = "", recognised=(), extra=(), never=()) -> str | None:
    """The game a program is, or None if it isn't one.
    title: its window's. recognised: programs Game Bar knows (full paths, lower case).
    extra and never: file names from the config that are, or are not, games."""
    path = (path or "").replace("/", "\\")
    if not path:
        return None
    exe = _exe(path)
    if exe in {_exe(n) for n in never}:
        return None
    if exe in {_exe(n) for n in extra}:
        return _title(title) or _spoken(exe)
    if exe in KNOWN:
        return KNOWN[exe]
    if exe in NOT_GAMES or _HELPER.search(exe):
        return None
    if exe in ("javaw.exe", "java.exe"):  # Minecraft's Java edition is just Java
        return "Minecraft" if re.match(r"minecraft\b", title, re.IGNORECASE) or \
            _MINECRAFT.search(path) else None
    m = _LIBRARY.search(path)
    if m:
        return None if m[1].lower() in _NOT_GAME_FOLDERS else _spoken(m[1])
    if path.lower() in recognised and not _BUILD.search(path):
        return _title(title) or _spoken(exe)
    return None


def _title(title: str) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"[™®©]", "", title)).strip()
    return t if 0 < len(t) <= 40 else ""


# Anti-cheats that run beside the game, and games that have one of their own inside. Some report any window over the game.
_GUARDS = re.compile(r"beservice|bedaisy|easyanticheat|^vgc\.exe$|eaanticheat\.gameservice|faceitclient|^ace-|sguard|xigncode|nprotect|gamemon", re.IGNORECASE)
GUARDED = {"Valorant", "League of Legends", "Fortnite", "Apex Legends", "Call of Duty", "Rainbow Six Siege", "PUBG", "Overwatch",
           "Counter-Strike 2", "Roblox", "Genshin Impact", "Escape from Tarkov", "Destiny 2", "Rust"}


def guarded(game: str) -> bool:
    """Whether an anti-cheat watches over this game. True as well if that can't be told: a ban can't be undone."""
    if game in GUARDED:
        return True
    try:
        import psutil

        return any(_GUARDS.search(p.info.get("name") or "") for p in psutil.process_iter(["name"]))
    except Exception:
        return True


also: tuple = ()   # the config's `games` and `not_games`, set by gaming.make_gaming, for anyone who asks without their own
not_games: tuple = ()


def running_game(extra=None, never=None) -> str | None:
    """The name of a game that is running, in front or not."""
    extra, never = also if extra is None else extra, not_games if never is None else never
    if IS_MAC:
        from .mac import games

        return games.running(extra, never)
    if not IS_WINDOWS:
        return None
    try:
        import psutil

        front = front_game(extra, never)
        if front:
            return front
        known = _recognised()
        for p in psutil.process_iter(["exe", "name"]):
            # A protected game hides its path but not its name.
            name = game_name(p.info.get("exe") or p.info.get("name") or "", "", known, extra, never)
            if name:
                return name
    except Exception:
        pass
    return None


def front_game(extra=None, never=None) -> str | None:
    """The game filling the screen right now."""
    found = front(extra, never)
    return found[0] if found else None


def front(extra=None, never=None) -> tuple[str, int] | None:
    """(name, process id) of the game filling the screen right now."""
    extra, never = also if extra is None else extra, not_games if never is None else never
    if IS_MAC:
        from .mac import games

        return games.front(extra, never)
    if not IS_WINDOWS:
        return None
    try:
        window = _front_window()
        if not window:
            return None
        path, title, pid = window
        name = game_name(path, title, _recognised(), extra, never)
        if name is None and _exclusive() and path and _exe(path) not in NOT_GAMES | {_exe(n) for n in never}:
            name = _title(title) or _spoken(_exe(path))  # it has the graphics card to itself: only games do that
        return (name, pid) if name else None
    except Exception:
        return None


# ---------- asking Windows ----------
_known: tuple[float, frozenset] = (0.0, frozenset())


def _recognised() -> frozenset:
    """Full paths of the programs Windows' Game Bar has recognised as games. Read again every 5 minutes."""
    global _known
    import time
    import winreg

    if _known[0] and time.monotonic() - _known[0] < 300:
        return _known[1]
    found = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"System\GameConfigStore\Children") as games:
            for i in range(winreg.QueryInfoKey(games)[0]):
                try:
                    with winreg.OpenKey(games, winreg.EnumKey(games, i)) as g:
                        found.add(str(winreg.QueryValueEx(g, "MatchedExeFullPath")[0]).lower())
                except OSError:
                    continue
    except OSError:
        pass
    _known = (time.monotonic(), frozenset(found))
    return _known[1]


def _exclusive() -> bool:
    """A Direct3D program has the whole screen to itself (true full screen, not a borderless window)."""
    import ctypes

    state = ctypes.c_int(0)
    return ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value == 3


def _front_window() -> tuple[str, str, int] | None:
    """(program's path, title, process id) of the window in front, if it covers its whole monitor."""
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.MonitorFromWindow.restype = wintypes.HMONITOR
    user.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    user.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]

    window = user.GetForegroundWindow()
    if not window:
        return None
    r, info = wintypes.RECT(), MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    if not user.GetWindowRect(window, ctypes.byref(r)) or \
            not user.GetMonitorInfoW(user.MonitorFromWindow(window, 2), ctypes.byref(info)):
        return None
    m = info.rcMonitor
    if r.left > m.left or r.top > m.top or r.right < m.right or r.bottom < m.bottom:
        return None
    if user.GetWindowLongW(window, -16) & 0x00C00000 == 0x00C00000:
        return None  # it has a title bar: maximised, not full screen
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    title = ctypes.create_unicode_buffer(256)
    user.GetWindowTextW(window, title, 256)
    return _path_of(pid.value), title.value, pid.value


def _path_of(pid: int) -> str:
    """A process's program. Anti-cheat can refuse the full path, so fall back on the name alone."""
    import psutil

    p = psutil.Process(pid)
    try:
        return p.exe() or p.name()
    except psutil.Error:
        return p.name()
