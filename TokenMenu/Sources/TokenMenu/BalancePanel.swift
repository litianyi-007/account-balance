import AppKit
import SwiftUI
import TokenCore

/// 菜单栏点击后弹出的余额面板。
///
/// 交互设计：
/// - 默认“同时查看”：DeepSeek 与火山引擎各一张卡片，上下排列；
/// - 顶部“全部 / DeepSeek / 火山引擎”分段控件可“分别查看”某一侧；
/// - 每张卡片可展开/收起明细（DeepSeek 多币种构成、火山引擎各余额科目）；
/// - 打开面板自动刷新（30 秒内有缓存则不重复请求），右上角可手动刷新；
/// - 齿轮按钮打开设置窗口，配置/更新 API 令牌（存入钥匙串）。
///
/// store 由 TokenMenuApp 持有（菜单栏标签与面板共享），面板刷新时菜单栏余额同步更新。
struct BalancePanel: View {

    @ObservedObject var store: BalanceStore

    var body: some View {
        VStack(spacing: 10) {
            header
            cards
            footer
        }
        .padding(14)
        // 只约束宽度，不约束高度：
        // 1. ScrollView 在 MenuBarExtra 窗口中的 ideal 高度为 0，会导致卡片区域不可见；
        // 2. 固定 height 的 FlexFrame 会在 MenuBarExtra 窗口布局中触发无限布局循环。
        // 因此内容用普通 VStack 排列，让窗口高度由内容自然撑开。
        .frame(width: 400)
        .onAppear {
            DebugLog.log("panel: onAppear fired")
            // 每次打开面板：先显示上次数据（store 状态未变），同时强制重新请求刷新
            store.kickRefresh(force: true)
        }
        // 设置窗口保存/清除令牌后 → 立即刷新（面板开着也能实时更新）
        .onReceive(NotificationCenter.default.publisher(for: .tokenCredentialsDidChange)) { _ in
            DebugLog.log("panel: credentials-did-change received")
            store.kickRefresh(force: true)
        }
        // 面板窗口重新成为 key（再次点开）→ 强制刷新（与 onAppear 双触发时复用同一任务）
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didBecomeKeyNotification)) { _ in
            DebugLog.log("panel: window became key")
            store.kickRefresh(force: true)
        }
    }

    // MARK: - 头部

    private var header: some View {
        VStack(spacing: 10) {
            HStack(spacing: 8) {
                Image(nsImage: TokenIcon.appIcon(size: 24))
                    .frame(width: 24, height: 24)
                    .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
                Text("Token")
                    .font(.system(.headline, design: .rounded))
                    .foregroundStyle(.primary)
                    .lineLimit(1)
                Spacer()
                Button {
                    DebugLog.log("panel: manual refresh tapped")
                    store.kickRefresh(force: true)
                } label: {
                    if store.isLoading || store.isBackgroundRefreshing {
                        ProgressView().controlSize(.small)
                    } else {
                        Image(systemName: "arrow.clockwise")
                    }
                }
                .help("刷新余额")

                Button(action: SettingsWindowController.open) {
                    Image(systemName: "gearshape")
                }
                .help("设置令牌")
            }

            Picker("", selection: $store.filter) {
                ForEach(BalanceFilter.allCases) { f in
                    Text(f.title).tag(f)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
        }
    }

    // MARK: - 卡片

    /// 三个 tab 的分工：
    /// - 「全部」：余额汇总总览 —— 两侧 CNY 合计 + 每侧一行概览（状态点 / 主余额），
    ///   点击某一行即聚焦到该侧（切换到对应 tab 看完整卡片）；
    /// - 「DeepSeek」/「火山引擎」：该侧完整余额卡片（主余额 + 构成 + 可展开明细）。
    @ViewBuilder
    private var cards: some View {
        // 不用 ScrollView：它在 MenuBarExtra 窗口中 ideal 高度为 0，
        // 会把卡片区域压没。内容不长，直接 VStack 排列。
        VStack(spacing: 10) {
            switch store.filter {
            case .all:
                SummaryCard(store: store)
                ProviderSummaryRow(provider: .deepseek, store: store)
                ProviderSummaryRow(provider: .volc, store: store)
                ProviderSummaryRow(provider: .zhipu, store: store)
                if !store.anyConfigured {
                    WelcomeCard()
                }
            case .deepseek:
                DeepSeekCardView(store: store)
            case .volc:
                VolcCardView(store: store)
            case .zhipu:
                ZhipuCardView(store: store)
            }
        }
    }

    // MARK: - 底部

    private var footer: some View {
        VStack(spacing: 4) {
            HStack {
                if store.isBackgroundRefreshing {
                    Label("正在更新…", systemImage: "arrow.triangle.2.circlepath")
                        .foregroundStyle(.secondary)
                } else if let t = store.lastUpdated {
                    Label("上次更新 \(t.formatted(date: .omitted, time: .standard))", systemImage: "clock")
                } else {
                    Text("尚未查询")
                }
                Spacer()
                Text("点击卡片可展开明细")
                    .foregroundStyle(.tertiary)
                Spacer()
                Button {
                    NSApp.terminate(nil)
                } label: {
                    Image(systemName: "power")
                        .foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
                .help("退出 Token")
            }
            // 后台刷新失败但保留有上次数据时的提示
            if let msg = store.lastRefreshFailedMessage {
                Label(msg, systemImage: "exclamationmark.triangle")
                    .font(.caption2)
                    .foregroundStyle(.orange)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            // 诊断行：显示两侧原始状态，便于定位问题（正式版可保留，信息量有用）
            Text(store.debugStatus)
                .font(.caption2)
                .foregroundStyle(.tertiary)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.caption)
        .foregroundStyle(.secondary)
    }

    private func openSettings() {
        SettingsWindowController.open()
    }
}

// MARK: - 「全部」视图：余额汇总

/// 「全部」tab 顶部的汇总卡：两侧 CNY 合计 + 状态摘要。
struct SummaryCard: View {
    @ObservedObject var store: BalanceStore

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("余额汇总")
                    .font(.system(.subheadline, design: .rounded))
                    .fontWeight(.semibold)
                Spacer()
                Text("DeepSeek \(store.deepseekStatusText) · 火山 \(store.volcStatusText) · 智谱 \(store.zhipuStatusText)")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            HStack(alignment: .firstTextBaseline) {
                Text("¥")
                    .font(.system(.title, design: .rounded)).fontWeight(.semibold)
                    .foregroundStyle(.secondary)
                Text(totalText)
                    .font(.system(.title, design: .rounded)).fontWeight(.semibold)
                    .monospacedDigit()
                Text("CNY 合计")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Spacer()
                if store.isLoading {
                    ProgressView().controlSize(.small)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 0.5)
                )
        )
    }

    /// 两侧都有 CNY 数据时显示合计；任一侧缺失/未加载时显示占位。
    private var totalText: String {
        guard let total = store.totalCNY else { return "——" }
        return total.formatted(.number.precision(.fractionLength(2)))
    }
}

/// 「全部」tab 的单侧概览行：状态点 / 名称 / 状态 / 主余额。
/// 点击后聚焦到该侧（切换到对应 tab 查看完整卡片）。
struct ProviderSummaryRow: View {
    let provider: Provider
    @ObservedObject var store: BalanceStore

    var body: some View {
        Button {
            store.filter = provider == .deepseek ? .deepseek : .volc
        } label: {
            HStack(spacing: 10) {
                Circle().fill(info.color).frame(width: 8, height: 8)
                Text(provider.displayName)
                    .font(.system(.subheadline, design: .rounded))
                    .fontWeight(.semibold)
                    .foregroundStyle(.primary)
                Spacer()
                Text(info.status)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                Text(info.amount)
                    .font(.system(.headline, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(.primary)
                Image(systemName: "chevron.right")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
            }
            .padding(12)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Color(nsColor: .controlBackgroundColor))
                    .overlay(
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 0.5)
                    )
            )
        }
        .buttonStyle(.plain)
        .help("查看\(provider.displayName)余额明细")
    }

    private struct RowInfo {
        let color: Color
        let status: String
        let amount: String
    }

    private var info: RowInfo {
        switch provider {
        case .deepseek:
            switch store.deepseek {
            case .idle, .loading:
                return RowInfo(color: .orange, status: "查询中…", amount: "——")
            case .notConfigured:
                return RowInfo(color: .gray, status: "未配置", amount: "——")
            case .failed:
                return RowInfo(color: .red, status: "查询失败", amount: "——")
            case .loaded(let b):
                let info = b.balance_infos.first { $0.currency == "CNY" } ?? b.balance_infos.first
                let amount = info.map { ($0.currency == "CNY" ? "¥" : "$") + $0.total_balance } ?? "——"
                return RowInfo(color: b.is_available ? .green : .yellow,
                               status: b.is_available ? "可调用" : "余额不足",
                               amount: amount)
            }
        case .volc:
            switch store.volc {
            case .idle, .loading:
                return RowInfo(color: .orange, status: "查询中…", amount: "——")
            case .notConfigured:
                return RowInfo(color: .gray, status: "未配置", amount: "——")
            case .failed:
                return RowInfo(color: .red, status: "查询失败", amount: "——")
            case .loaded(let r):
                let arrears = Double(r.ArrearsBalance ?? "0") ?? 0
                let amount = r.AvailableBalance.map { "¥" + $0 } ?? "——"
                return RowInfo(color: arrears > 0 ? .red : .green,
                               status: arrears > 0 ? "有欠费" : "正常",
                               amount: amount)
            }
        case .zhipu:
            switch store.zhipu {
            case .idle, .loading:
                return RowInfo(color: .orange, status: "查询中…", amount: "——")
            case .notConfigured:
                return RowInfo(color: .gray, status: "未配置", amount: "——")
            case .failed:
                return RowInfo(color: .red, status: "查询失败", amount: "——")
            case .loaded(let d):
                let color: Color = {
                    if d.balance != nil { return .green }
                    if let quota = d.quota,
                       let pct = ZhipuQuotaHelper.tokensWindowPercentage(quota) {
                        if pct >= 90 { return .red }
                        if pct >= 70 { return .yellow }
                    }
                    if let accounts = d.accounts, accounts.totalTokenBalance > 0 { return .green }
                    return .green
                }()
                let status = "现金余额"
                let amount = d.balance.map { "¥" + String(format: "%.2f", $0) }
                    ?? (d.accounts.flatMap { $0.totalTokenBalance > 0 ? formatTokenAmount($0.totalTokenBalance) : nil })
                    ?? (d.quota.flatMap { ZhipuQuotaHelper.tokensWindowPercentage($0) }
                        .map { "已用 " + ZhipuQuotaHelper.percent($0) } ?? "——")
                return RowInfo(color: color, status: status, amount: amount)
            }
        }
    }
}

