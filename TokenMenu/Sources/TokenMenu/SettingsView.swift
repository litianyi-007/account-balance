import SwiftUI
import TokenCore

/// 设置窗口：配置 DeepSeek / 火山引擎令牌。
/// 令牌只写进本机钥匙串（KeychainStore），输入框为安全文本框（SecureField），
/// 展示时永远掩码；提供单边“测试连接”以即时验证令牌有效性。
struct SettingsView: View {

    @State private var dsKey = ""
    @State private var volcAK = ""
    @State private var volcSK = ""
    @State private var zhipuKey = ""
    @State private var dsTest: TestOutcome?
    @State private var volcTest: TestOutcome?
    @State private var zhipuTest: TestOutcome?
    @State private var saveNote: String?

    enum TestOutcome: Equatable {
        case ok(String)
        case fail(String)
    }

    var body: some View {
        Form {
            Section {
                LabeledContent("DeepSeek API Key") {
                    SecureField("sk-…", text: $dsKey)
                        .textFieldStyle(.roundedBorder)
                        .frame(width: 300)
                }
                statusLine(
                    configured: KeychainStore.load(KeychainStore.Account.deepseekAPIKey),
                    test: dsTest
                )
                HStack {
                    Button("测试连接") { testDeepSeek() }
                    Button("保存到钥匙串") { saveDeepSeek() }
                    if KeychainStore.load(KeychainStore.Account.deepseekAPIKey) != nil {
                        Button("清除", role: .destructive) {
                            KeychainStore.delete(KeychainStore.Account.deepseekAPIKey)
                            saveNote = "已清除 DeepSeek 令牌"
                            notifyCredentialsChanged()
                        }
                    }
                }
            } header: {
                Text("DeepSeek 开放平台")
            } footer: {
                Text("API Key 在 https://platform.deepseek.com → API Keys 创建。")
            }

            Section {
                LabeledContent("AccessKey ID") {
                    SecureField("AKLT…", text: $volcAK)
                        .textFieldStyle(.roundedBorder)
                        .frame(width: 300)
                }
                LabeledContent("Secret Key") {
                    SecureField("…", text: $volcSK)
                        .textFieldStyle(.roundedBorder)
                        .frame(width: 300)
                }
                statusLine(
                    configured: KeychainStore.load(KeychainStore.Account.volcAccessKey),
                    test: volcTest
                )
                HStack {
                    Button("测试连接") { testVolc() }
                    Button("保存到钥匙串") { saveVolc() }
                    if KeychainStore.load(KeychainStore.Account.volcAccessKey) != nil {
                        Button("清除", role: .destructive) {
                            KeychainStore.delete(KeychainStore.Account.volcAccessKey)
                            KeychainStore.delete(KeychainStore.Account.volcSecretKey)
                            saveNote = "已清除火山引擎令牌"
                            notifyCredentialsChanged()
                        }
                    }
                }
            } header: {
                Text("火山引擎")
            } footer: {
                Text("AK/SK 在 https://console.volcengine.com/iam/keymanage 创建；查询余额需费用中心只读权限。")
            }

            Section {
                LabeledContent("API Key") {
                    SecureField("…", text: $zhipuKey)
                        .textFieldStyle(.roundedBorder)
                        .frame(width: 300)
                }
                statusLine(
                    configured: KeychainStore.load(KeychainStore.Account.zhipuAPIKey),
                    test: zhipuTest
                )
                HStack {
                    Button("测试连接") { testZhipu() }
                    Button("保存到钥匙串") { saveZhipu() }
                    if KeychainStore.load(KeychainStore.Account.zhipuAPIKey) != nil {
                        Button("清除", role: .destructive) {
                            KeychainStore.delete(KeychainStore.Account.zhipuAPIKey)
                            saveNote = "已清除智谱令牌"
                            notifyCredentialsChanged()
                        }
                    }
                }
            } header: {
                Text("智谱开放平台（bigmodel.cn）")
            } footer: {
                Text("API Key 在 https://open.bigmodel.cn/userkey/apikey 创建；查询的是 GLM Coding Plan 配额（智谱无公开余额 API）。")
            }

            Section {
                if let saveNote {
                    HStack {
                        Image(systemName: "info.circle")
                        Text(saveNote)
                        Spacer()
                    }
                    .font(.caption)
                }
                HStack {
                    Text("说明")
                    Spacer()
                    Text("令牌只保存在本机钥匙串，不写入磁盘明文、不随应用分发。")
                        .foregroundStyle(.secondary)
                }
            }
        }
        .formStyle(.grouped)
        .frame(width: 560, height: 460)
    }

