// Jarvis's own window on a Mac. It shows the page Jarvis serves on this Mac (jarvis/hud) and nothing else, fills the screen, and starts him
// in Terminal if he isn't running, so the microphone and the other permissions stay with Terminal. app_icon.py builds it.
//
// It fills the screen without macOS's own full screen, which would move it to a desktop of its own: an app opened from it then
// comes up over it, as it should, and the menu bar and the Dock are only hidden while it is in front.
import Cocoa
import WebKit
import Carbon.HIToolbox
import UserNotifications

// The panel can have the keyboard without making Jarvis the front application.
final class QuickPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
    override func sendEvent(_ event: NSEvent) {
        if event.type == .leftMouseDown { delegateBox()?.drag = event }
        super.sendEvent(event)
    }
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command && event.keyCode == 9,
           let web = contentView as? QuickWeb, web.take(.general) { return true }
        return super.performKeyEquivalent(with: event)
    }
    private func delegateBox() -> QuickBox? { delegate as? QuickBox }
}

final class QuickWeb: WKWebView {
    func paths(_ board: NSPasteboard) -> [String] {
        let urls = board.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        return urls.prefix(16).map { $0.path }
    }

    func take(_ board: NSPasteboard) -> Bool {
        let names = paths(board)
        guard !names.isEmpty else { return false }
        callAsyncJavaScript("attach(paths)", arguments: ["paths": names], in: nil, in: .page, completionHandler: nil)
        return true
    }

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        paths(sender.draggingPasteboard).isEmpty ? [] : .copy
    }
    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation { draggingEntered(sender) }
    override func prepareForDragOperation(_ sender: NSDraggingInfo) -> Bool { !paths(sender.draggingPasteboard).isEmpty }
    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool { take(sender.draggingPasteboard) }
}

