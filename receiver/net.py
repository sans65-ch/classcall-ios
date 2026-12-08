"""局域网服务：UDP 广播发现 + TCP 叫号通道。

学生端先发 UDP 广播寻找老师机（不用手填 IP），拿到回复后通过 TCP 提交呼叫，
TCP 保证不丢包、能拿到明确回执。

请求/响应都是「一行 JSON」：
  上线发现  {"t":"ping"}
  拉取名单  {"t":"roster"}
  提交呼叫  {"t":"call","name":"张三","purpose":"到办公室"}
  查询状态  {"t":"status"}
"""
from __future__ import annotations

import json
import socket
import threading

MAX_PACKET = 8192
APP_ID = "class-call"


def local_ips() -> list[str]:
    """尽量列出本机可被学生访问的 IPv4 地址。"""
    ips: set[str] = set()
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            ips.add(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


class LanService:
    def __init__(self, attendance, on_call=None, udp_port=45678, tcp_port=45679):
        self.att = attendance
        self.on_call = on_call
        self.udp_port = udp_port
        self.tcp_port = tcp_port
        self._stop = threading.Event()
        self._udp_sock: socket.socket | None = None
        self._tcp_sock: socket.socket | None = None
        self._threads: list[threading.Thread] = []

    # ------------------------------------------------------------ 生命周期
    def start(self) -> None:
        self._stop.clear()
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            pass
        udp.bind(("0.0.0.0", self.udp_port))
        udp.settimeout(0.5)
        self._udp_sock = udp

        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        tcp.bind(("0.0.0.0", self.tcp_port))
        tcp.listen(64)
        tcp.settimeout(0.5)
        self._tcp_sock = tcp

        self._threads = [
            threading.Thread(target=self._udp_loop, name="udp", daemon=True),
            threading.Thread(target=self._tcp_loop, name="tcp", daemon=True),
        ]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._stop.set()
        for sock in (self._udp_sock, self._tcp_sock):
            try:
                if sock:
                    sock.close()
            except OSError:
                pass
        self._udp_sock = None
        self._tcp_sock = None
        for t in self._threads:
            t.join(timeout=1.0)
        self._threads = []

    # ------------------------------------------------------------ 报文
    def _pong(self) -> dict:
        return {
            "t": "pong",
            "app": APP_ID,
            "ver": 1,
            "node": socket.gethostname(),
            "tcp": self.tcp_port,
            "total": self.att.total(),
        }

    def _dispatch(self, msg: dict, addr) -> dict:
        kind = msg.get("t")
        if kind == "ping":
            return self._pong()
        if kind == "status":
            return {"t": "status", "ok": True, "total": self.att.total()}
        if kind == "roster":
            students = self.att.all_students()
            return {
                "t": "roster",
                "ok": True,
                "total": len(students),
                "students": [
                    {"sid": s.sid, "name": s.name} for s in students
                ],
            }
        if kind == "call":
            name = str(msg.get("name", "")).strip()
            purpose = str(msg.get("purpose", "")).strip()
            ok = False
            if self.on_call is not None:
                ok = bool(self.on_call(name, purpose, "手机 · 局域网"))
            return {
                "t": "ack",
                "ok": ok,
                "code": "queued" if ok else "blocked",
                "msg": ("已呼叫「%s」" % name) if ok else ("名单里没有「%s」，已屏蔽" % name),
                "name": name,
            }
        return {"t": "error", "ok": False, "msg": "unknown request"}

    # ------------------------------------------------------------ UDP
    def _udp_loop(self) -> None:
        sock = self._udp_sock
        while not self._stop.is_set() and sock:
            try:
                raw, addr = sock.recvfrom(MAX_PACKET)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            reply = self._dispatch(msg, addr)
            try:
                sock.sendto(json.dumps(reply, ensure_ascii=False).encode("utf-8"), addr)
            except OSError:
                pass

    # ------------------------------------------------------------ TCP
    def _tcp_loop(self) -> None:
        sock = self._tcp_sock
        while not self._stop.is_set() and sock:
            try:
                conn, addr = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._serve_conn, args=(conn, addr), daemon=True
            ).start()

    def _serve_conn(self, conn: socket.socket, addr) -> None:
        try:
            conn.settimeout(6.0)
            buf = b""
            while b"\n" not in buf and len(buf) < MAX_PACKET:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
            if not buf:
                return
            line = buf.split(b"\n", 1)[0]
            try:
                msg = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                msg = {}
            if not isinstance(msg, dict):
                msg = {}
            reply = self._dispatch(msg, addr)
            conn.sendall((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
