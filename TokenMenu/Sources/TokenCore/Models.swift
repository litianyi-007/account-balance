import Foundation

// MARK: - DeepSeek 开放平台 /user/balance 响应
// 文档: https://api-docs.deepseek.com/api/get-user-balance/

public struct DeepSeekBalance: Codable, Equatable, Sendable {
    public let is_available: Bool
    public let balance_infos: [BalanceInfo]

    public struct BalanceInfo: Codable, Equatable, Sendable, Identifiable {
        public var id: String { currency }
        public let currency: String
        public let total_balance: String
        public let granted_balance: String
        public let topped_up_balance: String
    }
}

// MARK: - 火山引擎 billing.QueryBalanceAcct 响应
// 官方 SDK 结构: {"ResponseMetadata": {...}, "Result": {...}}
// Result 字段: AccountID / AvailableBalance / CashBalance / FreezeAmount / ArrearsBalance / CreditLimit

public struct VolcBalance: Codable, Equatable, Sendable {
    public let ResponseMetadata: Meta?
    public let Result: VolcResult?

    public struct Meta: Codable, Equatable, Sendable {
        public let RequestId: String?
        public let Error: ApiError?
    }

    public struct ApiError: Codable, Equatable, Sendable {
        public let Code: String?
        public let Message: String?
    }
}

public struct VolcResult: Codable, Equatable, Sendable {
    public let AccountID: Int64?
    public let AvailableBalance: String?
    public let CashBalance: String?
    public let FreezeAmount: String?
    public let ArrearsBalance: String?
    public let CreditLimit: String?
}

// MARK: - 智谱开放平台（bigmodel.cn）GLM Coding Plan 配额
// 接口: GET {base}/api/monitor/usage/quota/limit（无官方文档，第三方长期实测）
// 鉴权: Authorization: Bearer <API_KEY>
// 返回: {"success": true, "data": {"level": "...", "limits": [
//         {"type":"TOKENS_LIMIT","unit":3,"percentage":12.5,"nextResetTime":"...",
//          "usageDetails":[{"modelCode":"glm-4.6","usage":0.5}]},
//         {"type":"TOKENS_LIMIT","unit":6,"percentage":40,...},
//         {"type":"TIME_LIMIT","percentage":3,...}]}}
// 说明: 智谱没有公开的"现金余额" API（官方消费明细仅在网页财务总览，
//       https://open.bigmodel.cn/finance/overview）；此处为 Coding Plan 配额。

public struct ZhipuQuota: Codable, Equatable, Sendable {
    public let success: Bool?
    /// 响应结构兼容：{code, msg, data}（官方接口格式）
    public let code: Int?
    public let msg: String?
    public let data: ZhipuData?

    /// 官方接口按 code==200 判定成功。
    public var isOk: Bool { success == true || code == 200 }

    public struct ZhipuData: Codable, Equatable, Sendable {
        public let level: String?
        public let limits: [ZhipuLimit]?
    }
}

public struct ZhipuLimit: Codable, Equatable, Sendable {
    public let type: String?
    public let unit: Int?
    public let percentage: Double?
    public let nextResetTime: String?
    public let usageDetails: [ZhipuUsageDetail]?
}

public struct ZhipuUsageDetail: Codable, Equatable, Sendable {
    public let modelCode: String?
    public let usage: Double?
}

// MARK: - 智谱 Token 余额（tokenAccounts 资源包接口）
// 接口: GET https://bigmodel.cn/api/biz/tokenAccounts/list/my?pageNum=1&pageSize=50
// 鉴权: Authorization: Bearer <API_KEY>
// 响应: {"code":200, "msg":"...", "rows":[
//         {"tokenBalance":..., "tokensMagnitude":..., "status":"EFFECTIVE|EXPIRED|...",
//          "resourcePackageName":"...", "suitableModel":"..."}]}
// 说明: 智谱没有公开的"现金余额" API；tokenAccounts 返回 Token 资源包余额
//       （优先有效资源包），是官方接口中最接近"余额"的数据。

