import Foundation

/// 令牌（钥匙串）发生变化时发出的通知：设置窗口保存/清除后发出，面板据此自动刷新。
public extension Notification.Name {
    static let tokenCredentialsDidChange = Notification.Name("com.local.token.menu.credentialsDidChange")
}

/// 供应商枚举与展示名。
public enum Provider: String, CaseIterable, Identifiable, Sendable {
    case deepseek
    case volc
    case zhipu

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .deepseek: return "DeepSeek"
        case .volc: return "火山引擎"
        case .zhipu: return "智谱"
        }
    }

    public var accountName: String {
        switch self {
        case .deepseek: return KeychainStore.Account.deepseekAPIKey
        case .volc: return KeychainStore.Account.volcAccessKey
        case .zhipu: return KeychainStore.Account.zhipuAPIKey
        }
    }
}

/// 单边查询状态。
public enum AsyncState<T: Sendable>: Sendable {
    case idle
    case loading
    case loaded(T)
    case notConfigured
    case failed(String)
}

/// 面板过滤器：同时查看 / 分别查看。
public enum BalanceFilter: String, CaseIterable, Identifiable, Sendable {
    case all
    case deepseek
    case volc
    case zhipu

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .all: return "全部"
        case .deepseek: return "DeepSeek"
        case .volc: return "火山引擎"
        case .zhipu: return "智谱"
        }
    }
}

/// 全局余额状态。查询逻辑与 CLI 版 check_balance.py 一致，凭证来源：
/// 环境变量（优先，便于开发调试）→ 钥匙串（GUI 常规路径）。
@MainActor
public final class BalanceStore: ObservableObject {

    @Published public var deepseek: AsyncState<DeepSeekBalance> = .idle
    @Published public var volc: AsyncState<VolcResult> = .idle
    @Published public var zhipu: AsyncState<ZhipuBalanceData> = .idle
    @Published public var filter: BalanceFilter = .all
    @Published public var lastUpdated: Date?

    /// 凭证信息缓存：视图 body 渲染路径**绝不直接读钥匙串**（SecItemCopyMatching
    /// 会阻塞主线程等待 securityd / 权限确认，导致面板卡死）。
    /// 缓存在 refresh 时填充，body 只读这里。
    @Published public private(set) var deepseekCred = CredInfo(configured: false, masked: "(未设置)", source: "")
    @Published public private(set) var volcCred = CredInfo(configured: false, masked: "(未设置)", source: "")
    @Published public private(set) var zhipuCred = CredInfo(configured: false, masked: "(未设置)", source: "")

    public struct CredInfo: Sendable, Equatable {
        public let configured: Bool
        public let masked: String
        public let source: String
    }

    public init() {}

    public var isLoading: Bool {
        if case .loading = deepseek { return true }
        if case .loading = volc { return true }
        return false
    }

    public var anyConfigured: Bool {
        deepseekCred.configured || volcCred.configured || zhipuCred.configured
    }

    /// 两侧原始状态摘要（面板底部诊断行用）。
    public var debugStatus: String {
        func brief<T>(_ s: AsyncState<T>) -> String {
            switch s {
            case .idle: return "idle"
            case .loading: return "查询中…"
            case .loaded: return "已加载"
            case .notConfigured: return "未配置"
            case .failed(let m): return "失败:\(m)"
            }
        }
        return "DeepSeek: \(brief(deepseek)) · 火山: \(brief(volc)) · 智谱: \(brief(zhipu))"
    }

    // MARK: - 「全部」视图汇总

    /// DeepSeek CNY 总余额；未加载或没有 CNY 币种时为 nil。
    public var deepseekCNYTotal: Double? {
        guard case .loaded(let b) = deepseek,
              let info = b.balance_infos.first(where: { $0.currency == "CNY" }),
              let v = Double(info.total_balance) else { return nil }
        return v
    }

    /// 火山引擎可用余额；未加载或字段缺失时为 nil。
    public var volcAvailable: Double? {
        guard case .loaded(let r) = volc,
              let s = r.AvailableBalance, let v = Double(s) else { return nil }
        return v
    }

    /// 智谱现金余额（元，account 报告接口）；未加载/无数据显示 nil。
    public var zhipuCashBalance: Double? {
        guard case .loaded(let d) = zhipu else { return nil }
        return d.balance
    }

    /// 全部视图汇总：DeepSeek CNY 总余额 + 火山引擎可用余额 + 智谱现金余额。
    /// 只累加“已成功加载”的提供商；至少一家已加载才返回数值（失败/未配置的家
    /// 不计入，状态摘要行会显示各家状态供对照）。
    public var totalCNY: Double? {
        var total = 0.0
        var any = false
        if let d = deepseekCNYTotal { total += d; any = true }
        if let v = volcAvailable { total += v; any = true }
        if let z = zhipuCashBalance { total += z; any = true }
        return any ? total : nil
    }