// MARK: - 卡片外壳

struct CardShell<Content: View>: View {
    var title: String
    var subtitle: String?
    var dot: Color
    var dotLabel: String
    var content: Content

    init(title: String, subtitle: String? = nil, dot: Color, dotLabel: String,
         @ViewBuilder content: () -> Content) {
        self.title = title
        self.subtitle = subtitle
        self.dot = dot
        self.dotLabel = dotLabel
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Circle().fill(dot).frame(width: 8, height: 8)
                Text(title).font(.system(.subheadline, design: .rounded)).fontWeight(.semibold)
                Spacer()
                if let subtitle {
                    Text(subtitle).font(.caption).foregroundStyle(.secondary)
                }
                Text(dotLabel).font(.caption2).foregroundStyle(.secondary)
            }
            content
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 0.5)
                )
        )
    }
}

// MARK: - 状态行（加载 / 失败 / 未配置）

struct StateLine: View {
    let text: String
    var retry: (() -> Void)? = nil

    var body: some View {
        HStack(spacing: 8) {
            Text(text).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Spacer()
            if let retry {
                Button("重试", action: retry)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.vertical, 6)
    }
}

// MARK: - DeepSeek 卡片

struct DeepSeekCardView: View {
    @ObservedObject var store: BalanceStore

    private var cred: BalanceStore.CredInfo { store.credInfo(for: .deepseek) }