public struct ZhipuTokenAccounts: Codable, Equatable, Sendable {
    public let code: Int?
    public let msg: String?
    public let rows: [ZhipuTokenAccount]?

    /// 官方接口按 code==200 判定成功。
    public var isOk: Bool { code == 200 }

    /// 有效（EFFECTIVE）资源包；无有效包时回退到全部。
    public var effectiveRows: [ZhipuTokenAccount] {
        let rows = self.rows ?? []
        let effective = rows.filter { $0.status == "EFFECTIVE" }
        return effective.isEmpty ? rows : effective
    }

    /// 有效资源包 token 余额合计。
    public var totalTokenBalance: Double {
        effectiveRows.reduce(0) { $0 + ($1.tokenBalance ?? 0) }
    }
}

public struct ZhipuTokenAccount: Codable, Equatable, Sendable, Identifiable {
    public let tokenBalance: Double?
    public let tokensMagnitude: Double?
    public let status: String?
    public let resourcePackageName: String?
    public let suitableModel: String?

    public var id: String { resourcePackageName ?? "pkg" }
}

// MARK: - 智谱现金账户余额（账户报告接口，实测可用）
// 实测 GET https://bigmodel.cn/api/biz/account/query-customer-account-report
// 响应: {"code":200,"msg":"Operation successful","success":true,"data":{
//        "balance":99.9782786,"rechargeAmount":100.0,"giveAmount":0.0,
//        "totalSpendAmount":0.0217214,"todaySpendAmount":null,
//        "availableBalance":99.9782786,"frozenBalance":0,"creditBalance":null,
//        "availableCreditBalance":null,"creditStatus":"NOT_OPEN",
//        "modelSpendAmountList":null,"isKA":false}}

public struct ZhipuAccountReport: Codable, Equatable, Sendable {
    public let code: Int?
    public let msg: String?
    public let success: Bool?
    public let data: ZhipuAccountData?

    public var isOk: Bool { success == true || code == 200 }
}

public struct ZhipuAccountData: Codable, Equatable, Sendable {
    public let balance: Double?
    public let rechargeAmount: Double?
    public let giveAmount: Double?
    public let totalSpendAmount: Double?
    public let todaySpendAmount: Double?
    public let availableBalance: Double?
    public let frozenBalance: Double?
    public let creditBalance: Double?
    public let availableCreditBalance: Double?
    public let creditStatus: String?
    public let modelSpendAmountList: [ZhipuModelSpend]?
    public let isKA: Bool?

    /// 展示用余额：可用余额优先，回退 balance。
    public var displayBalance: Double? { availableBalance ?? balance }
}

/// 按模型消费明细（字段名/类型按线上宽松解析，不因未知结构导致整体失败）。
public struct ZhipuModelSpend: Codable, Equatable, Sendable {
    public let modelCode: String?
    public let spendAmount: Double?

    struct AnyKey: CodingKey {
        var stringValue: String
        var intValue: Int?
        init(stringValue: String) { self.stringValue = stringValue; self.intValue = nil }
        init?(intValue: Int) { self.stringValue = String(intValue); self.intValue = intValue }
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        modelCode = (try? c.decode(String.self, forKey: AnyKey(stringValue: "modelCode")))
            ?? (try? c.decode(String.self, forKey: AnyKey(stringValue: "modelName")))
        spendAmount = Self._readAmount(c)
    }

    private static func _readAmount(_ c: KeyedDecodingContainer<AnyKey>) -> Double? {
        for key in ["spendAmount", "amount", "spend"] {
            if let v = try? c.decode(Double.self, forKey: AnyKey(stringValue: key)) {
                return v
            }
            if let v = try? c.decode(String.self, forKey: AnyKey(stringValue: key)) {
                if let d = Double(v) { return d }
            }
        }
        return nil
    }
}