    private func statusLine(configured: String?, test: TestOutcome?) -> some View {
        HStack(spacing: 8) {
            if let configured {
                Label("已配置 \(maskKey(configured))", systemImage: "checkmark.circle.fill")
                    .foregroundStyle(.green)
            } else {
                Label("未配置", systemImage: "circle.dashed")
                    .foregroundStyle(.secondary)
            }
            if let test {
                switch test {
                case .ok(let msg):
                    Label(msg, systemImage: "checkmark.seal.fill").foregroundStyle(.green)
                case .fail(let msg):
                    Label(msg, systemImage: "xmark.seal.fill").foregroundStyle(.red)
                }
            }
            Spacer()
        }
        .font(.caption)
    }

    // MARK: - 测试连接

    private func testDeepSeek() {
        let key = dsKey.isEmpty ? KeychainStore.load(KeychainStore.Account.deepseekAPIKey) : dsKey
        guard let key, !key.isEmpty else {
            dsTest = .fail("请先填写 API Key")
            return
        }
        dsTest = nil
        Task {
            do {
                let b = try await DeepSeekClient().fetchBalance(apiKey: key)
                dsTest = .ok("连接成功，余额 \(b.balance_infos.first?.total_balance ?? "?") \(b.balance_infos.first?.currency ?? "")")
            } catch {
                dsTest = .fail(error.localizedDescription)
            }
        }
    }

    private func testVolc() {
        let ak = volcAK.isEmpty ? KeychainStore.load(KeychainStore.Account.volcAccessKey) : volcAK
        let sk = volcSK.isEmpty ? KeychainStore.load(KeychainStore.Account.volcSecretKey) : volcSK
        guard let ak, !ak.isEmpty, let sk, !sk.isEmpty else {
            volcTest = .fail("请先填写 AK / SK")
            return
        }
        volcTest = nil
        Task {
            do {
                let r = try await VolcClient().fetchBalance(accessKey: ak, secretKey: sk)
                volcTest = .ok("连接成功，可用余额 \(r.AvailableBalance ?? "?")")
            } catch {
                volcTest = .fail(error.localizedDescription)
            }
        }
    }

    // MARK: - 保存

    private func saveDeepSeek() {
        guard !dsKey.isEmpty else {
            saveNote = "DeepSeek API Key 为空，未保存"
            return
        }
        if KeychainStore.save(dsKey, account: KeychainStore.Account.deepseekAPIKey) {
            saveNote = "DeepSeek 令牌已保存到钥匙串"
            dsKey = ""
            notifyCredentialsChanged()
        } else {
            saveNote = "钥匙串写入失败"
        }
    }

    private func saveVolc() {
        guard !volcAK.isEmpty, !volcSK.isEmpty else {
            saveNote = "AK/SK 不能为空，未保存"
            return
        }
        if KeychainStore.save(volcAK, account: KeychainStore.Account.volcAccessKey),
           KeychainStore.save(volcSK, account: KeychainStore.Account.volcSecretKey) {
            saveNote = "火山引擎令牌已保存到钥匙串"
            volcAK = ""
            volcSK = ""
            notifyCredentialsChanged()
        } else {
            saveNote = "钥匙串写入失败"
        }
    }

    // MARK: - 智谱

    private func testZhipu() {
        let key = zhipuKey.isEmpty ? KeychainStore.load(KeychainStore.Account.zhipuAPIKey) : zhipuKey
        guard let key, !key.isEmpty else {
            zhipuTest = .fail("请先填写 API Key")
            return
        }
        zhipuTest = nil
        Task {
            do {
                let q = try await ZhipuClient().fetchQuota(apiKey: key)
                let pct = ZhipuQuotaHelper.tokensWindowPercentage(q)
                zhipuTest = .ok("连接成功，5h Token 已用 \(pct.map(ZhipuQuotaHelper.percent) ?? "?")")
            } catch {
                zhipuTest = .fail(error.localizedDescription)
            }
        }
    }

    private func saveZhipu() {
        guard !zhipuKey.isEmpty else {
            saveNote = "智谱 API Key 为空，未保存"
            return
        }
        if KeychainStore.save(zhipuKey, account: KeychainStore.Account.zhipuAPIKey) {
            saveNote = "智谱令牌已保存到钥匙串"
            zhipuKey = ""
            notifyCredentialsChanged()
        } else {
            saveNote = "钥匙串写入失败"
        }
    }

    private func notifyCredentialsChanged() {
        NotificationCenter.default.post(name: .tokenCredentialsDidChange, object: nil)
    }
}
