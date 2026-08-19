import Foundation

/// 极简文件日志：追加写 /tmp/token-debug.log。
/// 统一日志（NSLog/os_log）在无调试会话时难以读取，文件日志便于排查运行时问题。
public enum DebugLog {

    private static let path = "/tmp/token-debug.log"
    private static let lock = NSLock()

    public static func log(_ message: String) {
        lock.lock()
        defer { lock.unlock() }
        let line = "[\(Date().formatted(date: .omitted, time: .standard))] \(message)\n"
        if let data = line.data(using: .utf8) {
            if let fh = FileHandle(forWritingAtPath: path) {
                fh.seekToEndOfFile()
                fh.write(data)
                try? fh.close()
            } else {
                // 以 600 权限创建（日志只含掩码/长度信息，仍避免其他用户可读）
                let attrs = [FileAttributeKey.posixPermissions: 0o600]
                if !FileManager.default.createFile(atPath: path, contents: data, attributes: attrs) {
                    try? data.write(to: URL(fileURLWithPath: path), options: .atomic)
                }
            }
        }
    }

    /// 清空日志（应用启动时调用，避免新旧日志混杂）。
    public static func clear() {
        lock.lock()
        defer { lock.unlock() }
        try? FileManager.default.removeItem(atPath: path)
    }
}
