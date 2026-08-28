import Foundation
import Security

/// 令牌的安全存储：macOS 钥匙串（kSecClassGenericPassword）。
/// 令牌绝不写入磁盘明文；Settings 窗口读写都走这里。
public enum KeychainStore {

    public static let service = "com.local.token.menu"

    public enum Account {
        public static let deepseekAPIKey = "deepseek.api_key"
        public static let volcAccessKey = "volc.access_key"
        public static let volcSecretKey = "volc.secret_key"
        public static let zhipuAPIKey = "zhipu.api_key"
    }

    private static func baseQuery(account: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }

    @discardableResult
    public static func save(_ value: String, account: String) -> Bool {
        guard let data = value.data(using: .utf8) else { return false }
        var query = baseQuery(account: account)
        // ACL：仅允许"本应用"访问（基于应用路径/签名的 SecTrustedApplication）。
        // 固定代码签名（见 build.sh）下 CDHash 稳定，授权一次后重建不再弹窗；
        // 不要放宽为"所有应用"——那意味着本机任何进程都能读到 API 密钥。
        var access: SecAccess?
        let appPath = Bundle.main.bundlePath
        var trustedApp: SecTrustedApplication?
        let trustedStatus = appPath.withCString { cStr in
            SecTrustedApplicationCreateFromPath(cStr, &trustedApp)
        }
        if trustedStatus == errSecSuccess, let trustedApp {
            SecAccessCreate("Token" as CFString, [trustedApp] as CFArray, &access)
        }
        var attrs: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
        ]
        if let access {
            attrs[kSecAttrAccess as String] = access
        }
        let status = SecItemUpdate(query as CFDictionary, attrs as CFDictionary)
        if status == errSecItemNotFound {
            query.merge(attrs) { _, new in new }
            return SecItemAdd(query as CFDictionary, nil) == errSecSuccess
        }
        return status == errSecSuccess
    }

    public static func load(_ account: String) -> String? {
        var query = baseQuery(account: account)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    @discardableResult
    public static func delete(_ account: String) -> Bool {
        SecItemDelete(baseQuery(account: account) as CFDictionary) == errSecSuccess
    }
}

/// 掩码展示密钥：保留前 4 与后 4 位，中间用星号。
public func maskKey(_ value: String) -> String {
    guard !value.isEmpty else { return "(未设置)" }
    if value.count <= 8 {
        return String(repeating: "*", count: value.count)
    }
    let prefix = value.prefix(4)
    let suffix = value.suffix(4)
    return "\(prefix)****\(suffix)"
}
