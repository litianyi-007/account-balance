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
