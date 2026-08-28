import Foundation

/// 智谱开放平台客户端。
///
/// 两个官方接口（均 Bearer <API Key>）：
/// 1. Token 余额（资源包）：GET https://bigmodel.cn/api/biz/tokenAccounts/list/my
///    —— 普通 API Key 账号适用，返回 Token 资源包余额（智谱无公开"现金余额" API）。
/// 2. GLM Coding Plan 配额：GET https://open.bigmodel.cn/api/monitor/usage/quota/limit
///    —— 仅 Coding Plan 订阅账号返回配额数据。
public struct ZhipuClient: Sendable {

    public var quotaBaseURL: String
    public var bizBaseURL: String

    public init(quotaBaseURL: String = "https://open.bigmodel.cn",
                bizBaseURL: String = "https://bigmodel.cn") {
        self.quotaBaseURL = quotaBaseURL
        self.bizBaseURL = bizBaseURL
    }

    public struct APIError: LocalizedError, Equatable, Sendable {
        public let status: Int
        public let message: String
        public var errorDescription: String? { message }
    }

    // MARK: - Token 余额（tokenAccounts）

    public func fetchBalance(apiKey: String) async throws -> ZhipuTokenAccounts {
        guard let url = URL(string: bizBaseURL + "/api/biz/tokenAccounts/list/my?pageNum=1&pageSize=50") else {
            throw APIError(status: 0, message: "bizBaseURL 非法: \(bizBaseURL)")
        }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 || status == 403 {
            throw APIError(status: status, message: "鉴权失败，请检查 API Key 是否有效（401/403）")
        }
        guard status == 200 else {
            let raw = String(data: data, encoding: .utf8) ?? ""
            throw APIError(status: status, message: raw.isEmpty ? "HTTP \(status)" : raw)
        }
        let decoded: ZhipuTokenAccounts
        do {
            decoded = try JSONDecoder().decode(ZhipuTokenAccounts.self, from: data)
        } catch {
            throw APIError(status: status, message: "响应解析失败: \(error.localizedDescription)")
        }
        guard decoded.isOk else {
            throw APIError(status: status,
                           message: decoded.msg ?? "接口返回失败（code=\(decoded.code.map(String.init) ?? "?")）")
        }
        if decoded.rows == nil {
            throw APIError(status: status, message: "响应中未找到资源包数据（rows 缺失）")
        }
        return decoded
    }

    // MARK: - 现金账户余额（账户报告接口，实测可用）

    public func fetchAccountReport(apiKey: String) async throws -> ZhipuAccountReport {
        guard let url = URL(string: bizBaseURL + "/api/biz/account/query-customer-account-report") else {
            throw APIError(status: 0, message: "bizBaseURL 非法: \(bizBaseURL)")
        }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 || status == 403 {
            throw APIError(status: status, message: "鉴权失败，请检查 API Key 是否有效（401/403）")
        }
        guard status == 200 else {
            let raw = String(data: data, encoding: .utf8) ?? ""
            throw APIError(status: status, message: raw.isEmpty ? "HTTP \(status)" : raw)
        }
        let decoded: ZhipuAccountReport
        do {
            decoded = try JSONDecoder().decode(ZhipuAccountReport.self, from: data)
        } catch {
            throw APIError(status: status, message: "响应解析失败: \(error.localizedDescription)")
        }
        guard decoded.isOk else {
            throw APIError(status: status, message: decoded.msg ?? "接口返回失败（code=\(decoded.code.map(String.init) ?? "?")）")
        }
        guard decoded.data != nil else {
            throw APIError(status: status, message: "响应中未找到账户数据（data 缺失）")
        }
        return decoded
    }

    // MARK: - Coding Plan 配额

    public func fetchQuota(apiKey: String) async throws -> ZhipuQuota {
        guard let url = URL(string: quotaBaseURL + "/api/monitor/usage/quota/limit") else {
            throw APIError(status: 0, message: "quotaBaseURL 非法: \(quotaBaseURL)")
        }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 || status == 403 {
            throw APIError(status: status, message: "鉴权失败，请检查 API Key 是否有效（401/403）")
        }
        guard status == 200 else {
            let raw = String(data: data, encoding: .utf8) ?? ""
            throw APIError(status: status, message: raw.isEmpty ? "HTTP \(status)" : raw)
        }
        let decoded: ZhipuQuota
        do {
            decoded = try JSONDecoder().decode(ZhipuQuota.self, from: data)
        } catch {
            throw APIError(status: status, message: "响应解析失败: \(error.localizedDescription)")
        }
        guard decoded.isOk else {
            throw APIError(status: status,
                           message: decoded.msg ?? "接口返回失败（code=\(decoded.code.map(String.init) ?? "?")）")
        }
        // 无配额数据不算失败：Coding Plan 账号之外的 Key 返回空 limits
        return decoded
    }

    /// 组合查询：现金账户报告为主；资源包/配额查询失败时静默降级（不影响主数据）。
    public func fetchAll(apiKey: String) async throws -> ZhipuBalanceData {
        let report = try await fetchAccountReport(apiKey: apiKey)
        let accounts = try? await fetchBalance(apiKey: apiKey)
        let quota = try? await fetchQuota(apiKey: apiKey)
        return ZhipuBalanceData(account: report, accounts: accounts, quota: quota)
    }
}