    var body: some View {
        Group {
            switch store.deepseek {
            case .idle, .loading:
                CardShell(title: "DeepSeek 开放平台", subtitle: cred.masked, dot: .orange, dotLabel: "查询中") {
                    HStack { ProgressView().controlSize(.small); Text("正在查询余额…").font(.callout).foregroundStyle(.secondary) }
                        .padding(.vertical, 4)
                }
            case .notConfigured:
                CardShell(title: "DeepSeek 开放平台", subtitle: cred.masked, dot: .gray, dotLabel: "未配置") {
                    HStack {
                        Text("尚未配置 API Key，去设置里填写后即可查询。")
                            .font(.callout).foregroundStyle(.secondary)
                        Spacer()
                        Button("去设置", action: SettingsWindowController.open)
                    }
                }
            case .failed(let message):
                CardShell(title: "DeepSeek 开放平台", subtitle: cred.masked, dot: .red, dotLabel: "失败") {
                    StateLine(text: message) { store.kickRefresh(force: true) }
                }
            case .loaded(let balance):
                loadedBody(balance)
            }
        }
    }

    private func loadedBody(_ balance: DeepSeekBalance) -> some View {
        let headline = headlineInfo(balance)
        return CardShell(
            title: "DeepSeek 开放平台",
            subtitle: cred.masked,
            dot: balance.is_available ? .green : .yellow,
            dotLabel: balance.is_available ? "可调用" : "余额不足"
        ) {
            HStack(alignment: .firstTextBaseline) {
                Text(headline.symbol)
                    .font(.system(.title2, design: .rounded)).fontWeight(.semibold)
                    .foregroundStyle(.secondary)
                Text(headline.total)
                    .font(.system(.title2, design: .rounded)).fontWeight(.semibold)
                Spacer()
                Text("可用额度")
                    .font(.caption).foregroundStyle(.secondary)
            }
            HStack(spacing: 12) {
                Text("赠送 \(headline.symbol)\(headline.granted)")
                Text("充值 \(headline.symbol)\(headline.toppedUp)")
                Spacer()
            }
            .font(.caption)
            .foregroundStyle(.secondary)

            if balance.balance_infos.count > 1 || !balance.is_available {
                DisclosureGroup("明细") {
                    VStack(alignment: .leading, spacing: 6) {
                        if !balance.is_available {
                            Label("余额不足，API 可能无法调用", systemImage: "exclamationmark.triangle")
                                .font(.caption).foregroundStyle(.orange)
                        }
                        ForEach(balance.balance_infos) { info in
                            HStack {
                                Text(info.currency).fontWeight(.semibold).frame(width: 44, alignment: .leading)
                                Text("总 \(info.total_balance)")
                                Spacer()
                                Text("赠送 \(info.granted_balance) · 充值 \(info.topped_up_balance)")
                            }
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        }
                    }
                    .padding(.top, 2)
                }
                .font(.caption)
            }
        }
    }

