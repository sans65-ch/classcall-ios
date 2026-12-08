import Foundation
import Combine

/// 一次发送的结果
struct CallOutcome {
    enum Kind {
        case ok        // 电脑已接受
        case blocked   // 名字不在名单，电脑会屏蔽
        case failed    // 网络/配置问题
    }
    let kind: Kind
    let text: String
    let clearName: Bool
}

final class CallViewModel: ObservableObject {
    @Published var name: String = ""
    @Published var purpose: String
    @Published var room: String
    @Published var hostText: String
    @Published var statusText: String = ""
    @Published var resultText: String = "还没有发起呼叫"
    @Published var resultLevel: Int = 0      // 0 普通 / 1 成功 / 2 失败
    @Published var sending: Bool = false
    @Published var roster: [String]

    private let defaults = UserDefaults.standard

    init() {
        purpose = defaults.string(forKey: "purpose") ?? "到办公室"
        room = defaults.string(forKey: "room") ?? ""
        hostText = defaults.string(forKey: "manual_host") ?? ""
        let cached = defaults.string(forKey: "roster_cache") ?? ""
        roster = cached.split(separator: "\n").map { String($0) }
        refreshStatus()
    }

    /// 输入框下面提示的候选姓名
    var suggestions: [String] {
        let key = name.trimmingCharacters(in: .whitespacesAndNewlines)
        if key.isEmpty {
            return Array(roster.prefix(12))
        }
        return roster.filter { $0.contains(key) }.prefix(12).map { $0 }
    }

    func refreshStatus() {
        let trimmedRoom = room.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        if let (host, port) = CallViewModel.parseHost(hostText) {
            statusText = trimmedRoom.count >= 4
                ? "直连 \(host):\(port)，也可用通道码 \(trimmedRoom)"
                : "直连 \(host):\(port)"
        } else if trimmedRoom.count >= 4 {
            statusText = "公网通道 \(trimmedRoom)"
        } else {
            statusText = "还没设置：请填电脑地址或通道码"
        }
    }

    func setPurpose(_ value: String) {
        purpose = value
        defaults.set(value, forKey: "purpose")
    }

    func send() {
        guard !sending else { return }
        let callName = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !callName.isEmpty else {
            resultText = "请先填写要呼叫的学生姓名"
            resultLevel = 2
            return
        }
        var callPurpose = purpose.trimmingCharacters(in: .whitespacesAndNewlines)
        if callPurpose.isEmpty {
            callPurpose = "到办公室"
            purpose = callPurpose
        }
        let callRoom = room.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let hostSpec = hostText

        defaults.set(callPurpose, forKey: "purpose")
        defaults.set(callRoom, forKey: "room")
        defaults.set(hostSpec, forKey: "manual_host")

        sending = true
        resultText = "正在发送…"
        resultLevel = 0

        DispatchQueue.global(qos: .userInitiated).async {
            let outcome = CallViewModel.deliver(name: callName, purpose: callPurpose,
                                               room: callRoom, hostSpec: hostSpec)
            DispatchQueue.main.async {
                self.sending = false
                self.resultText = outcome.text
                self.resultLevel = outcome.kind == .ok ? 1 : 2
                if outcome.clearName {
                    self.name = ""
                }
            }
        }
    }

    // MARK: - 发送逻辑（后台线程）

    static func deliver(name: String, purpose: String, room: String, hostSpec: String) -> CallOutcome {
        let body = CallJSON.make(name: name, purpose: purpose)

        // 1) 同一 WiFi：直接连电脑
        if let (host, port) = parseHost(hostSpec) {
            if let ack = try? LineSocket.request(host: host, port: port, line: body, timeout: 4.5) {
                if let ok = ack["ok"] as? Bool, ok {
                    return CallOutcome(kind: .ok,
                                       text: "✓ 已呼叫：\(name)\n请\(name)同学\(purpose)\n电脑正在播报。",
                                       clearName: true)
                }
                let message = (ack["msg"] as? String) ?? "名单里没有这位同学，已屏蔽"
                return CallOutcome(kind: .blocked, text: "✕ \(message)", clearName: false)
            }
        }

        // 2) 不在同一 WiFi：走公网中继
        if room.count < 4 {
            return CallOutcome(kind: .failed,
                               text: "没有连上电脑，也没有填通道码。\n同一 WiFi 下请填电脑地址；不在同一 WiFi 时，请填电脑端「语音叫号」页的 6 位通道码。",
                               clearName: false)
        }
        if let code = RelaySender.post(room: room, body: body) {
            if (200..<300).contains(code) {
                return CallOutcome(kind: .ok,
                                   text: "✓ 已发送（通道 \(room)）\n请\(name)同学\(purpose)\n电脑收到后会先核对名单，名单里没有则不会播报。",
                                   clearName: true)
            }
            return CallOutcome(kind: .failed, text: "✕ 发送失败：中继返回 HTTP \(code)", clearName: false)
        }
        return CallOutcome(kind: .failed, text: "✕ 发送失败，请检查手机网络，或改用同一 WiFi。", clearName: false)
    }

    /// 解析「192.168.1.5」或「192.168.1.5:45679」
    static func parseHost(_ spec: String) -> (String, Int)? {
        let text = spec.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return nil }
        var host = text
        var port = 45679
        if let idx = text.lastIndex(of: ":") {
            let portText = String(text[text.index(after: idx)...])
            if let value = Int(portText), value > 0, value < 65536 {
                let hostText = String(text[text.startIndex..<idx]).trimmingCharacters(in: .whitespaces)
                if !hostText.isEmpty {
                    host = hostText
                    port = value
                }
            }
        }
        return (host, port)
    }
}
