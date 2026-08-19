import Foundation

/// 火山引擎费用中心 OpenAPI 客户端。
/// 接口: POST https://billing.volcengineapi.com/  Action=QueryBalanceAcct&Version=2022-01-01
/// 返回 Result: AccountID / AvailableBalance / CashBalance / FreezeAmount / ArrearsBalance / CreditLimit
public struct VolcClient: Sendable {
    public var endpoint: String
    public var region: String

    public init(endpoint: String = "https://billing.volcengineapi.com",
                region: String = "cn-north-1") {
        self.endpoint = endpoint
        self.region = region
    }

    public struct APIError: LocalizedError, Equatable, Sendable {
        public let status: Int
        public let message: String
        public var errorDescription: String? { message }
    }

    public func fetchBalance(accessKey: String, secretKey: String) async throws -> VolcResult {
        let query = ["Action": "QueryBalanceAcct", "Version": "2022-01-01"]
        let path = "/"
        let body = Data("{}".utf8)  // 该接口无入参

        guard let host = URL(string: endpoint)?.host else {
            throw APIError(status: 0, message: "endpoint 非法: \(endpoint)")
        }
        let urlStr = endpoint + path + "?" + VolcSigner.canonicalQueryString(query)
        guard let url = URL(string: urlStr) else {
            throw APIError(status: 0, message: "URL 非法: \(urlStr)")
        }

        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.httpBody = body
        let headers = VolcSigner.headers(
            accessKey: accessKey, secretKey: secretKey,
            service: "billing", region: region,
            host: host, method: "POST", path: path,
            query: query, body: body
        )
        for (k, v) in headers {
            req.setValue(v, forHTTPHeaderField: k)
        }

        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0

        let decoded = try? JSONDecoder().decode(VolcBalance.self, from: data)
        if let err = decoded?.ResponseMetadata?.Error, let code = err.Code, !code.isEmpty {
            throw APIError(status: status, message: "[\(code)] \(err.Message ?? "")")
        }
        if status != 200 {
            let raw = String(data: data, encoding: .utf8) ?? ""
            throw APIError(status: status, message: raw.isEmpty ? "HTTP \(status)" : raw)
        }
        if let result = decoded?.Result, result.AvailableBalance != nil {
            return result
        }
        // 兼容顶层直接返回 Result 的变体
        if let direct = try? JSONDecoder().decode(VolcResult.self, from: data), direct.AvailableBalance != nil {
            return direct
        }
        throw APIError(status: status, message: "响应中未找到余额字段（可能缺少费用中心只读权限）")
    }
}
