import Foundation

/// 智谱开放平台配额客户端。
/// 接口: GET {base}/api/monitor/usage/quota/limit，鉴权 Bearer <API Key>
/// 注意: 智谱没有公开的余额 API，这里查询的是 GLM Coding Plan 配额
///      （套餐档位 / 5h Token 窗口 / 周配额 / 时间额度，均为官方接口字段）。
public struct ZhipuClient: Sendable {
    public var baseURL: String

    public init(baseURL: String = "https://open.bigmodel.cn") {
        self.baseURL = baseURL
    }

    public struct APIError: LocalizedError, Equatable, Sendable {
        public let status: Int
        public let message: String
        public var errorDescription: String? { message }
    }

    public func fetchQuota(apiKey: String) async throws -> ZhipuQuota {
        guard let url = URL(string: baseURL + "/api/monitor/usage/quota/limit") else {
            throw APIError(status: 0, message: "baseURL 非法: \(baseURL)")
        }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")

        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 || status == 403 {
            throw APIError(status: status, message: "鉴权失败，请检查 ZHIPU_API_KEY 是否有效")
        }
        guard status == 200 else {
            let raw = String(data: data, encoding: .utf8) ?? ""
            throw APIError(status: status, message: raw.isEmpty ? "HTTP \(status)" : raw)
        }
        let decoded: ZhipuQuota?
        do {
            decoded = try JSONDecoder().decode(ZhipuQuota.self, from: data)
        } catch {
            throw APIError(status: status, message: "响应解析失败: \(error.localizedDescription)")
        }
        guard let decoded, decoded.success != false else {
            throw APIError(status: status, message: "接口返回失败（success=false）")
        }
        guard decoded.data?.level != nil || decoded.data?.limits != nil else {
            throw APIError(status: status, message: "响应中未找到配额数据（可能不是 GLM Coding Plan 账号）")
        }
        return decoded
    }
}
