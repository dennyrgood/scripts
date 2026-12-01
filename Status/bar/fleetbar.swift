// fleetbar - show a local web page in a borderless window that exactly covers
// FleetDev's strip display. FleetDev only.
//
// Usage: fleetbar <page.html> [--snapshot <out.png>] [--no-live]
//
// Unless --no-live is given, it passes ~/.fleetbar/live.json (written by
// live_probe.sh) to the page every 2 s for the early-warning tile inversion.
//
// --snapshot saves what the web view rendered, a few seconds after loading. It
// is the image sent to the display, so it does not show any panel scaling.

import AppKit
import WebKit

// Same model + serial matches as ~/repos/scripts/fleetdev.fix.strip. The strip
// normally reports as "RTK FHD"; after a reboot on 2026-12-01 it came up with a
// blank name and a second identity, at 1920x1080.
let stripIdentities: [(model: UInt32, serial: UInt32)] = [(10811, 16843009), (21009, 1025)]

func log(_ message: String) {
    print("\(ISO8601DateFormatter().string(from: Date())) \(message)")
}

func displayID(_ screen: NSScreen) -> CGDirectDisplayID {
    let key = NSDeviceDescriptionKey("NSScreenNumber")
    return (screen.deviceDescription[key] as? NSNumber)?.uint32Value ?? 0
}

func stripScreen() -> NSScreen? {
    NSScreen.screens.first { screen in
        let id = displayID(screen)
        return stripIdentities.contains {
            CGDisplayModelNumber(id) == $0.model && CGDisplaySerialNumber(id) == $0.serial
        }
    }
}

// Above the menu bar and its status items, which macOS draws on every display.
// This only covers them where the window is: the strip.
let coverLevel = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 1)
// Behind every ordinary window, still above the desktop.
let yieldLevel = NSWindow.Level(rawValue: NSWindow.Level.normal.rawValue - 1)

// Name of an app with a window showing on the given display, if any. Looks at
// ordinary and floating windows; the menu bar, Dock and this app do not count.
// Needs no screen recording or accessibility permission.
func appWithWindow(on display: CGDirectDisplayID) -> String? {
    let area = CGDisplayBounds(display)
    let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
    guard let windows = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]]
    else { return nil }
    for window in windows {
        guard let layer = window[kCGWindowLayer as String] as? Int,
              layer >= 0, layer < Int(CGWindowLevelForKey(.mainMenuWindow)),
              let pid = window[kCGWindowOwnerPID as String] as? Int32, pid != getpid(),
              let alpha = window[kCGWindowAlpha as String] as? Double, alpha > 0.05,
              let dict = window[kCGWindowBounds as String] as? NSDictionary,
              let bounds = CGRect(dictionaryRepresentation: dict)
        else { continue }
        let owner = window[kCGWindowOwnerName as String] as? String ?? "?"
        let overlap = bounds.intersection(area)
        // The size floor skips slivers from windows on a neighbouring display.
        if owner != "Dock", overlap.width >= 50, overlap.height >= 50 { return owner }
    }
    return nil
}

// AppKit otherwise nudges windows to keep them clear of screen furniture.
final class StripWindow: NSWindow {
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect {
        frameRect
    }
}