    private func headlineInfo(_ balance: DeepSeekBalance) -> (symbol: String, total: String, granted: String, toppedUp: String) {
        let info = balance.balance_infos.first { $0.currency == "CNY" } ?? balance.balance_infos.first
        let symbol = info?.currency == "CNY" ? "¥" : "$"
        return (symbol, info?.total_balance ?? "—", info?.granted_balance ?? "—", info?.topped_up_balance ?? "—")
    }
}

// MARK: - 火山引擎卡片

struct VolcCardView: View {
    @ObservedObject var store: BalanceStore

    private var cred: BalanceStore.CredInfo { store.credInfo(for: .volc) }

    var body: some View {
        Group {
            switch store.volc {
            case .idle, .loading:
                CardShell(title: "火山引擎", subtitle: cred.masked, dot: .orange, dotLabel: "查询中") {
                    HStack { ProgressView().controlSize(.small); Text("正在查询余额…").font(.callout).foregroundStyle(.secondary) }
                        .padding(.vertical, 4)
                }
            case .notConfigured:
                CardShell(title: "火山引擎", subtitle: cred.masked, dot: .gray, dotLabel: "未配置") {
                    HStack {
                        Text("尚未配置 AK/SK，去设置里填写后即可查询。")
                            .font(.callout).foregroundStyle(.secondary)
                        Spacer()
                        Button("去设置", action: SettingsWindowController.open)
                    }
                }
            case .failed(let message):
                CardShell(title: "火山引擎", subtitle: cred.masked, dot: .red, dotLabel: "失败") {
                    StateLine(text: message) { store.kickRefresh(force: true) }
                }
            case .loaded(let result):
                loadedBody(result)
            }
        }
    }

