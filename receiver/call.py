"""语音叫号：名单校验后的语音播报、音量托管与全屏提示。

播报规则（可在设置里改）：
    间隔 10 秒重复一次，共 5 遍；期间把系统音量强制到 100%，结束后还原。

TTS 用 Windows 自带的 SAPI 中文语音（Microsoft Huihui），不需要联网。
"""
from __future__ import annotations

import queue
import threading
import time

DEFAULT_TEXT = "到办公室"


def build_sentence(name: str, purpose: str) -> str:
    """拼出播报句子：请张三同学到办公室。"""
    purpose = (purpose or "").strip()
    if not purpose:
        purpose = DEFAULT_TEXT
    if not purpose.startswith(("到", "来", "去", "回", "请", "，", ",")):
        purpose = "到" + purpose
    return "请%s同学%s" % (name.strip(), purpose)


class Speaker:
    """SAPI 语音合成，整个程序共用一个实例。"""

    def __init__(self, rate: int = 0) -> None:
        self._lock = threading.Lock()
        self._voice = None
        self._rate = int(rate)
        self.desc = ""
        self.error = ""

    def _ensure(self) -> bool:
        if self._voice is not None:
            return True
        try:
            import comtypes
            import comtypes.client
            try:
                comtypes.CoInitialize()
            except Exception:
                pass
            voice = comtypes.client.CreateObject(
                "SAPI.SpVoice", comtypes.CLSCTX_INPROC_SERVER)
            best = None
            for token in voice.GetVoices():
                try:
                    desc = token.GetDescription()
                    vid = token.Id
                except Exception:
                    continue
                low = (desc + " " + vid).lower()
                if "zh" in low or "chinese" in low or "中文" in desc:
                    best = token
                    self.desc = desc
                    break
            if best is not None:
                voice.Voice = best
            voice.Rate = max(-10, min(10, self._rate))
            voice.Volume = 100
            self._voice = voice
            return True
        except Exception as exc:  # 没装语音包 / COM 不可用
            self.error = "%s" % (exc,)
            return False

    def set_rate(self, rate: int) -> None:
        self._rate = int(rate)
        if self._voice is not None:
            try:
                self._voice.Rate = max(-10, min(10, self._rate))
            except Exception:
                pass

    def speak(self, text: str, async_mode: bool = False) -> bool:
        with self._lock:
            if not self._ensure():
                return False
            try:
                self._voice.Speak(text, 1 if async_mode else 0)
                return True
            except Exception as exc:
                self.error = "%s" % (exc,)
                return False

    def say(self, text: str) -> bool:
        """阻塞播报一句话。"""
        return self.speak(text, async_mode=False)

    def interrupt(self) -> None:
        """立刻打断正在播报的句子（可以跨线程调用）。"""
        voice = self._voice
        if voice is None:
            return
        try:
            voice.Speak("", 2)  # SPF_PURGEBEFORESPEAK
        except Exception:
            pass