// Act on the first click even though another app is in front.
final class StripWebView: WKWebView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    private var activity: NSObjectProtocol?
    private let page: URL
    private let snapshot: URL?
    private let live: Bool
    private var window: StripWindow!
    private var web: WKWebView!

    init(page: URL, snapshot: URL?, live: Bool) {
        self.page = page
        self.snapshot = snapshot
        self.live = live
    }

    // Hand the page the live probe's latest result (see live_probe.sh). A missing or
    // old file means the probe has stopped, which the page shows rather than hides.
    private func pushLive() {
        let path = NSHomeDirectory() + "/.fleetbar/live.json"
        var json = "{\"stale\":true}"
        if let attrs = try? FileManager.default.attributesOfItem(atPath: path),
           let modified = attrs[.modificationDate] as? Date,
           Date().timeIntervalSince(modified) < 15,
           let text = try? String(contentsOfFile: path, encoding: .utf8) {
            json = text.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        web.evaluateJavaScript("window.setLive && window.setLive(\(json))", completionHandler: nil)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        window = StripWindow(contentRect: .zero, styleMask: .borderless,
                             backing: .buffered, defer: false)
        window.backgroundColor = .black
        window.level = coverLevel
        window.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]

        // Keep App Nap from slowing the page's refresh timers.
        activity = ProcessInfo.processInfo.beginActivity(
            options: .userInitiatedAllowingIdleSystemSleep, reason: "fleet display")

        web = StripWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self
        window.contentView = web
        load()
        place()

        NotificationCenter.default.addObserver(
            self, selector: #selector(screensChanged),
            name: NSApplication.didChangeScreenParametersNotification, object: nil)
        NSWorkspace.shared.notificationCenter.addObserver(
            self, selector: #selector(screensChanged),
            name: NSWorkspace.didWakeNotification, object: nil)
        Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            self?.yieldToOtherWindows()
        }
        if live {
            Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
                self?.pushLive()
            }
        }
    }

    // Step behind other apps' windows while any are on the strip, so new windows
    // and screenshot editors are not hidden; cover the menu bar again after.
    private func yieldToOtherWindows() {
        guard window.isVisible, let screen = stripScreen() else { return }
        let other = appWithWindow(on: displayID(screen))
        let level = other == nil ? coverLevel : yieldLevel
        guard window.level != level else { return }
        window.level = level
        if let other {
            log("\(other) has a window on the strip; stepping behind")
        } else {
            window.orderFrontRegardless()
            log("strip is clear; back on top")
        }
    }

    private func load() {
        web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
    }

    // Cover the strip, or hide entirely when it is not connected so the window
    // never lands on one of the main monitors.
    private func place() {
        guard let screen = stripScreen() else {
            window.orderOut(nil)
            log("strip display not found; window hidden")
            return
        }
        window.setFrame(screen.frame, display: true)
        window.orderFrontRegardless()
        log("window frame \(window.frame) on screen frame \(screen.frame)")
    }

    @objc private func screensChanged() {
        place()
        // macOS can still be moving windows when the notification arrives.
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { self.place() }
    }

    // The strip only ever shows the local page. Web links open in the browser.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, ["http", "https"].contains(url.scheme) {
            log("opening \(url.absoluteString) in the default browser")
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        log("loaded \(page.path)")
        guard let out = snapshot else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) {
            webView.takeSnapshot(with: nil) { image, error in
                guard let tiff = image?.tiffRepresentation,
                      let png = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:])
                else {
                    log("snapshot failed: \(String(describing: error))")
                    return
                }
                do {
                    try png.write(to: out)
                    log("snapshot saved to \(out.path)")
                } catch {
                    log("snapshot not saved: \(error)")
                }
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        log("load failed: \(error.localizedDescription)")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        log("web content process ended; reloading")
        load()
    }
}

setvbuf(stdout, nil, _IOLBF, 0)

var arguments = Array(CommandLine.arguments.dropFirst())
var snapshot: URL?
if let i = arguments.firstIndex(of: "--snapshot"), i + 1 < arguments.count {
    snapshot = URL(fileURLWithPath: arguments[i + 1])
    arguments.removeSubrange(i...(i + 1))
}
var live = true
if let i = arguments.firstIndex(of: "--no-live") {
    live = false
    arguments.remove(at: i)
}
guard arguments.count == 1, FileManager.default.fileExists(atPath: arguments[0]) else {
    print("usage: fleetbar <page.html> [--snapshot <out.png>] [--no-live]")
    exit(2)
}

let app = NSApplication.shared
let delegate = AppDelegate(page: URL(fileURLWithPath: arguments[0]), snapshot: snapshot, live: live)
app.delegate = delegate
app.setActivationPolicy(.accessory)  // no Dock icon, never steals focus
app.run()