    /// DeepSeek 状态摘要文本（「全部」视图用）。
    public var deepseekStatusText: String {
        switch deepseek {
        case .idle: return "未查询"
        case .loading: return "查询中…"
        case .notConfigured: return "未配置"
        case .failed: return "查询失败"
        case .loaded(let b): return b.is_available ? "可调用" : "余额不足"
        }
    }

    /// 火山引擎状态摘要文本。
    public var volcStatusText: String {
        switch volc {
        case .idle: return "未查询"
        case .loading: return "查询中…"
        case .notConfigured: return "未配置"
        case .failed: return "查询失败"
        case .loaded(let r): return (Double(r.ArrearsBalance ?? "0") ?? 0) > 0 ? "有欠费" : "正常"
        }
    }

    /// 智谱配额状态摘要（「全部」视图与概览行用）。
    public var zhipuStatusText: String {
        switch zhipu {
        case .idle: return "未查询"
        case .loading: return "查询中…"
        case .notConfigured: return "未配置"
        case .failed: return "查询失败"
        case .loaded(let d):
            if let balance = d.balance {
                return "现金余额 ¥\(String(format: "%.2f", balance))"
            }
            if let accounts = d.accounts, accounts.totalTokenBalance > 0 {
                return "Token 余额 \(formatTokenAmount(accounts.totalTokenBalance))"
            }
            if let quota = d.quota, let pct = ZhipuQuotaHelper.tokensWindowPercentage(quota) {
                return "5h 已用 \(ZhipuQuotaHelper.percent(pct))"
            }
            return d.accounts?.effectiveRows.first?.resourcePackageName ?? "可用"
        }
    }

    /// 智谱状态点着色：有余额绿；配额 70/90 阈值黄/红。
    public var zhipuPercentage: Double? {
        guard case .loaded(let d) = zhipu else { return nil }
        if d.balance != nil { return 0.0 }
        if let quota = d.quota {
            return ZhipuQuotaHelper.tokensWindowPercentage(quota)
        }
        if let accounts = d.accounts, accounts.totalTokenBalance > 0 { return 0.0 }
        return nil
    }

    // MARK: - 凭证

    private func env(_ names: [String]) -> String? {
        for name in names {
            if let v = ProcessInfo.processInfo.environment[name], !v.isEmpty {
                return v
            }
        }
        return nil
    }

    /// 后台读钥匙串。SecItemCopyMatching 可能触发授权弹窗并阻塞等待用户确认，
    /// 绝不能在主线程调用（会卡死 UI / 面板渲染）。这里用后台任务执行。
    private func keychainAsync(_ account: String) async -> String? {
        await Task.detached(priority: .userInitiated) {
            KeychainStore.load(account)
        }.value
    }

    /// body 渲染路径用：返回缓存的凭证信息（不触碰钥匙串）。
    public func credInfo(for provider: Provider) -> CredInfo {
        switch provider {
        case .deepseek: return deepseekCred
        case .volc: return volcCred
        case .zhipu: return zhipuCred
        }
    }

    // MARK: - 刷新

    /// 视图无关的刷新任务：SwiftUI 的 `.task` 会随视图更新/隐藏被取消，
    /// 导致进行中的网络请求抛 CancellationError。这里由 store 自己持有 Task，
    /// 与视图生命周期完全解耦。
    private var refreshTask: Task<Void, Never>?

    /// 刷新入口（供视图调用）。force 时无视缓存直接全量刷新。
    public func kickRefresh(force: Bool = false) {
        // 已有刷新任务在跑时直接复用（不取消）。面板 onAppear 与窗口 becomeKey
        // 会几乎同时各触发一次；若互相 cancel，进行中的网络请求会全部失败。
        if refreshTask != nil {
            DebugLog.log("kickRefresh: reuse running task (force=\(force))")
            return
        }
        refreshTask = Task { [weak self] in
            guard let self else { return }
            if force {
                await self.refreshAll()
            } else {
                await self.refreshIfStale()
            }
            self.refreshTask = nil
        }
    }

    public func refreshIfStale(maxAge: TimeInterval = 30) async {
        let fresh = lastUpdated.map { Date().timeIntervalSince($0) < maxAge } ?? false
        let allLoaded: Bool = {
            if case .loaded = deepseek, case .loaded = volc { return true }
            return false
        }()
        DebugLog.log("refreshIfStale fresh=\(fresh) allLoaded=\(allLoaded)")
        // 只有"两侧都有新鲜数据"才跳过；未配置/失败/单侧缺失都会在下次触发时重查，
        // 这样在设置里保存令牌后，重开面板或收到变更通知就能立刻拉到数据。
        if fresh && allLoaded { return }
        await refreshAll()
    }

