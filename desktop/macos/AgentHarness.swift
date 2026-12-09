import AppKit
import WebKit

@MainActor
final class WorkspaceApp: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate {
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 1120, height: 760),
        styleMask: [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered,
        defer: false
    )
    private let view = WKWebView(frame: .zero, configuration: {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        return configuration
    }())
    private let notice = NSTextField(wrappingLabelWithString: "Starting your workspace…")
    private var backend: Process?
    private var channel: Pipe?
    private var launchURL: URL?
    private var pendingOutput = Data()
    private var closing = false
    private var workspace: URL?
    private var demo = false
    private var stateDirectory: String?
    private var customInterpreter: String?
#if DEBUG
    private var smokeStarted = false
#endif

    func applicationDidFinishLaunching(_ notification: Notification) {
        appIcon()
        buildMenu()
        window.title = "Agent Harness"
        window.minSize = NSSize(width: 670, height: 480)
        window.delegate = self
        window.center()
        view.navigationDelegate = self
        view.uiDelegate = self
        showNotice("Starting your workspace…")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        do {
            try readArguments()
            try launch()
        } catch {
            showNotice(error.localizedDescription)
        }
    }

    private func readArguments() throws {
        var args = CommandLine.arguments.dropFirst().makeIterator()
        while let argument = args.next() {
            switch argument {
            case "--demo": demo = true
            case "--workspace":
                guard let value = args.next() else { throw LaunchIssue("Choose a workspace folder.") }
                workspace = URL(fileURLWithPath: value, isDirectory: true).standardizedFileURL
            case "--data-dir":
                guard let value = args.next() else { throw LaunchIssue("Provide a local state directory.") }
                stateDirectory = value
            case "--backend-python":
                guard let value = args.next() else { throw LaunchIssue("Provide the development Python path.") }
                customInterpreter = value
            default: throw LaunchIssue("Unsupported desktop argument: \(argument)")
            }
        }
    }

    private func launch() throws {
        let manager = FileManager.default
        let savedWorkspace = UserDefaults.standard.string(forKey: "workspace")
            .map { URL(fileURLWithPath: $0, isDirectory: true) }
        let fallback = manager.homeDirectoryForCurrentUser
            .appendingPathComponent("Agent Harness Workspace", isDirectory: true)
        let target = workspace ?? savedWorkspace ?? fallback
        if workspace == nil && savedWorkspace == nil {
            try manager.createDirectory(at: target, withIntermediateDirectories: true)
        }
        let bundleRuntime = Bundle.main.resourceURL?.appendingPathComponent("runtime", isDirectory: true)
        let python = customInterpreter.map { URL(fileURLWithPath: $0) }
            ?? bundleRuntime?.appendingPathComponent("python/bin/python3")
        guard let python, manager.isExecutableFile(atPath: python.path) else {
            throw LaunchIssue("The local runtime is missing. Reinstall Agent Harness or use the development launcher.")
        }

        let child = Process()
        child.executableURL = python
        child.currentDirectoryURL = target
        child.arguments = ["-I", "-m", "agent_harness.web", "--port", "0", "--workspace", target.path]
        if let stateDirectory { child.arguments?.append(contentsOf: ["--data-dir", stateDirectory]) }
        if demo { child.arguments?.append("--demo") }
        var environment = ProcessInfo.processInfo.environment
        if let bundleRuntime {
            let llama = bundleRuntime.appendingPathComponent("llama").path
            environment["PATH"] = llama + ":" + (environment["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
        }
        child.environment = environment

        let pipe = Pipe()
        child.standardOutput = pipe
        child.standardError = FileHandle.nullDevice
        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.receive(data, from: child) }
        }
        child.terminationHandler = { [weak self] process in
            // AppKit waits in its modal run loop after .terminateLater.
            RunLoop.main.perform(inModes: [.default, .modalPanel]) {
                MainActor.assumeIsolated { self?.stopped(process) }
            }
        }
        backend = child
        channel = pipe
        pendingOutput.removeAll()
        launchURL = nil
        do {
            try child.run()
        } catch {
            pipe.fileHandleForReading.readabilityHandler = nil
            backend = nil
            channel = nil
            throw LaunchIssue("Could not start the local workspace service.")
        }
    }

    private func receive(_ bytes: Data, from child: Process) {
        guard backend === child, launchURL == nil, !closing else { return }
        pendingOutput.append(bytes)
        while let newline = pendingOutput.firstIndex(of: 10) {
            let line = String(decoding: pendingOutput[..<newline], as: UTF8.self)
            pendingOutput.removeSubrange(...newline)
            guard line.hasPrefix("Open "),
                  let url = URL(string: String(line.dropFirst(5))),
                  url.scheme == "http", url.host == "127.0.0.1", url.port != nil,
                  url.path == "/", let token = url.fragment,
                  token.range(of: #"^token=[A-Za-z0-9_-]{32,}$"#, options: .regularExpression) != nil,
                  var desktop = URLComponents(url: url, resolvingAgainstBaseURL: false) else { continue }
            desktop.queryItems = [URLQueryItem(name: "surface", value: "desktop")]
            guard let url = desktop.url else { continue }
            launchURL = url
            window.contentView = view
            view.load(URLRequest(url: url))
            return
        }
        if pendingOutput.count > 16_384 { pendingOutput.removeAll() }
    }

    private func stopped(_ child: Process) {
        guard backend === child else { return }
        channel?.fileHandleForReading.readabilityHandler = nil
        channel = nil
        backend = nil
        if closing {
            NSApp.reply(toApplicationShouldTerminate: true)
        } else {
            launchURL = nil
            showNotice("The workspace service stopped. Choose File → Restart Workspace to try again.")
        }
    }

    private func showNotice(_ message: String) {
        let panel = NSView()
        notice.stringValue = message
        notice.alignment = .center
        notice.textColor = .secondaryLabelColor
        notice.font = .systemFont(ofSize: 15, weight: .medium)
        notice.translatesAutoresizingMaskIntoConstraints = false
        panel.addSubview(notice)
        NSLayoutConstraint.activate([
            notice.centerXAnchor.constraint(equalTo: panel.centerXAnchor),
            notice.centerYAnchor.constraint(equalTo: panel.centerYAnchor),
            notice.widthAnchor.constraint(lessThanOrEqualTo: panel.widthAnchor, multiplier: 0.78),
        ])
        window.contentView = panel
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard let child = backend, child.isRunning else { return .terminateNow }
        closing = true
        child.terminate()
        return .terminateLater
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if url.scheme == "http", url.host == "127.0.0.1", url.port == launchURL?.port {
            decisionHandler(.allow)
        } else {
            decisionHandler(.cancel)
            if action.navigationType == .linkActivated && url.scheme == "https" {
                NSWorkspace.shared.open(url)
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        guard let url = launchURL, backend?.isRunning == true, !closing else { return }
        let code = (error as NSError).code
        if code == NSURLErrorCannotConnectToHost || code == NSURLErrorNetworkConnectionLost {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { [weak self] in
                guard let self, self.launchURL == url, self.backend?.isRunning == true, !self.closing else { return }
                self.view.load(URLRequest(url: url))
            }
        }
    }

#if DEBUG
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard demo, !smokeStarted, let target = ProcessInfo.processInfo.environment["HARNESS_DESKTOP_SMOKE_DIR"],
              let port = launchURL?.port, let pid = backend?.processIdentifier else { return }
        smokeStarted = true
        Task { @MainActor in
            let directory = URL(fileURLWithPath: target, isDirectory: true)
            var result: String
            do {
                try await waitForPage("""
                    document.documentElement.dataset.surface === 'desktop' &&
                    location.hash === '' && !document.querySelector('#send').disabled &&
                    document.querySelector('#mode').textContent.toLowerCase().includes('demo')
                    """)
                _ = try await view.evaluateJavaScript("window.smokePreviousSession = sessionStorage.getItem('harness-session'); true;")
                newConversation()
                try await waitForPage("sessionStorage.getItem('harness-session') !== window.smokePreviousSession && document.activeElement.id === 'prompt'")
                _ = try await view.evaluateJavaScript("""
                    document.querySelector('#prompt').value = 'demo procedure';
                    document.querySelector('#composer').requestSubmit();
                    true;
                    """)
                try await waitForPage("document.body.innerText.includes('Open settings and review the result.')")
                let capture = try await view.takeSnapshot(configuration: nil)
                if let bitmap = capture.tiffRepresentation.flatMap(NSBitmapImageRep.init(data:)),
                   let png = bitmap.representation(using: .png, properties: [:]) {
                    try png.write(to: directory.appendingPathComponent("desktop.png"))
                }
                result = "PASS\n"
            } catch {
                result = "FAIL: \(error.localizedDescription)\n"
            }
            try? (result + "pid=\(pid)\nport=\(port)\n").write(
                to: directory.appendingPathComponent("result.txt"), atomically: true, encoding: .utf8)
            NSApp.terminate(nil)
        }
    }

    private func waitForPage(_ condition: String) async throws {
        for _ in 0..<100 {
            if try await view.evaluateJavaScript(condition) as? Bool == true { return }
            try await Task.sleep(for: .milliseconds(150))
        }
        throw LaunchIssue("Desktop UI did not satisfy a smoke check: \(condition)")
    }
#endif

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.beginSheetModal(for: window) { _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "Continue")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let picker = NSOpenPanel()
        picker.allowsMultipleSelection = parameters.allowsMultipleSelection
        picker.canChooseDirectories = parameters.allowsDirectories
        picker.beginSheetModal(for: window) { completionHandler($0 == .OK ? picker.urls : nil) }
    }

    private func buildMenu() {
        let bar = NSMenu()
        let app = menu("Agent Harness", on: bar)
        app.addItem(withTitle: "About Agent Harness", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: "Quit Agent Harness", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let file = menu("File", on: bar)
        file.addItem(item("New Conversation", #selector(newConversation), "n"))
        file.addItem(item("Use Workspace Folder…", #selector(chooseWorkspace), "o"))
        file.addItem(item("Restart Workspace", #selector(restartWorkspace), ""))
        let edit = menu("Edit", on: bar)
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let windowMenu = menu("Window", on: bar)
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        NSApp.windowsMenu = windowMenu
        NSApp.mainMenu = bar
    }

    private func menu(_ title: String, on bar: NSMenu) -> NSMenu {
        let entry = NSMenuItem()
        let submenu = NSMenu(title: title)
        bar.addItem(entry)
        entry.submenu = submenu
        return submenu
    }

    private func item(_ title: String, _ action: Selector, _ key: String) -> NSMenuItem {
        let result = NSMenuItem(title: title, action: action, keyEquivalent: key)
        result.target = self
        return result
    }

    @objc private func newConversation() {
        view.evaluateJavaScript("document.getElementById('new-session')?.click()")
    }

    @objc private func restartWorkspace() {
        guard backend == nil else { return }
        showNotice("Starting your workspace…")
        do { try launch() } catch { showNotice(error.localizedDescription) }
    }

    @objc private func chooseWorkspace() {
        let picker = NSOpenPanel()
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        picker.message = "The selected folder will be used the next time Agent Harness opens."
        picker.beginSheetModal(for: window) { response in
            if response == .OK, let path = picker.url?.path {
                UserDefaults.standard.set(path, forKey: "workspace")
            }
        }
    }

    private func appIcon() {
        NSApp.applicationIconImage = NSImage(size: NSSize(width: 128, height: 128), flipped: false) { rect in
            NSColor(srgbRed: 0.33, green: 0.23, blue: 0.19, alpha: 1).setFill()
            NSBezierPath(roundedRect: rect.insetBy(dx: 8, dy: 8), xRadius: 25, yRadius: 25).fill()
            let attributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: 37, weight: .semibold),
                .foregroundColor: NSColor(srgbRed: 0.98, green: 0.94, blue: 0.88, alpha: 1),
            ]
            let text = NSAttributedString(string: "AH", attributes: attributes)
            let size = text.size()
            text.draw(at: NSPoint(x: (rect.width - size.width) / 2, y: (rect.height - size.height) / 2))
            return true
        }
    }
}

struct LaunchIssue: LocalizedError {
    let errorDescription: String?
    init(_ description: String) { errorDescription = description }
}

MainActor.assumeIsolated {
    let application = NSApplication.shared
    let workspace = WorkspaceApp()
    application.setActivationPolicy(.regular)
    application.delegate = workspace
    withExtendedLifetime(workspace) { application.run() }
}
