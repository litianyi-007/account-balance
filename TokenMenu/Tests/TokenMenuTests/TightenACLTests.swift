import XCTest
import Security
@testable import TokenCore

/// 一次性运维测试：把现有钥匙串项的 ACL 收紧为"仅 Token.app 可访问"。
///
/// 背景：此前为了免弹窗曾把 ACL 放宽为"本机所有应用"，这是安全风险（任何本机
/// 进程都能读到 API 密钥）。本测试把 ACL 改为仅 Token.app（基于路径/签名），
/// 配合 build.sh 的固定代码签名，授权一次后重建不再弹窗且其他进程读不到。
///
/// 运行（用环境变量指定 Token.app 路径，缺省为仓库内 build 路径）：
///   TOKEN_APP_PATH="/path/to/Token.app" swift test --filter TightenACL
final class TightenACLTests: XCTestCase {

    func testTightenExistingKeychainACL() throws {
        let defaultPath = "/Users/litianyi/Documents/Code/_ai-goods/account-balance/TokenMenu/build/Token.app"
        let appPath = ProcessInfo.processInfo.environment["TOKEN_APP_PATH"] ?? defaultPath
        // 备注：build.sh 构建后会自动以 TOKEN_APP_PATH 运行本测试，使钥匙串 ACL
        // 与最新构建同步（SecTrustedApplication 基于创建时的应用签名，重建后会变化）。
        print("ACL: tightening to app path: \(appPath)")
        guard FileManager.default.fileExists(atPath: appPath) else {
            XCTFail("Token.app 不存在: \(appPath)，请先用 ./build.sh 构建")
            return
        }
        var trustedApp: SecTrustedApplication?
        let trustedStatus = appPath.withCString { cStr in
            SecTrustedApplicationCreateFromPath(cStr, &trustedApp)
        }
        XCTAssertEqual(trustedStatus, errSecSuccess, "SecTrustedApplicationCreateFromPath 失败: \(trustedStatus)")
        guard let trustedApp else { return }
        var access: SecAccess?
        let status = SecAccessCreate("Token" as CFString, [trustedApp] as CFArray, &access)
        XCTAssertEqual(status, errSecSuccess, "SecAccessCreate 失败: \(status)")
        guard let access else { return }

        let accounts = [
            KeychainStore.Account.deepseekAPIKey,
            KeychainStore.Account.volcAccessKey,
            KeychainStore.Account.volcSecretKey,
            KeychainStore.Account.zhipuAPIKey,
        ]
        for account in accounts {
            let query: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: KeychainStore.service,
                kSecAttrAccount as String: account,
                kSecAttrAccess as String: access,
            ]
            let updateStatus = SecItemUpdate(query as CFDictionary, [kSecAttrAccess as String: access] as CFDictionary)
            print("ACL: \(account) update status=\(updateStatus) (\(SecCopyErrorMessageString(updateStatus, nil) as String? ?? "?"))")
            XCTAssertTrue(updateStatus == errSecSuccess || updateStatus == errSecItemNotFound,
                          "ACL 收紧失败: \(account) status=\(updateStatus)")
        }
    }
}
