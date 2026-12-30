"""Private backup controls, in a short-lived local window like hud.ink.

No web view, HUD events, transcript, clipboard, command-line arguments or temporary
files carry the password. The child returns the masked field values over a pipe.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

TITLE = "Jarvis • Locked backup"


def screen(mode, message="", choices=None):
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())],
                                input=json.dumps([mode, message, choices]).encode(), stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=120, **flags)
        if result.returncode == 0:
            return json.loads(result.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        pass
    raise OSError("Backup window unavailable")


def windows(mode, message, choices):
    import tkinter as tk
    from tkinter import filedialog, ttk

    w = tk.Tk()
    w.withdraw()
    w.title(TITLE)
    w.attributes("-topmost", True)
    if mode == "folder":
        return filedialog.askdirectory(parent=w, title="Choose a folder for the locked backup", mustexist=True)
    if mode == "file":
        return filedialog.askopenfilename(parent=w, title="Open a locked Jarvis backup", filetypes=[("Jarvis backup", "*.jarvis-backup")])
    box = ttk.Frame(w, padding=24)
    box.pack(fill="both", expand=True)
    ttk.Label(box, text=TITLE, font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(box, text=message, wraplength=460, justify="left").pack(anchor="w", pady=(10, 16))
    selected, fields, answer = {}, [], []

    def done(*_):
        answer.extend([k for k, v in selected.items() if v.get()] if choices else [f.get() for f in fields])
        w.destroy()

    if choices:
        for k, label in choices.items():
            selected[k] = tk.BooleanVar(value=True)
            ttk.Checkbutton(box, text=label, variable=selected[k]).pack(anchor="w", pady=2)
    else:
        for label in (["Password", "Type it again"] if mode == "new" else ["Password"]):
            ttk.Label(box, text=label).pack(anchor="w")
            field = ttk.Entry(box, show="●", width=44, exportselection=False)
            field.pack(fill="x", pady=(4, 10))
            fields.append(field)
        fields[0].focus_set()
    buttons = ttk.Frame(box)
    buttons.pack(anchor="e", pady=(12, 0))
    ttk.Button(buttons, text="Cancel", command=w.destroy).pack(side="left", padx=8)
    ttk.Button(buttons, text="Continue", command=done).pack(side="left")
    w.bind("<Escape>", lambda _: w.destroy())
    w.bind("<Return>", done)
    w.resizable(False, False)
    w.deiconify()
    w.mainloop()
    return answer


def mac(mode, message, choices):
    import AppKit as K

    app = K.NSApplication.sharedApplication()
    app.setActivationPolicy_(K.NSApplicationActivationPolicyAccessory)
    app.activateIgnoringOtherApps_(True)
    if mode in ("folder", "file"):
        panel = K.NSOpenPanel.openPanel()
        panel.setTitle_(TITLE)
        panel.setCanChooseDirectories_(mode == "folder")
        panel.setCanChooseFiles_(mode == "file")
        panel.setResolvesAliases_(False)
        if mode == "file":
            panel.setAllowedFileTypes_(["jarvis-backup"])
        return str(panel.URL().path()) if panel.runModal() == K.NSModalResponseOK else ""
    alert = K.NSAlert.alloc().init()
    alert.setMessageText_(TITLE)
    alert.setInformativeText_(message)
    alert.addButtonWithTitle_("Continue")
    alert.addButtonWithTitle_("Cancel")
    labels = list(choices.values()) if choices else (["Password", "Type it again"] if mode == "new" else ["Password"])
    view = K.NSView.alloc().initWithFrame_(K.NSMakeRect(0, 0, 410, 30 * len(labels)))
    fields = []
    for i, label in enumerate(labels):
        frame = K.NSMakeRect(0, (len(labels) - i - 1) * 30, 410, 26)
        if choices:
            field = K.NSButton.alloc().initWithFrame_(frame)
            field.setButtonType_(K.NSSwitchButton)
            field.setTitle_(label)
            field.setState_(1)
        else:
            field = K.NSSecureTextField.alloc().initWithFrame_(frame)
            field.setPlaceholderString_(label)
        view.addSubview_(field)
        fields.append(field)
    alert.setAccessoryView_(view)
    alert.window().setInitialFirstResponder_(fields[0])
    if alert.runModal() != K.NSAlertFirstButtonReturn:
        return []
    return [k for k, f in zip(choices, fields) if f.state()] if choices else [str(f.stringValue()) for f in fields]


if __name__ == "__main__":
    dialog = mac if sys.platform == "darwin" else windows
    sys.stdout.buffer.write(json.dumps(dialog(*json.load(sys.stdin.buffer))).encode())
