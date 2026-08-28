import XCTest
@testable import TokenCore

/// 火山引擎 V4 签名与 DeepSeek 响应的回归测试。
/// 签名向量来自 Python 侧与官方 volcengine SDK 的字节级一致性校验结果。
final class TokenCoreTests: XCTestCase {

    // MARK: - Volcengine 签名

    func testVolcSignatureMatchesValidatedVector() throws {
        var comps = DateComponents()
        comps.year = 2025
        comps.month = 1
        comps.day = 2
        comps.hour = 3
        comps.minute = 4
        comps.second = 5
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(secondsFromGMT: 0)!
        let fixedDate = try XCTUnwrap(cal.date(from: comps))

        let headers = VolcSigner.headers(
            accessKey: "AKLTtestaccesskey12345678",
            secretKey: "S3cretKeyForValidation0123456789abcdef",
            service: "billing",
            region: "cn-north-1",
            host: "billing.volcengineapi.com",
            method: "POST",
            path: "/",
            query: ["Action": "QueryBalanceAcct", "Version": "2022-01-01"],
            body: Data("{}".utf8),
            date: fixedDate
        )

        XCTAssertEqual(headers["X-Date"], "20250102T030405Z")
        XCTAssertEqual(headers["X-Content-Sha256"],
                       "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a")
        XCTAssertEqual(headers["Authorization"],
                       "HMAC-SHA256 Credential=AKLTtestaccesskey12345678/20250102/cn-north-1/billing/request, " +
                       "SignedHeaders=content-type;host;x-content-sha256;x-date, " +
                       "Signature=15bc326e4f4ec49a852a872d4cc5700922889f60053d8e7922c3e13e7b239d32")
    }

    func testCanonicalQueryString() {
        XCTAssertEqual(
            VolcSigner.canonicalQueryString(["Version": "2022-01-01", "Action": "QueryBalanceAcct"]),
            "Action=QueryBalanceAcct&Version=2022-01-01"
        )
    }

    // MARK: - DeepSeek 响应解析

    func testDeepSeekBalanceDecoding() throws {
        let json = """
        {
          "is_available": true,
          "balance_infos": [
            {"currency": "CNY", "total_balance": "110.00", "granted_balance": "10.00", "topped_up_balance": "100.00"},
            {"currency": "USD", "total_balance": "5.00", "granted_balance": "0.00", "topped_up_balance": "5.00"}
          ]
        }
        """
        let decoded = try JSONDecoder().decode(DeepSeekBalance.self, from: Data(json.utf8))
        XCTAssertTrue(decoded.is_available)
        XCTAssertEqual(decoded.balance_infos.count, 2)
        XCTAssertEqual(decoded.balance_infos[0].currency, "CNY")
        XCTAssertEqual(decoded.balance_infos[0].total_balance, "110.00")
    }

    // MARK: - 火山引擎响应解析

    func testVolcBalanceDecoding() throws {
        let json = """
        {
          "ResponseMetadata": {"RequestId": "2024010100000000000000000000000000", "Action": "QueryBalanceAcct", "Version": "2022-01-01", "Service": "billing", "Region": "cn-north-1"},
          "Result": {
            "AccountID": 2100123456,
            "AvailableBalance": "88.50",
            "CashBalance": "80.00",
            "FreezeAmount": "8.50",
            "ArrearsBalance": "0.00",
            "CreditLimit": "0.00"
          }
        }
        """
        let decoded = try JSONDecoder().decode(VolcBalance.self, from: Data(json.utf8))
        XCTAssertEqual(decoded.Result?.AvailableBalance, "88.50")
        XCTAssertEqual(decoded.Result?.AccountID, 2100123456)
        XCTAssertNil(decoded.ResponseMetadata?.Error)
    }

    func testMaskKey() {
        XCTAssertEqual(maskKey("sk-abcdefgh12345678"), "sk-a****5678")
        XCTAssertEqual(maskKey("short"), "*****")
        XCTAssertEqual(maskKey(""), "(未设置)")
    }