    private func loadedBody(_ r: VolcResult) -> some View {
        let arrears = Double(r.ArrearsBalance ?? "0") ?? 0
        return CardShell(
            title: "火山引擎",
            subtitle: cred.masked,
            dot: arrears > 0 ? .red : .green,
            dotLabel: arrears > 0 ? "有欠费" : "正常"
        ) {
            HStack(alignment: .firstTextBaseline) {
                Text("¥").font(.system(.title2, design: .rounded)).fontWeight(.semibold).foregroundStyle(.secondary)
                Text(r.AvailableBalance ?? "—")
                    .font(.system(.title2, design: .rounded)).fontWeight(.semibold)
                Spacer()
                Text("可用余额")
                    .font(.caption).foregroundStyle(.secondary)
            }
            HStack(spacing: 12) {
                Text("现金 \(r.CashBalance ?? "—")")
                Text("冻结 \(r.FreezeAmount ?? "—")")
                Text("欠费 \(r.ArrearsBalance ?? "—")")
                Spacer()
            }
            .font(.caption)
            .foregroundStyle(.secondary)

            HStack(spacing: 12) {
                Label("信用额度 ¥\(r.CreditLimit ?? "—")", systemImage: "creditcard")
                Spacer()
            }
            .font(.caption)
            .foregroundStyle(.secondary)

            DisclosureGroup("明细") {
                VStack(alignment: .leading, spacing: 6) {
                    if arrears > 0 {
                        Label("存在欠费，请及时处理", systemImage: "exclamationmark.triangle")
                            .font(.caption).foregroundStyle(.red)
                    }
                    fieldRow("账户ID", r.AccountID.map(String.init) ?? "—")
                    fieldRow("可用余额 AvailableBalance", r.AvailableBalance ?? "—")
                    fieldRow("现金余额 CashBalance", r.CashBalance ?? "—")
                    fieldRow("冻结金额 FreezeAmount", r.FreezeAmount ?? "—")
                    fieldRow("欠费金额 ArrearsBalance", r.ArrearsBalance ?? "—")
                    fieldRow("信用额度 CreditLimit", r.CreditLimit ?? "—")
                }
                .padding(.top, 2)
            }
            .font(.caption)
        }
    }

    private func fieldRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).foregroundStyle(.secondary)
            Spacer()
            Text(value).fontWeight(.medium)
        }
        .font(.caption)
    }
}

// MARK: - 未配置时的引导卡

struct WelcomeCard: View {
    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: "key.horizontal")
                .font(.title2)
                .foregroundStyle(.secondary)
            Text("尚未配置任何令牌")
                .font(.system(.headline, design: .rounded))
            Text("点击右上角齿轮，把 DeepSeek API Key 与火山引擎 AK/SK 存入本机钥匙串，即可查看两边余额。")
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 18)
        .background(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 0.5)
                )
        )
    }
}

// MARK: - 智谱卡片

struct ZhipuCardView: View {
    @ObservedObject var store: BalanceStore

    private var cred: BalanceStore.CredInfo { store.credInfo(for: .zhipu) }

