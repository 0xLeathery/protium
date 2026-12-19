// Protium.app: the window a player uses to set up Steam Play for Protium, check it, repair it
// and take it out again. Everything it does is done by the app's copy of macos/steamplay, run
// with the app's own Python; this file is the window and the few steps only an app can take
// (asking for an administrator's password, asking Steam to quit, refusing to run from a disk
// image or from a translocated copy). It is also the icon in the menu bar: while that is on (it
// is, where Steam is set up, until the player turns it off) the app stays open when its window
// closes, without a Dock icon, and "Protium --menu" (the login item "steamplay menu on"
// installs) starts it that way. What the icon's menu and the
// window show comes from "steamplay app-state".
//
// Built by macos/make-release.sh: swiftc -swift-version 5 -target arm64-apple-macos27.0.
// Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.

import AppKit
import Darwin
import UserNotifications

let steamBundleID = "com.valvesoftware.steam"
let toolsDir = "/usr/local/share/steam/compatibilitytools.d"

/// One explicit request per player action. Never merge imported tests into live verdicts.
struct CompatibilitySummary: Decodable {
    struct Test: Decodable {
        let game_build, protium_version, observed_at, verification: String
    }
    struct Fingerprint: Decodable {
        let engines, graphics, dependencies, requirements: [String]
        let architecture: String
    }
    struct Failure: Decodable {
        let stage, category, confidence: String
    }
    struct Comparison: Decodable {
        let version, stage, previous, classification, confidence: String
    }
    struct Recommendation: Decodable {
        let rule_id, confidence, setting, current, suggested, execution: String
        let matching_failures: Int
    }
    let recommendation: Recommendation?
    let schema_version: Int
    let app_id, source, status, guidance: String
    let lifecycle: [String: String]
    let last_test: Test?
    let fingerprint: Fingerprint?
    let failure: Failure?
    let comparison: Comparison?
    let similar_games, consecutive_failures: Int
    static let stages = ["install", "launch", "gameplay", "exit", "relaunch"]

    static func read(_ data: Data, for app: Int) -> CompatibilitySummary? {
        guard let report = try? JSONDecoder().decode(Self.self, from: data),
              report.app_id == String(app), report.source == "observed", report.schema_version == 1,
              Set(report.lifecycle.keys) == Set(stages) else { return nil }
        return report
    }

    func details(allowAdvice: Bool) -> String {
        guard let test = last_test else { return guidance }
        var lines = ["Last imported test • \(test.observed_at.prefix(10)) UTC • \(test.verification)",
                     "Protium \(test.protium_version) • Game build \(test.game_build)",
                     "Your installed build and settings may differ.", ""]
        for stage in Self.stages {
            lines.append("\(stage.capitalized)    \(lifecycle[stage] ?? "untested")")
        }
        if let fp = fingerprint {
            lines.append("\nRecorded fingerprint • \(fp.architecture)")
            for (title, items) in [("Engine", fp.engines), ("Graphics", fp.graphics),
                                   ("Dependencies", fp.dependencies), ("CPU requirements", fp.requirements)] where !items.isEmpty {
                lines.append("\(title)    \(items.joined(separator: ", "))")
            }
        }
        if let f = failure {
            lines.append("\n\(f.stage.capitalized) failure • \(f.category) • \(f.confidence) confidence")
            if consecutive_failures > 1 { lines.append("Consecutive matching failures    \(consecutive_failures)") }
            if similar_games > 0 { lines.append("Other games with similar symptoms    \(similar_games)") }
        }
        if let c = comparison {
            lines.append("Protium \(c.version) • \(c.stage) \(c.previous) • \(c.confidence) comparison confidence")
        }
        if allowAdvice, let r = recommendation, r.rule_id == "graphics.modern_opengl.v1",
           r.setting == "opengl", r.current == "default", r.suggested == "new",
           r.execution == "recommendation_only", r.confidence == "medium", r.matching_failures >= 2,
           failure?.category == "Graphics", status == "Needs attention" || status == "Possible regression" {
            lines.append("\nSuggested test • Medium confidence")
            lines.append("\(r.matching_failures) consecutive failures reported a newer OpenGL requirement.")
            lines.append("In Games, turn on “Give this game a newer OpenGL” and repeat the failed step.")
            lines.append("To undo, turn that option off again. No settings have changed. This suggestion is unverified.")
        } else {
            lines.append("\n\(guidance)")
        }
        return lines.joined(separator: "\n")
    }
}

/// What "steamplay app-state" says, as far as the window and the menu use it.
struct Game {
    let app: Int
    let name: String
    /// "windows" or "mac": the version Steam starts now; choice is the player's own, or "auto"
    let runsAs: String
    let choice: String
    let macBuild: Bool
    let windowsBuild: Bool
    let envFile: Bool
    let settings: [String: Any]
    let shaders: [String: Any]
    let log: String
    let outcome: String
    let launchDiagnostic: String
    /// when it last ran, "2026-11-29T10:00:00", or "" for a game that never did
    let last: String
    /// what the player last said of it: works, plays-with-problems, menu-only, broken, or ""
    let verdict: String
}

/// A report stays on this Mac until the player chooses what to paste into GitHub.
struct GameReport: Decodable {
    let label: String
    let body: String
    let log: String
    let inode: String
}

/// A Windows folder nothing uses any more, as "steamplay leftovers --json" lists it.
struct Leftover {
    let path: String
    let name: String
    /// "uninstalled": of a game that is no longer installed; "before": the copy a fresh start kept
    let kind: String
    let bytes: Int64
    let last: String

    static func list(json data: Data) -> [Leftover] {
        let found = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] ?? []
        return found.compactMap { f in
            guard let path = f["path"] as? String, let name = f["name"] as? String else { return nil }
            return Leftover(path: path, name: name, kind: f["kind"] as? String ?? "", bytes: (f["bytes"] as? NSNumber)?.int64Value ?? 0,
                            last: f["last"] as? String ?? "")
        }
    }

    /// "Left 4 Dead: 2.3 GB, last used 17 Nov 2026"
    var line: String {
        let size = ByteCountFormatter.string(fromByteCount: bytes, countStyle: .file)
        let parse = DateFormatter()
        parse.dateFormat = "yyyy-MM-dd"
        let show = DateFormatter()
        show.dateStyle = .medium
        let when = parse.date(from: last).map { show.string(from: $0) } ?? last
        return kind == "before" ? "\(name), its folder from before a fresh start: \(size), put aside \(when)"
                                : "\(name): \(size), last used \(when)"
    }
}

/// A view whose contents start at its top, for a list in a scroll view.
final class TopDown: NSView {
    override var isFlipped: Bool { true }
}

struct Shown {
    /// false until steamplay has answered once
    var loaded = false
    var games: [Game] = []
    var running: [(app: Int, name: String, log: String)] = []
    var setUp = false
    var steamRunning = false
    var guardWarning = ""
    var cacheWait = ""
    var hud = false
    var hires = "auto"
    /// the icon in the menu bar: nil while the player never chose
    var menu: Bool? = nil
    /// a newer version of Protium, when the last check found one
    var update: String? = nil

    init() {}

    init(json data: Data) {
        guard let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return }
        loaded = true
        setUp = o["set_up"] as? Bool ?? false
        steamRunning = o["steam_running"] as? Bool ?? false
        cacheWait = o["cache_wait"] as? String ?? ""
        guardWarning = o["guard_warning"] as? String ?? ""
        hud = o["hud"] as? Bool ?? false
        hires = o["hires"] as? String ?? "auto"
        menu = o["menu"] as? Bool
        update = (o["update"] as? [String: Any])?["version"] as? String
        for g in o["games"] as? [[String: Any]] ?? [] {
            guard let app = g["app"] as? Int, let name = g["name"] as? String else { continue }
            games.append(Game(app: app, name: name, runsAs: g["runs_as"] as? String ?? "windows",
                              choice: g["choice"] as? String ?? "auto", macBuild: g["mac_build"] as? Bool ?? false,
                              windowsBuild: g["windows_build"] as? Bool ?? true, envFile: g["env_file"] as? Bool ?? false,
                              settings: g["settings"] as? [String: Any] ?? [:], shaders: g["shaders"] as? [String: Any] ?? [:],
                              log: g["log"] as? String ?? "",
                              outcome: g["outcome"] as? String ?? "",
                              launchDiagnostic: (g["launch_diagnostic"] as? [String: Any])?["message"] as? String ?? "",
                              last: g["last"] as? String ?? "",
                              verdict: g["verdict"] as? String ?? ""))
        }
        for r in o["running"] as? [[String: Any]] ?? [] {
            guard let app = r["app"] as? Int else { continue }
            running.append((app: app, name: r["name"] as? String ?? "App \(app)", log: r["log"] as? String ?? ""))
        }
    }
}

// MARK: the menu of the icon in the menu bar
//
// What the menu holds is worked out here from what steamplay said, as plain values: the app
// makes its NSMenu from them, and "Protium --menu-dump <file>" prints them, which is how
// macos/tests/check-menu.sh reads the menu without anything on the screen.

enum Act {
    case none, log(String), hires, hud, diagnose, update, open, quit
    /// one game's: the overlay and the frame rate display turned on or off, and its page in the window
    case overlay(Int, Bool), gameHud(Int, Bool), settings(Int), shaders(Int)
}

struct Entry {
    var title = ""
    /// .none with no children: a line that only says something
    var act = Act.none
    var checked: Bool? = nil
    var children: [Entry] = []
    var separator = false
}

func menuEntries(_ s: Shown) -> [Entry] {
    var out: [Entry] = []
    if !s.guardWarning.isEmpty {
        out.append(Entry(title: "Check Steam before reopening it", act: .open))
    }
    if !s.cacheWait.isEmpty {
        out.append(Entry(title: "Waiting for Steam to update its game library", act: .open))
    } else if !s.setUp {
        out.append(Entry(title: s.steamRunning ? "Steam is running without Protium" : "Steam isn't set up for Windows games yet"))
        out.append(Entry(title: s.steamRunning ? "Open Protium to repair it" : "Open Protium to set it up", act: .open))
    }
    for game in s.running {
        out.append(Entry(title: "Playing \(game.name)"))
        out.append(Entry(title: "Show its log", act: game.log.isEmpty ? .none : .log(game.log)))
    }
    if s.setUp && s.running.isEmpty {
        out.append(Entry(title: "No game is running"))
    }
    if let version = s.update {
        out.append(Entry(title: "Update to Protium \(version)…", act: .update))
    }
    // the games played last, each with what is changed most often; its page has the rest
    let recent = s.games.filter { !$0.last.isEmpty }.sorted { $0.last > $1.last }.prefix(8)
    if !recent.isEmpty {
        out.append(Entry(separator: true))
        out.append(Entry(title: "Recent games", children: recent.map { game in
            var items: [Entry] = []
            if game.runsAs != "mac" {       // a Mac version runs without Protium: nothing of this is its
                let overlay = (game.settings["overlay"] as? String) != "off"
                let own = game.settings["hud"] as? String
                let frames = own == "on" || (own == nil && s.hud)
                items = [Entry(title: "Steam overlay (Shift+Tab)", act: .overlay(game.app, !overlay), checked: overlay),
                         Entry(title: "Show frame rate", act: .gameHud(game.app, !frames), checked: frames),
                         Entry(title: "Show its log", act: game.log.isEmpty ? .none : .log(game.log)),
                         Entry(separator: true)]
                if let status = game.shaders["reason"] as? String {
                    items.append(Entry(title: "Shaders…", act: .shaders(game.app)))
                    items.append(Entry(title: status))
                }
            }
            return Entry(title: game.name, children: items + [Entry(title: "Settings…", act: .settings(game.app))])
        }))
    }
    out.append(Entry(separator: true))
    out.append(Entry(title: "Use the screen's full resolution in games", act: .hires, checked: s.hires != "off"))
    out.append(Entry(title: "Show frame rate in games", act: .hud, checked: s.hud))
    out.append(Entry(title: "Save a diagnostics file", act: .diagnose))
    out.append(Entry(separator: true))
    out.append(Entry(title: "Open Protium", act: .open))
    out.append(Entry(title: "Quit Protium", act: .quit))
    return out
}