class VolumeGuard:
    """把主音量临时拉到 100%，退出时还原。"""

    def __init__(self) -> None:
        self._volume = None
        self._old = None
        self._muted = None

    def _endpoint(self):
        import comtypes
        import comtypes.client
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown, POINTER
        from ctypes import c_float, c_int, c_uint, c_ulong, c_wchar_p

        class IMMDevice(IUnknown):
            _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
            _methods_ = [
                COMMETHOD([], HRESULT, "Activate",
                          (["in"], POINTER(GUID), "iid"),
                          (["in"], c_ulong, "dwClsCtx"),
                          (["in"], POINTER(c_uint), "pActivationParams"),
                          (["out"], POINTER(POINTER(IUnknown)), "ppInterface")),
            ]

        class IMMDeviceEnumerator(IUnknown):
            _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            _methods_ = [
                COMMETHOD([], HRESULT, "EnumAudioEndpoints",
                          (["in"], c_int, "dataFlow"),
                          (["in"], c_ulong, "mask"),
                          (["out"], POINTER(POINTER(IUnknown)), "ppDevices")),
                COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint",
                          (["in"], c_int, "dataFlow"),
                          (["in"], c_int, "role"),
                          (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint")),
                COMMETHOD([], HRESULT, "GetDevice",
                          (["in"], c_ulong, "a"), (["in"], c_ulong, "b"),
                          (["out"], POINTER(POINTER(IUnknown)), "p")),
                COMMETHOD([], HRESULT, "RegisterEndpointNotificationCallback",
                          (["in"], c_ulong, "a"), (["in"], c_ulong, "b")),
                COMMETHOD([], HRESULT, "UnregisterEndpointNotificationCallback",
                          (["in"], c_ulong, "a"), (["in"], c_ulong, "b")),
            ]

        class IAudioEndpointVolume(IUnknown):
            _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            _methods_ = [
                COMMETHOD([], HRESULT, "RegisterControlChangeNotify",
                          (["in"], c_ulong, "a"), (["in"], c_ulong, "b")),
                COMMETHOD([], HRESULT, "UnregisterControlChangeNotify",
                          (["in"], c_ulong, "a"), (["in"], c_ulong, "b")),
                COMMETHOD([], HRESULT, "GetChannelCount",
                          (["out"], POINTER(c_uint), "p")),
                COMMETHOD([], HRESULT, "SetMasterVolumeLevel",
                          (["in"], c_float, "l"), (["in"], POINTER(GUID), "ctx")),
                COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar",
                          (["in"], c_float, "l"), (["in"], POINTER(GUID), "ctx")),
                COMMETHOD([], HRESULT, "GetMasterVolumeLevel",
                          (["out"], POINTER(c_float), "p")),
                COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar",
                          (["out"], POINTER(c_float), "p")),
                COMMETHOD([], HRESULT, "SetChannelVolumeLevel",
                          (["in"], c_uint, "ch"), (["in"], c_float, "l"),
                          (["in"], POINTER(GUID), "ctx")),
                COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar",
                          (["in"], c_uint, "ch"), (["in"], c_float, "l"),
                          (["in"], POINTER(GUID), "ctx")),
                COMMETHOD([], HRESULT, "GetChannelVolumeLevel",
                          (["in"], c_uint, "ch"), (["out"], POINTER(c_float), "p")),
                COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar",
                          (["in"], c_uint, "ch"), (["out"], POINTER(c_float), "p")),
                COMMETHOD([], HRESULT, "SetMute",
                          (["in"], c_int, "mute"), (["in"], POINTER(GUID), "ctx")),
                COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int), "p")),
            ]

        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        enum = comtypes.client.CreateObject(
            GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
            interface=IMMDeviceEnumerator, clsctx=comtypes.CLSCTX_ALL)
        device = enum.GetDefaultAudioEndpoint(0, 1)  # eRender, eMultimedia
        return device.Activate(IAudioEndpointVolume._iid_,
                               comtypes.CLSCTX_ALL, None).QueryInterface(
                                   IAudioEndpointVolume)

    def __enter__(self):
        try:
            self._volume = self._endpoint()
            self._old = self._volume.GetMasterVolumeLevelScalar()
            self._muted = bool(self._volume.GetMute())
            self._volume.SetMute(0, None)
            self._volume.SetMasterVolumeLevelScalar(1.0, None)
        except Exception:
            self._volume = None
        return self

    def __exit__(self, *exc):
        if self._volume is not None:
            try:
                if self._old is not None:
                    self._volume.SetMasterVolumeLevelScalar(self._old, None)
                if self._muted:
                    self._volume.SetMute(1, None)
            except Exception:
                pass
        return False


class CallEngine:
    """队列化执行叫号：每 10 秒播一遍，共 5 遍。"""

    def __init__(self, emit, check_name, repeat: int = 5, interval: float = 10.0,
                 rate: int = 0):
        self.emit = emit
        self.check_name = check_name
        self.repeat = max(1, int(repeat))
        self.interval = max(3.0, float(interval))
        self.speaker = Speaker(rate)
        self._queue: "queue.Queue[dict]" = queue.Queue()
        self._stop = threading.Event()
        self._abort = threading.Event()
        self._thread: threading.Thread | None = None
        self.busy = False

    # ---------------------------------------------------------- 生命周期
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="call", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._abort.set()

    def submit(self, name: str, purpose: str, source: str = "", force: bool = False) -> bool:
        """校验姓名后入队；姓名不在名单里直接屏蔽。"""
        name = (name or "").strip()
        purpose = (purpose or "").strip()
        if not name:
            self.emit("call_blocked", {"name": name, "reason": "姓名为空",
                                       "source": source})
            return False
        student = self.check_name(name)
        if student is None and not force:
            self.emit("call_blocked", {"name": name, "purpose": purpose,
                                       "reason": "名单里没有「%s」" % name,
                                       "source": source})
            return False
        self._queue.put({"name": student.name if student else name,
                         "purpose": purpose, "source": source,
                         "query": name})
        self.emit("call_queued", {"name": student.name if student else name,
                                  "purpose": purpose, "source": source,
                                  "pending": self._queue.qsize()})
        return True

    def abort(self) -> None:
        self._abort.set()
        self.speaker.interrupt()

    # ---------------------------------------------------------- 播报
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.4)
            except queue.Empty:
                continue
            self._run(item)

    def _run(self, item: dict) -> None:
        self._abort.clear()
        self.busy = True
        name = item["name"]
        purpose = item["purpose"]
        sentence = build_sentence(name, purpose)
        total = self.repeat
        self.emit("call_start", {"name": name, "purpose": purpose,
                                 "sentence": sentence, "total": total,
                                 "source": item.get("source", "")})
        ok = True
        try:
            with VolumeGuard():
                for index in range(1, total + 1):
                    if self._abort.is_set():
                        break
                    self.emit("call_tick", {"index": index, "total": total})
                    began = time.time()
                    ok = self.speaker.say(sentence) and ok
                    if index >= total or self._abort.is_set():
                        break
                    left = self.interval - (time.time() - began)
                    while left > 0:
                        if self._abort.is_set() or self._stop.is_set():
                            break
                        step = min(0.2, left)
                        time.sleep(step)
                        left -= step
        finally:
            self.busy = False
            self.emit("call_end", {"name": name, "purpose": purpose,
                                   "aborted": self._abort.is_set(),
                                   "ok": ok, "speaker_error": self.speaker.error})