final class QuickBox: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate, NSWindowDelegate {
    let panel = QuickPanel(contentRect: NSRect(x: 0, y: 0, width: 580, height: 158),
                           styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    let web: QuickWeb
    let page: URL
    let appKey: String
    var key: EventHotKeyRef?
    var handler: EventHandlerRef?
    var shortcut = "", notice = ""
    var allowed = false, ready = false, pinned = false, down = false, held = false
    var opened = 0, press = 0
    var height: CGFloat = 158
    var drag: NSEvent?

    init(_ url: URL, appKey: String) {
        self.appKey = appKey
        page = url.appendingPathComponent("quick/index.html")
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        if #available(macOS 12.3, *) { config.preferences.tabFocusesLinks = true }
        web = QuickWeb(frame: .zero, configuration: config)
        super.init()
        web.configuration.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "quick")
        panel.title = "Jarvis Quick Ask"
        panel.delegate = self
        panel.hidesOnDeactivate = false
        panel.isFloatingPanel = true
        panel.level = .floating
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.sharingType = .none
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.contentView = web
        web.navigationDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        web.registerForDraggedTypes([.fileURL])
        loadPage()

        var kinds = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                     EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
        InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
            guard let event = event else { return OSStatus(eventNotHandledErr) }
            let pressed = GetEventKind(event) == UInt32(kEventHotKeyPressed)
            DispatchQueue.main.async { delegate.quick?.keyChanged(pressed) }
            return noErr
        }, 2, &kinds, nil, &handler)
    }

    /// Registering one that macOS uses itself, such as Spotlight's, is not refused. It just never comes here.
    func taken(_ code: UInt32, _ mods: UInt32) -> Bool {
        var all: Unmanaged<CFArray>?
        guard CopySymbolicHotKeys(&all) == noErr, let keys = all?.takeRetainedValue() as? [[String: Any]] else { return false }
        return keys.contains {
            $0[kHISymbolicHotKeyEnabled as String] as? Bool == true && ($0[kHISymbolicHotKeyCode as String] as? NSNumber)?.uint32Value == code
                && ($0[kHISymbolicHotKeyModifiers as String] as? NSNumber)?.uint32Value == mods
        }
    }

    func register(_ code: UInt32, _ mods: UInt32) -> Bool {
        if taken(code, mods) { return false }
        let id = EventHotKeyID(signature: 0x4a525653, id: 1)
        return handler != nil && RegisterEventHotKey(code, mods, id, GetApplicationEventTarget(), 0, &key) == noErr
    }

    func dispose() {
        suspend()
        if let old = handler { RemoveEventHandler(old); handler = nil }
        web.configuration.userContentController.removeScriptMessageHandler(forName: "quick", contentWorld: .page)
        web.stopLoading()
    }

    func suspend() {
        allowed = false
        if let old = key { UnregisterEventHotKey(old); key = nil }
        shortcut = ""
        if ready { web.evaluateJavaScript("conceal()") }
        panel.orderOut(nil)
        down = false
    }

    func update(_ scene: [String: Any]) {
        allowed = true
        guard ready else { return }
        let name = scene["key"] as? String ?? "option j"
        if name != shortcut {
            if let old = key { UnregisterEventHotKey(old); key = nil }
            shortcut = name
            if !register((scene["code"] as? NSNumber)?.uint32Value ?? 38, (scene["mods"] as? NSNumber)?.uint32Value ?? 2048) {
                let fallback = register(38, UInt32(controlKey | optionKey))
                notice = "macOS refused " + name + (fallback ? ". Try Control Option J." : ". Open me from the top bar.")
                open()
            }
        }
        let number = scene["open"] as? Int ?? 0
        if number != opened {
            opened = number
            if number > 0 { open(pin: scene["pin"] as? Bool == true, card: scene["card"] as? Int == number) }
        }
    }

    func keyChanged(_ pressed: Bool) {
        guard ready, allowed, down != pressed else { return }
        down = pressed
        if pressed {
            press += 1
            held = false
            let n = press
            open()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                if self.down && self.press == n && self.allowed {
                    self.held = true
                    self.web.evaluateJavaScript("hold()")
                }
            }
        } else if held { web.evaluateJavaScript("up()") }
    }

    func open(pin: Bool = false, card: Bool = false) {
        guard allowed, ready else { return }
        web.callAsyncJavaScript("down(pin,card,notice)", arguments: ["pin":pin, "card":card, "notice":notice],
                                in: nil, in: .page, completionHandler: nil)
        notice = ""
    }

    func place(reset: Bool = false) {
        let area = (NSScreen.screens.first(where: { $0.frame.contains(NSEvent.mouseLocation) }) ?? NSScreen.main ?? NSScreen.screens[0]).visibleFrame
        let w = min(area.width - 24, pinned ? 460 : 580)
        let h = min(area.height * 0.78, pinned ? 470 : height)
        var point = NSPoint(x: area.midX - w / 2, y: area.minY + area.height * 0.14)
        if pinned {
            point = panel.isVisible && !reset ? panel.frame.origin : NSPoint(x: area.maxX - w - 24, y: area.minY + 24)
            if !panel.isVisible, let saved = UserDefaults.standard.string(forKey: "QuickPosition") {
                point = NSPointFromString(saved)
            }
        }
        point.x = min(max(area.minX, point.x), area.maxX - w)
        point.y = min(max(area.minY, point.y), area.maxY - h)
        panel.setFrame(NSRect(origin: point, size: NSSize(width: w, height: h)), display: true)
    }

    func windowDidBecomeKey(_ notification: Notification) {
        web.evaluateJavaScript("keyChanged(true)")
    }

    func windowDidResignKey(_ notification: Notification) {
        web.evaluateJavaScript("keyChanged(false)")
    }

    func windowDidMove(_ notification: Notification) {
        if pinned && panel.isVisible { UserDefaults.standard.set(NSStringFromPoint(panel.frame.origin), forKey: "QuickPosition") }
    }

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage, replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url == page, message.webView === web,
              let data = message.body as? [String: Any], let action = data["do"] as? String else { replyHandler(false, nil); return }
        switch action {
        case "ready":
            ready = true
            if let config = delegate.scene["quick"] as? [String: Any] { update(config) }
            delegate.giveService()
        case "show", "resume":
            guard allowed, action == "show" || panel.isVisible else { replyHandler(false, nil); return }
            place()
            panel.makeKeyAndOrderFront(nil)
            panel.makeFirstResponder(web)
        case "back":
            // Order out first. Never press Command-C from a key panel. Ordering front alone doesn't take the keyboard.
            panel.orderOut(nil)
            DispatchQueue.main.async {
                if self.allowed && data["hide"] as? Bool != true { self.panel.orderFrontRegardless() }
                replyHandler(!self.panel.isKeyWindow, nil)
            }
            return
        case "close":
            panel.orderOut(nil)
            if !delegate.window.isVisible { delegate.giveBack() }  // else they went on in his own window
            delegate.serviceApp = nil
        case "given":
            // Nothing has opened, and macOS may still be bringing Jarvis to the front.
            let app = delegate.serviceApp
            delegate.giveBack()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
                guard app === delegate.serviceApp, !self.panel.isVisible else { return }
                delegate.giveBack()
                delegate.serviceApp = nil
            }
        case "pin":
            pinned = data["on"] as? Bool == true
            place(reset: true)
        case "move":
            if pinned, let event = drag { panel.performDrag(with: event) }
        case "nudge":
            if pinned, let area = panel.screen?.visibleFrame {
                var p = panel.frame.origin
                switch data["direction"] as? String {
                case "ArrowLeft": p.x -= 32
                case "ArrowRight": p.x += 32
                case "ArrowUp": p.y += 32
                case "ArrowDown": p.y -= 32
                default: break
                }
                p.x = min(max(area.minX, p.x), area.maxX - panel.frame.width)
                p.y = min(max(area.minY, p.y), area.maxY - panel.frame.height)
                panel.setFrameOrigin(p)
            }
        case "size":
            height = max(102, CGFloat(data["height"] as? Int ?? 158))
            if !pinned { place() }
        default: replyHandler(false, nil); return
        }
        replyHandler(true, nil)
    }

    func webView(_ v: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url == page && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
    }

    func loadPage() {
        var request = URLRequest(url: page)
        request.setValue(appKey, forHTTPHeaderField: "X-Jarvis-App")
        web.load(request)
    }

    func reload() {
        ready = false
        suspend()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in
            guard let box = self, !box.ready else { return }
            box.loadPage()
        }
    }
    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { reload() }
    func webView(_ v: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { reload() }
}