    // MARK: - 「全部」视图汇总

    private func dsBalance(cny: String? = nil, usd: String? = nil, isAvailable: Bool = true) -> DeepSeekBalance {
        var infos: [DeepSeekBalance.BalanceInfo] = []
        if let cny {
            infos.append(.init(currency: "CNY", total_balance: cny, granted_balance: "0", topped_up_balance: cny))
        }
        if let usd {
            infos.append(.init(currency: "USD", total_balance: usd, granted_balance: "0", topped_up_balance: usd))
        }
        return DeepSeekBalance(is_available: isAvailable, balance_infos: infos)
    }

    @MainActor
    func testTotalCNYBothSides() {
        let store = BalanceStore()
        store.deepseek = .loaded(dsBalance(cny: "110.00"))
        store.volc = .loaded(VolcResult(
            AccountID: 1, AvailableBalance: "88.50", CashBalance: "80.00",
            FreezeAmount: "8.50", ArrearsBalance: "0.00", CreditLimit: "0.00"
        ))
        XCTAssertEqual(store.deepseekCNYTotal, 110.00)
        XCTAssertEqual(store.volcAvailable, 88.50)
        XCTAssertEqual(store.totalCNY, 198.50)
    }

    @MainActor
    func testTotalCNYIncludesLoadedOnly() {
        let store = BalanceStore()
        XCTAssertNil(store.totalCNY)
        store.deepseek = .loaded(dsBalance(cny: "110.00"))
        // 火山未加载 → 只算 deepseek
        XCTAssertEqual(store.totalCNY ?? 0, 110.00, accuracy: 0.0001)
        store.volc = .loaded(VolcResult(
            AccountID: 1, AvailableBalance: nil, CashBalance: nil,
            FreezeAmount: nil, ArrearsBalance: nil, CreditLimit: nil
        ))
        // 火山字段缺失 → 仍只算 deepseek
        XCTAssertEqual(store.totalCNY ?? 0, 110.00, accuracy: 0.0001)
    }

    @MainActor
    func testTotalCNYIncludesZhipuCashBalance() {
        let store = BalanceStore()
        store.deepseek = .loaded(dsBalance(cny: "32.41"))
        store.volc = .loaded(VolcResult(
            AccountID: 1, AvailableBalance: "58.10", CashBalance: "58.10",
            FreezeAmount: "0.00", ArrearsBalance: "0.00", CreditLimit: "0.00"
        ))
        XCTAssertEqual(store.totalCNY ?? 0, 90.51, accuracy: 0.0001)
        // 智谱现金余额加入汇总
        let report = try! JSONDecoder().decode(ZhipuAccountReport.self,
                                               from: Data(zhipuAccountJSON.utf8))
        store.zhipu = .loaded(ZhipuBalanceData(account: report))
        XCTAssertEqual(store.totalCNY ?? 0, 190.4882786, accuracy: 0.01)
        XCTAssertEqual(store.zhipuCashBalance ?? 0, 99.9782786, accuracy: 0.0001)
        // 智谱未配置/失败 → 不计入但其他两家仍汇总
        store.zhipu = .notConfigured
        XCTAssertEqual(store.totalCNY ?? 0, 90.51, accuracy: 0.0001)
    }

    @MainActor
    func testTotalCNYDeepSeekUSDOnly() {
        let store = BalanceStore()
        store.deepseek = .loaded(dsBalance(usd: "5.00"))
        store.volc = .loaded(VolcResult(
            AccountID: 1, AvailableBalance: "88.50", CashBalance: "80.00",
            FreezeAmount: "8.50", ArrearsBalance: "0.00", CreditLimit: "0.00"
        ))
        XCTAssertNil(store.deepseekCNYTotal)
        XCTAssertEqual(store.volcAvailable, 88.50)
        // DeepSeek 无 CNY 不计入；已加载的火花仍汇总
        XCTAssertEqual(store.totalCNY ?? 0, 88.50, accuracy: 0.0001)
    }

