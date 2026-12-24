"""Make NVIDIA libraries installed with pip visible to faster-whisper and ONNX Runtime.

On Windows, `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` puts the CUDA DLLs in
site-packages/nvidia/<lib>/bin, which Windows does not search by default. Adding
those folders here means no CUDA Toolkit install and no PATH editing is needed.
"""
from __future__ import annotations

import os
import threading
import site
import sys
from pathlib import Path

_done = False
_lock = threading.Lock()


def nvidia_dll_dirs() -> list[Path]:
    roots = [Path(p) for p in site.getsitepackages() + [site.getusersitepackages()]]
    roots += [Path(p) for p in sys.path if p.endswith("site-packages")]
    found = []
    for root in dict.fromkeys(roots):
        base = root / "nvidia"
        if base.is_dir():
            for lib in sorted(base.iterdir()):
                for sub in ("bin", "lib"):
                    d = lib / sub
                    if d.is_dir() and d not in found:
                        found.append(d)
    return found


def enable_pip_cuda() -> list[Path]:
    """Register the pip NVIDIA library folders. Safe to call more than once."""
    global _done
    with _lock:  # the voice and speech recognition load at the same time
        dirs = nvidia_dll_dirs()
        if not _done and dirs:
            _add(dirs)
            _done = True
    return dirs


def _add(dirs: list[Path]):
    os.environ["PATH"] = os.pathsep.join([str(d) for d in dirs] + [os.environ.get("PATH", "")])
    if hasattr(os, "add_dll_directory"):  # Windows
        for d in dirs:
            try:
                os.add_dll_directory(str(d))
            except OSError:
                pass


def onnxruntime_clash() -> bool:
    """True if pip has put the CPU onnxruntime back next to onnxruntime-gpu.

    Both install the same `onnxruntime` folder, so whichever went in last wins and the
    voice can silently drop to the CPU. `pip install -r requirements.txt` after
    install_gpu.bat does exactly this.
    """
    from importlib import metadata

    def has(dist):
        try:
            metadata.distribution(dist)
            return True
        except metadata.PackageNotFoundError:
            return False
    return has("onnxruntime-gpu") and has("onnxruntime")


def cuda_available() -> bool:
    """True if ONNX Runtime can see a CUDA GPU (onnxruntime-gpu installed and working)."""
    try:
        import onnxruntime as ort

        return "CUDAExecutionProvider" in ort.get_available_providers()
    except Exception:
        return False


def _report():
    """python -m jarvis.gpu : say whether speech recognition and the voice can use the GPU."""
    dirs = enable_pip_cuda()
    if onnxruntime_clash():
        print("Problem: both onnxruntime and onnxruntime-gpu are installed. Run install_gpu.bat again.")
    print(f"pip NVIDIA library folders found: {len(dirs)}")
    try:
        import onnxruntime as ort

        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
        print("Voice (ONNX Runtime) providers:", ", ".join(ort.get_available_providers()))
    except Exception as e:
        print(f"ONNX Runtime problem: {e}")
    try:
        import ctranslate2

        n = ctranslate2.get_cuda_device_count()
        print(f"Speech recognition (faster-whisper) sees {n} CUDA GPU(s)")
    except Exception as e:
        print(f"faster-whisper GPU check failed: {e}")
    print("GPU ready." if cuda_available() else "GPU not available: Jarvis will use the CPU.")


if __name__ == "__main__":
    _report()
