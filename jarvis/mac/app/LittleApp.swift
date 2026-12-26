// The window of an app made from a little tool Jarvis built (jarvis/gadget_apps.py), on a Mac. The same program for all of them: which one it is,
// is in its Info.plist and in the page beside it, app.html (jarvis/app_page.py). It runs without Jarvis.
//
// The tool in that page was written by a model, so it runs in the sealed frame the page has for it. This adds a wall of its own: nothing is
// loaded from anywhere, nothing is opened, and the one thing that is listened to is the page around the tool, with what was typed into it.
import Cocoa
import WebKit

let most = 20_000  // letters, as gadget_page.py has it

final class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    let name = Bundle.main.object(forInfoDictionaryKey: "CFBundleName") as? String ?? "App"
    var window: NSWindow!
    var web: WKWebView!
    var opened = false

    /// What was typed is kept here, outside the app, so that a newer version of it finds it again.
    var kept: URL? {
        guard let folder = Bundle.main.object(forInfoDictionaryKey: "JarvisAppFolder") as? String else { return nil }
        return URL(fileURLWithPath: folder).appendingPathComponent("kept.json")
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        menus()
        let settings = WKWebViewConfiguration()
        settings.websiteDataStore = .nonPersistent()
        settings.userContentController.add(self, name: "keep")
        if let file = kept, let data = try? Data(contentsOf: file), data.count < 8 * most, let text = String(data: data, encoding: .utf8),
           let said = try? JSONSerialization.data(withJSONObject: [text]), let list = String(data: said, encoding: .utf8) {
            settings.userContentController.addUserScript(WKUserScript(source: "window.jarvisKept = \(list)[0];", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 820), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = name
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = NSColor(red: 0.016, green: 0.024, blue: 0.043, alpha: 1)
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 420, height: 320)
        web = WKWebView(frame: .zero, configuration: settings)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.setValue(false, forKey: "drawsBackground")  // no white before the page is there
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("app")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        // Without the wall it doesn't open at all.
        WKContentRuleListStore.default().compileContentRuleList(forIdentifier: "nothing", encodedContentRuleList: "[" + ["^https?:", "^wss?:", "^ftp:", "^file:"].map { #"{"trigger":{"url-filter":"\#($0)"},"action":{"type":"block"}}"# }.joined(separator: ",") + "]") { rules, _ in
            DispatchQueue.main.async {
                guard let rules = rules, let page = Bundle.main.url(forResource: "app", withExtension: "html"), let html = try? String(contentsOf: page, encoding: .utf8) else { return self.cannot() }
                self.web.configuration.userContentController.add(rules)
                self.web.loadHTMLString(html, baseURL: nil)
            }
        }
    }

    func cannot() {
        let say = NSAlert()
        say.messageText = "\(name) can't open"
        say.informativeText = "Part of it is missing. Ask Jarvis to make it an app again."
        say.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool { window.makeKeyAndOrderFront(nil); return false }

    /// Only from the page around the tool, never from the frame the tool is in.
    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let text = message.body as? String, text.utf16.count <= most, let file = kept,
              (try? JSONSerialization.jsonObject(with: Data(text.utf8), options: .fragmentsAllowed)) != nil else { return }
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? Data(text.utf8).write(to: file, options: .atomic)
    }

    /// The page itself, once, and the frame that is written inside it. Nothing else is ever gone to. Its name for WebKit is written out, as with
    /// a signature that only nearly fits it would be left out in silence.
    @objc(webView:decidePolicyForNavigationAction:decisionHandler:)
    func webView(_ v: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let to = action.request.url?.absoluteString ?? ""
        if action.targetFrame?.isMainFrame == true, !opened { opened = true; return decisionHandler(.allow) }
        decisionHandler(action.targetFrame?.isMainFrame == false && (to == "about:srcdoc" || to == "about:blank") ? .allow : .cancel)
    }

    /// That wall was never asked, so it isn't there.
    func webView(_ v: WKWebView, didFinish navigation: WKNavigation!) { if !opened { v.isHidden = true; cannot() } }

    func webView(_ v: WKWebView, createWebViewWith c: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? { nil }

    @available(macOS 12.0, *)
    func webView(_ v: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) { decisionHandler(.deny) }

    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { NSApp.terminate(nil) }

    // Without these the usual keys do nothing.
    func menus() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [(String, Selector, String)]) {
            let top = NSMenuItem(), under = NSMenu(title: title)
            for (name, does, key) in items { under.addItem(NSMenuItem(title: name, action: does, keyEquivalent: key)) }
            top.submenu = under
            bar.addItem(top)
        }
        menu(name, [("Hide \(name)", #selector(NSApplication.hide(_:)), "h"), ("Quit \(name)", #selector(NSApplication.terminate(_:)), "q")])
        menu("Edit", [("Undo", Selector(("undo:")), "z"), ("Cut", #selector(NSText.cut(_:)), "x"), ("Copy", #selector(NSText.copy(_:)), "c"), ("Paste", #selector(NSText.paste(_:)), "v"), ("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("Window", [("Minimise", #selector(NSWindow.performMiniaturize(_:)), "m"), ("Close", #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
