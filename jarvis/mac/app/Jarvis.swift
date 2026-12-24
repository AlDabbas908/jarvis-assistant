// Jarvis's own window on a Mac. It shows the page Jarvis serves on this Mac (jarvis/hud) and nothing else, fills the screen, and starts him
// in Terminal if he isn't running, so the microphone and the other permissions stay with Terminal. app_icon.py builds it.
//
// It fills the screen without macOS's own full screen, which would move it to a desktop of its own: an app opened from it then
// comes up over it, as it should, and the menu bar and the Dock are only hidden while it is in front.
import Cocoa
import WebKit

final class Window: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
    override func constrainFrameRect(_ frame: NSRect, to screen: NSScreen?) -> NSRect { frame }  // over the menu bar too
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    let home = Bundle.main.object(forInfoDictionaryKey: "JarvisHome") as? String ?? NSHomeDirectory() + "/Jarvis"
    var window: Window!
    var web: WKWebView!
    var url = URL(string: "http://127.0.0.1:7777/")!
    var loaded = false, full = false, starting = false, quitting = false
    var wanted: Bool?  // whether it is to fill the screen when it is next seen
    var coming = 0     // counts each time he is asked to show or to hide, as the last one asked for counts
    var heard = 0.0    // when Jarvis last left word
    var hid = 0.0      // when he was last asked to hide
    var before = NSRect.zero  // where the window was before it filled the screen
    let windowed: NSWindow.StyleMask = [.titled, .closable, .miniaturizable, .resizable]

    // MARK: starting

    func applicationDidFinishLaunching(_ note: Notification) {
        ProcessInfo.processInfo.disableAutomaticTermination("Jarvis is only out of sight")  // macOS may quit an app that shows nothing
        menus()
        let settings = WKWebViewConfiguration()
        settings.mediaTypesRequiringUserActionForPlayback = []  // his entrance has a sound
        if #available(macOS 12.3, *) { settings.preferences.tabFocusesLinks = true }  // else Tab only goes to boxes to type in
        settings.userContentController.add(self, name: "jarvis")
        let screen = (NSScreen.main ?? NSScreen.screens[0]).visibleFrame
        before = NSRect(x: screen.midX - min(1600, screen.width * 0.9) / 2, y: screen.midY - min(900, screen.height * 0.9) / 2,
                        width: min(1600, screen.width * 0.9), height: min(900, screen.height * 0.9))
        window = Window(contentRect: before, styleMask: windowed, backing: .buffered, defer: false)
        window.title = "Jarvis"
        window.appearance = NSAppearance(named: .darkAqua)
        window.isReleasedWhenClosed = false
        window.backgroundColor = NSColor(red: 0.016, green: 0.024, blue: 0.043, alpha: 1)
        window.collectionBehavior = [.fullScreenNone]
        window.delegate = self
        web = WKWebView(frame: .zero, configuration: settings)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.setValue(false, forKey: "drawsBackground")  // no white before the page is there
        window.contentView = web
        come()
    }

    /// What Jarvis left for it to know: where his page is, whether to fill the screen, and whether to stay behind.
    func told() -> [String: Any] {
        let file = URL(fileURLWithPath: home + "/workspace/app_window.json")
        guard let data = try? Data(contentsOf: file), let got = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return got
    }

    /// Opened, by the user or by Jarvis: show the window and find him, or start him.
    func come() {
        let known = told()
        if let at = known["url"] as? String, let there = URL(string: at), there.host == "127.0.0.1" { url = there }
        let at = known["at"] as? Double ?? 0, new = at > heard
        heard = at
        if new && at <= hid && Date().timeIntervalSince1970 - hid < 5 { return }  // asked to show before he was asked to hide, and only now getting here
        if wanted == nil || new && known["fill"] as? Bool == true { wanted = known["fullscreen"] as? Bool ?? true }
        let quiet = new && known["quiet"] as? Bool == true && Date().timeIntervalSince1970 - at < 30
        coming += 1
        let asked = coming
        answers { here in
            if here && quiet { if asked == self.coming { self.window.orderBack(nil); self.tuckAway(asked) } } else if asked == self.coming { self.show() }
            if here { if !self.loaded { self.web.load(URLRequest(url: self.url)) } } else { self.start() }
        }
    }

    func show() {
        if NSApp.isHidden { NSApp.unhide(nil) }
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        if wanted == true { fill(true) }
        NSApp.activate(ignoringOtherApps: true)
    }

    /// Whether he is there.
    func answers(_ then: @escaping (Bool) -> Void) {
        var ask = URLRequest(url: url.appendingPathComponent("api/info"))
        ask.timeoutInterval = 2
        URLSession.shared.dataTask(with: ask) { _, answer, _ in
            DispatchQueue.main.async { then((answer as? HTTPURLResponse)?.statusCode == 200) }
        }.resume()
    }

    func start() {
        if starting { return }
        starting = true
        let open = Process()
        open.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        open.arguments = ["-g", "-a", "Terminal", home + "/run_jarvis.command"]
        try? open.run()
        if !loaded {
            web.loadHTMLString("<body style='background:#04060b;color:#b3a48c;font:20px -apple-system;display:grid;place-items:center;height:100vh;margin:0'>Starting Jarvis", baseURL: nil)
        }
        wait(120)
    }

    func wait(_ tries: Int) {
        if tries == 0 { starting = false; return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) {
            if let at = self.told()["url"] as? String, let there = URL(string: at), there.host == "127.0.0.1" { self.url = there }
            self.answers { here in
                if !here { return self.wait(tries - 1) }
                self.starting = false
                if !self.loaded { self.web.load(URLRequest(url: self.url)) }  // a page from before finds him again by itself
            }
        }
    }

    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool { come(); return false }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    // MARK: filling the screen

    func fill(_ on: Bool) {
        wanted = false
        if on == full { return }
        if on {
            let screen = window.screen ?? NSScreen.main ?? NSScreen.screens[0]
            before = window.frame
            full = true
            window.styleMask = [.borderless, .miniaturizable]
            window.setFrame(screen.frame, display: true)
        } else {
            full = false
            window.styleMask = windowed
            window.title = "Jarvis"
            window.setFrame(before, display: true)
        }
        bars()
        window.makeFirstResponder(web)
        say()
    }

    /// The menu bar and the Dock are out of the way only while he fills the screen, not while he is minimised.
    func bars() { NSApp.presentationOptions = full && !gone ? [.autoHideDock, .autoHideMenuBar] : [] }

    /// Showing or hiding the Dock counts as a change too. A minimised window is left as it is until it is back.
    func applicationDidChangeScreenParameters(_ note: Notification) { fit() }
    func fit() {
        if full, !window.isMiniaturized, let screen = window.screen ?? NSScreen.main { window.setFrame(screen.frame, display: true) }
    }

    @objc func toggle() { fill(!full) }
    @objc func away() { coming += 1; hid = Date().timeIntervalSince1970; tuckAway(coming) }

    /// Out of sight, as a minimised window or a hidden app.
    var gone: Bool { window.isMiniaturized || NSApp.isHidden || !window.isVisible }

    /// Minimise it. macOS now and then ignores that, just after the window filled the screen or while another app has it: so it is asked again,
    /// and at last the whole app is hidden, as Command H does. A click on the icon or a word from Jarvis brings back either.
    func tuckAway(_ asked: Int, _ tries: Int = 3) {
        if asked != coming || gone { return }
        if tries == 0 { return NSApp.hide(nil) }
        window.miniaturize(nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { self.tuckAway(asked, tries - 1) }
    }

    // MARK: Jarvis and the page

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.frameInfo.securityOrigin.host == "127.0.0.1" else { return }
        switch message.body as? String {
        case "full": fill(true)
        case "leave": fill(false)
        case "minimise": away()
        case "here": loaded = true; say()
        default: break
        }
    }

    /// Tell him how the window is.
    func say(_ leaving: Bool = false) {
        guard loaded, !quitting || leaving else { return }  // its window still tells of itself while it quits
        var post = URLRequest(url: url.appendingPathComponent("api/window"))
        post.httpMethod = "POST"
        post.httpBody = try? JSONSerialization.data(withJSONObject: ["app": !leaving, "full": full, "away": gone, "front": NSApp.isActive && window.isKeyWindow && !gone, "at": Date().timeIntervalSince1970])
        let sent = DispatchSemaphore(value: 0)
        post.timeoutInterval = 1
        URLSession.shared.dataTask(with: post) { _, _, _ in sent.signal() }.resume()
        if leaving { _ = sent.wait(timeout: .now() + 1) }
    }

    func applicationWillTerminate(_ note: Notification) { quitting = true; say(true) }
    func windowDidBecomeKey(_ note: Notification) { say() }
    func windowDidResignKey(_ note: Notification) { say() }
    func applicationDidHide(_ note: Notification) { bars(); say() }
    func applicationDidUnhide(_ note: Notification) { bars(); fit(); say() }
    func windowDidMiniaturize(_ note: Notification) { bars(); say() }
    func windowDidDeminiaturize(_ note: Notification) { if wanted == true { fill(true) }; bars(); fit(); say() }

    /// Only his page is shown here. Anything else that a click asks for goes to the user's own browser.
    func webView(_ v: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let to = action.request.url
        if action.targetFrame?.isMainFrame == false || to?.host == "127.0.0.1" || to?.scheme == "about" { return decisionHandler(.allow) }
        if action.navigationType == .linkActivated, let to = to, to.scheme == "https" { NSWorkspace.shared.open(to) }
        decisionHandler(.cancel)
    }

    func webView(_ v: WKWebView, createWebViewWith c: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let to = action.request.url, to.scheme == "https" { NSWorkspace.shared.open(to) }
        return nil
    }

    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { loaded = false; v.load(URLRequest(url: url)) }

    // MARK: the menus, which also make the usual keys work

    func menus() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [(String, Selector?, String, NSEvent.ModifierFlags)]) {
            let top = NSMenuItem(), under = NSMenu(title: title)
            for (name, does, key, with) in items {
                if name.isEmpty { under.addItem(.separator()); continue }
                let item = NSMenuItem(title: name, action: does, keyEquivalent: key)
                item.keyEquivalentModifierMask = with
                under.addItem(item)
            }
            top.submenu = under
            bar.addItem(top)
        }
        menu("Jarvis", [("Hide Jarvis", #selector(NSApplication.hide(_:)), "h", .command), ("", nil, "", []), ("Close Jarvis's window", #selector(NSApplication.terminate(_:)), "q", .command)])
        menu("Edit", [("Undo", Selector(("undo:")), "z", .command), ("Cut", #selector(NSText.cut(_:)), "x", .command), ("Copy", #selector(NSText.copy(_:)), "c", .command),
                      ("Paste", #selector(NSText.paste(_:)), "v", .command), ("Select All", #selector(NSText.selectAll(_:)), "a", .command)])
        menu("Window", [("Full Screen", #selector(toggle), "f", [.command, .control]), ("Minimise", #selector(away), "m", .command), ("Close", #selector(NSWindow.performClose(_:)), "w", .command)])
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
