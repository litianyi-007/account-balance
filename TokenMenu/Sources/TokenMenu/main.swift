import AppKit
import Foundation
import TokenCore

DebugLog.clear()
DebugLog.log("app launch, pid=\(ProcessInfo.processInfo.processIdentifier)")

// 支持多种运行方式：
//   1. 正常启动 → 菜单栏应用
//   2. `TokenMenu --render-icons <dir>` → 渲染图标集（供 build.sh 生成 .icns）
//   3. `TokenMenu --render-screenshots <dir>` → 离屏渲染产品截图
//   4. `TokenMenu --self-test` → 读取钥匙串并写结果文件（运维验证用）
if CommandLine.arguments.count >= 3, CommandLine.arguments[1] == "--render-icons" {
    do {
        try TokenIcon.renderIconset(to: CommandLine.arguments[2])
        print("icons rendered to \(CommandLine.arguments[2])")
        exit(0)
    } catch {
        FileHandle.standardError.write(Data("render failed: \(error)\n".utf8))
        exit(1)
    }
}

if CommandLine.arguments.count >= 3, CommandLine.arguments[1] == "--render-screenshots" {
    do {
        try MainActor.assumeIsolated {
            try ScreenshotRenderer.render(to: CommandLine.arguments[2])
        }
        exit(0)
    } catch {
        FileHandle.standardError.write(Data("screenshot render failed: \(error)\n".utf8))
        exit(1)
    }
}

if CommandLine.arguments.count >= 2, CommandLine.arguments[1] == "--self-test" {
    // 运维自检：确认当前签名/ACL 下能否读到钥匙串中的令牌（只输出长度，绝不输出内容）。
    var lines: [String] = []
    let entries: [(String, String)] = [
        ("deepseek_api_key", KeychainStore.Account.deepseekAPIKey),
        ("volc_access_key", KeychainStore.Account.volcAccessKey),
        ("volc_secret_key", KeychainStore.Account.volcSecretKey),
    ]
    for (name, account) in entries {
        if let v = KeychainStore.load(account) {
            lines.append("\(name): OK (len=\(v.count))")
        } else {
            lines.append("\(name): nil")
        }
    }
    let out = lines.joined(separator: "\n") + "\n"
    try? out.write(toFile: "/tmp/token-selftest.txt", atomically: true, encoding: .utf8)
    print(out)
    exit(0)
}

if CommandLine.arguments.count >= 2, CommandLine.arguments[1] == "--probe-zhipu" {
    // 运维调查：实测智谱候选余额接口（响应不含密钥，不会输出 key）
    guard let key = KeychainStore.load(KeychainStore.Account.zhipuAPIKey) else {
        print("no zhipu key in keychain")
        exit(1)
    }
    let endpoints = [
        "https://bigmodel.cn/api/biz/account/query-customer-account-report",
        "https://open.bigmodel.cn/api/paas/v4/balance",
    ]
    for urlStr in endpoints {
        guard let url = URL(string: urlStr) else { continue }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let sem = DispatchSemaphore(value: 0)
        var result = "NO-RESPONSE"
        URLSession.shared.dataTask(with: req) { data, resp, err in
            if let err {
                result = "ERR \(err.localizedDescription)"
            } else {
                let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
                let body = data.map { String(data: $0, encoding: .utf8) ?? "" } ?? ""
                result = "HTTP \(status) BODY: \(String(body.prefix(800)))"
            }
            sem.signal()
        }.resume()
        sem.wait()
        print("=== \(urlStr)\n\(result)\n")
    }
    exit(0)
}

TokenMenuApp.main()
