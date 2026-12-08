"""公网中继：借助 ntfy.sh 的公开通道，手机和电脑不在同一局域网也能收到呼叫。

为什么用 ntfy：
  · 不需要自己租服务器、不需要域名，电脑和手机都只要能上网就行；
  · 发布是普通 HTTP POST，手机端用 HttpURLConnection 几行代码即可；
  · 订阅是一条长连接（NDJSON 流），电脑端一直挂着，消息 1 秒左右到达。

通道名 = classcall-<通道码>，通道码在电脑端「语音叫号」页面显示，
手机端填同一个通道码即可。通道码相当于房间口令，请勿外传。
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

BASE = "https://ntfy.sh"
USER_AGENT = "ClassCall/1.0 (+classroom)"
ALPHABET = "ACDEFGHJKLMNPQRTUVWXY23456789"


def new_room(length: int = 6) -> str:
    import secrets
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def room_token(room: str) -> str:
    room = (room or "").strip().upper()
    return room or "CLASS"


def topic(room: str) -> str:
    return "classcall-" + room_token(room)


def publish(room: str, payload: dict, timeout: float = 8.0) -> bool:
    """把一条消息发到通道（手机端同款协议）。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        "%s/%s" % (BASE, topic(room)), data=body, method="POST",
        headers={"User-Agent": USER_AGENT,
                 "Content-Type": "text/plain; charset=utf-8"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, OSError):
        return False


class Subscriber:
    """常驻订阅线程：连上通道读 JSON 流，断了自动重连。"""

    def __init__(self, room: str, on_message, on_status):
        self.room = room
        self.on_message = on_message
        self.on_status = on_status
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False

    def set_room(self, room: str) -> None:
        if room == self.room:
            return
        self.room = room
        self.restart()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="relay", daemon=True)
        self._thread.start()

    def restart(self) -> None:
        self.stop()
        self.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._thread = None

    def _loop(self) -> None:
        failures = 0
        while not self._stop.is_set():
            url = "%s/%s/json" % (BASE, topic(self.room))
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=90) as response:
                    self.connected = True
                    failures = 0
                    self.on_status("online", "")
                    for raw in response:
                        if self._stop.is_set():
                            break
                        line = raw.strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line.decode("utf-8", "replace"))
                        except ValueError:
                            continue
                        if event.get("event") != "message":
                            continue
                        try:
                            payload = json.loads(event.get("message") or "{}")
                        except ValueError:
                            continue
                        if isinstance(payload, dict):
                            self.on_message(payload)
            except Exception as exc:  # 断网 / 服务端重启
                self.connected = False
                failures += 1
                self.on_status("offline", "%s" % (exc,))
            finally:
                self.connected = False
            if self._stop.is_set():
                break
            time.sleep(min(20.0, 2.0 + failures * 2.0))
