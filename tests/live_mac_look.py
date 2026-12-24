"""How his screen really looks on a Mac, without Screen Recording: python tests/live_mac_look.py FOLDER [scene ...]

A small program of its own shows his page in the kind of window his Mac app has, plays the made-up scenes of demo.js one by one, and takes a
picture of that window alone, which macOS lets any program do of its own. `<scene>.png` is what the screen shows, `<scene>-page.png`
what the page says it drew: a canvas can be in the second and missing from the first. No sound. It fills most of the screen for about seven
seconds a scene.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jarvis.config import load_config  # noqa: E402
from jarvis.hud import Hud  # noqa: E402

SCENES = ("idle", "model", "model-apart", "globe", "heavens", "lyrics", "chess", "party", "sunrise", "helpers", "my-day", "stars-lit")
SWIFT = r"""
import Cocoa
import WebKit

typealias Shot = @convention(c) (CGRect, UInt32, UInt32, UInt32) -> Unmanaged<CGImage>?
let shot = dlsym(UnsafeMutableRawPointer(bitPattern: -2), "CGWindowListCreateImage").map { unsafeBitCast($0, to: Shot.self) }
let base = CommandLine.arguments[1], folder = CommandLine.arguments[2], scenes = Array(CommandLine.arguments.dropFirst(3))

func keep(_ image: CGImage?, _ name: String) {
    guard let image = image, let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else { return print("no picture:", name) }
    try? png.write(to: URL(fileURLWithPath: "\(folder)/\(name).png"))
}

final class App: NSObject, NSApplicationDelegate {
    var window: NSWindow!, web: WKWebView!
    func applicationDidFinishLaunching(_ n: Notification) {
        let settings = WKWebViewConfiguration()
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1400, height: 800), styleMask: [.titled], backing: .buffered, defer: false)
        window.title = "Jarvis's looks, a test"
        window.backgroundColor = NSColor(red: 0.016, green: 0.024, blue: 0.043, alpha: 1)
        web = WKWebView(frame: .zero, configuration: settings)
        web.setValue(false, forKey: "drawsBackground")
        window.contentView = web
        window.center()
        window.orderFrontRegardless()
        next(0)
    }
    func next(_ n: Int) {
        if n == scenes.count { return NSApp.terminate(nil) }
        web.load(URLRequest(url: URL(string: "\(base)?demo=\(scenes[n])")!))
        DispatchQueue.main.asyncAfter(deadline: .now() + 7) {
            keep(shot?(.null, 8, UInt32(self.window.windowNumber), 1)?.takeRetainedValue(), scenes[n])  // only this window, without its shadow
            self.web.takeSnapshot(with: nil) { image, wrong in
                keep(image?.cgImage(forProposedRect: nil, context: nil, hints: nil), scenes[n] + "-page")
                if let wrong = wrong { print(scenes[n], wrong) }
                self.next(n + 1)
            }
        }
    }
}
let app = NSApplication.shared, delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
"""


def main():
    folder = Path(sys.argv[1]).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    with tempfile.TemporaryDirectory() as tmp:
        cfg.raw["hud"] = {**(cfg.raw.get("hud") or {}), "entrance": False, "sounds": False, "weather": False}
        cfg.codex["workspace"] = str(Path(tmp) / "workspace")
        (Path(tmp) / "look.swift").write_text(SWIFT, encoding="utf-8")
        subprocess.run(["xcrun", "swiftc", "-O", "-framework", "Cocoa", "-framework", "WebKit", f"{tmp}/look.swift", "-o", f"{tmp}/look"], check=True)
        hud = Hud(cfg, port=0)
        hud.start(open_window=False)
        try:
            subprocess.run([f"{tmp}/look", hud.url, str(folder), *(sys.argv[2:] or SCENES)], check=True, timeout=300)
        finally:
            hud.stop()
    print(*sorted(p.name for p in folder.glob("*.png")), sep="\n")


if __name__ == "__main__":
    main()
