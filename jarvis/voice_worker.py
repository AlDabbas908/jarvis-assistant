"""The program that speaks in a recorded voice (recorded_voice.py), kept in a process of its own.

    python -m jarvis.voice_worker serve <llama-server> <its arguments>    until whoever started this is gone
    python -m jarvis.voice_worker print <folder> <model> <voice file>     a recording on stdin, what it sounds like on stdout

serve: llama-server outlives whoever started it. This waits on its own input, which ends when Jarvis does, however he goes, and
then takes it along: it holds two gigabytes of memory.

print: the model describes a voice as one row of numbers. llama-server works that out again for each sentence, which takes seconds,
and has no way to hand it over, so it is asked of the same library here, once. The structures below are llama.cpp's own at the one
version that recorded_voice.py fetches (include/llama.h and tools/mtmd/mtmd.h at b13721), and have to be looked at again with another.
"""
from __future__ import annotations

import base64
import ctypes as C
import os
import subprocess
import sys
import threading
from pathlib import Path

WIDTH = 1024         # numbers in a row. The library can't be asked, as only the words of the model are loaded
ANSWER = b"VOICE "  # the libraries may write lines of their own
P = C.c_void_p


class _Model(C.Structure):  # llama_model_params
    _fields_ = [("devices", P), ("tensor_buft_overrides", P), ("n_gpu_layers", C.c_int32), ("split_mode", C.c_int), ("load_mode", C.c_int),
                ("lazy_mode", C.c_int), ("main_gpu", C.c_int32), ("tensor_split", P), ("progress_callback", P), ("progress_callback_user_data", P),
                ("kv_overrides", P), ("vocab_only", C.c_bool), ("check_tensors", C.c_bool), ("use_extra_bufts", C.c_bool), ("no_host", C.c_bool),
                ("no_alloc", C.c_bool), ("load_mtp", C.c_bool)]


class _Sound(C.Structure):  # mtmd_context_params
    _fields_ = [("use_gpu", C.c_bool), ("device", P), ("print_timings", C.c_bool), ("n_threads", C.c_int), ("image_marker", C.c_char_p),
                ("media_marker", C.c_char_p), ("flash_attn_type", C.c_int), ("warmup", C.c_bool), ("image_min_tokens", C.c_int),
                ("image_max_tokens", C.c_int), ("cb_eval", P), ("cb_eval_user_data", P), ("batch_max_tokens", C.c_int32),
                ("progress_callback", P), ("progress_callback_user_data", P)]


class _Text(C.Structure):  # mtmd_input_text
    _fields_ = [("text", C.c_char_p), ("text_len", C.c_size_t), ("add_special", C.c_bool), ("parse_special", C.c_bool)]


def _library(folder: Path, name: str):
    if sys.platform == "win32":
        return C.CDLL(str(folder / f"{name}.dll"))
    return C.CDLL(str(folder / f"lib{name}.{'dylib' if sys.platform == 'darwin' else 'so'}"), mode=C.RTLD_GLOBAL)


def _of(library, name: str, gives, *takes):
    f = getattr(library, name)
    f.restype, f.argtypes = gives, takes
    return f


def voice_print(folder: Path, model: Path, voices: Path, sound: bytes) -> bytes:
    """sound: 16 kHz, one channel, float32. The row of numbers, as float32."""
    folder = folder.resolve()
    if sys.platform == "win32":
        os.add_dll_directory(str(folder))
    _library(folder, "ggml-base")
    ggml, llama, mtmd = (_library(folder, n) for n in ("ggml", "llama", "mtmd"))
    _of(ggml, "ggml_backend_load_all_from_path", None, C.c_char_p)(os.fsencode(folder) if sys.platform != "win32" else str(folder).encode())
    _of(llama, "llama_backend_init", None)()
    how = _of(llama, "llama_model_default_params", _Model)()
    how.vocab_only, how.n_gpu_layers = True, 0
    text = _of(llama, "llama_model_load_from_file", P, C.c_char_p, _Model)(str(model).encode(), how)
    if not text:
        raise RuntimeError("the model couldn't be read")
    how = _of(mtmd, "mtmd_context_params_default", _Sound)()
    how.use_gpu, how.warmup = False, False
    ctx = _of(mtmd, "mtmd_init_from_file", P, C.c_char_p, P, _Sound)(str(voices).encode(), text, how)
    if not ctx:
        raise RuntimeError("the voices couldn't be read")
    if _of(mtmd, "mtmd_get_audio_sample_rate", C.c_int, P)(ctx) != 16000:
        raise RuntimeError("it listens at another rate")
    samples = (C.c_float * (len(sound) // 4)).from_buffer_copy(sound)
    heard = (P * 1)(_of(mtmd, "mtmd_bitmap_init_from_audio", P, C.c_size_t, P)(len(samples), C.cast(samples, P)))
    marker = _of(mtmd, "mtmd_get_marker", C.c_char_p, P)(ctx)
    asked = _Text(marker, len(marker), False, True)
    chunks = _of(mtmd, "mtmd_input_chunks_init", P)()
    if _of(mtmd, "mtmd_tokenize", C.c_int32, P, P, C.POINTER(_Text), P, C.c_size_t)(ctx, chunks, C.byref(asked), heard, 1):
        raise RuntimeError("the recording couldn't be read")
    for i in range(_of(mtmd, "mtmd_input_chunks_size", C.c_size_t, P)(chunks)):
        chunk = _of(mtmd, "mtmd_input_chunks_get", P, P, C.c_size_t)(chunks, i)
        if _of(mtmd, "mtmd_input_chunk_get_type", C.c_int, P)(chunk) != 2:  # sound
            continue
        rows = _of(mtmd, "mtmd_input_chunk_get_n_tokens", C.c_size_t, P)(chunk)
        if rows != 1 or _of(mtmd, "mtmd_encode_chunk", C.c_int32, P, P)(ctx, chunk):
            break
        return C.string_at(_of(mtmd, "mtmd_get_output_embd", P, P)(ctx), WIDTH * 4)
    raise RuntimeError("the voice couldn't be worked out")


def serve(command: list[str]):
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def watch():
        try:
            while sys.stdin.buffer.read(1):
                pass
        finally:
            child.kill()
    threading.Thread(target=watch, daemon=True).start()
    os._exit(child.wait())  # the other thread is still reading, which an ordinary goodbye trips over


def main(argv: list[str]) -> int:
    if argv[:1] == ["serve"]:
        return serve(argv[1:])
    if argv[:1] == ["print"] and len(argv) == 4:
        row = voice_print(*map(Path, argv[1:]), sys.stdin.buffer.read())
        sys.stdout.flush()
        sys.stdout.buffer.write(b"\n" + ANSWER + base64.b64encode(row) + b"\n")
        sys.stdout.buffer.flush()
        os._exit(0)  # without the libraries' own goodbyes, which have nothing left to save
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