/// The menu as text: a line that only says something in brackets, a tick as [x].
func dump(_ entries: [Entry], indent: String = "") -> String {
    var out = ""
    for e in entries {
        if e.separator {
            out += indent + "---\n"
            continue
        }
        var says = false
        if case .none = e.act, e.children.isEmpty { says = true }
        let mark = e.checked.map { $0 ? "[x] " : "[ ] " } ?? ""
        out += indent + mark + (says ? "(\(e.title))" : e.title) + (e.children.isEmpty ? "" : " >") + "\n"
        out += dump(e.children, indent: indent + "    ")
    }
    return out
}

/// An entry's action, for the menu item that carries it.
final class ActBox: NSObject {
    let act: Act
    init(_ act: Act) { self.act = act }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate, NSTableViewDataSource, NSTableViewDelegate {
    var window: NSWindow!
    /// started for the icon alone ("--menu"): no window until somebody asks for it
    var menuOnly = false
    /// this Protium holds app.lock (see the end of this file): the one that may show the icon
    var mayShowIcon = false
    var statusItem: NSStatusItem?
    /// the window is open: on screen, in the Dock, or hidden with the app
    var windowOpen = false
    let statusMenu = NSMenu()
    /// the menu as it was last filled in, as text: it is only made again when that changes
    var statusMenuText = ""
    var shown = Shown()
    var refreshing = false
    var cacheRetry: Timer?
    var shaderTimer: Timer?
    var shaderBusy = false
    var lastShaderApp: Int?
    var setupHeading: NSTextField?
    let setupTitle = "Play Windows games from your Steam library on this Mac."
    /// not nil: steamplay is to be asked once more after this answer, and these wait for that
    var queued: [() -> Void]? = nil
    var runningWatch: DispatchSourceFileSystemObject?
    /// Attempt the default menu setting just once, even if writing it fails.
    var iconTurnedOn = false
    var menuCheckbox: NSButton!
    // the Games page: the list, and the chosen game's settings beside it
    var tabs: NSTabView!
    var gamesTable: NSTableView!
    var gameDetail: NSStackView!
    var gameEmpty: NSTextField!
    var gameTitle: NSTextField!
    var gameSays: NSTextField!
    var compatibilityButton: NSButton!
    var gameGrid: NSGridView!
    var versionPopup: NSPopUpButton!
    var overlayCheckbox: NSButton!
    var openglCheckbox: NSButton!
    var hudPopup: NSPopUpButton!
    var controllerPopup: NSPopUpButton!
    /// what only a game that runs through Protium has (a Mac version runs without it)
    var protonOnly: [NSView] = []
    var nativeNote: NSTextField!
    var extraText: NSTextView!
    var envFileNote: NSStackView!
    var logButton: NSButton!
    var resetButton: NSButton!
    var verdictPopup: NSPopUpButton!
    // the sheet with what is tried when a game misbehaves
    var troubleSheet: NSWindow?
    var troubleTitle: NSTextField!
    var debugCheckbox: NSButton!
    var fsyncCheckbox: NSButton!
    var fexCheckbox: NSButton!
    var x87Checkbox: NSButton!
    var tsoPopup: NSPopUpButton!
    // the sheet with the folders nothing uses any more
    var leftoverSheet: NSWindow?
    var leftovers: [Leftover] = []
    var leftoverBoxes: [NSButton] = []
    var leftoverTotal: NSTextField!
    var trashButton: NSButton!
    var selectedApp: Int?
    /// the extra settings as last put into their box, so that what is being typed stays
    var extraShown: (app: Int, text: String)?
    var selectedGame: Game? { shown.games.first { $0.app == selectedApp } }
    let output = NSTextView()
    var buttons: [NSButton] = []
    var busy = false
    /// "Protium 0.3.0 is available", Update and Later; hidden until a newer release is found
    let updateRow = NSStackView()
    let updateLabel = NSTextField(labelWithString: "")
    var updateButton: NSButton!
    var updatePage: URL?
    var updateVersion = ""
    var updateHasImage = false
    var tellCheckbox: NSButton!
    var betaCheckbox: NSButton!
    var checkNowButton: NSButton!
    var updateRequest = 0
    var hiresCheckbox: NSButton!
    var hudCheckbox: NSButton!
    var notifyButton: NSButton!
    /// what steamplay printed since the last command started, for the lines the app reads
    var lastOutput = ""
    var steamplayHome: String {
        ProcessInfo.processInfo.environment["STEAMPLAY_HOME"]
            ?? NSHomeDirectory() + "/Library/Application Support/SteamPlay"
    }
    var ownVersion: String {
        let path = contents.appendingPathComponent("Resources/steamplay/VERSION")
        if let text = try? String(contentsOf: path, encoding: .utf8) {
            return text.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
    }

    let contents = Bundle.main.bundleURL.appendingPathComponent("Contents")
    var steamplay: String { contents.appendingPathComponent("Resources/steamplay/steamplay").path }
    var python: String { contents.appendingPathComponent("SharedSupport/python/bin/python3").path }

    func applicationDidFinishLaunching(_ notification: Notification) {
        statusMenu.autoenablesItems = false
        statusMenu.delegate = self
        watchRunningGames()
        refreshState()
        // the login item has to start this app, also after the app was moved or another copy
        // of it turned the icon on: steamplay writes it again when it names another
        if mayShowIcon { askSteamplay(["menu", "refresh"]) { _ in } }
        if menuOnly {
            askSteamplay(["guard", "refresh"]) { _ in self.refreshState() }
        } else {
            showWindow()
        }
    }

    /// The window: made the first time it is asked for, brought to the front after that. The
    /// app has a Dock icon while it is open.
    func showWindow() {
        windowOpen = true
        NSApp.setActivationPolicy(.regular)
        let first = window == nil
        if first { makeWindow() }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        guard first else { return }
        // A manual replacement has no update-pending.json. Check the
        // installed helper in both cases, before reporting setup status.
        let refresh = afterUpdate() ? ["tools", "--refresh"] : ["guard", "refresh"]
        setBusy(true)
        runSteamplay(refresh) { refreshed in
            self.runSteamplay(["status"]) { code in
                self.setBusy(false)
                self.refreshState()
                if refreshed == 0 && code == 0 && self.shown.setUp { self.tabs.selectTabViewItem(at: 0) }
                self.checkForUpdate()
            }
        }
    }

    /// Two pages: Games, the list of games with each one's settings, and Protium, the setup and
    /// what it says. A newer version is offered above both.
    func makeWindow() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 860, height: 560),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Protium"
        window.isReleasedWhenClosed = false     // it is shown again from the menu
        window.delegate = self
        window.center()

        let title = NSTextField(labelWithString: setupTitle)
        setupHeading = title
        title.font = NSFont.systemFont(ofSize: 13, weight: .medium)

        output.isEditable = false
        output.font = NSFont.monospacedSystemFont(ofSize: 11, weight: .regular)
        output.textContainerInset = NSSize(width: 6, height: 6)
        let scroll = NSScrollView()
        scroll.documentView = output
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        output.autoresizingMask = [.width]
        output.isVerticallyResizable = true

        let row = NSStackView()
        row.orientation = .horizontal
        for (label, action) in [("Set up Steam", #selector(setUp)), ("Repair", #selector(setUp)),
                                ("Status", #selector(status)), ("Uninstall", #selector(uninstall)),
                                ("Diagnostics", #selector(diagnose)), ("Clean up…", #selector(cleanUp))] {
            let button = NSButton(title: label, target: self, action: action)
            buttons.append(button)
            row.addArrangedSubview(button)
        }
        buttons[0].keyEquivalent = "\r"

        updateLabel.font = NSFont.systemFont(ofSize: 13, weight: .semibold)
        updateRow.orientation = .horizontal
        updateRow.addArrangedSubview(updateLabel)
        updateButton = NSButton(title: "Update", target: self, action: #selector(update))
        updateRow.addArrangedSubview(updateButton)
        updateRow.addArrangedSubview(NSButton(title: "Later", target: self, action: #selector(updateLater)))
        updateRow.isHidden = true

        // the settings, on a row of their own below the buttons
        let options = NSStackView()
        options.orientation = .horizontal
        hiresCheckbox = NSButton(checkboxWithTitle: "Use the screen's full resolution in games", target: self, action: #selector(hiresChanged))
        hiresCheckbox.state = .on
        hiresCheckbox.toolTip = "On a Retina or 4K screen, games can use every pixel. Turn this off if games run too slowly; you can also pick a lower resolution in a game's own settings."
        options.addArrangedSubview(hiresCheckbox)
        hudCheckbox = NSButton(checkboxWithTitle: "Show frame rate in games", target: self, action: #selector(hudChanged))
        hudCheckbox.toolTip = "Draws macOS's performance display over every game: frames per second and frame times."
        options.addArrangedSubview(hudCheckbox)
        tellCheckbox = NSButton(checkboxWithTitle: "Tell me about new versions", target: self, action: #selector(tellChanged))
        tellCheckbox.state = .on
        options.addArrangedSubview(tellCheckbox)
        notifyButton = NSButton(title: "Allow notifications…", target: self, action: #selector(allowNotifications))
        options.addArrangedSubview(notifyButton)
        showNotificationState()
        let more = NSStackView()
        more.orientation = .horizontal
        menuCheckbox = NSButton(checkboxWithTitle: "Show Protium in the menu bar", target: self, action: #selector(menuChanged))
        menuCheckbox.toolTip = "Keeps a small Protium icon at the top of the screen: it says which game is running and opens a game's log, and Protium stays open for it when this window is closed."
        more.addArrangedSubview(menuCheckbox)
        betaCheckbox = NSButton(checkboxWithTitle: "Include beta updates", target: self, action: #selector(betaChanged))
        betaCheckbox.toolTip = "Offer signed test builds as well as stable releases. Turning this off keeps your installed version until a newer stable release arrives."
        more.addArrangedSubview(betaCheckbox)
        checkNowButton = NSButton(title: "Check Now", target: self, action: #selector(checkNow))
        more.addArrangedSubview(checkNowButton)
        showSettings()

        let stack = NSStackView(views: [title, scroll, row, options, more])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 10
        stack.edgeInsets = NSEdgeInsets(top: 14, left: 14, bottom: 14, right: 14)
        stack.translatesAutoresizingMaskIntoConstraints = false
        let setupPage = NSView()
        setupPage.addSubview(stack)

        tabs = NSTabView()
        for (name, page) in [("Games", makeGamesPage()), ("Protium", setupPage)] {
            let item = NSTabViewItem(identifier: name)
            item.label = name
            item.view = page
            tabs.addTabViewItem(item)
        }
        // the setup's page until it is known that all is well (see showWindow)
        tabs.selectTabViewItem(at: shown.loaded && shown.setUp ? 0 : 1)
        tabs.setContentHuggingPriority(.defaultLow, for: .vertical)

        let all = NSStackView(views: [updateRow, tabs])
        all.orientation = .vertical
        all.alignment = .leading
        all.spacing = 8
        all.edgeInsets = NSEdgeInsets(top: 10, left: 10, bottom: 10, right: 10)
        all.translatesAutoresizingMaskIntoConstraints = false
        window.contentView = NSView()
        window.contentView!.addSubview(all)
        NSLayoutConstraint.activate([
            all.leadingAnchor.constraint(equalTo: window.contentView!.leadingAnchor),
            all.trailingAnchor.constraint(equalTo: window.contentView!.trailingAnchor),
            all.topAnchor.constraint(equalTo: window.contentView!.topAnchor),
            all.bottomAnchor.constraint(equalTo: window.contentView!.bottomAnchor),
            tabs.widthAnchor.constraint(equalTo: all.widthAnchor, constant: -20),
            stack.leadingAnchor.constraint(equalTo: setupPage.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: setupPage.trailingAnchor),
            stack.topAnchor.constraint(equalTo: setupPage.topAnchor),
            stack.bottomAnchor.constraint(equalTo: setupPage.bottomAnchor),
            scroll.widthAnchor.constraint(equalTo: stack.widthAnchor, constant: -28),
        ])
        window.contentMinSize = NSSize(width: 780, height: 500)
        window.title = "Protium \(ownVersion)"
        showGames()
    }

    // MARK: the Games page

    func label(_ text: String, size: CGFloat = 13, weight: NSFont.Weight = .regular, color: NSColor = .labelColor, wraps: Bool = false) -> NSTextField {
        let l = wraps ? NSTextField(wrappingLabelWithString: text) : NSTextField(labelWithString: text)
        l.font = NSFont.systemFont(ofSize: size, weight: weight)
        l.textColor = color
        if wraps { l.isSelectable = false } else { l.lineBreakMode = .byTruncatingTail }
        l.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return l
    }

    func popup(_ titles: [String], _ action: Selector) -> NSPopUpButton {
        let p = NSPopUpButton(frame: .zero, pullsDown: false)
        p.addItems(withTitles: titles)
        p.autoenablesItems = false
        p.target = self
        p.action = action
        return p
    }

    func makeGamesPage() -> NSView {
        gamesTable = NSTableView()
        let column = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("game"))
        column.resizingMask = .autoresizingMask
        gamesTable.addTableColumn(column)
        gamesTable.headerView = nil
        gamesTable.rowHeight = 40
        gamesTable.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        gamesTable.dataSource = self
        gamesTable.delegate = self
        let list = NSScrollView()
        list.documentView = gamesTable
        list.hasVerticalScroller = true
        list.borderType = .bezelBorder
        list.translatesAutoresizingMaskIntoConstraints = false

        gameTitle = label("", size: 17, weight: .semibold)
        gameSays = label("", size: 12, color: .secondaryLabelColor, wraps: true)
        versionPopup = popup(["Let Protium choose", "Its Windows version", "Its Mac version"], #selector(versionChanged))
        overlayCheckbox = NSButton(checkboxWithTitle: "Open Steam's overlay in this game with Shift+Tab", target: self, action: #selector(overlayChanged))
        overlayCheckbox.toolTip = "Friends and chat, guides, the web browser and the game's Steam pages, over the game. On for every game unless you turn it off here; turn it off if a game misbehaves with it."
        openglCheckbox = NSButton(checkboxWithTitle: "Give this game a newer OpenGL (up to 4.6)", target: self, action: #selector(openglChanged))
        openglCheckbox.toolTip = "The Mac's own OpenGL stops at version 2.1 for most Windows games, and a game that needs a newer one doesn't start or shows nothing. With this on Protium gives the game an OpenGL of its own, up to 4.6. It is new and has been played in one game; turn it off if a game misbehaves with it. A game that doesn't draw with OpenGL takes no notice."
        hudPopup = popup(["As in every game", "On", "Off"], #selector(hudChoiceChanged))
        controllerPopup = popup(["With an Xbox controller's layout, which most games expect", "A PlayStation controller as itself", "As macOS reports it"],
                                #selector(controllerChanged))
        controllerPopup.toolTip = "Most games only know an Xbox controller, so Protium shows them every controller as one. Choose the second for a game that knows PlayStation controllers and should show their buttons."
        verdictPopup = popup(["I haven't said", "It works", "It plays, with problems", "Only its menu works", "It doesn't work"], #selector(verdictChanged))
        verdictPopup.toolTip = "What you say here is what Protium goes by for this game from then on, before anything it works out itself."
        compatibilityButton = NSButton(title: "Compatibility…", target: self, action: #selector(showCompatibility))
        compatibilityButton.toolTip = "Review this game's last imported test and suggested checks. No settings change."
        let shaders = NSButton(title: "Shaders…", target: self, action: #selector(showShaders))
        shaders.toolTip = "Set global and per-game preferences or prepare shaders just for this game."
        let results = NSStackView(views: [verdictPopup, compatibilityButton, shaders])
        results.orientation = .horizontal
        gameGrid = NSGridView(views: [[label("Steam runs"), versionPopup],
                                      [label("Steam overlay"), overlayCheckbox],
                                      [label("Frame rate"), hudPopup],
                                      [label("OpenGL"), openglCheckbox],
                                      [label("Controllers come"), controllerPopup],
                                      [label("How it runs"), results]])
        gameGrid.column(at: 0).xPlacement = .trailing
        gameGrid.rowAlignment = .firstBaseline
        gameGrid.rowSpacing = 10
        gameGrid.columnSpacing = 10
        nativeNote = label("Its own Mac version runs without Protium, so there is nothing more to set for it here.", size: 12,
                           color: .secondaryLabelColor, wraps: true)

        let extraTitle = label("Extra settings", weight: .medium)
        let extraHint = label("For a setting somebody asked you to try: one NAME=value on a line.", size: 12, color: .secondaryLabelColor, wraps: true)
        extraText = NSTextView()
        extraText.font = NSFont.monospacedSystemFont(ofSize: 11, weight: .regular)
        extraText.isRichText = false
        // what is typed has to stay as typed: no curly quotes, no dashes made of two hyphens
        extraText.isAutomaticQuoteSubstitutionEnabled = false
        extraText.isAutomaticDashSubstitutionEnabled = false
        extraText.isAutomaticTextReplacementEnabled = false
        extraText.isAutomaticSpellingCorrectionEnabled = false
        extraText.textContainerInset = NSSize(width: 4, height: 4)
        extraText.autoresizingMask = [.width]
        extraText.isVerticallyResizable = true
        let extraScroll = NSScrollView()
        extraScroll.documentView = extraText
        extraScroll.hasVerticalScroller = true
        extraScroll.borderType = .bezelBorder
        extraScroll.translatesAutoresizingMaskIntoConstraints = false
        let extraSave = NSButton(title: "Save extra settings", target: self, action: #selector(saveExtra))

        envFileNote = NSStackView(views: [
            label("This game also has a settings file written by hand. It is read after these, and wins.", size: 12, color: .secondaryLabelColor, wraps: true),
            NSButton(title: "Show the file", target: self, action: #selector(showEnvFile))])
        envFileNote.orientation = .horizontal

        logButton = NSButton(title: "Show its log", target: self, action: #selector(showGameLog))
        logButton.toolTip = "What Protium and the game wrote the last time it ran: the file to attach when you report a problem."
        resetButton = NSButton(title: "Back to Protium's settings", target: self, action: #selector(resetGame))
        let report = NSButton(title: "Report a problem…", target: self, action: #selector(reportProblem))
        report.toolTip = "Choose a run and review a draft on this Mac. You can copy it and open a blank GitHub issue. No files are attached."
        let trouble = NSButton(title: "Troubleshooting…", target: self, action: #selector(showTrouble))
        let buttons = NSStackView(views: [logButton, report, trouble])
        buttons.orientation = .horizontal

        let saves = NSStackView(views: [extraSave, resetButton])
        saves.orientation = .horizontal
        protonOnly = [extraTitle, extraHint, extraScroll, saves, envFileNote, buttons]
        gameDetail = NSStackView(views: [gameTitle, gameSays, gameGrid, nativeNote, extraTitle, extraHint, extraScroll, saves, envFileNote, buttons])
        gameDetail.orientation = .vertical
        gameDetail.alignment = .leading
        gameDetail.spacing = 10
        gameDetail.setCustomSpacing(16, after: gameSays)
        gameDetail.setCustomSpacing(18, after: gameGrid)
        gameDetail.setCustomSpacing(4, after: extraTitle)
        gameDetail.setCustomSpacing(16, after: saves)
        gameDetail.translatesAutoresizingMaskIntoConstraints = false
        gameEmpty = label("", color: .secondaryLabelColor, wraps: true)
        gameEmpty.translatesAutoresizingMaskIntoConstraints = false

        let page = NSView()
        for view in [list, gameDetail!, gameEmpty!] as [NSView] { page.addSubview(view) }
        NSLayoutConstraint.activate([
            list.leadingAnchor.constraint(equalTo: page.leadingAnchor, constant: 12),
            list.topAnchor.constraint(equalTo: page.topAnchor, constant: 12),
            list.bottomAnchor.constraint(equalTo: page.bottomAnchor, constant: -12),
            list.widthAnchor.constraint(equalToConstant: 250),
            gameDetail.leadingAnchor.constraint(equalTo: list.trailingAnchor, constant: 18),
            gameDetail.trailingAnchor.constraint(equalTo: page.trailingAnchor, constant: -14),
            gameDetail.topAnchor.constraint(equalTo: page.topAnchor, constant: 14),
            gameDetail.bottomAnchor.constraint(lessThanOrEqualTo: page.bottomAnchor, constant: -12),
            gameEmpty.leadingAnchor.constraint(equalTo: list.trailingAnchor, constant: 18),
            gameEmpty.trailingAnchor.constraint(equalTo: page.trailingAnchor, constant: -14),
            gameEmpty.topAnchor.constraint(equalTo: page.topAnchor, constant: 18),
            gameSays.widthAnchor.constraint(equalTo: gameDetail.widthAnchor),
            extraScroll.widthAnchor.constraint(equalTo: gameDetail.widthAnchor),
            extraScroll.heightAnchor.constraint(equalToConstant: 74),
            envFileNote.widthAnchor.constraint(lessThanOrEqualTo: gameDetail.widthAnchor),
        ])
        return page
    }

    func numberOfRows(in tableView: NSTableView) -> Int { shown.games.count }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let game = shown.games[row]
        let playing = shown.running.contains { $0.app == game.app }
        let lines = NSStackView(views: [label(game.name, weight: .medium),
                                        label(playing ? "Playing now" : game.runsAs == "mac" ? "Mac version" : "Windows version",
                                              size: 11, color: .secondaryLabelColor)])
        lines.orientation = .vertical
        lines.alignment = .leading
        lines.spacing = 1
        lines.translatesAutoresizingMaskIntoConstraints = false
        let cell = NSTableCellView()
        cell.addSubview(lines)
        NSLayoutConstraint.activate([
            lines.leadingAnchor.constraint(equalTo: cell.leadingAnchor, constant: 4),
            lines.trailingAnchor.constraint(lessThanOrEqualTo: cell.trailingAnchor, constant: -4),
            lines.centerYAnchor.constraint(equalTo: cell.centerYAnchor),
        ])
        return cell
    }

    func tableViewSelectionDidChange(_ notification: Notification) {
        let row = gamesTable.selectedRow
        selectedApp = row >= 0 && row < shown.games.count ? shown.games[row].app : nil
        showGame()
    }

    /// The list as steamplay has it now, with the game that was chosen still chosen.
    func showGames() {
        guard gamesTable != nil else { return }
        let keep = selectedApp
        gamesTable.reloadData()
        let row = shown.games.firstIndex { $0.app == keep } ?? (shown.games.isEmpty ? -1 : 0)
        selectedApp = row >= 0 ? shown.games[row].app : nil
        if row >= 0 { gamesTable.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false) }
        showGame()
    }

    /// The chosen game's settings, as steamplay has them.
    func showGame() {
        guard gameDetail != nil else { return }
        guard let game = selectedGame else {
            gameDetail.isHidden = true
            gameEmpty.isHidden = false
            if !shown.cacheWait.isEmpty {
                gameEmpty.stringValue = shown.cacheWait
                return
            }
            gameEmpty.stringValue = !shown.loaded ? "" : shown.setUp
                ? "No Windows games are installed yet. Install one in Steam and it shows up here."
                : "Steam isn't set up for Windows games yet. Press Set up Steam on the Protium page."
            return
        }
        gameDetail.isHidden = false
        gameEmpty.isHidden = true
        let native = game.runsAs == "mac"
        gameTitle.stringValue = game.name
        var says = native ? "Steam runs its own Mac version, without Protium." : "Steam runs its Windows version, through Protium."
        if shown.running.contains(where: { $0.app == game.app }) {
            says += " It is running now: a change counts from its next start."
        } else if !native && !game.launchDiagnostic.isEmpty {
            says += " " + game.launchDiagnostic
        } else if !game.outcome.isEmpty {
            says += " So far: \(game.outcome)."
        }
        if game.choice == "unconfirmed" {
            says = "The last build change couldn’t be confirmed. Choose a version again before starting Steam."
        } else if !shown.guardWarning.isEmpty {
            says = shown.guardWarning
        }
        gameSays.stringValue = says
        versionPopup.selectItem(at: ["proton": 1, "native": 2, "unconfirmed": native ? 2 : 1][game.choice] ?? 0)
        versionPopup.item(at: 1)?.isEnabled = game.windowsBuild
        versionPopup.item(at: 2)?.isEnabled = game.macBuild
        overlayCheckbox.state = (game.settings["overlay"] as? String) == "off" ? .off : .on
        hudPopup.selectItem(at: ["on": 1, "off": 2][game.settings["hud"] as? String ?? ""] ?? 0)
        openglCheckbox.state = game.settings["opengl"] == nil ? .off : .on
        controllerPopup.selectItem(at: ["playstation": 1, "plain": 2][game.settings["controller"] as? String ?? ""] ?? 0)
        for row in 1..<gameGrid.numberOfRows { gameGrid.row(at: row).isHidden = native }
        protonOnly.forEach { $0.isHidden = native }
        nativeNote.isHidden = !native
        if !native { envFileNote.isHidden = !game.envFile }
        let extra = (game.settings["extra"] as? [String] ?? []).joined(separator: "\n")
        if extraShown?.app != game.app || extraShown?.text != extra {
            extraText.string = extra
            extraShown = (game.app, extra)
        }
        logButton.isEnabled = !game.log.isEmpty
        resetButton.isEnabled = !game.settings.isEmpty
        verdictPopup.selectItem(at: ["works": 1, "plays-with-problems": 2, "menu-only": 3, "broken": 4][game.verdict] ?? 0)
        verdictPopup.item(at: 0)?.isEnabled = game.verdict.isEmpty      // what was said cannot be unsaid, only said anew
        fillTrouble()
    }

    // MARK: when a game misbehaves

    func makeTroubleSheet() -> NSWindow {
        let sheet = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 560, height: 320), styleMask: [.titled], backing: .buffered, defer: false)
        sheet.isReleasedWhenClosed = false
        troubleTitle = label("", size: 15, weight: .semibold)
        let hint = label("Things to try when a game doesn't start, hangs, crashes or runs very slowly. Each counts from the game's next start. Turn off again what didn't help.",
                         size: 12, color: .secondaryLabelColor, wraps: true)
        debugCheckbox = NSButton(checkboxWithTitle: "Write a detailed log at its next start", target: self, action: #selector(troubleChanged))
        debugCheckbox.toolTip = "For one start. The log then also says which errors the game ran into and which programs it started. Attach it to a report."
        fsyncCheckbox = NSButton(checkboxWithTitle: "Have its threads wait for each other the older, slower way", target: self, action: #selector(troubleChanged))
        fsyncCheckbox.toolTip = "Protium lets a game's threads wait for each other without asking Wine's server each time, as Proton does on Linux. With this on they ask it: slower, and worth a try when a game hangs or freezes."
        fexCheckbox = NSButton(checkboxWithTitle: "Translate its code afresh at every start", target: self, action: #selector(troubleChanged))
        fexCheckbox.toolTip = "Protium keeps a game's translated code from one start to the next, which shortens its starts and loads. With this on it doesn't: worth a try when a game that worked crashes after an update of the game or of Protium."
        x87Checkbox = NSButton(checkboxWithTitle: "Do its older kind of maths the quicker, less exact way", target: self, action: #selector(troubleChanged))
        x87Checkbox.toolTip = "Some older games do their sums in a way only Intel processors have, and Protium then works each one out step by step. With this on it uses the Mac's own, slightly less exact sums: worth a try when an older game loads or runs very slowly. Turn it off again if the game then looks or behaves wrongly."
        tsoPopup = popup(["Never (Protium's choice)", "In every call out of its code", "In system calls only", "In Wine's own calls only"], #selector(troubleChanged))
        tsoPopup.toolTip = "A game's code expects the memory ordering of an Intel processor. Protium keeps it on even while a thread is in the Mac's own code, which saves time at every call out of the game's code but makes some of the Mac's code a little slower. Change it when you are asked to, or to see whether a game runs smoother."
        let order = NSStackView(views: [label("Give up Intel's memory ordering"), tsoPopup])
        order.orientation = .horizontal
        let again = NSButton(title: "Install its Windows components again", target: self, action: #selector(reinstallComponents))
        again.toolTip = "The Microsoft runtimes and whatever else the game installs for itself, at its next start, which then takes longer."
        let fresh = NSButton(title: "Start fresh…", target: self, action: #selector(startFresh))
        fresh.toolTip = "Gives the game a new Windows folder, as if it had never been started. The old one is kept."
        let steps = NSStackView(views: [again, fresh])
        steps.orientation = .horizontal
        let done = NSButton(title: "Done", target: self, action: #selector(closeTrouble))
        done.keyEquivalent = "\r"
        let gap = NSView()
        gap.setContentHuggingPriority(NSLayoutConstraint.Priority(1), for: .horizontal)
        let closing = NSStackView(views: [gap, done])
        closing.orientation = .horizontal
        let all = NSStackView(views: [troubleTitle, hint, debugCheckbox, fsyncCheckbox, fexCheckbox, x87Checkbox, order, steps, closing])
        all.orientation = .vertical
        all.alignment = .leading
        all.spacing = 10
        all.setCustomSpacing(16, after: hint)
        all.setCustomSpacing(18, after: order)
        all.setCustomSpacing(18, after: steps)
        all.edgeInsets = NSEdgeInsets(top: 18, left: 20, bottom: 18, right: 20)
        all.translatesAutoresizingMaskIntoConstraints = false
        sheet.contentView = NSView()
        sheet.contentView!.addSubview(all)
        NSLayoutConstraint.activate([
            all.leadingAnchor.constraint(equalTo: sheet.contentView!.leadingAnchor),
            all.trailingAnchor.constraint(equalTo: sheet.contentView!.trailingAnchor),
            all.topAnchor.constraint(equalTo: sheet.contentView!.topAnchor),
            all.bottomAnchor.constraint(equalTo: sheet.contentView!.bottomAnchor),
            all.widthAnchor.constraint(equalToConstant: 560),
            hint.widthAnchor.constraint(equalToConstant: 520),
            closing.widthAnchor.constraint(equalToConstant: 520),
        ])
        sheet.setContentSize(all.fittingSize)
        return sheet
    }

    /// The sheet's switches, for the chosen game, when there is a sheet.
    func fillTrouble() {
        guard troubleSheet != nil, let game = selectedGame else { return }
        troubleTitle.stringValue = "Troubleshooting \(game.name)"
        debugCheckbox.state = game.settings["debuglog"] == nil ? .off : .on
        fsyncCheckbox.state = game.settings["fsync"] == nil ? .off : .on
        fexCheckbox.state = game.settings["fexcache"] == nil ? .off : .on
        x87Checkbox.state = game.settings["x87"] == nil ? .off : .on
        tsoPopup.selectItem(at: ["all": 1, "syscall": 2, "unix": 3][game.settings["tso"] as? String ?? ""] ?? 0)
    }

    @objc func showCompatibility() {
        guard let game = selectedGame, game.runsAs != "mac", compatibilityButton.isEnabled else { return }
        compatibilityButton.isEnabled = false
        compatibilityButton.title = "Checking…"
        runQuiet(["compatibility", "summary", String(game.app), "--json"]) { status, text in
            self.compatibilityButton.isEnabled = true
            self.compatibilityButton.title = "Compatibility…"
            guard self.window.isVisible, let selected = self.selectedGame, selected.app == game.app,
                  selected.runsAs == "windows", self.tabs.selectedTabViewItem === self.tabs.tabViewItem(at: 0) else { return }
            guard status == 0, let report = CompatibilitySummary.read(Data(text.utf8), for: game.app) else {
                _ = self.alert("Compatibility unavailable", "The local evidence could not be checked. You can still use the game as usual.")
                return
            }
            let eligible = selected.settings.isEmpty && !selected.envFile && selected.windowsBuild
                && selected.choice != "unconfirmed" && self.shown.guardWarning.isEmpty
                && self.extraText.string.isEmpty && self.openglCheckbox.state == .off
                && !self.shown.running.contains(where: { $0.app == selected.app })
            _ = self.alert("\(game.name) — \(report.status)", report.details(allowAdvice: eligible))
        }
    }

    @objc func showTrouble() {
        guard selectedGame != nil else { return }
        if troubleSheet == nil { troubleSheet = makeTroubleSheet() }
        fillTrouble()
        window.beginSheet(troubleSheet!)
    }

    @objc func closeTrouble() {
        if let sheet = troubleSheet { window.endSheet(sheet) }
    }

    /// One switch of the sheet was changed: each is written as it stands, which costs nothing
    /// for those that did not change.
    @objc func troubleChanged(_ sender: NSControl) {
        if sender === debugCheckbox { setGame(["set", "debuglog", debugCheckbox.state == .on ? "once" : "default"]) }
        if sender === fsyncCheckbox { setGame(["set", "fsync", fsyncCheckbox.state == .on ? "off" : "default"]) }
        if sender === fexCheckbox { setGame(["set", "fexcache", fexCheckbox.state == .on ? "off" : "default"]) }
        if sender === x87Checkbox { setGame(["set", "x87", x87Checkbox.state == .on ? "fast" : "default"]) }
        if sender === tsoPopup { setGame(["set", "tso", ["default", "all", "syscall", "unix"][tsoPopup.indexOfSelectedItem]]) }
    }

    /// Runs "steamplay game <the chosen game> <step>" and shows what it says, done or refused.
    func gameStep(_ step: String, done title: String) {
        guard let game = selectedGame else { return }
        runQuiet(["game", String(game.app), step]) { status, text in
            _ = self.alert(status == 0 ? title : "That wasn't done", text)
            self.refreshState()
        }
    }

    @objc func reinstallComponents() { gameStep("components", done: "At the game's next start") }

    @objc func startFresh() {
        guard let game = selectedGame else { return }
        if alert("Give \(game.name) a new Windows folder?",
                 "The game then starts as if for the first time: its Windows settings, and what it installed for itself, are set up again. The old folder is kept, so saves that are only on this Mac are not lost. Clean up, on the Protium page, removes it when you no longer want it.",
                 buttons: ["Start fresh", "Cancel"]) != .alertFirstButtonReturn { return }
        gameStep("fresh", done: "A fresh start")
    }

    @objc func verdictChanged() {
        guard let game = selectedGame, verdictPopup.indexOfSelectedItem > 0 else { return showGame() }
        let verdict = ["works", "plays-with-problems", "menu-only", "broken"][verdictPopup.indexOfSelectedItem - 1]
        runQuiet(["result", String(game.app), verdict]) { status, text in
            if status != 0 { _ = self.alert("That wasn't saved", text) }
            self.refreshState()
        }
    }

    @objc func reportProblem() {
        guard let game = selectedGame, !busy else { return }
        if let newer = shown.update,
           alert("Protium \(newer) is out", "Update first if you can, then try the game again.",
                 buttons: ["Report anyway", "Cancel"]) != .alertFirstButtonReturn { return }
        setBusy(true)
        runQuiet(["game", String(game.app), "report", "--json"]) { status, text in
            defer { self.setBusy(false) }
            guard status == 0, let drafts = try? JSONDecoder().decode([GameReport].self, from: Data(text.utf8)),
                  !drafts.isEmpty else {
                _ = self.alert("Protium couldn't prepare the report", status == 0 ? "Try again after quitting the game." : text)
                return
            }
            var index = 0
            if drafts.count > 1 {
                let choose = NSAlert()
                choose.messageText = "Which run of \(game.name) went wrong?"
                choose.informativeText = "The newest run is first. Choose the one that shows the problem."
                let runs = NSPopUpButton(frame: NSRect(x: 0, y: 0, width: 520, height: 28), pullsDown: false)
                runs.addItems(withTitles: drafts.map { $0.label })
                runs.selectItem(at: 0)
                choose.accessoryView = runs
                choose.addButton(withTitle: "Review Draft")
                choose.addButton(withTitle: "Cancel")
                guard choose.runModal() == .alertFirstButtonReturn else { return }
                index = runs.indexOfSelectedItem
            }
            if drafts.indices.contains(index) { self.reviewReport(drafts[index]) }
        }
    }

    func reviewReport(_ draft: GameReport) {
        let review = NSAlert()
        review.messageText = "Review your report"
        review.informativeText = "Edit this draft here, then paste it into a blank GitHub issue. GitHub issues are public. Copying opens the form without sending the draft."
        if !draft.log.isEmpty {
            review.informativeText += " Finder will show the selected log. Read it before attaching it, as it may contain personal details."
        }
        let scroll = NSTextView.scrollableTextView()
        scroll.frame = NSRect(x: 0, y: 0, width: 520, height: 280)
        guard let editor = scroll.documentView as? NSTextView else { return }
        editor.isRichText = false
        editor.font = .systemFont(ofSize: 13)
        editor.textContainerInset = NSSize(width: 6, height: 6)
        editor.string = draft.body
        review.accessoryView = scroll
        review.window.initialFirstResponder = editor
        review.addButton(withTitle: "Copy and Open GitHub")
        review.addButton(withTitle: "Cancel")
        guard review.runModal() == .alertFirstButtonReturn else { return }

        let clipboard = NSPasteboard.general
        clipboard.clearContents()
        guard clipboard.setString(editor.string, forType: .string) else {
            _ = alert("The draft couldn't be copied", "Please try again.")
            return
        }
        if !draft.log.isEmpty {
            // A new start can rotate the logs while the draft is on screen.
            let attributes = try? FileManager.default.attributesOfItem(atPath: draft.log)
            if let number = attributes?[.systemFileNumber] as? NSNumber, number.stringValue == draft.inode {
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: draft.log)])
            } else {
                _ = alert("The selected log has moved", "The draft is on the clipboard. Check the run date before attaching a log.")
            }
        }
        let address = "https://github.com/0xLeathery/protium/issues/new"
        if !NSWorkspace.shared.open(URL(string: address)!) {
            _ = alert("The draft is on the clipboard", "Open \(address) in your browser and paste it there.")
        }
    }

    // MARK: folders nothing uses any more

    @objc func cleanUp() {
        guard !busy else { return }
        setBusy(true)
        runQuiet(["leftovers", "--json"]) { status, text in
            self.setBusy(false)
            let found = Leftover.list(json: Data(text.utf8))
            if status != 0 {
                _ = self.alert("Protium couldn't look for leftovers", text)
            } else if found.isEmpty {
                _ = self.alert("Nothing is left over", "There are no Windows folders of games that are no longer installed, and none put aside by a fresh start.")
            } else {
                self.leftoverSheet = self.makeLeftoverSheet(found)
                self.window.beginSheet(self.leftoverSheet!)
            }
        }
    }

    func makeLeftoverSheet(_ found: [Leftover]) -> NSWindow {
        leftovers = found
        let sheet = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 600, height: 380), styleMask: [.titled], backing: .buffered, defer: false)
        sheet.isReleasedWhenClosed = false
        let title = label("Folders nothing uses any more", size: 15, weight: .semibold)
        let hint = label("Steam leaves a game's Windows folder behind when you uninstall the game. Saves that aren't in Steam Cloud are in these folders, so tick only what you are sure of. What you tick goes to the Trash.",
                         size: 12, color: .secondaryLabelColor, wraps: true)
        leftoverBoxes = found.map { NSButton(checkboxWithTitle: $0.line, target: self, action: #selector(leftoverTicked)) }
        for (box, folder) in zip(leftoverBoxes, found) { box.toolTip = folder.path }
        let list = NSStackView(views: leftoverBoxes)
        list.orientation = .vertical
        list.alignment = .leading
        list.spacing = 8
        list.edgeInsets = NSEdgeInsets(top: 8, left: 8, bottom: 8, right: 8)
        list.translatesAutoresizingMaskIntoConstraints = false
        let inner = TopDown()
        inner.translatesAutoresizingMaskIntoConstraints = false
        inner.addSubview(list)
        let scroll = NSScrollView()
        scroll.documentView = inner
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        scroll.translatesAutoresizingMaskIntoConstraints = false
        leftoverTotal = label("", size: 12, color: .secondaryLabelColor)
        trashButton = NSButton(title: "Move to the Trash", target: self, action: #selector(trashLeftovers))
        let cancel = NSButton(title: "Cancel", target: self, action: #selector(closeLeftovers))
        cancel.keyEquivalent = "\u{1b}"
        let gap = NSView()
        gap.setContentHuggingPriority(NSLayoutConstraint.Priority(1), for: .horizontal)
        let buttons = NSStackView(views: [leftoverTotal, gap, cancel, trashButton])
        buttons.orientation = .horizontal
        let all = NSStackView(views: [title, hint, scroll, buttons])
        all.orientation = .vertical
        all.alignment = .leading
        all.spacing = 10
        all.edgeInsets = NSEdgeInsets(top: 18, left: 20, bottom: 18, right: 20)
        all.translatesAutoresizingMaskIntoConstraints = false
        sheet.contentView = NSView()
        sheet.contentView!.addSubview(all)
        NSLayoutConstraint.activate([
            all.leadingAnchor.constraint(equalTo: sheet.contentView!.leadingAnchor),
            all.trailingAnchor.constraint(equalTo: sheet.contentView!.trailingAnchor),
            all.topAnchor.constraint(equalTo: sheet.contentView!.topAnchor),
            all.bottomAnchor.constraint(equalTo: sheet.contentView!.bottomAnchor),
            all.widthAnchor.constraint(equalToConstant: 600),
            hint.widthAnchor.constraint(equalToConstant: 560),
            scroll.widthAnchor.constraint(equalToConstant: 560),
            scroll.heightAnchor.constraint(equalToConstant: min(220, CGFloat(found.count) * 26 + 20)),
            buttons.widthAnchor.constraint(equalToConstant: 560),
            list.leadingAnchor.constraint(equalTo: inner.leadingAnchor),
            list.topAnchor.constraint(equalTo: inner.topAnchor),
            list.bottomAnchor.constraint(equalTo: inner.bottomAnchor),
            list.trailingAnchor.constraint(equalTo: inner.trailingAnchor),
            inner.leadingAnchor.constraint(equalTo: scroll.contentView.leadingAnchor),
            inner.topAnchor.constraint(equalTo: scroll.contentView.topAnchor),
            inner.widthAnchor.constraint(greaterThanOrEqualTo: scroll.contentView.widthAnchor),
        ])
        leftoverTicked()
        sheet.setContentSize(all.fittingSize)
        return sheet
    }

    @objc func leftoverTicked() {
        let chosen = zip(leftoverBoxes, leftovers).filter { $0.0.state == .on }.map { $0.1 }
        let all = ByteCountFormatter.string(fromByteCount: leftovers.reduce(0) { $0 + $1.bytes }, countStyle: .file)
        leftoverTotal.stringValue = chosen.isEmpty ? "\(leftovers.count) folders, \(all) in all"
            : "\(chosen.count) ticked, \(ByteCountFormatter.string(fromByteCount: chosen.reduce(0) { $0 + $1.bytes }, countStyle: .file))"
        trashButton.isEnabled = !chosen.isEmpty
    }

    @objc func closeLeftovers() {
        if let sheet = leftoverSheet { window.endSheet(sheet) }
        leftoverSheet = nil
    }

    /// Moves the ticked folders to the Trash, where they stay until the player empties it.
    @objc func trashLeftovers() {
        let chosen = zip(leftoverBoxes, leftovers).filter { $0.0.state == .on }.map { $0.1 }
        closeLeftovers()
        var moved: Int64 = 0
        var failed: [String] = []
        for folder in chosen {
            do {
                try FileManager.default.trashItem(at: URL(fileURLWithPath: folder.path), resultingItemURL: nil)
                moved += folder.bytes
                note("moved to the Trash: \(folder.path)")
            } catch {
                failed.append("\(folder.name): \(error.localizedDescription)")
            }
        }
        let size = ByteCountFormatter.string(fromByteCount: moved, countStyle: .file)
        if failed.isEmpty {
            _ = alert("Moved to the Trash", "\(chosen.count) folder\(chosen.count == 1 ? "" : "s"), \(size). The space is free once you empty the Trash.")
        } else {
            _ = alert("Not everything could be moved", "Moved: \(size).\n\n" + failed.joined(separator: "\n"))
        }
    }

    /// Runs steamplay quietly and gives its exit status and all it said, on the main thread.
    func runQuiet(_ args: [String], then done: @escaping (Int32, String) -> Void) {
        let logged = args.first == "compatibility" ? ["compatibility", "(local report)"]
            : args.count == 5 && args[0] == "game" && args[2] == "set" && args[3] == "extra"
            ? Array(args.prefix(4)) + ["(omitted)"] : args
        note("$ steamplay \(logged.joined(separator: " ").replacingOccurrences(of: "\n", with: "; "))")
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-B", steamplay] + args
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        process.terminationHandler = { p in
            let text = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            DispatchQueue.main.async { done(p.terminationStatus, text.trimmingCharacters(in: .whitespacesAndNewlines)) }
        }
        do { try process.run() } catch { done(-1, error.localizedDescription) }
    }

    @objc func showShaders() {
        if let game = selectedGame { shaderPanel(game) }
    }

    func shaderPanel(_ game: Game) {
        let job = game.shaders
        guard let values = job["values"] as? [String], values.count == 4 else {
            _ = alert("Shader settings unavailable", "Check your shader preferences. You can still play.")
            return
        }
        let panel = NSAlert()
        panel.messageText = "Shaders for \(game.name)"
        let status = job["reason"] as? String ?? "No status available."
        let completed = job["completed"] as? Int ?? 0
        let counts = completed > 0 ? " \(completed) known entries prepared." : ""
        panel.informativeText = status + counts + "\n\nAutomatic preparation requires an idle Mac on external power. A manual request can use battery power and leaves settings unchanged. Both pause during games or under memory or thermal pressure."
        let auto = [("off", "Off"), ("on", "On")]
        let launch = [("ask", "Ask every time"), ("play", "Play Now"), ("wait", "Wait for Preparation")]
        let inherit = [("inherit", "Use global setting")]
        let options = [auto, launch, inherit + auto, inherit + launch]
        let titles = ["Automatic for all games", "When work remains", "Automatic for this game", "When work remains here"]
        var controls = [NSPopUpButton]()
        var rows = [[NSView]]()
        for i in options.indices {
            let control = NSPopUpButton(frame: .zero, pullsDown: false)
            control.addItems(withTitles: options[i].map { $0.1 })
            control.selectItem(at: options[i].firstIndex { $0.0 == values[i] } ?? 0)
            controls.append(control)
            rows.append([label(titles[i]), control])
        }
        let grid = NSGridView(views: rows)
        grid.rowSpacing = 8
        grid.columnSpacing = 12
        grid.frame.size = grid.fittingSize
        panel.accessoryView = grid
        panel.addButton(withTitle: "Save Settings")
        let resume = job["resume_required"] as? Bool == true
        let prepare = panel.addButton(withTitle: resume ? "Resume" : "Prepare Shaders")
        prepare.isEnabled = !shaderBusy && (job["pending"] as? Int ?? 0) > 0
        panel.addButton(withTitle: "Cancel").keyEquivalent = "\u{1b}"
        switch panel.runModal() {
        case .alertFirstButtonReturn:
            let selection = controls.indices.map { options[$0][controls[$0].indexOfSelectedItem].0 }
            runQuiet(["shaders", String(game.app), "save"] + selection) { status, text in
                if status != 0 { _ = self.alert("Settings weren’t saved", text) }
                self.refreshState()
            }
        case .alertSecondButtonReturn:
            prepareShaders(game.app, resume ? "resume" : "manual")
        default: break
        }
    }

    func prepareShaders(_ app: Int, _ action: String) {
        guard !shaderBusy else { return }
        shaderBusy = true
        runQuiet(["shaders", String(app), action]) { _, text in
            self.shaderBusy = false
            if action != "auto" { _ = self.alert("Shader preparation", text) }
            self.refreshState()
        }
    }

    // Only schedule a tick for known work. The worker rechecks safety before every unit.
    func scheduleShaders() {
        let pending = shown.games.filter { game in
            let job = game.shaders
            return (job["pending"] as? Int ?? 0) > 0 &&
                (job["automatic"] as? Bool == true || job["manual"] as? Bool == true)
        }
        guard shown.running.isEmpty, !pending.isEmpty else {
            shaderTimer?.invalidate()
            shaderTimer = nil
            return
        }
        guard shaderTimer == nil, !shaderBusy else { return }
        shaderTimer = Timer.scheduledTimer(withTimeInterval: 10, repeats: false) { [weak self] _ in
            guard let self = self else { return }
            self.shaderTimer = nil
            let index = pending.firstIndex { $0.app == self.lastShaderApp } ?? -1
            let next = pending[(index + 1) % pending.count]
            self.lastShaderApp = next.app
            self.prepareShaders(next.app, "auto")
        }
    }

    /// "steamplay game <the chosen game> ...": a refusal is shown, and the page shows what is kept.
    func setGame(_ args: [String]) {
        guard let game = selectedGame else { return }
        runQuiet(["game", String(game.app)] + args) { status, text in
            if status != 0 { _ = self.alert("That wasn't saved", text) }
            self.refreshState()
        }
    }

    @objc func overlayChanged() { setGame(["set", "overlay", overlayCheckbox.state == .on ? "default" : "off"]) }
    @objc func openglChanged() { setGame(["set", "opengl", openglCheckbox.state == .on ? "new" : "default"]) }
    @objc func hudChoiceChanged() { setGame(["set", "hud", ["default", "on", "off"][hudPopup.indexOfSelectedItem]]) }
    @objc func controllerChanged() { setGame(["set", "controller", ["default", "playstation", "plain"][controllerPopup.indexOfSelectedItem]]) }
    @objc func saveExtra() { setGame(["set", "extra", extraText.string]) }
    @objc func resetGame() { setGame(["reset"]) }

    @objc func showGameLog() {
        guard let game = selectedGame, !game.log.isEmpty else { return }
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: game.log)])
    }

    @objc func showEnvFile() {
        guard let game = selectedGame else { return }
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: steamplayHome + "/env.\(game.app)")])
    }

    /// Steam writes settings on exit. Require a normal quit, including after
    /// the prompt, and leave the next start to the player.
    @objc func versionChanged() {
        guard let game = selectedGame, !busy else { return showGame() }
        let choice = ["auto", "proton", "native"][versionPopup.indexOfSelectedItem]
        guard choice != game.choice else { return }
        let what = ["proton": "the Windows version", "native": "the Mac version"][choice] ?? "the version Protium chooses"
        guard steamIsClosed() else { return showGame() }
        let ask = "Steam may download this version in place of the installed one. Leave Steam closed until the change finishes."
        guard alert("Have Steam run \(what) of \(game.name)?", ask, buttons: ["Change", "Cancel"]) == .alertFirstButtonReturn,
              steamIsClosed() else { return showGame() }
        setBusy(true)
        runQuiet(["prefer", String(game.app), choice]) { status, text in
            self.setBusy(false)
            if status != 0 {
                _ = self.alert("Couldn't confirm Steam's build setting", text + "\n\nCheck the game's settings before reopening Steam.")
            }
            self.refreshState()
        }
    }

    // MARK: a newer version

    /// Runs steamplay quietly and gives its output, on the main thread.
    func askSteamplay(_ args: [String], then done: @escaping (String) -> Void) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-B", steamplay] + args
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = FileHandle.nullDevice
        do { try process.run() } catch { done(""); return }
        // Several betas' release notes can fill the pipe before the child exits.
        DispatchQueue.global().async {
            let text = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            process.waitUntilExit()
            DispatchQueue.main.async { done(text) }
        }
    }

    /// Asks, through steamplay, whether GitHub has a newer release of Protium than this one. If
    /// so it shows the row above the output and what the newer versions change. Says nothing
    /// when there is none, no network, or the player turned the asking off.
    func checkForUpdate(now: Bool = false) {
        updateRequest += 1
        let request = updateRequest
        checkNowButton.isEnabled = false
        askSteamplay(["version", "--check"] + (now ? ["--now"] : [])) { text in
            guard request == self.updateRequest else { return }
            var fields: [String: [String]] = [:]
            var changes: [String] = []
            var inChanges = false
            for line in text.components(separatedBy: "\n") {
                if line == "changes-begin" { inChanges = true; continue }
                if line == "changes-end" { inChanges = false; continue }
                if inChanges { changes.append(line); continue }
                let words = line.split(separator: " ").map(String.init)
                if let key = words.first { fields[key] = Array(words.dropFirst()) }
            }
            let enabled = fields["check"]?.first != "off"
            self.tellCheckbox.state = enabled ? .on : .off
            self.betaCheckbox.state = fields["beta"]?.first == "on" ? .on : .off
            self.betaCheckbox.isEnabled = enabled && !self.busy
            self.checkNowButton.isEnabled = enabled && !self.busy
            if now && enabled {
                if fields["latest"]?.first == "unknown" || fields["latest"] == nil {
                    self.say("\nCouldn’t check GitHub for updates. Try again later.\n")
                } else if fields["newer"]?.first == "no" {
                    self.say("\nNo newer release is available for your update settings.\n")
                }
            }
            guard fields["newer"]?.first == "yes", let latest = fields["latest"], latest.count == 2,
                  let page = URL(string: latest[1]), page.scheme == "https", page.host == "github.com" else {
                self.updateRow.isHidden = true
                return
            }
            let changed = self.updateVersion != latest[0]
            self.updatePage = page
            self.updateVersion = latest[0]
            self.updateHasImage = fields["download"] != nil
            self.updateButton.title = self.updateHasImage ? "Update" : "Open its page"
            self.updateLabel.stringValue = "Protium \(latest[0]) is available. You have \(self.ownVersion)."
            if self.updateRow.isHidden || changed {
                self.say("\nWhat's new:\n\n" + changes.joined(separator: "\n") + "\n")
            }
            self.updateRow.isHidden = false
        }
    }

    @objc func updateLater() { updateRow.isHidden = true }

    // MARK: macOS notifications

    /// The button says what macOS allows: it asks while that is undecided, and is done once the
    /// player allowed notifications.
    func showNotificationState() {
        // the binary outside an app, as the checks run it, has no Notification Centre to talk to
        guard Bundle.main.bundleIdentifier != nil else { return }
        UNUserNotificationCenter.current().getNotificationSettings { settings in
            DispatchQueue.main.async {
                switch settings.authorizationStatus {
                case .authorized, .provisional:
                    self.notifyButton.title = "Notifications allowed"
                    self.notifyButton.isEnabled = false
                case .denied:
                    self.notifyButton.title = "Notifications are off…"
                default:
                    self.notifyButton.title = "Allow notifications…"
                }
            }
        }
    }

    /// Asked from the open window, where macOS shows its question. A game's start never asks.
    @objc func allowNotifications() {
        let center = UNUserNotificationCenter.current()
        center.getNotificationSettings { settings in
            if settings.authorizationStatus == .denied {
                DispatchQueue.main.async {
                    _ = self.alert("Notifications are off for Protium",
                                   "Turn them on in System Settings > Notifications > Protium to be told there when a new version is available. The banner shown in games works either way.")
                }
                return
            }
            center.requestAuthorization(options: [.alert]) { _, error in
                DispatchQueue.main.async {
                    if let error = error { self.say("\nmacOS couldn't ask for permission to send notifications: \(error.localizedDescription)\n") }
                    self.showNotificationState()
                }
            }
        }
    }

    /// Checked is "automatic": full resolution when the main screen is a HiDPI one.
    @objc func hiresChanged() {
        askSteamplay(["hires", hiresCheckbox.state == .on ? "auto" : "off"]) { text in
            self.say("\n" + text)
            self.refreshState()
        }
    }

    @objc func hudChanged() {
        askSteamplay(["hud", hudCheckbox.state == .on ? "on" : "off"]) { text in
            self.say("\n" + text)
            self.refreshState()
        }
    }

    @objc func menuChanged() {
        askSteamplay(["menu", menuCheckbox.state == .on ? "on" : "off"]) { _ in self.refreshState() }
    }

    @objc func checkNow() { checkForUpdate(now: true) }

    @objc func tellChanged() { saveUpdateSetting(["updates", tellCheckbox.state == .on ? "on" : "off"]) }

    @objc func betaChanged() {
        if betaCheckbox.state == .on &&
            alert("Include beta updates?", "Beta builds can introduce new problems. You choose when to install one. Turning this off stops beta offers and keeps the installed version until a newer stable release arrives.",
                  buttons: ["Include Betas", "Cancel"]) != .alertFirstButtonReturn {
            betaCheckbox.state = .off
            return
        }
        saveUpdateSetting(["updates", "beta", betaCheckbox.state == .on ? "on" : "off"])
    }

    func saveUpdateSetting(_ args: [String]) {
        updateRequest += 1
        updateRow.isHidden = true
        setBusy(true)
        runQuiet(args) { status, text in
            self.setBusy(false)
            if status != 0 { _ = self.alert("Couldn’t save the update preference", text) }
            self.refreshState()
            self.checkForUpdate(now: true)
        }
    }

    /// Downloads the newer release, has steamplay test it, and hands over to the helper that
    /// puts it in this app's place once this app has quit. Every refusal is shown as it is.
    @objc func update() {
        guard !busy else { return }
        guard updateHasImage else {
            if let page = updatePage { NSWorkspace.shared.open(page) }
            return
        }
        guard inStablePlace() else { return }
        setBusy(true)
        runSteamplay(["update", "--fetch", updateVersion]) { code in
            let words = self.lastOutput.components(separatedBy: "\n").last(where: { $0.hasPrefix("ok fetched ") })?
                .dropFirst("ok fetched ".count).split(separator: " ").map(String.init) ?? []
            guard code == 0, words.count >= 2, let version = words.last else {
                self.setBusy(false)
                return
            }
            let image = words.dropLast().joined(separator: " ")
            self.runSteamplay(["update", "--install", image, version, String(ProcessInfo.processInfo.processIdentifier)]) { code in
                guard code == 0 else {
                    self.setBusy(false)
                    return
                }
                self.say("\nProtium will now quit and reopen as version \(version).\n")
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { NSApp.terminate(nil) }
            }
        }
    }

    /// The first start after an update: tells the helper that the new version runs (it puts the
    /// old one back otherwise), brings Steam's tools up to date, and says what is new, from the
    /// changelog the app carries.
    func afterUpdate() -> Bool {
        let path = steamplayHome + "/update-pending.json"
        guard let data = FileManager.default.contents(atPath: path),
              var pending = (try? JSONSerialization.jsonObject(with: data)) as? [String: String] else { return false }
        if let failed = pending["failed"] {
            try? FileManager.default.removeItem(atPath: path)
            _ = alert("Protium wasn't updated", failed)
            return false
        }
        guard pending["new"] == ownVersion, pending["started"] == nil else {
            try? FileManager.default.removeItem(atPath: path)     // an update that is over
            return false
        }
        pending["started"] = ownVersion
        if let out = try? JSONSerialization.data(withJSONObject: pending) {
            try? out.write(to: URL(fileURLWithPath: path))
        }
        say("Updated from \(pending["old"] ?? "an older version") to \(ownVersion).\n\n" + whatsNew(since: pending["old"] ?? "") + "\n")
        return true
    }

    /// The sections of the bundled CHANGELOG.md for the versions after `old`, up to this one.
    func whatsNew(since old: String) -> String {
        let file = contents.appendingPathComponent("Resources/steamplay/CHANGELOG.md").path
        guard let text = try? String(contentsOfFile: file, encoding: .utf8) else { return "" }
        func key(_ v: String) -> [Int] {
            let parts = v.components(separatedBy: "-beta.")
            let base = parts[0].split(separator: ".").map { Int($0) ?? 0 }
            return base + [parts.count == 2 ? (Int(parts[1]) ?? 0) : 256]
        }
        func newer(_ a: String, than b: String) -> Bool { key(b).lexicographicallyPrecedes(key(a)) }
        var out: [String] = []
        var keep = false
        for line in text.components(separatedBy: "\n") {
            if line.hasPrefix("## [") {
                let version = String(line.dropFirst(4).prefix(while: { $0 != "]" }))
                keep = version.first?.isNumber == true && newer(version, than: old) && !newer(version, than: ownVersion)
                if keep { out.append("What's new in \(version)") }
                continue
            }
            if line.hasPrefix("[") && line.contains("]: ") { keep = false }
            if keep { out.append(line.hasPrefix("### ") ? String(line.dropFirst(4)) + ":" : line) }
        }
        return out.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// With the icon in the menu bar the app stays open for it, and gives up its Dock icon.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { statusItem == nil }

    func windowWillClose(_ notification: Notification) {
        windowOpen = false
        guard statusItem != nil else { return }
        DispatchQueue.main.async { NSApp.setActivationPolicy(.accessory) }
    }

    /// Protium opened again while it runs (from the Finder, the Dock or Launchpad): macOS tells
    /// the one that runs, also when that one was started for the icon alone.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return false
    }

    // MARK: what steamplay says, and the icon in the menu bar

    /// Asks steamplay for the state and shows it. One question at a time: a call that comes
    /// while one is out has it asked once more afterwards.
    func refreshState(then done: (() -> Void)? = nil) {
        if refreshing {
            queued = (queued ?? []) + (done.map { [$0] } ?? [])
            return
        }
        refreshing = true
        askSteamplay(["app-state"]) { text in
            let new = Shown(json: Data(text.utf8))
            // Keep refreshes queued until the first setup's menu preference is
            // written. Otherwise a stale nil preference can quit the login item.
            if self.mayShowIcon && new.loaded && new.setUp && new.menu == nil && !self.iconTurnedOn {
                self.iconTurnedOn = true
                self.askSteamplay(["menu", "on"]) { _ in
                    let waiting = self.queued ?? []
                    self.queued = nil
                    self.refreshing = false
                    self.refreshState {
                        done?()
                        waiting.forEach { $0() }
                    }
                }
                return
            }
            self.refreshing = false
            if new.loaded { self.shown = new }
            // Only refresh the display. A setup or build change needs a fresh user action.
            self.cacheRetry?.invalidate()
            if !self.shown.cacheWait.isEmpty {
                self.cacheRetry = Timer.scheduledTimer(withTimeInterval: 5, repeats: false) { [weak app = self] _ in
                    app?.refreshState()
                }
            }
            self.applyState()
            if new.loaded { self.scheduleShaders() }
            done?()
            if let waiting = self.queued {
                self.queued = nil
                self.refreshState { waiting.forEach { $0() } }
            }
        }
    }

    /// A game is running while "steamplay record --after" has its file in running/ (see
    /// RUNNING_DIR in steamplay). The folder is watched, so nothing is asked while a game plays.
    func watchRunningGames() {
        let folder = steamplayHome + "/running"
        try? FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
        let fd = open(folder, O_EVTONLY)
        guard fd >= 0 else { return }
        let source = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: .write, queue: .main)
        source.setEventHandler { [weak self] in self?.refreshState() }
        source.resume()
        runningWatch = source
    }

    /// Puts what steamplay said where it shows: the icon and its menu, and the window's settings.
    func applyState() {
        let wanted = mayShowIcon && shown.menu == true
        if wanted && statusItem == nil {
            let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
            let resources = contents.appendingPathComponent("Resources")
            func menuIconRep(_ name: String) -> NSBitmapImageRep? {
                guard let data = try? Data(contentsOf: resources.appendingPathComponent(name)) else { return nil }
                return NSBitmapImageRep(data: data)
            }
            if let standard = menuIconRep("ProtiumMenuBar.png"),
               let retina = menuIconRep("ProtiumMenuBar@2x.png") {
                let size = NSSize(width: 18, height: 18)
                let icon = NSImage(size: size)
                for rep in [standard, retina] {
                    rep.size = size
                    icon.addRepresentation(rep)
                }
                icon.isTemplate = true
                item.button?.image = icon
            } else {
                item.button?.title = "P"    // the binary outside an app, as the checks run it
            }
            item.button?.toolTip = "Protium"
            item.menu = statusMenu
            statusItem = item
        } else if !wanted, let item = statusItem {
            NSStatusBar.system.removeStatusItem(item)
            statusItem = nil
        }
        let entries = menuEntries(shown)
        let text = dump(entries)
        if text != statusMenuText {     // an open menu is not made again under the pointer for nothing
            statusMenuText = text
            fill(statusMenu, entries)
            // PROTIUM_MENU_LOG is for macos/tests/check-menu.sh: whether the app has its icon, and the
            // menu, each time the menu changes
            if let log = ProcessInfo.processInfo.environment["PROTIUM_MENU_LOG"],
               let handle = FileHandle(forWritingAtPath: log) ?? (FileManager.default.createFile(atPath: log, contents: nil) ? FileHandle(forWritingAtPath: log) : nil) {
                handle.seekToEndOfFile()
                handle.write((statusItem?.isVisible == true ? "icon\n" : "no icon\n").data(using: .utf8)!)
                handle.write((text + "\n").data(using: .utf8)!)
                handle.closeFile()
            }
        }
        showSettings()
        showGames()
        // no icon and no window: nothing of Protium is left to see (started for an icon that
        // was turned off since, or the icon turned off while the window was closed)
        if statusItem == nil && !windowOpen {
            NSApp.terminate(nil)
        }
    }

    /// The settings in the window, when there is one, as steamplay has them.
    func showSettings() {
        guard shown.loaded else { return }
        setupHeading?.stringValue = shown.cacheWait.isEmpty ? setupTitle : shown.cacheWait
        hiresCheckbox?.state = shown.hires == "off" ? .off : .on
        hudCheckbox?.state = shown.hud ? .on : .off
        menuCheckbox?.state = shown.menu == true ? .on : .off
    }

    func fill(_ menu: NSMenu, _ entries: [Entry]) {
        menu.removeAllItems()
        for e in entries {
            if e.separator {
                menu.addItem(.separator())
                continue
            }
            let item = NSMenuItem(title: e.title, action: nil, keyEquivalent: "")
            if !e.children.isEmpty {
                let sub = NSMenu()
                sub.autoenablesItems = false
                fill(sub, e.children)
                item.submenu = sub
            } else if case .none = e.act {
                item.isEnabled = false
            } else {
                item.target = self
                item.action = #selector(menuPicked(_:))
                item.representedObject = ActBox(e.act)
            }
            if let checked = e.checked { item.state = checked ? .on : .off }
            menu.addItem(item)
        }
    }

    /// The menu shows what was known when it opens, and is brought up to date while it is open.
    func menuWillOpen(_ menu: NSMenu) {
        if menu === statusMenu { refreshState() }
    }

    @objc func menuPicked(_ sender: NSMenuItem) {
        guard let act = (sender.representedObject as? ActBox)?.act else { return }
        switch act {
        case .none:
            break
        case .log(let path):
            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
        case .hires:
            askSteamplay(["hires", shown.hires == "off" ? "auto" : "off"]) { _ in self.refreshState() }
        case .hud:
            askSteamplay(["hud", shown.hud ? "off" : "on"]) { _ in self.refreshState() }
        case .diagnose:
            diagnose()
        case .update:
            // the window shows what the newer version changes, and has the Update button
            let made = window != nil
            showWindow()
            if made { checkForUpdate() }
        case .open:
            showWindow()
        case .quit:
            NSApp.terminate(nil)
        case .overlay(let app, let on):
            runQuiet(["game", String(app), "set", "overlay", on ? "default" : "off"]) { _, _ in self.refreshState() }
        case .gameHud(let app, let on):
            runQuiet(["game", String(app), "set", "hud", on ? "on" : "off"]) { _, _ in self.refreshState() }
        case .shaders(let app):
            if let game = shown.games.first(where: { $0.app == app }) {
                NSApp.activate(ignoringOtherApps: true)
                shaderPanel(game)
            }
        case .settings(let app):
            selectedApp = app
            showWindow()
            tabs.selectTabViewItem(at: 0)
            showGames()
        }
    }

    // MARK: output

    func say(_ text: String) {
        lastOutput += text
        output.textStorage?.append(NSAttributedString(string: text, attributes: [
            .font: output.font!, .foregroundColor: NSColor.textColor]))
        output.scrollToEndOfDocument(nil)
    }

    /// What the window does not show (which command ran, and with what status), kept in
    /// ~/Library/Logs/SteamPlay/app.log for whoever looks into a problem.
    func note(_ line: String) {
        let folder = NSHomeDirectory() + "/Library/Logs/SteamPlay"
        try? FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
        let stamp = ISO8601DateFormatter().string(from: Date())
        guard let data = "\(stamp) \(line)\n".data(using: .utf8) else { return }
        if let handle = FileHandle(forWritingAtPath: folder + "/app.log") {
            handle.seekToEndOfFile()
            handle.write(data)
            handle.closeFile()
        } else {
            FileManager.default.createFile(atPath: folder + "/app.log", contents: data)
        }
    }

    func setBusy(_ on: Bool) {
        busy = on
        buttons.forEach { $0.isEnabled = !on }
        tellCheckbox?.isEnabled = !on
        betaCheckbox?.isEnabled = !on && tellCheckbox?.state == .on
        checkNowButton?.isEnabled = !on && tellCheckbox?.state == .on
        updateButton?.isEnabled = !on
    }

    /// Runs the app's steamplay with its own Python; the output goes to the window as it comes.
    /// The completion gets the exit status, on the main thread.
    func runSteamplay(_ args: [String], then done: @escaping (Int32) -> Void) {
        say("\n")
        note("$ steamplay \(args.joined(separator: " "))")
        lastOutput = ""
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-B", steamplay] + args     // -B: nothing is written into the app
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            DispatchQueue.main.async { self.say(text) }
        }
        process.terminationHandler = { p in
            pipe.fileHandleForReading.readabilityHandler = nil
            let rest = pipe.fileHandleForReading.readDataToEndOfFile()
            DispatchQueue.main.async {
                if !rest.isEmpty, let text = String(data: rest, encoding: .utf8) { self.say(text) }
                done(p.terminationStatus)
            }
        }
        do {
            try process.run()
        } catch {
            say("Protium couldn't run its helper: \(error.localizedDescription)\n")
            done(-1)
        }
    }

    /// Runs the steps one after another and stops at the first that fails.
    func runSteps(_ steps: [[String]], then done: @escaping (Bool) -> Void) {
        guard let first = steps.first else { return done(true) }
        runSteamplay(first) { code in
            if code != 0 {
                self.note("stopped: steamplay \(first.joined(separator: " ")) failed (\(code))")
                return done(false)
            }
            self.runSteps(Array(steps.dropFirst()), then: done)
        }
    }

    // MARK: checks only an app can make

    func alert(_ message: String, _ info: String, buttons labels: [String] = ["OK"]) -> NSApplication.ModalResponse {
        let a = NSAlert()
        a.messageText = message
        a.informativeText = info
        labels.forEach { a.addButton(withTitle: $0) }
        return a.runModal()
    }

    /// The tools Steam starts hold this app's path, so it has to stay where it is: not on the disk
    /// image it came on, and not in the temporary copy macOS runs a downloaded app from.
    func inStablePlace() -> Bool {
        let path = Bundle.main.bundlePath
        if path.contains("/AppTranslocation/") || path.hasPrefix("/Volumes/") {
            _ = alert("Move Protium to Applications first",
                      "Drag Protium into the Applications folder and open it from there. Steam starts games through Protium, so the app has to stay in one place.")
            return false
        }
        return true
    }

    /// Steam reads its tools and settings when it starts and rewrites them when it quits.
    func steamIsClosed() -> Bool {
        guard NSRunningApplication.runningApplications(withBundleIdentifier: steamBundleID).isEmpty else {
            _ = alert("Quit Steam normally first", "Steam needs to be closed while Protium changes its settings. Quit Steam, then try again.")
            return false
        }
        return true
    }

    /// Steam looks for tools in a folder outside the user's home, made once with an
    /// administrator's password and then given to this user.
    func toolsDirReady() -> Bool {
        if FileManager.default.isWritableFile(atPath: toolsDir) { return true }
        say("Protium needs to create a folder for Steam (\(toolsDir)), and macOS will ask for your password.\n")
        let source = """
            do shell script "mkdir -p \(toolsDir) && chown " & quoted form of "\(NSUserName())" & " \(toolsDir)" ¬
                with prompt "Protium needs to create the folder where Steam looks for compatibility tools." with administrator privileges
            """
        var error: NSDictionary?
        NSAppleScript(source: source)?.executeAndReturnError(&error)
        if let error = error {
            say("The folder wasn't created: \(error[NSAppleScript.errorMessage] ?? "cancelled")\n")
            return false
        }
        return FileManager.default.isWritableFile(atPath: toolsDir)
    }

    // MARK: actions

    @objc func setUp() {
        guard !busy, inStablePlace(), steamIsClosed() else { return }
        setBusy(true)
        let finish = { (ok: Bool) in
            self.setBusy(false)
            self.refreshState()     // a first set-up brings the icon in the menu bar (see applyState)
            self.say(ok ? "\nSetup finished. Check the status above before opening Steam.\n"
                        : "\nSetup didn't finish. Fix the problem shown above and press Set up Steam again, or press Diagnostics to save a report.\n")
            // asked here, with Protium in front, and never when a game starts
            if ok { self.allowNotifications() }
        }
        // whether this Steam can be set up at all comes first: nobody is asked for an
        // administrator's password on a Mac where setting up cannot work
        runSteps([["setup", "--check"]]) { ready in
            guard ready, self.toolsDirReady() else { return finish(false) }
            self.runSteps([["steamclient"], ["setup"], ["guard", "install"], ["status"]], then: finish)
        }
    }

    @objc func status() {
        guard !busy else { return }
        setBusy(true)
        runSteamplay(["status"]) { _ in self.setBusy(false) }
    }

    @objc func reviewCompatibility() {
        guard !busy else { return }
        let panel = NSOpenPanel()
        panel.title = "Review a compatibility test"
        panel.message = "Choose a test JSON file. No games will start or settings change."
        guard panel.runModal() == .OK, let url = panel.url else { return }
        setBusy(true)
        runQuiet(["compatibility", url.path, "--summary"]) { status, text in
            self.setBusy(false)
            _ = self.alert(status == 0 ? "Compatibility results" : "Couldn’t review test", text)
        }
    }

    /// Writes the diagnostics file and shows it in the Finder, for the player to attach to an issue.
    @objc func diagnose() {
        guard !busy else { return }
        setBusy(true)
        runSteamplay(["diagnose"]) { _ in
            self.setBusy(false)
            let mark = "diagnostics saved: "
            if let line = self.lastOutput.components(separatedBy: "\n").last(where: { $0.hasPrefix(mark) }) {
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: String(line.dropFirst(mark.count)))])
            }
        }
    }

    @objc func uninstall() {
        guard !busy else { return }
        if alert("Remove Protium from Steam?",
                 "Steam will go back to showing only Mac games and will delete the Windows games it installed through Protium. Cloud saves are kept, and local save data stays in steamapps/compatdata.",
                 buttons: ["Uninstall", "Cancel"]) != .alertFirstButtonReturn { return }
        guard steamIsClosed() else { return }
        setBusy(true)
        runSteps([["uninstall"]]) { ok in
            self.setBusy(false)
            self.refreshState()     // the icon in the menu bar goes with it
            self.say(ok ? "\nProtium has been removed from Steam. You can delete Protium.app now.\n"
                        : "\nUninstall didn't finish. Fix the problem shown above and try again, or press Diagnostics to save a report.\n")
        }
    }
}

// "Protium --game-notice <version> <what is new>": tells the player in the game they just started
// that a newer Protium is out. steamplay starts it when a game starts. It is an application
// without a Dock icon that never becomes the active one: it waits for a game window of this
// Protium to be on screen, shows a small banner at the top of that screen for a few seconds,
// which the mouse goes straight through, posts a macOS notification as well if the player
// allowed those, and ends.
if CommandLine.arguments.count >= 3, CommandLine.arguments[1] == "--game-notice" {
    let version = CommandLine.arguments[2]
    let line = CommandLine.arguments.dropFirst(3).joined(separator: " ")
    // PROTIUM_RUNTIME and PROTIUM_NOTICE_WAIT are for macos/tests/check-notice.sh: another Wine
    // than the app's own, and fewer than 180 seconds of waiting for a game's window
    let runtime = URL(fileURLWithPath: ProcessInfo.processInfo.environment["PROTIUM_RUNTIME"]
        ?? Bundle.main.bundleURL.appendingPathComponent("Contents/SharedSupport/runtime").path).resolvingSymlinksInPath().path
    let longestWait = Int(ProcessInfo.processInfo.environment["PROTIUM_NOTICE_WAIT"] ?? "") ?? 180
    let notice = NSApplication.shared
    notice.setActivationPolicy(.accessory)

    /// The screen rectangle (origin top left, as Quartz counts) of a game's window: one of at
    /// least 640 by 480 that belongs to a program of this Protium's Wine.
    func gameWindow() -> CGRect? {
        let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        for window in list {
            guard let pid = window[kCGWindowOwnerPID as String] as? Int32,
                  let dict = window[kCGWindowBounds as String] as? NSDictionary,
                  let bounds = CGRect(dictionaryRepresentation: dict), bounds.width >= 640, bounds.height >= 480 else { continue }
            var buffer = [CChar](repeating: 0, count: 4096)
            guard proc_pidpath(pid, &buffer, UInt32(buffer.count)) > 0 else { continue }
            if String(cString: buffer).hasPrefix(runtime + "/") { return bounds }
        }
        return nil
    }

    func show(over game: CGRect) {
        // Quartz counts from the top of the main screen, AppKit from its bottom
        let mainHeight = NSScreen.screens.first?.frame.height ?? 0
        let centre = NSPoint(x: game.midX, y: mainHeight - game.midY)
        let screen = NSScreen.screens.first(where: { $0.frame.contains(centre) }) ?? NSScreen.main ?? NSScreen.screens[0]
        let size = NSSize(width: 520, height: 88)
        let frame = NSRect(x: screen.frame.midX - size.width / 2, y: screen.frame.maxY - size.height - 56,
                           width: size.width, height: size.height)
        let panel = NSPanel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.level = NSWindow.Level(rawValue: Int(CGShieldingWindowLevel()) + 1)   // above a fullscreen game
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.ignoresMouseEvents = true     // a click here is the game's
        panel.hidesOnDeactivate = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.title = "Protium notice"

        let back = NSVisualEffectView(frame: NSRect(origin: .zero, size: size))
        back.material = .hudWindow
        back.state = .active
        back.blendingMode = .behindWindow
        back.wantsLayer = true
        back.layer?.cornerRadius = 18
        back.layer?.masksToBounds = true
        let title = NSTextField(labelWithString: "Protium \(version) is available")
        title.font = NSFont.systemFont(ofSize: 15, weight: .semibold)
        title.textColor = .white
        let what = NSTextField(labelWithString: line)
        what.font = NSFont.systemFont(ofSize: 12)
        what.textColor = NSColor.white.withAlphaComponent(0.85)
        what.lineBreakMode = .byTruncatingTail
        // a long line is cut short; it must not make the panel wider
        what.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        title.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let how = NSTextField(labelWithString: "Open Protium to update.")
        how.font = NSFont.systemFont(ofSize: 12)
        how.textColor = NSColor.white.withAlphaComponent(0.6)
        let text = NSStackView(views: [title, what, how])
        text.orientation = .vertical
        text.alignment = .leading
        text.spacing = 3
        let row = NSStackView()
        row.orientation = .horizontal
        row.spacing = 14
        row.edgeInsets = NSEdgeInsets(top: 12, left: 16, bottom: 12, right: 16)
        if let icon = NSImage(contentsOf: Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/Protium.icns")) {
            let image = NSImageView(image: icon)
            image.widthAnchor.constraint(equalToConstant: 56).isActive = true
            image.heightAnchor.constraint(equalToConstant: 56).isActive = true
            row.addArrangedSubview(image)
        }
        row.addArrangedSubview(text)
        row.frame = back.bounds
        row.autoresizingMask = [.width, .height]
        back.addSubview(row)
        panel.contentView = back
        panel.setFrame(frame, display: false)       // the size it was given, whatever its contents wish

        panel.alphaValue = 0
        panel.orderFrontRegardless()
        NSAnimationContext.runAnimationGroup { $0.duration = 0.4; panel.animator().alphaValue = 1 }
        DispatchQueue.main.asyncAfter(deadline: .now() + 8.4) {
            NSAnimationContext.runAnimationGroup({ $0.duration = 0.6; panel.animator().alphaValue = 0 },
                                                 completionHandler: { exit(0) })
        }
        // the same, for Notification Centre, if the player allowed notifications (the binary
        // outside an app, as the checks run it, has no Notification Centre to talk to)
        guard Bundle.main.bundleIdentifier != nil else { return }
        let center = UNUserNotificationCenter.current()
        center.getNotificationSettings { settings in
            guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }
            let content = UNMutableNotificationContent()
            content.title = "Protium \(version) is available"
            content.body = line.isEmpty ? "Open Protium to update." : line
            center.add(UNNotificationRequest(identifier: "update-\(version)", content: content, trigger: nil)) { _ in }
        }
    }

    var waited = 0
    Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { timer in
        waited += 1
        if let game = gameWindow() {
            timer.invalidate()
            // not over a splash screen that is gone a moment later
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { show(over: gameWindow() ?? game) }
        } else if waited >= longestWait {
            exit(0)     // no game came
        }
    }
    notice.run()
    exit(0)
}

// Exercise the same decoder and text as Games without starting the application.
if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--compatibility-dump" {
    guard let id = Int(CommandLine.arguments[2]),
          let report = CompatibilitySummary.read(FileHandle.standardInput.readDataToEndOfFile(), for: id) else { exit(65) }
    print(report.status)
    print(report.details(allowAdvice: true))
    exit(0)
}

// "Protium --menu-dump <file>": the icon's menu as text, for what "steamplay app-state" said in
// the file. Nothing is shown; macos/tests/check-menu.sh reads the menu this way.
if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--menu-dump" {
    guard let data = FileManager.default.contents(atPath: CommandLine.arguments[2]) else {
        FileHandle.standardError.write("Protium: cannot read \(CommandLine.arguments[2])\n".data(using: .utf8)!)
        exit(66)
    }
    print(dump(menuEntries(Shown(json: data))), terminator: "")
    exit(0)
}

// "Protium --page-shot <file> <png> [app id | protium | trouble:<app id> | cleanup]": the
// window's Games page as a picture, for what "steamplay app-state" said in the file and with
// that game chosen; "protium" is the other page, "trouble:" the game's troubleshooting sheet,
// and "cleanup" the sheet of leftover folders (the file then holds "steamplay leftovers --json").
// The window is made and drawn, and never comes on screen: how a change to a page is looked at
// while somebody uses the Mac.
if CommandLine.arguments.count >= 4, CommandLine.arguments[1] == "--page-shot" {
    _ = NSApplication.shared
    let shot = AppDelegate()
    guard let data = FileManager.default.contents(atPath: CommandLine.arguments[2]) else { exit(66) }
    shot.shown = Shown(json: data)
    shot.makeWindow()
    let which = CommandLine.arguments.count > 4 ? CommandLine.arguments[4] : ""
    shot.tabs.selectTabViewItem(at: which == "protium" ? 1 : 0)
    shot.selectedApp = Int(which.replacingOccurrences(of: "trouble:", with: ""))
    shot.showGames()
    shot.showSettings()
    var view = shot.window.contentView!
    if which.hasPrefix("trouble:") {            // the sheet for that game
        shot.troubleSheet = shot.makeTroubleSheet()
        shot.fillTrouble()
        view = shot.troubleSheet!.contentView!
    } else if which == "cleanup" {              // the file is what "steamplay leftovers --json" said
        view = shot.makeLeftoverSheet(Leftover.list(json: data)).contentView!
    }
    view.layoutSubtreeIfNeeded()
    guard let picture = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { exit(70) }
    view.cacheDisplay(in: view.bounds, to: picture)
    try? picture.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[3]))
    exit(0)
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate

// One Protium shows the icon in the menu bar: the one that holds a lock on app.lock in SteamPlay's
// folder, for as long as it runs. macOS itself sees to it that opening the app a second time
// reaches the one that runs; but the login item starts the program directly ("Protium --menu"),
// which macOS would run beside an open Protium as a second one with a second icon, so that
// start ends at once when the lock is taken. (The identifier of the bundle would not tell: the
// notice over a game, above, is Protium too.)
try? FileManager.default.createDirectory(atPath: delegate.steamplayHome, withIntermediateDirectories: true)
let lockFile = open(delegate.steamplayHome + "/app.lock", O_CREAT | O_RDWR | O_CLOEXEC, 0o644)
delegate.mayShowIcon = lockFile >= 0 && flock(lockFile, LOCK_EX | LOCK_NB) == 0
delegate.menuOnly = CommandLine.arguments.contains("--menu")
if delegate.menuOnly && !delegate.mayShowIcon { exit(0) }

// Quit, and what the window's text and the Extra settings box need of an Edit menu
let mainMenu = NSMenu()
let appMenuItem = NSMenuItem()
let appMenu = NSMenu()
appMenu.addItem(withTitle: "Review Compatibility Test…", action: #selector(AppDelegate.reviewCompatibility), keyEquivalent: "").target = delegate
appMenu.addItem(.separator())
appMenu.addItem(withTitle: "Quit Protium", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
appMenuItem.submenu = appMenu
let editMenuItem = NSMenuItem()
let editMenu = NSMenu(title: "Edit")
editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
editMenu.addItem(.separator())
editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
editMenuItem.submenu = editMenu
mainMenu.addItem(appMenuItem)
mainMenu.addItem(editMenuItem)
app.mainMenu = mainMenu
app.setActivationPolicy(delegate.menuOnly ? .accessory : .regular)
app.run()
