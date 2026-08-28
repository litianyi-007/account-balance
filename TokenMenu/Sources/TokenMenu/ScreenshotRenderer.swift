import AppKit
import SwiftUI
import TokenCore

/// 离屏渲染产品截图（`TokenMenu --render-screenshots <dir>`）。
/// 与 --render-icons 同一思路：不进 GUI 事件循环，直接布局并导出 PNG。
/// 截图使用示例余额数据（非真实账户数据）。
enum ScreenshotRenderer {

    @MainActor
    static func render(to dir: String) throws {
        _ = NSApplication.shared
        let fm = FileManager.default
        try fm.createDirectory(atPath: dir, withIntermediateDirectories: true)

        // 示例余额数据（仅用于产品截图，非真实数据）。
        // 用 JSON 解码构造模型（模型无公开 memberwise init）。
        let store = BalanceStore()
        let dsJSON = """
        {"is_available": true, "balance_infos": [
          {"currency": "CNY", "total_balance": "59.17", "granted_balance": "0.00", "topped_up_balance": "59.17"},
          {"currency": "USD", "total_balance": "5.00", "granted_balance": "0.00", "topped_up_balance": "5.00"}
        ]}
        """
        store.deepseek = .loaded(try! JSONDecoder().decode(DeepSeekBalance.self, from: Data(dsJSON.utf8)))
        let volcJSON = """
        {"AccountID": 2100123456, "AvailableBalance": "63.08", "CashBalance": "63.08",
         "FreezeAmount": "0.00", "ArrearsBalance": "0.00", "CreditLimit": "0.00"}
        """
        store.volc = .loaded(try! JSONDecoder().decode(VolcResult.self, from: Data(volcJSON.utf8)))

        let panelSize = NSSize(width: 400, height: 480)

        store.filter = .all
        try renderView(BalancePanel(store: store), to: dir + "/screenshot-all.png", size: panelSize)

        store.filter = .deepseek
        try renderView(BalancePanel(store: store), to: dir + "/screenshot-deepseek.png", size: panelSize)

        store.filter = .volc
        try renderView(BalancePanel(store: store), to: dir + "/screenshot-volc.png", size: panelSize)

        // 智谱示例数据（Token 资源包余额 + GLM Coding Plan 配额）
        let zhipuBalanceJSON = """
        {"code": 200, "msg": "success", "rows": [
          {"tokenBalance": 125000000, "tokensMagnitude": 1, "status": "EFFECTIVE",
           "resourcePackageName": "GLM-4.6 资源包", "suitableModel": "glm-4.6"},
          {"tokenBalance": 5000, "tokensMagnitude": 1, "status": "EFFECTIVE",
           "resourcePackageName": "新用户体验包", "suitableModel": "glm-4.5"}
        ]}
        """
        let zhipuQuotaJSON = """
        {"code": 200, "msg": "success", "data": {"level": "GLM Coding Plan Plus", "limits": [
          {"type": "TOKENS_LIMIT", "unit": 3, "percentage": 12.5, "nextResetTime": "2026-08-20T10:00:00+08:00"},
          {"type": "TOKENS_LIMIT", "unit": 6, "percentage": 40.0, "nextResetTime": "2026-08-25T10:00:00+08:00"}
        ]}}
        """
        let zhipuAccountJSON = """
        {"code": 200, "msg": "Operation successful", "success": true, "data": {
          "balance": 99.98, "rechargeAmount": 100.0, "giveAmount": 0.0,
          "totalSpendAmount": 0.02, "todaySpendAmount": 0.02,
          "availableBalance": 99.98, "frozenBalance": 0.0,
          "creditStatus": "NOT_OPEN", "modelSpendAmountList": null, "isKA": false}}
        """
        let zhipuAccounts = try! JSONDecoder().decode(ZhipuTokenAccounts.self, from: Data(zhipuBalanceJSON.utf8))
        let zhipuQuota = try! JSONDecoder().decode(ZhipuQuota.self, from: Data(zhipuQuotaJSON.utf8))
        let zhipuAccount = try! JSONDecoder().decode(ZhipuAccountReport.self, from: Data(zhipuAccountJSON.utf8))
        store.zhipu = .loaded(ZhipuBalanceData(account: zhipuAccount, accounts: zhipuAccounts, quota: zhipuQuota))
        store.filter = .zhipu
        try renderView(BalancePanel(store: store), to: dir + "/screenshot-zhipu.png", size: panelSize)

        store.filter = .all
        try renderView(BalancePanel(store: store), to: dir + "/screenshot-all.png", size: panelSize)

        try renderView(SettingsView(), to: dir + "/screenshot-settings.png",
                       size: NSSize(width: 560, height: 460))

        print("screenshots rendered to \(dir)")
    }

    private static func renderView<V: View>(_ view: V, to path: String, size: NSSize) throws {
        let hosting = NSHostingView(rootView: view)
        // 按内容理想尺寸渲染（避免底部留白）；宽度用给定值，高度取内容高度
        let fit = hosting.fittingSize
        let useSize = NSSize(width: size.width,
                             height: fit.height > 0 ? min(size.height, fit.height) : size.height)
        hosting.frame = NSRect(origin: .zero, size: useSize)
        hosting.appearance = NSAppearance(named: .darkAqua)
        hosting.layoutSubtreeIfNeeded()
        guard let rep = hosting.bitmapImageRepForCachingDisplay(in: hosting.bounds) else {
            throw NSError(domain: "ScreenshotRenderer", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "bitmap rep 创建失败"])
        }
        hosting.cacheDisplay(in: hosting.bounds, to: rep)
        guard let png = rep.representation(using: .png, properties: [:]) else {
            throw NSError(domain: "ScreenshotRenderer", code: 2,
                          userInfo: [NSLocalizedDescriptionKey: "PNG 编码失败"])
        }
        try png.write(to: URL(fileURLWithPath: path))
    }
}
