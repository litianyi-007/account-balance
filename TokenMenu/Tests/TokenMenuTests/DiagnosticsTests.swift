import XCTest
@testable import TokenCore

/// 诊断测试：读取钥匙串中已保存的真实令牌，直连两家查询。
/// 用于定位"设置页能查、面板不显示"的问题（本测试不产生断言，仅打印）。
final class DiagnosticsTests: XCTestCase {

    @MainActor
    func testLiveQueriesWithKeychainCredentials() async throws {
        let dsKey = KeychainStore.load(KeychainStore.Account.deepseekAPIKey)
        print("🔑 DeepSeek key configured:", dsKey != nil ? "YES" : "NO")
        if let key = dsKey {
            do {
                let b = try await DeepSeekClient().fetchBalance(apiKey: key)
                print("✅ DeepSeek OK:", b.is_available, b.balance_infos.map { "\($0.currency)=\($0.total_balance)" })
            } catch {
                print("❌ DeepSeek FAIL:", error.localizedDescription)
            }
        }

        let ak = KeychainStore.load(KeychainStore.Account.volcAccessKey)
        let sk = KeychainStore.load(KeychainStore.Account.volcSecretKey)
        print("🔑 Volc AK/SK configured:", ak != nil && sk != nil ? "YES" : "NO")
        if let ak, let sk {
            do {
                let r = try await VolcClient().fetchBalance(accessKey: ak, secretKey: sk)
                print("✅ Volc OK: Available=\(r.AvailableBalance ?? "nil") Cash=\(r.CashBalance ?? "nil") Arrears=\(r.ArrearsBalance ?? "nil")")
            } catch {
                print("❌ Volc FAIL:", error.localizedDescription)
            }
        }

        // 走一遍 BalanceStore 的完整状态机
        let store = BalanceStore()
        await store.refreshAll()
        switch store.deepseek {
        case .loaded(let b): print("✅ Store.deepseek loaded: \(b.balance_infos.map { "\($0.currency)=\($0.total_balance)" })")
        case .notConfigured: print("⚠️ Store.deepseek notConfigured")
        case .failed(let m): print("❌ Store.deepseek failed: \(m)")
        case .idle: print("⚠️ Store.deepseek idle")
        case .loading: print("⚠️ Store.deepseek loading (unfinished)")
        }
        switch store.volc {
        case .loaded(let r): print("✅ Store.volc loaded: Available=\(r.AvailableBalance ?? "nil")")
        case .notConfigured: print("⚠️ Store.volc notConfigured")
        case .failed(let m): print("❌ Store.volc failed: \(m)")
        case .idle: print("⚠️ Store.volc idle")
        case .loading: print("⚠️ Store.volc loading (unfinished)")
        }
    }
}