    var body: some View {
        Group {
            switch store.zhipu {
            case .idle, .loading:
                CardShell(title: "智谱开放平台", subtitle: cred.masked, dot: .orange, dotLabel: "查询中") {
                    HStack { ProgressView().controlSize(.small); Text("正在查询配额…").font(.callout).foregroundStyle(.secondary) }
                        .padding(.vertical, 4)
                }
            case .notConfigured:
                CardShell(title: "智谱开放平台", subtitle: cred.masked, dot: .gray, dotLabel: "未配置") {
                    HStack {
                        Text("尚未配置 API Key，去设置里填写后即可查询配额。")
                            .font(.callout).foregroundStyle(.secondary)
                        Spacer()
                        Button("去设置", action: SettingsWindowController.open)
                    }
                }
            case .failed(let message):
                CardShell(title: "智谱开放平台", subtitle: cred.masked, dot: .red, dotLabel: "失败") {
                    StateLine(text: message) { store.kickRefresh(force: true) }
                }
            case .loaded(let quota):
                loadedBody(quota)
            }
        }
    }

    private func loadedBody(_ data: ZhipuBalanceData) -> some View {
        let balance = data.balance
        let account = data.account?.data
        let accounts = data.effectiveAccounts
        let accountsTotal = accounts.reduce(0) { $0 + ($1.tokenBalance ?? 0) }
        let quota = data.quota
        let pct = quota.flatMap { ZhipuQuotaHelper.tokensWindowPercentage($0) }
        let level = quota?.data?.level
        let pctColor: Color = {
            guard let pct else { return .green }
            if pct >= 90 { return .red }
            if pct >= 70 { return .yellow }
            return .green
        }()
        return CardShell(
            title: "智谱开放平台",
            subtitle: cred.masked,
            dot: pctColor,
            dotLabel: level.map { "档位 \($0)" } ?? "可用"
        ) {
            HStack(alignment: .firstTextBaseline) {
                Text(balance.map { "¥" + String(format: "%.2f", $0) } ?? "——")
                    .font(.system(.title2, design: .rounded)).fontWeight(.semibold)
                    .foregroundStyle(balance != nil ? Color.primary : .secondary)
                Spacer()
                Text("现金余额")
                    .font(.caption).foregroundStyle(.secondary)
            }
            HStack(spacing: 12) {
                if let recharge = account?.rechargeAmount {
                    Text("充值 ¥\(String(format: "%.2f", recharge))")
                }
                if let give = account?.giveAmount, give > 0 {
                    Text("赠送 ¥\(String(format: "%.2f", give))")
                }
                if let spend = account?.totalSpendAmount {
                    Text("已消费 ¥\(String(format: "%.2f", spend))")
                }
                if let frozen = account?.frozenBalance, frozen > 0 {
                    Text("冻结 ¥\(String(format: "%.2f", frozen))")
                }
                if account?.rechargeAmount == nil && account?.totalSpendAmount == nil {
                    if let pct {
                        Text("5h 已用 \(ZhipuQuotaHelper.percent(pct))")
                            .foregroundStyle(pctColor)
                    } else if accountsTotal > 0 {
                        Text("Token 资源包 \(formatTokenAmount(accountsTotal))")
                    } else {
                        Text("资源包 \(accounts.count) 个")
                    }
                }
                Spacer()
            }
            .font(.caption)
            .foregroundStyle(.secondary)

            DisclosureGroup("明细") {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(accountRowItems(account, accounts: accounts)) { row in
                        fieldRow(row.label, row.value)
                    }
                    if let quota {
                        ForEach(detailRows(quota)) { row in
                            fieldRow(row.label, row.value)
                        }
                    }
                    Text("余额为智谱现金账户余额（query-customer-account-report）· 资源包/配额为附加信息")
                        .font(.caption2).foregroundStyle(.tertiary)
                }
                .padding(.top, 2)
            }
            .font(.caption)
        }
    }

    private struct DetailRow: Identifiable {
        let id = UUID()
        let label: String
        let value: String
    }

    private func accountRowItems(_ account: ZhipuAccountData?,
                                 accounts: [ZhipuTokenAccount]) -> [DetailRow] {
        var rows: [DetailRow] = []
        if let account {
            if let v = account.balance { rows.append(DetailRow(label: "余额", value: "¥\(fmt(v))")) }
            if let v = account.availableBalance { rows.append(DetailRow(label: "可用余额", value: "¥\(fmt(v))")) }
            if let v = account.rechargeAmount { rows.append(DetailRow(label: "充值金额", value: "¥\(fmt(v))")) }
            if let v = account.giveAmount, v > 0 { rows.append(DetailRow(label: "赠送金额", value: "¥\(fmt(v))")) }
            if let v = account.totalSpendAmount { rows.append(DetailRow(label: "总消费", value: "¥\(fmt(v))")) }
            if let v = account.todaySpendAmount { rows.append(DetailRow(label: "今日消费", value: "¥\(fmt(v))")) }
            if let v = account.frozenBalance, v > 0 { rows.append(DetailRow(label: "冻结金额", value: "¥\(fmt(v))")) }
            if let s = account.creditStatus { rows.append(DetailRow(label: "信用状态", value: s)) }
            for model in account.modelSpendAmountList ?? [] {
                rows.append(DetailRow(label: "  模型 \(model.modelCode ?? "?")",
                                      value: model.spendAmount.map { "¥\(fmt($0))" } ?? "—"))
            }
        }
        if !accounts.isEmpty {
            rows.append(DetailRow(label: "Token 资源包", value: "\(accounts.count) 个"))
        }
        for account in accounts {
            let magnitude = account.tokensMagnitude.map { "×\(formatTokenAmount($0))" } ?? ""
            rows.append(DetailRow(
                label: account.resourcePackageName ?? "未命名资源包",
                value: [account.tokenBalance.map { formatTokenAmount($0) } ?? "0", magnitude, account.status ?? ""]
                    .joined(separator: " ")))
            if let model = account.suitableModel {
                rows.append(DetailRow(label: "  适用模型", value: model))
            }
        }
        return rows
    }

    private func fmt(_ v: Double) -> String { String(format: "%.2f", v) }

    private func accountRows(_ accounts: [ZhipuTokenAccount]) -> [DetailRow] {
        var rows: [DetailRow] = []
        if accounts.isEmpty {
            rows.append(DetailRow(label: "资源包", value: "无有效 Token 资源包"))
        }
        for account in accounts {
            let magnitude = account.tokensMagnitude.map { "×\(formatTokenAmount($0))" } ?? ""
            rows.append(DetailRow(
                label: account.resourcePackageName ?? "未命名资源包",
                value: [account.tokenBalance.map { formatTokenAmount($0) } ?? "0", magnitude, account.status ?? ""]
                    .joined(separator: " ")))
            if let model = account.suitableModel {
                rows.append(DetailRow(label: "  适用模型", value: model))
            }
        }
        return rows
    }

    private func detailRows(_ q: ZhipuQuota) -> [DetailRow] {
        var rows: [DetailRow] = []
        if let level = q.data?.level {
            rows.append(DetailRow(label: "套餐档位", value: level))
        }
        for limit in q.data?.limits ?? [] {
            let text = [
                limit.percentage.map { "已用 " + ZhipuQuotaHelper.percent($0) } ?? "—",
                limit.nextResetTime.map { "重置 \($0)" },
            ].compactMap { $0 }.joined(separator: " · ")
            rows.append(DetailRow(label: limitName(limit), value: text))
            for detail in limit.usageDetails ?? [] {
                rows.append(DetailRow(
                    label: "  模型 \(detail.modelCode ?? "?")",
                    value: detail.usage.map { "\($0)%" } ?? "—"))
            }
        }
        return rows
    }

    private func limitName(_ limit: ZhipuLimit) -> String {
        switch limit.type {
        case "TOKENS_LIMIT":
            if limit.unit == 3 { return "5h Token 窗口" }
            if limit.unit == 6 { return "周配额" }
            return "Token 额度"
        case "TIME_LIMIT":
            return "时间额度"
        default:
            return limit.type ?? "额度"
        }
    }

    private func fieldRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).foregroundStyle(.secondary)
            Spacer()
            Text(value).fontWeight(.medium)
        }
        .font(.caption)
    }
}