    public func refreshAll() async {
        guard !refreshInFlight else {
            DebugLog.log("refreshAll skipped (already refreshing)")
            return
        }
        refreshInFlight = true
        defer { refreshInFlight = false }
        DebugLog.log("refreshAll start")
        lastRefreshFailedMessage = nil
        isBackgroundRefreshing = hasLoadedData
        defer { isBackgroundRefreshing = false }
        await refresh(.deepseek)
        await refresh(.volc)
        await refresh(.zhipu)
        DebugLog.log("refreshAll done")
    }

    private var refreshInFlight = false

    /// 后台刷新中：已有上次数据时，刷新期间仍显示旧数据（不切 loading），
    /// UI 用此标志提示"刷新中"。
    @Published public private(set) var isBackgroundRefreshing = false

    /// 最近一次后台刷新失败提示：有上次数据可显示时非空（数据未丢失）。
    @Published public private(set) var lastRefreshFailedMessage: String?

    /// 是否已有可显示的加载结果（stale-while-revalidate 的依据）。
    private var hasLoadedData: Bool {
        if case .loaded = deepseek { return true }
        if case .loaded = volc { return true }
        return false
    }

    public func refresh(_ provider: Provider) async {
        switch provider {
        case .deepseek:
            // stale-while-revalidate：已有数据则刷新期间保持显示，失败也不覆盖
            let hasStaleData = { if case .loaded = deepseek { return true } else { return false } }()
            if !hasStaleData { deepseek = .loading }
            let envKey = env(["DEEPSEEK_API_KEY"])
            let keychainKey = await keychainAsync(KeychainStore.Account.deepseekAPIKey)
            let key = envKey ?? keychainKey
            deepseekCred = CredInfo(configured: key != nil,
                                    masked: key.map(maskKey) ?? maskKey(""),
                                    source: envKey != nil ? "环境变量" : "钥匙串")
            guard let key else {
                DebugLog.log("deepseek: no credential -> notConfigured")
                deepseek = .notConfigured
                lastUpdated = Date()
                return
            }
            DebugLog.log("deepseek: querying (key len=\(key.count), stale=\(hasStaleData))")
            do {
                let b = try await DeepSeekClient().fetchBalance(apiKey: key)
                deepseek = .loaded(b)
                DebugLog.log("deepseek: loaded \(b.balance_infos.map { "\($0.currency)=\($0.total_balance)" })")
            } catch {
                if hasStaleData {
                    // 保留上次数据，仅提示刷新失败
                    DebugLog.log("deepseek: refresh failed, keeping stale data: \(error.localizedDescription)")
                    lastRefreshFailedMessage = "刷新失败，当前显示上次数据"
                } else {
                    deepseek = .failed(error.localizedDescription)
                    DebugLog.log("deepseek: failed \(error.localizedDescription)")
                }
            }
        case .volc:
            let hasStaleData = { if case .loaded = volc { return true } else { return false } }()
            if !hasStaleData { volc = .loading }
            let envAK = env(["VOLC_ACCESS_KEY", "VOLCENGINE_ACCESS_KEY"])
            let envSK = env(["VOLC_SECRET_KEY", "VOLCENGINE_SECRET_KEY"])
            let keychainAK = await keychainAsync(KeychainStore.Account.volcAccessKey)
            let keychainSK = await keychainAsync(KeychainStore.Account.volcSecretKey)
            let ak = envAK ?? keychainAK
            let sk = envSK ?? keychainSK
            volcCred = (ak != nil && sk != nil)
                ? CredInfo(configured: true,
                           masked: "\(maskKey(ak ?? "")) / \(maskKey(sk ?? ""))",
                           source: envAK != nil ? "环境变量" : "钥匙串")
                : CredInfo(configured: false, masked: maskKey(""), source: "")
            guard let ak, let sk else {
                DebugLog.log("volc: no credential -> notConfigured")
                volc = .notConfigured
                lastUpdated = Date()
                return
            }
            DebugLog.log("volc: querying (ak=\(ak.count) sk=\(sk.count), stale=\(hasStaleData))")
            do {
                let r = try await VolcClient().fetchBalance(accessKey: ak, secretKey: sk)
                volc = .loaded(r)
                DebugLog.log("volc: loaded Available=\(r.AvailableBalance ?? "nil")")
            } catch {
                if hasStaleData {
                    DebugLog.log("volc: refresh failed, keeping stale data: \(error.localizedDescription)")
                    lastRefreshFailedMessage = "刷新失败，当前显示上次数据"
                } else {
                    volc = .failed(error.localizedDescription)
                    DebugLog.log("volc: failed \(error.localizedDescription)")
                }
            }
        case .zhipu:
            let hasStaleData = { if case .loaded = zhipu { return true } else { return false } }()
            if !hasStaleData { zhipu = .loading }
            let envKey = env(["ZHIPU_API_KEY", "BIGMODEL_API_KEY"])
            let keychainKey = await keychainAsync(KeychainStore.Account.zhipuAPIKey)
            let key = envKey ?? keychainKey
            zhipuCred = CredInfo(configured: key != nil,
                                 masked: key.map(maskKey) ?? maskKey(""),
                                 source: envKey != nil ? "环境变量" : "钥匙串")
            guard let key else {
                DebugLog.log("zhipu: no credential -> notConfigured")
                zhipu = .notConfigured
                lastUpdated = Date()
                return
            }
            DebugLog.log("zhipu: querying (key len=\(key.count), stale=\(hasStaleData))")
            do {
                let result = try await ZhipuClient().fetchAll(apiKey: key)
                zhipu = .loaded(result)
                let bal = result.account?.data?.displayBalance.map { String(format: "%.2f", $0) } ?? "nil"
                DebugLog.log("zhipu: loaded balance=\(bal) accounts=\(result.accounts?.effectiveRows.count ?? 0) quota=\(result.quota == nil ? "none" : "ok")")
            } catch {
                if hasStaleData {
                    DebugLog.log("zhipu: refresh failed, keeping stale data: \(error.localizedDescription)")
                    lastRefreshFailedMessage = "刷新失败，当前显示上次数据"
                } else {
                    zhipu = .failed(error.localizedDescription)
                    DebugLog.log("zhipu: failed \(error.localizedDescription)")
                }
            }
        }
        lastUpdated = Date()
    }
}

