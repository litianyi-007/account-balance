import CryptoKit
import Foundation

/// 火山引擎 OpenAPI 签名（HMAC-SHA256，类 AWS SigV4）。
///
/// 算法逐行对照官方实现移植，已在 Python 侧与官方 SDK 做过字节级一致性校验：
///   - Go:   volcengine/volc-sdk-golang 的 base/sign.go（GetSignRequest / getSignatureStr）
///   - Py:   volcengine/auth/SignerV4.py（hashed_canonical_request_v4 / get_signing_secret_key_v4）
/// 参与签名的头部集合（与 Go SDK 一致）：content-type;host;x-content-sha256;x-date
public enum VolcSigner {

    /// 生成需要在请求上设置的签名相关头部（含 Authorization）。
    /// - Parameters:
    ///   - date: 可注入固定时间，仅测试用；正常调用不传。
    public static func headers(
        accessKey: String,
        secretKey: String,
        service: String,
        region: String,
        host: String,
        method: String,
        path: String,
        query: [String: String],
        body: Data,
        date: Date = Date()
    ) -> [String: String] {
        // 对齐 Go timeFormatV4 = "20060102T150405Z"
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.timeZone = TimeZone(secondsFromGMT: 0)
        fmt.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        let xdate = fmt.string(from: date)
        let day = String(xdate.prefix(8))
        let credentialScope = "\(day)/\(region)/\(service)/request"
        let contentType = "application/json; charset=utf-8"
        let bodyHash = hex(SHA256.hash(data: body))

        // 等价于 Go requestSignMap：Host / Content-Type / X-Date / X-Content-Sha256
        let signMap: [String: String] = [
            "content-type": contentType,
            "host": host,
            "x-date": xdate,
            "x-content-sha256": bodyHash,
        ]
        let signedHeaders = signMap.keys.sorted()  // content-type;host;x-content-sha256;x-date

        // canonical headers：每行 "key:value\n"；host 去掉默认端口
        var canonicalHeaders = ""
        for key in signedHeaders {
            var value = signMap[key]!
            if key == "host", let colon = value.firstIndex(of: ":") {
                let port = value[value.index(after: colon)...]
                if port == "80" || port == "443" {
                    value = String(value[..<colon])
                }
            }
            canonicalHeaders += "\(key):\(value)\n"
        }

        // canonical request（canonicalHeaders 以 \n 结尾，join 后与 signed headers 之间留空行）
        let canonicalRequest = [
            method,
            path,
            canonicalQueryString(query),
            canonicalHeaders,
            signedHeaders.joined(separator: ";"),
            bodyHash,
        ].joined(separator: "\n")
        let hashedCanonicalRequest = hex(SHA256.hash(data: Data(canonicalRequest.utf8)))

        let stringToSign = [
            "HMAC-SHA256",
            xdate,
            credentialScope,
            hashedCanonicalRequest,
        ].joined(separator: "\n")

        // 四级 HMAC 派生密钥（Go signingKeyV4）
        let kDate = hmac(key: Data(secretKey.utf8), message: day)
        let kRegion = hmac(key: kDate, message: region)
        let kService = hmac(key: kRegion, message: service)
        let kSigning = hmac(key: kService, message: "request")
        let signature = hex(hmac(key: kSigning, message: stringToSign))

        let authorization = "HMAC-SHA256 Credential=\(accessKey)/\(credentialScope), " +
            "SignedHeaders=\(signedHeaders.joined(separator: ";")), Signature=\(signature)"

        return [
            "Host": host,
            "Content-Type": contentType,
            "X-Date": xdate,
            "X-Content-Sha256": bodyHash,
            "Authorization": authorization,
        ]
    }

    /// 规范查询串：按键排序、key=value&…；值做百分号编码（保留字母数字与 -_.~，空格为 %20）。
    /// 与 Go url.Values.Encode() 对齐（本工具查询参数均为普通 ASCII，结果一致）。
    public static func canonicalQueryString(_ query: [String: String]) -> String {
        let parts = query.keys.sorted().map { key in
            "\(key)=\(percentEncode(query[key] ?? ""))"
        }
        return parts.joined(separator: "&")
    }

    private static func percentEncode(_ s: String) -> String {
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_.~"))
        return s.addingPercentEncoding(withAllowedCharacters: allowed) ?? s
    }

    private static func hmac(key: Data, message: String) -> Data {
        Data(HMAC<SHA256>.authenticationCode(
            for: Data(message.utf8),
            using: SymmetricKey(data: key)
        ))
    }

    private static func hex(_ digest: SHA256.Digest) -> String {
        digest.map { String(format: "%02x", $0) }.joined()
    }

    private static func hex(_ data: Data) -> String {
        data.map { String(format: "%02x", $0) }.joined()
    }
}
