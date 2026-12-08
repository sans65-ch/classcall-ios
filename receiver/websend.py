"""内置网页发送端。

老师电脑上顺带开一个很小的网页服务（默认 45680），学生在同一 WiFi 下用手机
浏览器打开 http://电脑IP:45680 就能直接叫号，不用装 App。

只处理四种请求：
    GET  /            发送页面
    GET  /api/ping    探活（页面用来看"是否连上电脑"）
    GET  /api/roster  当前名单（输入框自动补全用）
    POST /api/call    叫号（和 TCP 45679 的 call 同一套校验，名字不在名单里会返回 blocked）
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 8192


class _Handler(BaseHTTPRequestHandler):
    server_version = "ClassCallWeb/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args) -> None:  # 不刷屏
        pass

    # ------------------------------------------------------------ 输出
    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_bytes(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(code, body, "application/json; charset=utf-8")

    def _send_text(self, code: int, text: str) -> None:
        self._send_bytes(code, text.encode("utf-8"), "text/plain; charset=utf-8")

    def _send_file(self, name: str, ctype: str) -> None:
        path = os.path.join(self.server.web_root, name)
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            self._send_text(404, "not found")
            return
        self._send_bytes(200, body, ctype)

    # ------------------------------------------------------------ 路由
    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        route = self.path.split("?")[0]
        if route in ("/", "/index.html"):
            self._send_file("index.html", "text/html; charset=utf-8")
        elif route == "/manifest.json":
            self._send_file("manifest.json", "application/manifest+json; charset=utf-8")
        elif route == "/api/ping":
            self._send_json({"ok": True, "app": "class-call",
                             "total": self.server.web_total()})
        elif route == "/api/roster":
            self._send_json(self.server.web_roster())
        elif route in ("/icon-180.png", "/icon-192.png", "/icon-512.png"):
            self._send_file(route.lstrip("/"), "image/png")
        else:
            self._send_text(404, "not found")

    def do_POST(self) -> None:
        route = self.path.split("?")[0]
        if route != "/api/call":
            self._send_text(404, "not found")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = b""
        if 0 < length <= MAX_BODY:
            try:
                raw = self.rfile.read(length)
            except OSError:
                raw = b""
        try:
            payload = json.loads(raw.decode("utf-8", "replace") or "{}")
            if not isinstance(payload, dict):
                raise ValueError
        except ValueError:
            self._send_json({"ok": False, "code": "bad", "msg": "请求格式不对"}, 400)
            return

        name = str(payload.get("name", "")).strip()
        purpose = str(payload.get("purpose", "")).strip()
        if not name:
            self._send_json({"ok": False, "code": "blocked", "msg": "姓名为空"})
            return
        try:
            accepted = bool(self.server.web_submit(name, purpose, "手机 · 网页"))
        except Exception as exc:  # 叫号引擎异常也不要 500
            self._send_json({"ok": False, "code": "error", "msg": "%s" % exc})
            return
        if accepted:
            self._send_json({"ok": True, "code": "queued", "name": name})
        else:
            self._send_json({"ok": False, "code": "blocked", "name": name,
                             "msg": "名单里没有「%s」，已屏蔽" % name})


class WebSender:
    """网页服务：start() 后浏览器即可访问，stop() 释放端口。"""

    def __init__(self, port: int, root: str, submit, roster, total):
        self.port = int(port)
        self.httpd = ThreadingHTTPServer(("0.0.0.0", self.port), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.web_root = root
        self.httpd.web_submit = submit
        self.httpd.web_roster = roster
        self.httpd.web_total = total
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self.httpd.serve_forever,
                                        name="websend", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self._thread = None