// MARK: - 智谱组合数据（Token 余额 + 可选 Coding Plan 配额）

public struct ZhipuBalanceData: Equatable, Sendable {
    /// 现金账户余额（query-customer-account-report，主数据）
    public let account: ZhipuAccountReport?
    /// Token 资源包（tokenAccounts，附加）
    public let accounts: ZhipuTokenAccounts?
    /// GLM Coding Plan 配额（附加）
    public let quota: ZhipuQuota?

    public init(account: ZhipuAccountReport? = nil,
                accounts: ZhipuTokenAccounts? = nil,
                quota: ZhipuQuota? = nil) {
        self.account = account
        self.accounts = accounts
        self.quota = quota
    }

    /// 现金余额（元）。
    public var balance: Double? { account?.data?.displayBalance }

    /// 资源配置按 effective/全量（无账户报告时使用）。
    public var effectiveAccounts: [ZhipuTokenAccount] {
        (accounts?.effectiveRows ?? [])
    }
}

/// Token 余额展示格式：数值较大时按万/亿缩写（如 125000000 -> "1.25亿"）。
public func formatTokenAmount(_ value: Double) -> String {
    let absValue = abs(value)
    if absValue >= 100_000_000 {
        return String(format: "%.2f亿", value / 100_000_000)
    }
    if absValue >= 10_000 {
        return String(format: "%.2f万", value / 10_000)
    }
    return String(format: "%.0f", value)
}

// MARK: - 智谱配额展示辅助（百分比/窗口提取逻辑，供 UI 与测试复用）

public enum ZhipuQuotaHelper {

    /// "12.5%" 格式（保留 1 位小数）。
    public static func percent(_ value: Double) -> String {
        String(format: "%.1f%%", value)
    }

    /// 5h Token 窗口（TOKENS_LIMIT unit=3）已用百分比；有则优先返回。
    public static func tokensWindowPercentage(_ quota: ZhipuQuota) -> Double? {
        firstLimit(quota, type: "TOKENS_LIMIT", unit: 3)?.percentage
            ?? firstLimit(quota, type: "TOKENS_LIMIT", unit: nil)?.percentage
    }

    /// 周配额（TOKENS_LIMIT unit=6）已用百分比。
    public static func weeklyPercentage(_ quota: ZhipuQuota) -> Double? {
        firstLimit(quota, type: "TOKENS_LIMIT", unit: 6)?.percentage
    }

    /// 时间额度（TIME_LIMIT）及其按模型 usage 明细。
    public static func timeLimit(_ quota: ZhipuQuota) -> (percentage: Double?, usage: [ZhipuUsageDetail])? {
        if let limit = firstLimit(quota, type: "TIME_LIMIT", unit: nil) {
            return (limit.percentage, limit.usageDetails ?? [])
        }
        return nil
    }

    public static func firstLimit(_ quota: ZhipuQuota, type: String, unit: Int?) -> ZhipuLimit? {
        for limit in quota.data?.limits ?? [] {
            if limit.type == type && (unit == nil || limit.unit == unit) {
                return limit
            }
        }
        return nil
    }
}