    // MARK: - 智谱配额

    private let zhipuJSON = """
    {"code": 200, "msg": "success", "data": {"level": "GLM Coding Plan Plus", "limits": [
      {"type": "TOKENS_LIMIT", "unit": 3, "percentage": 12.5, "nextResetTime": "2026-08-20T10:00:00+08:00"},
      {"type": "TOKENS_LIMIT", "unit": 6, "percentage": 40.0, "nextResetTime": "2026-08-25T10:00:00+08:00"},
      {"type": "TIME_LIMIT", "percentage": 3.0, "usageDetails": [
        {"modelCode": "glm-4.6", "usage": 0.5}, {"modelCode": "glm-4.7", "usage": 2.5}
      ]}
    ]}}
    """

    private let zhipuBalanceJSON = """
    {"code": 200, "msg": "success", "rows": [
      {"tokenBalance": 125000000, "tokensMagnitude": 1, "status": "EFFECTIVE",
       "resourcePackageName": "GLM-4.6 资源包", "suitableModel": "glm-4.6"},
      {"tokenBalance": 5000, "tokensMagnitude": 1, "status": "EXPIRED",
       "resourcePackageName": "旧包", "suitableModel": "glm-4.5"}
    ]}
    """

    private let zhipuAccountJSON = """
    {"code": 200, "msg": "Operation successful", "success": true, "data": {
      "balance": 99.9782786, "rechargeAmount": 100.0, "giveAmount": 0.0,
      "totalSpendAmount": 0.0217214, "todaySpendAmount": null,
      "availableBalance": 99.9782786, "frozenBalance": 0, "creditBalance": null,
      "availableCreditBalance": null, "creditStatus": "NOT_OPEN",
      "modelSpendAmountList": null, "isKA": false}}
    """

    func testZhipuAccountReportDecoding() throws {
        let r = try JSONDecoder().decode(ZhipuAccountReport.self, from: Data(zhipuAccountJSON.utf8))
        XCTAssertTrue(r.isOk)
        XCTAssertEqual(r.data?.availableBalance ?? 0, 99.9782786, accuracy: 0.0001)
        XCTAssertEqual(r.data?.displayBalance ?? 0, 99.9782786, accuracy: 0.0001)
        XCTAssertEqual(r.data?.rechargeAmount, 100.0)
        XCTAssertEqual(r.data?.creditStatus, "NOT_OPEN")
        XCTAssertNil(r.data?.modelSpendAmountList)
    }

    func testZhipuQuotaDecoding() throws {
        let q = try JSONDecoder().decode(ZhipuQuota.self, from: Data(zhipuJSON.utf8))
        XCTAssertEqual(q.code, 200)
        XCTAssertEqual(q.msg, "success")
        XCTAssertTrue(q.isOk)
        XCTAssertEqual(q.data?.level, "GLM Coding Plan Plus")
        XCTAssertEqual(q.data?.limits?.count, 3)
        XCTAssertEqual(ZhipuQuotaHelper.tokensWindowPercentage(q), 12.5)
        XCTAssertEqual(ZhipuQuotaHelper.weeklyPercentage(q), 40.0)
        let time = ZhipuQuotaHelper.timeLimit(q)
        XCTAssertEqual(time?.percentage, 3.0)
        XCTAssertEqual(time?.usage.first?.modelCode, "glm-4.6")
        XCTAssertEqual(ZhipuQuotaHelper.percent(12.5), "12.5%")
    }

