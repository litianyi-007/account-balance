import AppKit
import SwiftUI
import TokenCore

/// 应用入口：菜单栏图标（MenuBarExtra）+ 设置窗口（自建 NSWindow，稳定可靠）。
/// 余额只展示在点击图标弹出的面板里，菜单栏保持纯图标、不显示金额。
public struct TokenMenuApp: App {

    /// 全局余额状态：菜单栏面板持有，打开面板即查询并展示余额。
    @StateObject private var store = BalanceStore()

    public init() {}

    public var body: some Scene {
        MenuBarExtra {
            BalancePanel(store: store)
        } label: {
            Image(nsImage: TokenIcon.menuBarImage())
        }
        .menuBarExtraStyle(.window)
    }
}

/// 设置窗口控制器：MenuBarExtra 应用里 `Settings` scene / `showSettingsWindow:` selector
/// 并不可靠，这里用自建 NSWindow 承载 SettingsView，保证点齿轮必开。
enum SettingsWindowController {

    private static var window: NSWindow?
    private static var hosting: NSHostingController<SettingsView>?

    static func open() {
        if window == nil {
            let hosting = NSHostingController(rootView: SettingsView())
            let w = NSWindow(contentViewController: hosting)
            w.title = "Token 设置"
            w.styleMask = [.titled, .closable]
            w.setContentSize(NSSize(width: 560, height: 460))
            w.isReleasedWhenClosed = false
            w.center()
            self.hosting = hosting
            window = w
        }
        if let window {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
    }
}
