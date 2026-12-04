import Foundation

/// 呼叫消息体（与安卓端一致）
enum CallJSON {
    static func make(name: String, purpose: String) -> String {
        let payload: [String: Any] = [
            "t": "call",
            "name": name,
            "purpose": purpose,
            "device": "iPhone",
            "ts": Int(Date().timeIntervalSince1970)
        ]
        if let data = try? JSONSerialization.data(withJSONObject: payload),
           let text = String(data: data, encoding: .utf8) {
            return text
        }
        return "{\"t\":\"call\",\"name\":\"\(name)\",\"purpose\":\"\(purpose)\"}"
    }
}

/// 公网中继：POST https://ntfy.sh/classcall-<通道码>
enum RelaySender {
    static let base = "https://ntfy.sh/"

    static func topic(_ room: String) -> String {
        let value = room.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        return "classcall-" + (value.isEmpty ? "CLASS" : value)
    }

    /// 同步发送（请在后台线程调用），返回 HTTP 状态码。
    static func post(room: String, body: String) -> Int? {
        guard let url = URL(string: base + topic(room)) else { return nil }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.httpBody = body.data(using: .utf8)
        request.setValue("text/plain; charset=utf-8", forHTTPHeaderField: "Content-Type")
        request.setValue("ClassCall/1.0", forHTTPHeaderField: "User-Agent")
        request.timeoutInterval = 10

        var code: Int?
        let semaphore = DispatchSemaphore(value: 0)
        URLSession.shared.dataTask(with: request) { _, response, _ in
            code = (response as? HTTPURLResponse)?.statusCode
            semaphore.signal()
        }.resume()
        _ = semaphore.wait(timeout: .now() + 12)
        return code
    }

    /// 拉取电脑端名单（局域网）
    static func roster(host: String, port: Int) -> [String]? {
        guard let reply = try? LineSocket.request(host: host, port: port,
                                                  line: "{\"t\":\"roster\"}", timeout: 4.0),
              let ok = reply["ok"] as? Bool, ok,
              let students = reply["students"] as? [[String: Any]] else {
            return nil
        }
        return students.compactMap { $0["name"] as? String }
    }
}

enum SockError: LocalizedError {
    case resolve(String)
    case connect(String)
    case io
    case timeout
    case badReply

    var errorDescription: String? {
        switch self {
        case .resolve(let message): return "找不到这个地址：\(message)"
        case .connect(let message): return "连不上电脑：\(message)"
        case .io: return "网络读写失败"
        case .timeout: return "电脑没有响应"
        case .badReply: return "电脑返回的内容无法识别"
        }
    }
}

/// 一行 JSON 请求/应答（和安卓端、电脑端同一协议）
enum LineSocket {
    static func request(host: String, port: Int, line: String, timeout: TimeInterval) throws -> [String: Any] {
        var hints = addrinfo(ai_flags: 0, ai_family: AF_UNSPEC, ai_socktype: SOCK_STREAM,
                             ai_protocol: IPPROTO_TCP, ai_addrlen: 0, ai_canonname: nil,
                             ai_addr: nil, ai_next: nil)
        var info: UnsafeMutablePointer<addrinfo>?
        let result = getaddrinfo(host, String(port), &hints, &info)
        guard result == 0, let head = info else {
            throw SockError.resolve(String(cString: gai_strerror(result)))
        }
        defer { freeaddrinfo(head) }

        var socketFD: Int32 = -1
        var reason = "未知错误"
        var cursor: UnsafeMutablePointer<addrinfo>? = head
        while let node = cursor {
            let item = node.pointee
            let candidate = socket(item.ai_family, item.ai_socktype, item.ai_protocol)
            if candidate >= 0 {
                if connectWithTimeout(fd: candidate, addr: item.ai_addr,
                                      len: item.ai_addrlen, timeout: timeout) {
                    socketFD = candidate
                    break
                }
                reason = String(cString: strerror(errno))
                close(candidate)
            }
            cursor = item.ai_next
        }
        guard socketFD >= 0 else { throw SockError.connect(reason) }
        defer { close(socketFD) }

        setTimeout(socketFD, timeout)
        var payload = Array(line.utf8)
        payload.append(0x0A)
        try writeAll(socketFD, payload)

        var buffer = [UInt8](repeating: 0, count: 4096)
        var reply = Data()
        while true {
            let count = recv(socketFD, &buffer, buffer.count, 0)
            if count > 0 {
                reply.append(contentsOf: buffer[0..<count])
                if reply.contains(0x0A) { break }
                if reply.count > 2_000_000 { break }
            } else if count == 0 {
                break
            } else if errno == EAGAIN || errno == EWOULDBLOCK {
                throw SockError.timeout
            } else {
                throw SockError.io
            }
        }

        guard let text = String(data: reply, encoding: .utf8) else { throw SockError.badReply }
        let firstLine = text.split(separator: "\n", maxSplits: 1,
                                   omittingEmptySubsequences: false).first.map(String.init) ?? ""
        guard let data = firstLine.data(using: .utf8),
              let object = try? JSONSerialization.jsonObject(with: data),
              let dict = object as? [String: Any] else {
            throw SockError.badReply
        }
        return dict
    }

    private static func connectWithTimeout(fd: Int32, addr: UnsafePointer<sockaddr>?,
                                           len: socklen_t, timeout: TimeInterval) -> Bool {
        guard let address = addr else { return false }
        let flags = fcntl(fd, F_GETFL, 0)
        _ = fcntl(fd, F_SETFL, flags | O_NONBLOCK)
        var connected = false
        if connect(fd, address, len) == 0 {
            connected = true
        } else if errno == EINPROGRESS {
            var descriptor = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
            let millis = Int32(max(0.2, timeout) * 1000.0)
            if poll(&descriptor, 1, millis) > 0 {
                var code: Int32 = 0
                var size = socklen_t(MemoryLayout<Int32>.size)
                getsockopt(fd, SOL_SOCKET, SO_ERROR, &code, &size)
                connected = (code == 0)
            }
        }
        _ = fcntl(fd, F_SETFL, flags)
        return connected
    }

    private static func setTimeout(_ fd: Int32, _ seconds: TimeInterval) {
        var value = timeval(tv_sec: Int(seconds), tv_usec: 0)
        let size = socklen_t(MemoryLayout<timeval>.size)
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &value, size)
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &value, size)
    }

    private static func writeAll(_ fd: Int32, _ bytes: [UInt8]) throws {
        var sent = 0
        while sent < bytes.count {
            let count = bytes.withUnsafeBytes { (raw: UnsafeRawBufferPointer) -> Int in
                guard let base = raw.baseAddress else { return -1 }
                return send(fd, base.advanced(by: sent), bytes.count - sent, 0)
            }
            if count > 0 {
                sent += count
            } else {
                throw SockError.io
            }
        }
    }
}