    func testZhipuTokenAccountsDecoding() throws {
        let a = try JSONDecoder().decode(ZhipuTokenAccounts.self, from: Data(zhipuBalanceJSON.utf8))
        XCTAssertTrue(a.isOk)
        XCTAssertEqual(a.rows?.count, 2)
        XCTAssertEqual(a.effectiveRows.count, 1)  // 只保留 EFFECTIVE
        XCTAssertEqual(a.totalTokenBalance, 125000000)
        XCTAssertEqual(a.effectiveRows.first?.resourcePackageName, "GLM-4.6 资源包")
        XCTAssertEqual(formatTokenAmount(125_000_000), "1.25亿")
        XCTAssertEqual(formatTokenAmount(12_000), "1.20万")
        XCTAssertEqual(formatTokenAmount(999), "999")
    }

    func testZhipuQuotaDecodingWithoutLimitFields() throws {
        let json = #"{"success": true, "data": {"level": "Free", "limits": []}}"#
        let q = try JSONDecoder().decode(ZhipuQuota.self, from: Data(json.utf8))
        XCTAssertNil(ZhipuQuotaHelper.tokensWindowPercentage(q))
        XCTAssertNil(ZhipuQuotaHelper.weeklyPercentage(q))
        XCTAssertNil(ZhipuQuotaHelper.timeLimit(q))
    }

    @MainActor
    func testZhipuStatusText() {
        let store = BalanceStore()
        XCTAssertEqual(store.zhipuStatusText, "未查询")
        store.zhipu = .notConfigured
        XCTAssertEqual(store.zhipuStatusText, "未配置")
        store.zhipu = .failed("boom")
        XCTAssertEqual(store.zhipuStatusText, "查询失败")
        let report = try! JSONDecoder().decode(ZhipuAccountReport.self, from: Data(zhipuAccountJSON.utf8))
        let accounts = try! JSONDecoder().decode(ZhipuTokenAccounts.self, from: Data(zhipuBalanceJSON.utf8))
        let quota = try! JSONDecoder().decode(ZhipuQuota.self, from: Data(zhipuJSON.utf8))
        store.zhipu = .loaded(ZhipuBalanceData(account: report, accounts: accounts, quota: quota))
        XCTAssertEqual(store.zhipuStatusText, "现金余额 ¥99.98")
        XCTAssertEqual(store.zhipuPercentage, 0.0)
        store.zhipu = .loaded(ZhipuBalanceData(account: report, accounts: accounts, quota: nil))
        XCTAssertEqual(store.zhipuStatusText, "现金余额 ¥99.98")
        // 无账户报告时回退 Token 余额
        store.zhipu = .loaded(ZhipuBalanceData(accounts: accounts, quota: nil))
        XCTAssertEqual(store.zhipuStatusText, "Token 余额 1.25亿")
    }

    @MainActor
    func testStatusTexts() {
        let store = BalanceStore()
        XCTAssertEqual(store.deepseekStatusText, "未查询")
        XCTAssertEqual(store.volcStatusText, "未查询")
        store.deepseek = .notConfigured
        store.volc = .notConfigured
        XCTAssertEqual(store.deepseekStatusText, "未配置")
        XCTAssertEqual(store.volcStatusText, "未配置")
        store.deepseek = .loaded(dsBalance(cny: "1.00", isAvailable: false))
        store.volc = .loaded(VolcResult(
            AccountID: 1, AvailableBalance: "10.00", CashBalance: "10.00",
            FreezeAmount: "0", ArrearsBalance: "2.00", CreditLimit: "0"
        ))
        XCTAssertEqual(store.deepseekStatusText, "余额不足")
        XCTAssertEqual(store.volcStatusText, "有欠费")
        store.deepseek = .loaded(dsBalance(cny: "1.00", isAvailable: true))
        store.volc = .loaded(VolcResult(
            AccountID: 1, AvailableBalance: "10.00", CashBalance: "10.00",
            FreezeAmount: "0", ArrearsBalance: "0.00", CreditLimit: "0"
        ))
        XCTAssertEqual(store.deepseekStatusText, "可调用")
        XCTAssertEqual(store.volcStatusText, "正常")
    }
}
