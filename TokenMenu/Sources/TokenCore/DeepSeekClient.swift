import Foundation

/// DeepSeek 开放平台客户端。
/// 接口: GET {base}/user/balance，鉴权 Bearer <API Key>
/// 文档: https://api-docs.deepseek.com/api/get-user-balance/
public struct DeepSeekClient: Sendable {
    public var baseURL: String

    public init(baseURL: String = "https://api.deepseek.com") {
        self.baseURL = baseURL
    }

    public struct APIError: LocalizedError, Equatable, Sendable {
        public let status: Int
        public let message: String
        public var errorDescription: String? { message }
    }

    public func fetchBalance(apiKey: String) async throws -> DeepSeekBalance {
        var url = URL(string: baseURL)!
        url.appendPathComponent("user/balance")
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")

        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if status != 200 {
            let msg = extractMessage(from: data) ?? String(data: data, encoding: .utf8) ?? ""
            throw APIError(status: status, message: msg.isEmpty ? "HTTP \(status)" : msg)
        }
        do {
            return try JSONDecoder().decode(DeepSeekBalance.self, from: data)
        } catch {
            throw APIError(status: 200, message: "响应解析失败: \(error.localizedDescription)")
        }
    }

    private func extractMessage(from data: Data) -> String? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        if let err = obj["error"] as? [String: Any], let msg = err["message"] as? String {
            return msg
        }
        if let msg = obj["message"] as? String {
            return msg
        }
        return nil
    }
}
