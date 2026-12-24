"""How heavy Jarvis is: the memory, processor and graphics card he and his helper programs take, and how long he takes to start.

    python tests/live_weight.py [--voices FOLDER] [--config FILE] [--real] [--page] [--seconds 60] [--threads] [--out FILE] [--from FOLDER]

It starts a copy of this checkout the way live_start.py does, so this Jarvis isn't touched, nothing is said aloud and no window
opens. The wake word, speech recognition and voice are real, the microphone and the speaker aren't. Then it adds up what every
program of his takes while he is left alone, and while he answers "what's the time?" a few times.

--voices    where the voices are already (else they are downloaded)
--config    his settings, such as those he is used with, in place of config.yaml's own. Outlook and his projects are left alone all the same
--real      the real Codex and Claude Code wait beside him, as they do for the user, in place of the stand-ins. Neither is asked anything
--page      his page is open too, in a browser that draws on the graphics card but has no window. --size and --asks say how
--threads   what each of his threads takes of the processor
--from      weigh the Jarvis in another folder, to compare two versions

Compare two versions on the same computer, one straight after the other. Memory is what each program has to itself.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_start import MAKE_CLIP, ROOT, STAND_INS, START_SECONDS, VOICE, Broken, Running, copy_of, settings, the_time  # noqa: E402

GPU = r"""$ErrorActionPreference='SilentlyContinue'
$c = Get-Counter -Counter '\GPU Engine(*)\Utilization Percentage','\GPU Process Memory(*)\Dedicated Usage' -SampleInterval SECONDS -MaxSamples 1
$c.CounterSamples | Where-Object { $_.CookedValue -gt 0 } | ForEach-Object { $_.Path.Split('\')[-2] + '|' + $_.CookedValue }"""


def family(pid: int) -> list[psutil.Process]:
    try:
        p = psutil.Process(pid)
        return [p, *p.children(recursive=True)]
    except psutil.Error:
        return []


def what(p: psutil.Process) -> str:
    """What a program of his is there for."""
    try:
        name, args = p.name().lower().removesuffix(".exe"), " ".join(p.cmdline())
    except psutil.Error:
        return "gone"
    kind = next((a.split("=")[1] for a in args.split() if a.startswith("--type=")), "")
    if name in ("chrome", "msedge"):
        return f"browser {kind or 'itself'}"
    if "stand_ins" in args:
        return "stand-in"
    if name.startswith("python"):
        module = args.split(" -m ")[-1].split()[0] if " -m " in args else "?"
        return module if module != "jarvis" else "Jarvis"
    return name


def memory(p: psutil.Process) -> tuple[float, float]:
    """In MB: what it has in use for itself, as Task Manager shows it, and all it has asked for, which Windows sets aside."""
    m = p.memory_full_info()
    return m.uss / 1e6, getattr(m, "private", m.uss) / 1e6


class Clock:
    """How much a program or a thread has run, in seconds of one core. Windows' own times go by a clock that ticks 64 times a
    second, which is no good for something that wakes up for a millisecond, so there it is the processor's cycles."""

    def __init__(self):
        self.rate = 0.0
        if sys.platform == "win32":
            import ctypes

            self._k, self._n = ctypes.windll.kernel32, ctypes.c_ulonglong
            self._k.OpenProcess.restype = self._k.OpenThread.restype = ctypes.c_void_p
            me, began = psutil.Process(), time.perf_counter()
            before = self._cycles(me.pid)
            while time.perf_counter() - began < 0.5:
                pass
            self.rate = (self._cycles(me.pid) - before) / (time.perf_counter() - began)

    def _cycles(self, pid: int, thread: bool = False) -> int:
        import ctypes

        h, n = (self._k.OpenThread(0x0800, False, pid) if thread else self._k.OpenProcess(0x1000, False, pid)), self._n()
        if h:
            (self._k.QueryThreadCycleTime if thread else self._k.QueryProcessCycleTime)(ctypes.c_void_p(h), ctypes.byref(n))
            self._k.CloseHandle(ctypes.c_void_p(h))
        return n.value

    def of(self, p: psutil.Process) -> float:
        if self.rate:
            return self._cycles(p.pid) / self.rate
        t = p.cpu_times()
        return t.user + t.system

    def threads(self, p: psutil.Process) -> dict[int, float]:
        return {t.id: self._cycles(t.id, True) / self.rate if self.rate else t.user_time + t.system_time for t in p.threads()}


def graphics(seconds: int) -> dict[int, tuple[float, float]]:
    """Each program's share of the graphics card's busiest part, in percent, and its memory there in MB. Windows only."""
    if sys.platform != "win32":
        time.sleep(seconds)
        return {}
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", GPU.replace("SECONDS", str(seconds))], capture_output=True, text=True).stdout
    busy, held = {}, {}
    for line in out.splitlines():
        name, _, value = line.partition("|")
        if "pid_" not in name:
            continue
        pid, value = int(name.split("pid_")[1].split("_")[0]), float(value.replace(",", "."))
        if "engtype" in name:
            busy[pid] = max(busy.get(pid, 0), value)
        else:
            held[pid] = held.get(pid, 0) + value / 1e6
    return {pid: (busy.get(pid, 0), held.get(pid, 0)) for pid in {*busy, *held}}


def weigh(clock: Clock, pids: list[int], seconds: int, threads: Path | None = None) -> dict:
    """What all of it takes over some seconds. Processor: percent of ONE core."""
    def used():
        out = {}
        for p in (p for pid in pids for p in family(pid)):
            try:
                out[p.pid] = (p, clock.of(p), clock.threads(p) if threads else {})
            except psutil.Error:
                pass
        return out

    before, began = used(), time.monotonic()
    cards = graphics(seconds)
    after, took = used(), time.monotonic() - began
    rows, busy = [], []
    for pid, (p, cpu, each) in after.items():
        try:
            old = before.get(pid, (p, 0, {}))
            used_mb, asked_mb = memory(p)
            rows.append({"what": what(p), "pid": pid, "mb": round(used_mb), "asked_mb": round(asked_mb), "cpu": round(100 * (cpu - old[1]) / took, 2), "threads": p.num_threads(),
                         "gpu": round(cards.get(pid, (0, 0))[0], 2), "gpu_mb": round(cards.get(pid, (0, 0))[1])})
        except psutil.Error:
            continue
        file = Path(f"{threads}.{pid}.json") if threads else None
        if file and file.exists():
            names = json.loads(file.read_text(encoding="utf-8"))
            busy += [(round(100 * (t - old[2].get(n, 0)) / took, 2), names.get(str(n), "not Python's")) for n, t in each.items()]
    rows.sort(key=lambda r: -r["mb"])
    total = {k: round(sum(r[k] for r in rows), 1) for k in ("mb", "asked_mb", "cpu", "threads", "gpu", "gpu_mb")} | {"programs": len(rows)}
    return {"total": total, "programs": rows, **({"busiest": sorted((b for b in busy if b[0] >= 0.02), reverse=True)[:25]} if threads else {})}


def show(title: str, w: dict):
    t = w["total"]
    print(f"\n--- {title}: {t['mb']:.0f} MB in use ({t['asked_mb']:.0f} set aside), processor {t['cpu']:.1f}% of one core, graphics card {t['gpu']:.1f}% and {t['gpu_mb']:.0f} MB, {t['programs']} programs, {t['threads']} threads")
    for r in w["programs"]:
        print(f"    {r['what']:<32}{r['mb']:>6} MB ({r['asked_mb']:>5}){r['cpu']:>8.2f}%{r['gpu']:>8.2f}% gpu{r['gpu_mb']:>6} MB gpu{r['threads']:>5} threads")
    for cpu, name in w.get("busiest", []):
        print(f"      {cpu:>6.2f}%  {name}")


def browser() -> Path | None:
    from jarvis.hud import browsers

    kept = os.environ.pop("JARVIS_CHECK_SAYS", None)
    try:
        return next(iter(browsers()), None)
    finally:
        if kept:
            os.environ["JARVIS_CHECK_SAYS"] = kept


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--voices", type=Path)
    p.add_argument("--config", type=Path)
    p.add_argument("--real", action="store_true")
    p.add_argument("--page", action="store_true")
    p.add_argument("--size", default="1920,1080")
    p.add_argument("--asks", default="", help="what comes after the page's address, such as ?wallpaper=1")
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--settle", type=int, default=60)
    p.add_argument("--threads", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("--from", dest="source", type=Path, default=ROOT)
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.path.insert(0, str(args.source.resolve()))
    tmp = Path(tempfile.mkdtemp(prefix="jarvis-weight-"))
    jarvis = copy_of(args.source.resolve(), tmp / "jarvis")
    if args.config:
        ours, his = (yaml.safe_load(f.read_text(encoding="utf-8")) for f in (jarvis / "config.yaml", args.config))
        merged = {**ours, **{k: {**ours[k], **v} if isinstance(v, dict) and isinstance(ours.get(k), dict) else v for k, v in his.items()}}
        (jarvis / "config.yaml").write_text(yaml.safe_dump(merged, allow_unicode=True, sort_keys=False), encoding="utf-8")
    notes = (yaml.safe_load((jarvis / "config.yaml").read_text(encoding="utf-8")).get("quiz") or {}).get("notes_folder")
    voices = (args.voices or tmp / "voices").resolve()
    config, port = settings(jarvis, tmp, voices, "small.en")
    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    cfg["hud"].update(orb=False, overlay=False, wallpaper=False)
    cfg["actions"]["outlook"], cfg["projects"]["links"] = False, {}
    cfg["voice"]["kokoro_model"] = "auto"
    cfg["arabic"]["enabled"] = (voices / "arabic").is_dir()
    if notes:
        cfg["quiz"]["notes_folder"], cfg["vaults"]["folders"] = notes, []
    if args.real:
        cfg["codex"]["command"], cfg["claude"]["command"] = "codex", "claude"
    config.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    clip = tmp / "hey.pcm"
    subprocess.run([sys.executable, "-c", MAKE_CLIP, str(voices), str(clip), VOICE], cwd=jarvis, check=True)
    if args.threads:
        os.environ["JARVIS_THREADS"] = str(tmp / "threads")
    run, page, result, clock = None, None, {}, Clock()
    try:
        began = time.time()
        run = Running(jarvis, tmp, config, port, "--mode", "wakeword", also=[str(STAND_INS / "named")] if args.threads else [])
        run.until("listening", lambda: "Listening for" in run.out, START_SECONDS)
        result["start"] = round(time.time() - began, 1)
        pids = [run.p.pid]
        if args.page:
            page = subprocess.Popen([str(browser()), "--headless=new", f"--user-data-dir={tmp / 'page'}", "--no-first-run", "--mute-audio", f"--window-size={args.size}",
                                     f"http://127.0.0.1:{port}/{args.asks}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pids.append(page.pid)
        time.sleep(args.settle)
        threads = tmp / "threads" if args.threads else None
        result["idle"] = weigh(clock, pids, args.seconds, threads)
        for n in range(3):
            shutil.copyfile(clip, run.says / f"{n}.part")
            os.replace(run.says / f"{n}.part", run.says / f"{n}.pcm")
            run.answered("the time, asked aloud", the_time, 45)
            time.sleep(25)
        result["after three questions"] = weigh(clock, pids, args.seconds, threads)
        run.goodbye()
    except (Broken, OSError) as e:
        print(f"\nFAILED: {e}")
        return 1
    finally:
        for proc in (page, run and run.p):
            for x in reversed(family(proc.pid)) if proc else []:
                try:
                    x.kill()
                except psutil.Error:
                    pass
        time.sleep(1)
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nStarted in {result['start']} s")
    for k in ("idle", "after three questions"):
        show(k, result[k])
    if args.out:
        args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