// The desktop belongs to Finder. This window goes between its picture and its icons, even if the icons are hidden.
final class WallpaperWindow: NSWindow {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
    override func constrainFrameRect(_ frame: NSRect, to screen: NSScreen?) -> NSRect { frame }
}

final class DesktopPage: NSObject, NSWindowDelegate, WKNavigationDelegate {
    let page: URL
    let window: WallpaperWindow
    let web: WKWebView
    var ready = false, failures = 0
    var picture: [String: Any]?
    var sent: NSDictionary?

    init(_ url: URL, frame: NSRect) {
        page = url
        window = WallpaperWindow(contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.mediaTypesRequiringUserActionForPlayback = .all
        web = WKWebView(frame: .zero, configuration: config)
        super.init()
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.ignoresMouseEvents = true
        window.isExcludedFromWindowsMenu = true
        window.canHide = false
        window.hasShadow = false
        window.sharingType = .none
        // One step above kCGDesktopWindowLevel, still below kCGDesktopIconWindowLevel.
        window.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopWindow)) + 1)
        window.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle, .fullScreenNone]
        #if compiler(>=5.9)
        if #available(macOS 14.0, *) {
            window.collectionBehavior.insert(.canJoinAllApplications)  // stay with the desktop in Stage Manager
        }
        #endif
        window.delegate = self
        window.contentView = web
        web.navigationDelegate = self
        web.load(URLRequest(url: page))
    }

    func update(frame: NSRect, showing: [String: Any]?) {
        picture = showing
        if window.frame != frame { window.setFrame(frame, display: false) }
        draw()
    }

    func draw() {
        guard ready else { return }
        if let data = picture, window.occlusionState.contains(.visible), window.isOnActiveSpace {
            if sent?.isEqual(to: data) == true { return }
            sent = data as NSDictionary
            web.callAsyncJavaScript("Wall.desktop(picture)", arguments: ["picture": data], in: nil, in: .page, completionHandler: nil)
        } else if sent != nil {
            sent = nil
            web.evaluateJavaScript("Wall.desktop(null)")
        }
    }

    func windowDidChangeOcclusionState(_ note: Notification) { draw() }

    func dispose() {
        picture = nil
        draw()
        ready = false
        window.delegate = nil
        window.orderOut(nil)
        web.navigationDelegate = nil
        web.stopLoading()
        window.contentView = nil
        window.close()
    }

    // There is no bridge for the wallpaper to order anything, even from another page on the same port.
    func webView(_ v: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url == page && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
    }
    func webView(_ v: WKWebView, didFinish navigation: WKNavigation!) {
        guard v.url == page else { return }
        // An offline or incomplete page must never replace the desktop with a blank window.
        v.evaluateJavaScript("typeof Wall !== 'undefined' && Wall.mac && typeof Wall.desktop === 'function'") { [weak self] ok, _ in
            guard let desk = self else { return }
            guard ok as? Bool == true else { desk.retry(); return }
            desk.ready = true
            desk.window.orderFrontRegardless()
            desk.draw()
        }
    }
    func retry() {
        ready = false
        sent = nil
        window.orderOut(nil)
        failures += 1
        guard failures <= 3 else { return }  // leave the user's picture alone after repeated failures
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            guard let desktop = self, !desktop.ready else { return }
            desktop.web.load(URLRequest(url: desktop.page))
        }
    }
    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { retry() }
    func webView(_ v: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { retry() }
    func webView(_ v: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { retry() }
}

final class Window: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
    override func constrainFrameRect(_ frame: NSRect, to screen: NSScreen?) -> NSRect { frame }  // over the menu bar too
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, NSMenuDelegate, URLSessionDataDelegate {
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
        watchDisplays()
        come()
        follow()
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.setNotificationCategories(notes())
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(activated(_:)), name: NSWorkspace.didActivateApplicationNotification, object: nil)
        lastApp = otherApp()
        NSApp.servicesProvider = self
        NSUpdateDynamicServices()
    }

    // MARK: the right-click menu of other apps, under Services (NSServices in app_icon.py)
    var service: [String: Any]?
    var serviceAt = Date.distantPast
    var serviceApp: NSRunningApplication?  // where it came from, until his box has closed
    var lastApp: NSRunningApplication?     // the last one in front that isn't this

    @objc func askJarvis(_ board: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) { take("ask", board) }
    @objc func readAloud(_ board: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) { take("read", board) }
    @objc func saveForLater(_ board: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) { take("save", board) }

    func take(_ what: String, _ board: NSPasteboard) {
        let urls = board.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        let paths = what == "ask" ? urls.prefix(16).map { $0.path } : []
        let text = String((board.string(forType: .string) ?? "").prefix(200_000))
        guard !paths.isEmpty || !text.isEmpty else { return }
        let concealed = board.types?.contains { $0.rawValue == "org.nspasteboard.ConcealedType" } == true  // how password managers mark what is secret
        serviceApp = otherApp()
        service = ["what": what, "text": text, "paths": paths, "from": concealed ? "" : serviceApp?.localizedName ?? ""]
        serviceAt = Date()
        giveBack()
        giveService()
    }

    /// The app the user was in. macOS has already brought Jarvis to the front by the time a service gets here.
    func otherApp() -> NSRunningApplication? {
        let mine = ProcessInfo.processInfo.processIdentifier
        if let front = NSWorkspace.shared.frontmostApplication, front.processIdentifier != mine { return front }
        if let last = lastApp, !last.isTerminated { return last }
        let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []  // front to back
        for w in windows where (w[kCGWindowLayer as String] as? Int) == 0 {
            if let pid = w[kCGWindowOwnerPID as String] as? Int32, pid != mine { return NSRunningApplication(processIdentifier: pid) }
        }
        return nil
    }

    @objc func activated(_ note: Notification) {
        if let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication, app.processIdentifier != ProcessInfo.processInfo.processIdentifier { lastApp = app }
    }

    /// The box doesn't need Jarvis to be the app in front, so the one the user was in stays there.
    func giveBack() {
        guard NSApp.isActive, let app = serviceApp, !app.isTerminated else { return }
        if #available(macOS 14.0, *) {
            NSApp.yieldActivation(to: app)
            app.activate()
        } else { app.activate(options: [.activateIgnoringOtherApps]) }
    }

    /// Now, or once he has started: the box asks for it again when it is there.
    func giveService() {
        guard let given = service else { return }
        if Date().timeIntervalSince(serviceAt) > 120 { service = nil; return }
        guard let box = quick, box.ready, box.allowed else { return }
        service = nil
        box.web.callAsyncJavaScript("given(what,text,paths,from)", arguments: given, in: nil, in: .page, completionHandler: nil)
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
            if quiet {
                if self.window.isVisible && !self.loaded { self.window.orderOut(nil) }
                self.say()
                return
            }
            if !here { self.start(); return }
            if asked == self.coming {
                self.show()
                if !self.loaded { self.web.load(URLRequest(url: self.url)) }
            }
        }
    }

    func show() {
        NSApp.setActivationPolicy(.regular)
        if NSApp.isHidden { NSApp.unhide(nil) }
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        if wanted == true { fill(true) }
        bars()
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
        if window.isVisible && !loaded {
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
                if (self.told()["at"] as? Double ?? 0) > self.heard { self.come(); return }
                if !self.loaded && self.window.isVisible { self.web.load(URLRequest(url: self.url)) }
            }
        }
    }

    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool { come(); return false }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { !staying }

    // MARK: live wallpaper. Keep these windows separate from the one that can take the keyboard.
    var desktops: [CGDirectDisplayID: DesktopPage] = [:]
    var sleeping = false, switchedOut = false

    var staying: Bool { item != nil || scene["wallpaper"] != nil }

    func watchDisplays() {
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.screensDidSleepNotification, NSWorkspace.screensDidWakeNotification,
                     NSWorkspace.sessionDidResignActiveNotification, NSWorkspace.sessionDidBecomeActiveNotification,
                     NSWorkspace.activeSpaceDidChangeNotification, NSWorkspace.accessibilityDisplayOptionsDidChangeNotification] {
            center.addObserver(self, selector: #selector(displayChanged(_:)), name: name, object: nil)
        }
    }

    @objc func displayChanged(_ note: Notification) {
        switch note.name {
        case NSWorkspace.screensDidSleepNotification: sleeping = true
        case NSWorkspace.screensDidWakeNotification: sleeping = false
        case NSWorkspace.sessionDidResignActiveNotification: switchedOut = true
        case NSWorkspace.sessionDidBecomeActiveNotification: switchedOut = false
        default: break
        }
        wallpaper()
    }

    func wallpaper() {
        let screens = NSScreen.screens
        let data = scene["wallpaper"] as? [String: Any]
        guard connected, !quitting, let picture = data, let which = picture["where"] as? String,
              let visible = picture["visible"] as? [[Int]], let first = screens.first,
              url.scheme == "http", url.host == "127.0.0.1" else {
            for desk in desktops.values { desk.dispose() }
            desktops.removeAll()
            return
        }
        let awake = !sleeping && !switchedOut && !ProcessInfo.processInfo.isLowPowerModeEnabled
        let sharing = screens.contains { screen in
            guard let number = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else { return true }
            return CGDisplayIsInMirrorSet(number.uint32Value) != 0
        }
        var wanted = Set<CGDirectDisplayID>()
        for (i, screen) in screens.enumerated() {
            guard screens.count == 1 || which == "all" || (i == 0) == (which == "main"),
                  let number = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else { continue }
            let id = number.uint32Value, frame = screen.frame
            wanted.insert(id)
            // mac/native.py reports rectangles from the top of the primary screen, in points.
            let top = first.frame.maxY
            let box = [Int(frame.minX), Int(top - frame.maxY), Int(frame.maxX), Int(top - frame.minY)]
            let draw = awake && visible.contains(box) && CGDisplayIsAsleep(id) == 0
            guard let page = URL(string: "?wallpaper=\(i + 1)&mac=1&next=0", relativeTo: url)?.absoluteURL else { continue }
            if let old = desktops[id], old.page != page {
                old.dispose()
                desktops[id] = nil
            }
            if draw && desktops[id] == nil { desktops[id] = DesktopPage(page, frame: frame) }
            var show = picture
            show["still"] = picture["still"] as? Bool == true || NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
            if sharing { show["next"] = nil }
            desktops[id]?.update(frame: frame, showing: draw ? show : nil)
        }
        for id in desktops.keys.filter({ !wanted.contains($0) }) {
            desktops.removeValue(forKey: id)?.dispose()
        }
    }

    // MARK: the top bar. The stream also watches for Jarvis going away.
    var quick: QuickBox?
    var appKey = ""
    var item: NSStatusItem?
    var scene: [String: Any] = [:]
    var animation: Timer?
    var phase: CGFloat = 0
    var connection: URLSessionDataTask?
    lazy var session = URLSession(configuration: .ephemeral, delegate: self, delegateQueue: .main)
    var lines = Data()
    var lost: Date?
    var connected = false
    var answer: Int?
    var noted = Set<String>()  // notifications already taken from him
    var waitingNotes: [[String: Any]] = []
    var askingLeave = false
    var plainNotes = false     // he shows them himself, without buttons
    var lookedAt = Date.distantPast

    func follow() {
        guard connection == nil, !quitting else { return }
        let known = told()
        if let at = known["url"] as? String, let there = URL(string: at), there.host == "127.0.0.1", there.scheme == "http" {
            url = there
            appKey = known["app_key"] as? String ?? ""
        }
        var ask = URLRequest(url: url.appendingPathComponent("api/bar"))
        ask.setValue(appKey, forHTTPHeaderField: "X-Jarvis-App")
        ask.timeoutInterval = 12
        lines.removeAll()
        connection = session.dataTask(with: ask)
        connection?.resume()
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard dataTask === connection, (dataTask.response as? HTTPURLResponse)?.statusCode == 200 else { return }
        lines.append(data)
        while let end = lines.firstIndex(of: 10) {
            let line = lines.prefix(upTo: end)
            lines.removeSubrange(...end)
            if line.isEmpty {  // five-second heartbeat. Only one of several displays may have gone to sleep.
                if scene["wallpaper"] != nil { wallpaper() }
                continue
            }
            guard let next = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
            if !connected { say() }
            connected = true
            lost = nil
            updateBar(next)
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard task === connection, !quitting else { return }
        connected = false
        connection = nil
        if lost == nil { lost = Date() }
        let back = scene["returning"] as? Bool == true
        updateBar(["on": scene["on"] as? Bool ?? true, "returning": back, "state": back ? "Restarting" : "Connecting…"])
        if !starting && !back, let since = lost, Date().timeIntervalSince(since) >= 20 { NSApp.terminate(nil); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.follow() }
    }

    func updateBar(_ next: [String: Any]) {
        scene = next
        putUp(next)
        wallpaper()
        if let config = next["quick"] as? [String: Any] {
            if quick?.page != url.appendingPathComponent("quick/index.html") || quick?.appKey != appKey {
                quick?.dispose()
                quick = QuickBox(url, appKey: appKey)
            }
            quick?.update(config)
            giveService()
        } else { quick?.suspend() }
        animation?.invalidate()
        animation = nil
        if scene["menu"] as? Bool != true {
            item?.menu?.cancelTracking()
            item?.menu?.removeAllItems()
        }
        if scene["on"] as? Bool == false {
            if let old = item { NSStatusBar.system.removeStatusItem(old); item = nil }
            return
        }
        if item == nil {
            let made = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
            made.autosaveName = "Jarvis"
            let menu = NSMenu()
            menu.delegate = self
            menu.autoenablesItems = false
            made.menu = menu
            item = made
        }
        item?.button?.setAccessibilityLabel("Jarvis, " + (scene["state"] as? String ?? ""))
        drawRing()
        if ["work", "voice"].contains(scene["ring"] as? String ?? ""), scene["still"] as? Bool != true, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            animation = Timer.scheduledTimer(withTimeInterval: 0.125, repeats: true) { [weak self] tick in
                guard let me = self, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { tick.invalidate(); return }
                me.phase = (me.phase + 30).truncatingRemainder(dividingBy: 360)
                me.drawRing()
            }
        }
    }

    func drawRing() {
        let ring = scene["ring"] as? String ?? "", angle = phase
        let mic = scene["mic"] as? Bool == true, dot = scene["ask"] as? Bool == true
        let image = NSImage(size: NSSize(width: 20, height: 20), flipped: false) { _ in
            NSColor.black.set()
            let circle = NSBezierPath()
            let r: CGFloat = ring == "voice" ? 6 + 1.5 * sin(angle * .pi / 90) : 6.6
            circle.appendArc(withCenter: NSPoint(x: 10, y: 10), radius: r, startAngle: angle, endAngle: angle + (ring == "work" ? 260 : 360))
            circle.lineWidth = 1.8
            circle.lineCapStyle = .round
            if ring == "listen" { circle.fill() } else { circle.stroke() }
            if mic {
                let slash = NSBezierPath()
                slash.move(to: NSPoint(x: 3, y: 17))
                slash.line(to: NSPoint(x: 17, y: 3))
                slash.lineWidth = 2
                slash.stroke()
            }
            if dot { NSBezierPath(ovalIn: NSRect(x: 15, y: 15, width: 5, height: 5)).fill() }
            return true
        }
        image.isTemplate = true
        item?.button?.image = image
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        func row(_ title: String, _ key: String = "", _ enabled: Bool = true) {
            let button = menu.addItem(withTitle: title, action: #selector(pressed(_:)), keyEquivalent: "")
            button.target = self
            button.representedObject = key
            button.isEnabled = enabled && !key.isEmpty
        }
        row(scene["state"] as? String ?? "Jarvis")
        guard scene["menu"] as? Bool == true else { return }
        menu.addItem(.separator())
        row("Ask Jarvis", "ask")
        row("Talk to him now", "talk", scene["talk"] as? Bool == true)
        menu.addItem(.separator())
        row(scene["next"] as? String ?? "Today")
        row("Needs you (\(scene["needs"] as? Int ?? 0))", "needs")
        let numbers = scene["numbers"] as? [Int] ?? []
        for (number, words) in zip(numbers, scene["answers"] as? [String] ?? []) {
            row(words, "reply")
            menu.items.last?.tag = number
        }
        menu.addItem(.separator())
        let can = scene["can"] as? [String: Bool] ?? [:]
        row(scene["voice"] as? Bool == true ? "Unmute his voice" : "Mute his voice", "voice", can["voice"] == true)
        row(scene["mic"] as? Bool == true ? "Unmute the microphone" : "Mute the microphone", "mic", can["mic"] == true)
        row("Stop what he's doing", "stop")
        menu.addItem(.separator())
        row("Open Jarvis (full screen)", "open")
        row("Settings", "settings")
        row("Close his window but keep him here", "close", window.isVisible)
        row("Shut Jarvis down", "goodbye")
    }

    func post(_ path: String, _ body: [String: Any], then: (() -> Void)? = nil) {
        var request = URLRequest(url: url.appendingPathComponent("api/" + path))
        request.setValue(appKey, forHTTPHeaderField: "X-Jarvis-App")
        request.httpMethod = "POST"
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.timeoutInterval = 5
        URLSession.shared.dataTask(with: request) { data, _, _ in
            guard let data = data, let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any], result["ok"] as? Bool == true else { return }
            DispatchQueue.main.async { then?() }
        }.resume()
    }

    @objc func pressed(_ sender: NSMenuItem) {
        guard scene["menu"] as? Bool == true, let key = sender.representedObject as? String else { return }
        switch key {
        case "talk": post("talk", ["on": true])
        case "mic", "voice": post("mute", ["what": key, "on": scene[key] as? Bool != true])
        case "stop", "goodbye": post("ask", ["text": key])
        case "close": closeWindow()
        case "settings", "needs", "reply":
            post("stage", ["do": "focus", "panel": key.hasPrefix("reply") ? "log" : key]) {
                self.answer = key == "reply" ? sender.tag : nil
                self.openScreen()
            }
        case "ask":
            if let box = quick, box.ready { box.open() }
            else { openScreen() }
        case "open": post("window", ["do": "open", "full": true])
        default: break
        }
    }

    func openScreen() {
        guard scene["menu"] as? Bool == true else { return }
        wanted = true
        show()
        if !loaded { web.load(URLRequest(url: url)) } else { jump() }
    }

    func jump() {
        if let n = answer {
            answer = nil
            web.evaluateJavaScript("jumpToReply(\(n))")
        }
    }

    @objc func closeWindow() {
        if !staying { NSApp.terminate(nil); return }
        coming += 1
        window.orderOut(nil)
        bars()
        NSApp.setActivationPolicy(.accessory)
        loaded = false
        web.loadHTMLString("", baseURL: nil)  // no hidden animation or open HUD connection
        say()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if !staying { return true }
        closeWindow()
        return false
    }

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
    func applicationDidChangeScreenParameters(_ note: Notification) { fit(); wallpaper() }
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
        let origin = message.frameInfo.securityOrigin
        guard message.frameInfo.isMainFrame, origin.host == "127.0.0.1", origin.protocol == "http", origin.port == url.port else { return }
        switch message.body as? String {
        case "full": fill(true)
        case "leave": fill(false)
        case "minimise": away()
        case "here": loaded = true; say(); jump()
        case "close": closeWindow()
        default: break
        }
    }

    /// Tell him how the window is.
    func say(_ leaving: Bool = false) {
        guard !quitting || leaving else { return }  // its window still tells of itself while it quits
        var post = URLRequest(url: url.appendingPathComponent("api/window"))
        post.httpMethod = "POST"
        post.httpBody = try? JSONSerialization.data(withJSONObject: ["app": !leaving, "full": full, "away": gone, "front": NSApp.isActive && window.isKeyWindow && !gone, "at": Date().timeIntervalSince1970])
        let sent = DispatchSemaphore(value: 0)
        post.timeoutInterval = 1
        URLSession.shared.dataTask(with: post) { _, _, _ in sent.signal() }.resume()
        if leaving { _ = sent.wait(timeout: .now() + 1) }
    }

    func applicationWillTerminate(_ note: Notification) { quitting = true; wallpaper(); say(true) }
    func windowDidBecomeKey(_ note: Notification) { say() }
    func windowDidResignKey(_ note: Notification) { say() }
    func applicationDidHide(_ note: Notification) { bars(); say() }
    func applicationDidUnhide(_ note: Notification) { bars(); fit(); say() }
    func windowDidMiniaturize(_ note: Notification) { bars(); say() }
    func windowDidDeminiaturize(_ note: Notification) { if wanted == true { fill(true) }; bars(); fit(); say() }

    /// Only his page is shown here. Anything else that a click asks for goes to the user's own browser.
    func webView(_ v: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let to = action.request.url
        if action.targetFrame?.isMainFrame == false || (to?.host == "127.0.0.1" && to?.scheme == "http" && to?.port == url.port) || to?.scheme == "about" { return decisionHandler(.allow) }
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
        menu("Jarvis", [("Hide Jarvis", #selector(NSApplication.hide(_:)), "h", .command), ("", nil, "", []), ("Close Jarvis's window", #selector(closeWindow), "q", .command)])
        menu("Edit", [("Undo", Selector(("undo:")), "z", .command), ("Cut", #selector(NSText.cut(_:)), "x", .command), ("Copy", #selector(NSText.copy(_:)), "c", .command),
                      ("Paste", #selector(NSText.paste(_:)), "v", .command), ("Select All", #selector(NSText.selectAll(_:)), "a", .command)])
        menu("Window", [("Full Screen", #selector(toggle), "f", [.command, .control]), ("Minimise", #selector(away), "m", .command), ("Close", #selector(closeWindow), "w", .command)])
        NSApp.mainMenu = bar
    }
}

// MARK: his notifications. What is worth one, and what a press comes to, is for mac/banners.py.
extension App: UNUserNotificationCenterDelegate {
    /// The buttons of each kind. None of them works on a locked Mac, and none says yes to anything.
    func notes() -> Set<UNNotificationCategory> {
        func button(_ id: String, _ title: String) -> UNNotificationAction { UNNotificationAction(identifier: id, title: title, options: [.authenticationRequired]) }
        let done = button("done", "Done"), snooze = button("snooze", "Snooze 10 Minutes"), show = button("show", "Show")
        let reply = UNTextInputNotificationAction(identifier: "reply", title: "Reply", options: [.authenticationRequired], textInputButtonTitle: "Send", textInputPlaceholder: "Tell Jarvis")
        let kinds: [(String, [UNNotificationAction])] = [("reminder", [done, snooze, reply]), ("repeat", [done, reply]), ("answer", [show, reply]), ("question", [show]), ("news", [reply])]
        return Set(kinds.map { UNNotificationCategory(identifier: $0.0, actions: $0.1, intentIdentifiers: [], options: []) })
    }

    func putUp(_ next: [String: Any]) {
        let center = UNUserNotificationCenter.current()
        if next["state"] as? String == "Private" { center.removeAllDeliveredNotifications() }
        if let gone = next["gone"] as? [String], !gone.isEmpty { center.removeDeliveredNotifications(withIdentifiers: gone) }
        for note in next["banners"] as? [[String: Any]] ?? [] {
            guard let id = note["id"] as? String, !noted.contains(id) else { continue }
            noted.insert(id)
            waitingNotes.append(note)
        }
        if !waitingNotes.isEmpty && !askingLeave { mayI(first: true) }
        if plainNotes && Date().timeIntervalSince(lookedAt) > 30 {  // he sends none while they come plainly, so look whether the user has allowed them since
            lookedAt = Date()
            UNUserNotificationCenter.current().getNotificationSettings { settings in
                guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }
                DispatchQueue.main.async {
                    self.plainNotes = false
                    self.post("banner", ["do": "may", "is": "yes"])
                }
            }
        }
    }

    /// macOS asks the user the first time there is one to show. After a no, it never asks again.
    func mayI(first: Bool) {
        askingLeave = true
        UNUserNotificationCenter.current().getNotificationSettings { settings in
            let status = settings.authorizationStatus
            DispatchQueue.main.async {
                if status == .notDetermined && first {
                    UserDefaults.standard.set(true, forKey: "NotesAsking")
                    self.post("banner", ["do": "may", "is": "asking"])  // reminders come plainly until the user has answered
                    UNUserNotificationCenter.current().requestAuthorization(options: [.alert]) { _, _ in
                        DispatchQueue.main.async {
                            self.mayI(first: false)
                        }
                    }
                    return
                }
                self.askingLeave = false
                // Closed while the question was up: macOS counts that as a no, though nobody said it.
                let lost = first && status == .denied && UserDefaults.standard.bool(forKey: "NotesAsking")
                UserDefaults.standard.removeObject(forKey: "NotesAsking")
                self.plainNotes = false
                // Only what he still has up: a reminder may have been shown plainly, or put off, while macOS asked.
                let still = Set((self.scene["banners"] as? [[String: Any]] ?? []).compactMap { $0["id"] as? String })
                let notes = self.waitingNotes.filter { still.contains($0["id"] as? String ?? "") }
                for note in self.waitingNotes { if let id = note["id"] as? String, !still.contains(id) { self.noted.remove(id) } }
                self.waitingNotes = []
                if status == .authorized || status == .provisional {
                    UserDefaults.standard.set(true, forKey: "NotesAsked")
                    self.post("banner", ["do": "may", "is": "yes"])
                    notes.forEach { self.show($0) }
                } else {
                    // Refused without the user having been asked: this app may not ask. Then he shows them without buttons.
                    let refused = status == .denied && !lost && (first ? UserDefaults.standard.bool(forKey: "NotesAsked") : true)
                    if refused { UserDefaults.standard.set(true, forKey: "NotesAsked") }
                    self.plainNotes = !refused
                    self.lookedAt = Date()
                    self.post("banner", ["do": "may", "is": lost ? "lost" : refused ? "no" : "never"])
                }
            }
        }
    }

    func show(_ note: [String: Any]) {
        guard let id = note["id"] as? String else { return }
        let content = UNMutableNotificationContent()
        content.title = note["title"] as? String ?? "Jarvis"
        content.body = note["body"] as? String ?? ""
        content.categoryIdentifier = note["kind"] as? String ?? "news"
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: id, content: content, trigger: nil)) { error in
            if error == nil { DispatchQueue.main.async { self.post("banner", ["do": "shown", "id": id]) } }
        }
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification, withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner, .list])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse, withCompletionHandler done: @escaping () -> Void) {
        var body: [String: Any] = ["id": response.notification.request.identifier]
        switch response.actionIdentifier {
        case UNNotificationDefaultActionIdentifier: body["do"] = "show"
        case "done", "snooze", "show", "reply": body["do"] = response.actionIdentifier
        default: done(); return
        }
        if let typed = response as? UNTextInputNotificationResponse { body["text"] = typed.userText }
        DispatchQueue.main.async { self.press(body, tries: 3) }
        done()
    }

    /// Once more after a moment, as he may only just have seen that the Mac is unlocked.
    func press(_ body: [String: Any], tries: Int) {
        var request = URLRequest(url: url.appendingPathComponent("api/banner"))
        request.setValue(appKey, forHTTPHeaderField: "X-Jarvis-App")
        request.httpMethod = "POST"
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.timeoutInterval = 5
        URLSession.shared.dataTask(with: request) { data, answer, _ in
            let result = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            DispatchQueue.main.async {
                guard result?["ok"] as? Bool == true else {
                    if (answer as? HTTPURLResponse)?.statusCode == 409 && tries > 1 {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.press(body, tries: tries - 1) }
                    }
                    return
                }
                guard let row = result?["answer"] as? Int else { return }
                self.answer = row
                if self.scene["menu"] as? Bool == true { self.openScreen() } else { self.post("window", ["do": "open", "full": true]) }
            }
        }.resume()
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
