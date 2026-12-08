"""接收端界面：自适应分辨率 —— 左侧导航 + 卡片式「语音叫号 / 学生名单 / 设置」。

整体参照学校后台风格：左上角产品标识，左侧一列竖向导航，中间是卡片区。
所有字号、间距、面板宽度都按屏幕分辨率缩放，小屏不溢出、大屏不显得空。
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

import call
import core
import net
import relay
import websend

FONT = "Microsoft YaHei UI"

BG = "#f1f5fb"
SIDEBAR = "#ffffff"
CARD = "#ffffff"
INK = "#0f1d33"
SUB = "#7b8aa3"
LINE = "#e4ebf5"
ACCENT = "#2f6bff"
ACCENT_D = "#1f56e0"
ACCENT_S = "#eaf1ff"
NAVY = "#1c2a55"
NAVY_2 = "#2a3d75"
GREEN = "#0f9d58"
GREEN_S = "#e8f8ef"
RED = "#e0435c"
RED_S = "#fdecef"
AMBER = "#b8791a"
AMBER_S = "#fff6e6"

# 分辨率缩放系数：在 App 创建时根据屏幕尺寸计算，之后所有尺寸都乘以它。
SCALE = 1.0


def scaled(v: float) -> int:
    return max(1, int(round(v * SCALE)))


def font(size: int, bold: bool = False):
    s = max(5, int(round(size * SCALE)))
    return (FONT, s, "bold") if bold else (FONT, s)


def base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


DEFAULT_CONFIG = {
    "udp_port": 45678,
    "tcp_port": 45679,
    "last_roster": "",
    "call_room": "",
    "relay_on": True,
    "call_repeat": 5,
    "call_interval": 10,
    "call_rate": 0,
    "call_purpose": "到办公室",
    "web_port": 45680,
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    path = os.path.join(base_dir(), "config.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict) -> None:
    path = os.path.join(base_dir(), "config.json")
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    """在 Canvas 上画圆角矩形（用平滑多边形近似）。"""
    r = max(2, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class Card(tk.Frame):
    """圆角白色卡片：Canvas 画底，内容放在 card.body 里。"""

    def __init__(self, master, bg=CARD, radius=None, height=None, parent_bg=BG):
        super().__init__(master, bg=parent_bg)
        if height:
            self.configure(height=height)
        self.pack_propagate(False)
        self.grid_propagate(False)
        self._radius = radius if radius is not None else scaled(14)
        self.canvas = tk.Canvas(self, bg=parent_bg, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=bg)
        pad = scaled(7)
        self._pad = pad
        self._win = self.canvas.create_window(pad, pad, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", self._redraw)

    def _redraw(self, ev):
        self.canvas.delete("card")
        round_rect(self.canvas, 1, 1, ev.width - 1, ev.height - 1, self._radius,
                   fill=self.body["bg"], outline=LINE, tags="card")
        self.canvas.tag_lower("card")
        self.canvas.itemconfigure(self._win,
                                  width=max(1, ev.width - 2 * self._pad),
                                  height=max(1, ev.height - 2 * self._pad))


class Pill(tk.Canvas):
    """胶囊按钮 / 标签。"""

    def __init__(self, master, text, command=None, height=30, padx=14, size=9,
                 bg=ACCENT_S, fg=ACCENT, bold=True, hover=None, radius=None,
                 parent_bg=CARD, width_extra=0):
        super().__init__(master, height=scaled(height), bg=parent_bg,
                         highlightthickness=0, bd=0)
        self._text = text
        self._cmd = command
        self._padx = scaled(padx)
        self._size = size
        self._bold = bold
        self._font = font(size, bold)
        self._bg = bg
        self._fg = fg
        self._hover = hover or bg
        self._h = height
        self._radius = (radius if radius is not None else height // 2)
        self._hovering = False
        self._enabled = True
        self._width_extra = scaled(width_extra)
        self.configure(width=self._measure(), cursor="hand2" if command else "arrow")
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        if command:
            self.bind("<Button-1>", self._on_click)

    def _measure(self) -> int:
        return tkfont.Font(font=self._font).measure(self._text) + self._padx * 2 + self._width_extra

    def _on_click(self, _e):
        if self._enabled and self._cmd:
            self._cmd()

    def _on_enter(self, _e):
        if not self._enabled:
            return
        self._hovering = True
        self._draw()

    def _on_leave(self, _e):
        self._hovering = False
        self._draw()

    def _draw(self):
        w = int(self.winfo_width())
        h = int(self.winfo_height())
        if w <= 1 or h <= 1:
            return
        self.delete("all")
        fill = self._hover if (self._hovering and self._enabled) else self._bg
        round_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=fill, outline="")
        self.create_text(w / 2.0, h / 2.0, text=self._text, fill=self._fg,
                         font=self._font)

    def set_style(self, text=None, bg=None, fg=None, hover=None):
        if text is not None:
            self._text = text
            self.configure(width=self._measure())
        if bg:
            self._bg = bg
        if fg:
            self._fg = fg
        if hover:
            self._hover = hover
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if (enabled and self._cmd) else "arrow")
        self._draw()


class NavItem(tk.Canvas):
    """左侧导航项：圆角高亮 + 图标 + 文字。"""

    def __init__(self, master, icon, text, command, active=False):
        super().__init__(master, height=scaled(40), bg=SIDEBAR, highlightthickness=0,
                         bd=0, cursor="hand2")
        self._icon = icon
        self._text = text
        self._cmd = command
        self._active = active
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._enter(True))
        self.bind("<Leave>", lambda e: self._enter(False))
        self.bind("<Button-1>", lambda e: self._cmd())

    def _enter(self, flag):
        self._hover = flag
        self._draw()

    def set_active(self, flag: bool) -> None:
        self._active = flag
        self._draw()

    def _draw(self):
        w = int(self.winfo_width())
        h = int(self.winfo_height())
        if w <= 1:
            return
        self.delete("all")
        if self._active:
            round_rect(self, scaled(8), scaled(4), w - scaled(8), h - scaled(4),
                       scaled(10), fill=ACCENT_S, outline="")
            fg = ACCENT
        elif self._hover:
            round_rect(self, scaled(8), scaled(4), w - scaled(8), h - scaled(4),
                       scaled(10), fill="#f4f7fd", outline="")
            fg = INK
        else:
            fg = "#5b6b82"
        self.create_text(scaled(26), h / 2.0, text=self._icon, fill=fg, font=font(11))
        self.create_text(scaled(46), h / 2.0, text=self._text, fill=fg, anchor="w",
                         font=font(10, bold=self._active))


class CallOverlay(tk.Toplevel):
    """叫号时的全屏提示：请 XXX 同学到办公室。字号随屏幕大小缩放。"""

    def __init__(self, master, on_stop):
        super().__init__(master)
        self.configure(bg=NAVY)
        self.title("语音叫号")
        self.attributes("-fullscreen", True)
        self.attributes("-topmost", True)
        self.bind("<Escape>", lambda _e: on_stop())
        self.protocol("WM_DELETE_WINDOW", on_stop)

        sw = self.winfo_screenwidth()
        name_size = max(56, int(sw * 0.075))
        side_size = max(28, int(name_size * 0.45))
        dot_size = max(12, int(name_size * 0.20))
        tick_size = max(10, int(name_size * 0.13))
        tiny_size = max(9, int(name_size * 0.11))

        tk.Label(self, text="班级远程点名 · 语音叫号", bg=NAVY, fg="#7d90c4",
                 font=(FONT, tiny_size)).pack(pady=(scaled(40), 0))

        row = tk.Frame(self, bg=NAVY)
        row.pack(expand=True)
        self.head_label = tk.Label(row, text="请", bg=NAVY, fg="#c7d4f2",
                                   font=(FONT, side_size))
        self.head_label.pack(side="left", padx=(0, scaled(16)), pady=(scaled(26), 0))
        self.name_label = tk.Label(row, text="", bg=NAVY, fg="#ffffff",
                                   font=(FONT, name_size, "bold"))
        self.name_label.pack(side="left")
        self.tail_label = tk.Label(row, text="同学到办公室", bg=NAVY, fg="#c7d4f2",
                                   font=(FONT, side_size))
        self.tail_label.pack(side="left", padx=(scaled(16), 0), pady=(scaled(26), 0))

        self.dots = tk.Label(self, text="", bg=NAVY, fg="#4ef08b",
                             font=(FONT, dot_size))
        self.dots.pack(pady=(scaled(18), 0))
        self.tick_label = tk.Label(self, text="", bg=NAVY, fg="#7d90c4",
                                   font=(FONT, tick_size))
        self.tick_label.pack(pady=(scaled(6), 0))
        tk.Label(self, text="点击右上角按钮停止并关闭本屏", bg=NAVY, fg="#4d5f92",
                 font=(FONT, tiny_size)).pack(side="bottom", pady=scaled(28))

        # 触屏关闭按钮：右上角红色圆形 X，手指点一下即停止并关闭
        close_size = max(56, int(name_size * 0.62))
        pad = max(8, int(close_size * 0.30))
        self._close = tk.Canvas(self, width=close_size, height=close_size, bg=NAVY,
                                highlightthickness=0, cursor="hand2")
        self._close.place(relx=1.0, rely=0.0, x=-scaled(20), y=scaled(20), anchor="ne")
        self._close.create_oval(2, 2, close_size - 2, close_size - 2,
                                fill="#d33a4e", outline="#8f1626",
                                width=max(2, close_size // 24))
        lw = max(3, close_size // 11)
        self._close.create_line(pad, pad, close_size - pad, close_size - pad,
                                fill="#ffffff", width=lw, capstyle="round")
        self._close.create_line(close_size - pad, pad, pad, close_size - pad,
                                fill="#ffffff", width=lw, capstyle="round")
        self._close.bind("<Button-1>", lambda _e: on_stop())

    def show_call(self, name: str, tail: str, index: int, total: int) -> None:
        self.name_label.config(text=name)
        self.tail_label.config(text=tail)
        self.dots.config(text="● " * index + "○ " * max(0, total - index))
        self.tick_label.config(text="第 %d / %d 遍 · 每 10 秒重复一次" % (index, total))

    def touch(self, index: int, total: int, interval: int) -> None:
        self.dots.config(text="● " * index + "○ " * max(0, total - index))
        self.tick_label.config(text="第 %d / %d 遍 · 每 %d 秒重复一次" % (index, total, interval))


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        global SCALE
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        SCALE = max(0.6, min(1.35, sw / 1440.0, sh / 820.0))

        self.cfg = load_config()
        self.att = core.Attendance()
        self.events: queue.Queue = queue.Queue()
        self.service: net.LanService | None = None
        self._last_roster = self.cfg.get("last_roster") or ""
        if not self.cfg.get("call_room"):
            self.cfg["call_room"] = relay.new_room()
            save_config(self.cfg)
        self.call_engine = call.CallEngine(
            self._on_call_event, self._lookup_student,
            repeat=int(self.cfg.get("call_repeat", 5)),
            interval=float(self.cfg.get("call_interval", 10)),
            rate=int(self.cfg.get("call_rate", 0)))
        self.call_engine.start()
        self.relay = None
        self.web = None
        self.web_port = 0
        self._overlay = None
        self._nav: dict[str, NavItem] = {}
        self._pages: dict[str, tk.Frame] = {}
        self.page = "call"

        self.title("班级远程点名 · 接收端")
        self.minsize(scaled(880), scaled(540))
        self.configure(bg=BG)
        self._set_icon()
        self._setup_style()
        self._build_shell()
        self._build_pages()
        self.show_page("call")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._fit_window()
        self._start_service()
        self._start_relay()
        self._start_web()
        if self._last_roster and os.path.exists(self._last_roster):
            self._load_roster_file(self._last_roster, silent=True)
        self._status("程序已启动，请导入名单")
        self.after(120, self._pump)
        self.after(400, self._tick)

    # ------------------------------------------------------------ 外观
    def _fit_window(self) -> None:
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        width = min(sw - scaled(40), max(scaled(1120), int(sw * 0.92)))
        height = min(sh - scaled(40), max(scaled(680), int(sh * 0.90)))
        self.geometry("%dx%d+%d+%d" % (
            width, height,
            max(0, (sw - width) // 2), max(0, (sh - height) // 2 - 12)))

    def _set_icon(self) -> None:
        roots = [getattr(sys, "_MEIPASS", ""), base_dir()]
        for root in roots:
            if not root:
                continue
            for name in ("assets/app.ico", "app.ico"):
                path = os.path.join(root, name)
                if os.path.exists(path):
                    try:
                        self.iconbitmap(path)
                        return
                    except tk.TclError:
                        pass

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=font(10), background=CARD, foreground=INK)
        style.configure("TFrame", background=CARD)
        style.configure("TLabel", background=CARD, foreground=INK)
        style.configure("Treeview", background=CARD, fieldbackground=CARD,
                        rowheight=scaled(34), font=font(10), borderwidth=0,
                        relief="flat")
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Treeview.Heading", background="#f7f9fd", foreground="#6b7a91",
                        font=font(9, bold=True), relief="flat",
                        padding=(scaled(6), scaled(9)), borderwidth=0)
        style.map("Treeview.Heading", background=[("active", "#eef3fb")])
        style.map("Treeview", background=[("selected", ACCENT_S)],
                  foreground=[("selected", ACCENT_D)])
        style.configure("TEntry", padding=(scaled(7), scaled(5)),
                        fieldbackground="#f7f9fd", bordercolor=LINE,
                        lightcolor=LINE, darkcolor=LINE)
        style.configure("TCombobox", padding=(scaled(6), scaled(5)))
        style.configure("TScrollbar", background="#dde5f1", troughcolor="#f4f7fc",
                        bordercolor="#f4f7fc", arrowcolor="#8fa0b8", borderwidth=0)
        style.map("TScrollbar", background=[("active", "#c9d5e6")])

    # ------------------------------------------------------------ 骨架
    def _build_shell(self) -> None:
        self.sidebar = tk.Frame(self, bg=SIDEBAR, width=scaled(196))
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        tk.Frame(self, bg=LINE, width=1).pack(side="left", fill="y")

        main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        self._build_topbar(main)
        self._build_statusbar(main)
        self.host = tk.Frame(main, bg=BG)
        self.host.pack(fill="both", expand=True, padx=scaled(18), pady=(scaled(14), scaled(14)))

    def _build_sidebar(self) -> None:
        logo = tk.Frame(self.sidebar, bg=SIDEBAR, height=scaled(74))
        logo.pack(fill="x")
        logo.pack_propagate(False)
        mark = tk.Canvas(logo, width=scaled(34), height=scaled(34), bg=SIDEBAR,
                         highlightthickness=0)
        mark.place(x=scaled(18), y=scaled(20))
        round_rect(mark, 0, 0, scaled(34), scaled(34), scaled(11), fill=ACCENT, outline="")
        mark.create_text(scaled(17), scaled(18), text="点", fill="#ffffff",
                         font=font(12, bold=True))
        tk.Label(logo, text="班级远程点名", bg=SIDEBAR, fg=INK,
                 font=font(13, bold=True)).place(x=scaled(62), y=scaled(17))
        tk.Label(logo, text="语音叫号系统", bg=SIDEBAR, fg="#9aa8bd",
                 font=font(8)).place(x=scaled(62), y=scaled(41))

        tk.Frame(self.sidebar, bg=LINE, height=1).pack(
            fill="x", padx=scaled(16), pady=(scaled(2), scaled(12)))

        tk.Label(self.sidebar, text="工作台", bg=SIDEBAR, fg="#a8b5c8",
                 font=font(8)).pack(anchor="w", padx=scaled(26), pady=(0, scaled(6)))
        self._add_nav("call", "🔔", "语音叫号", lambda: self.show_page("call"))
        self._add_nav("roster", "▤", "学生名单", lambda: self.show_page("roster"))

        tk.Label(self.sidebar, text="工具", bg=SIDEBAR, fg="#a8b5c8",
                 font=font(8)).pack(anchor="w", padx=scaled(26), pady=(scaled(18), scaled(6)))
        self._add_nav("settings", "⚙", "设置", self.open_settings)

        foot = tk.Frame(self.sidebar, bg=SIDEBAR)
        foot.pack(side="bottom", fill="x", pady=(0, scaled(16)))
        tk.Frame(foot, bg=LINE, height=1).pack(fill="x", padx=scaled(16),
                                               pady=(0, scaled(12)))
        tk.Label(foot, text="v1.1 · 叫号版", bg=SIDEBAR, fg="#a8b5c8",
                 font=font(8)).pack(anchor="w", padx=scaled(26))
        tk.Label(foot, text="跨网络 · 自动校验名单", bg=SIDEBAR, fg="#c3cddb",
                 font=font(8)).pack(anchor="w", padx=scaled(26), pady=(scaled(2), 0))

    def _add_nav(self, key: str, icon: str, text: str, command) -> None:
        item = NavItem(self.sidebar, icon, text, command,
                       active=(key == self.page))
        item.pack(fill="x", padx=scaled(10), pady=1)
        self._nav[key] = item

    def _build_topbar(self, parent) -> None:
        bar = tk.Frame(parent, bg=CARD, height=scaled(62))
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)
        tk.Frame(parent, bg=LINE, height=1).pack(side="top", fill="x")

        self.page_title = tk.Label(bar, text="语音叫号", bg=CARD, fg=INK,
                                   font=font(14, bold=True))
        self.page_title.place(x=scaled(20), y=scaled(14))
        self.page_crumb = tk.Label(bar, text="手机发来呼叫，电脑自动校验名单并播报",
                                   bg=CARD, fg=SUB, font=font(8))
        self.page_crumb.place(x=scaled(20), y=scaled(39))

        self.clock_label = tk.Label(bar, text="--:--:--", bg=CARD, fg=INK,
                                    font=font(13, bold=True))
        self.clock_label.pack(side="right", padx=(scaled(12), scaled(22)))
        self.addr_label = tk.Label(bar, text="", bg=CARD, fg=SUB, font=font(8))
        self.addr_label.pack(side="right", padx=(scaled(12), scaled(12)))

    def _build_statusbar(self, parent) -> None:
        bar = tk.Frame(parent, bg=CARD, height=scaled(30))
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        tk.Frame(bar, bg=LINE, height=1).pack(side="top", fill="x")
        self.status_label = tk.Label(bar, text="正在启动服务…", bg=CARD, fg=SUB,
                                     font=font(8), anchor="w")
        self.status_label.pack(side="left", fill="x", expand=True, padx=scaled(18))
        tk.Label(bar, text="学生端 APK · 安卓 5.0+", bg=CARD, fg="#b6c1d1",
                 font=font(8)).pack(side="right", padx=scaled(18))

    # ------------------------------------------------------------ 页面
    def _build_pages(self) -> None:
        self._pages["call"] = tk.Frame(self.host, bg=BG)
        self._pages["roster"] = tk.Frame(self.host, bg=BG)
        self._build_call_page(self._pages["call"])
        self._build_roster_page(self._pages["roster"])

    def show_page(self, key: str) -> None:
        if key not in self._pages:
            return
        self.page = key
        for frame in self._pages.values():
            frame.pack_forget()
        self._pages[key].pack(fill="both", expand=True)
        for name, item in self._nav.items():
            item.set_active(name == key)
        titles = {
            "call": ("语音叫号", "手机发来呼叫，电脑自动校验名单并语音播报"),
            "roster": ("学生名单", "导入 .txt 名单，也可以手动增删学生"),
        }
        title, crumb = titles.get(key, ("语音叫号", ""))
        self.page_title.config(text=title)
        self.page_crumb.config(text=crumb)
        if key == "roster":
            self._refresh_roster_page()

    # ------------------------------------------------------------ 语音叫号页
    def _build_call_page(self, parent) -> None:
        left = tk.Frame(parent, bg=BG)
        left.pack(side="left", fill="both", expand=True)

        card = Card(left, height=scaled(230))
        card.pack(fill="x")
        b = card.body
        head = tk.Frame(b, bg=CARD)
        head.pack(fill="x", padx=scaled(18), pady=(scaled(14), 0))
        tk.Label(head, text="语音叫号", bg=CARD, fg=INK,
                 font=font(11, bold=True)).pack(side="left")
        Pill(head, "名单校验", height=22, padx=9, size=8, bold=False,
             bg=ACCENT_S, fg=ACCENT).pack(side="left", padx=(scaled(8), 0))
        self.web_hint = tk.Label(head, text="手机端填姓名和目的 → 电脑校验后自动播报",
                                 bg=CARD, fg=SUB, font=font(8))
        self.web_hint.pack(side="right")

        form = tk.Frame(b, bg=CARD)
        form.pack(fill="x", padx=scaled(18), pady=(scaled(16), 0))
        tk.Label(form, text="学生姓名", bg=CARD, fg=SUB,
                 font=font(8)).pack(side="left", padx=(0, scaled(6)))
        self.call_name = tk.StringVar()
        ttk.Entry(form, textvariable=self.call_name, width=14,
                  font=font(11)).pack(side="left", padx=(0, scaled(14)))
        tk.Label(form, text="目的", bg=CARD, fg=SUB,
                 font=font(8)).pack(side="left", padx=(0, scaled(6)))
        self.call_purpose = tk.StringVar(value=self.cfg.get("call_purpose") or "到办公室")
        ttk.Entry(form, textvariable=self.call_purpose, width=16,
                  font=font(11)).pack(side="left", padx=(0, scaled(12)))
        Pill(form, "立即播报", height=36, padx=18, size=9, bg=ACCENT, fg="#ffffff",
             hover=ACCENT_D, command=self._manual_call).pack(side="left")
        Pill(form, "试听", height=36, padx=12, size=9, bold=False, bg="#f2f6fd",
             fg="#5b6b82", hover="#e7eefb",
             command=self._test_voice).pack(side="left", padx=(scaled(8), 0))

        chips = tk.Frame(b, bg=CARD)
        chips.pack(fill="x", padx=scaled(18), pady=(scaled(12), 0))
        tk.Label(chips, text="常用目的", bg=CARD, fg="#9aa8bd",
                 font=font(8)).pack(side="left", padx=(0, scaled(8)))
        for text in ("到办公室", "到年级组", "到班主任处", "回教室"):
            Pill(chips, text, height=26, padx=10, size=8, bold=False,
                 bg="#f2f6fd", fg="#5b6b82", hover="#e7eefb",
                 command=lambda t=text: self._set_purpose(t)).pack(
                     side="left", padx=(0, scaled(6)))

        foot = tk.Frame(b, bg=CARD)
        foot.pack(fill="x", padx=scaled(18), pady=(scaled(16), scaled(12)))
        self.call_state = tk.Label(foot, text="等待呼叫 · 共 5 遍，每 10 秒一遍",
                                   bg=CARD, fg=SUB, font=font(9))
        self.call_state.pack(side="left")
        self.call_abort_pill = Pill(foot, "停止播报", height=30, padx=14, size=9,
                                    bold=False, bg="#f4f6fa", fg="#b6c1d1",
                                    hover="#f4f6fa", command=self._abort_call)
        self.call_abort_pill.pack(side="right")
        self.call_abort_pill.set_enabled(False)

        hist = Card(left)
        hist.pack(fill="both", expand=True, pady=(scaled(12), 0))
        hb = hist.body
        hhead = tk.Frame(hb, bg=CARD)
        hhead.pack(fill="x", padx=scaled(16), pady=(scaled(12), scaled(4)))
        tk.Label(hhead, text="呼叫记录", bg=CARD, fg=INK,
                 font=font(10, bold=True)).pack(side="left")
        tk.Label(hhead, text="名单里没有的姓名会被直接屏蔽，不会播报", bg=CARD,
                 fg="#9aa8bd", font=font(8)).pack(side="right")
        self.call_log = tk.Text(hb, bg=CARD, fg="#42506a", font=font(9),
                                relief="flat", highlightthickness=0, wrap="word",
                                bd=0, padx=scaled(16), pady=scaled(6), state="disabled",
                                spacing3=3)
        self.call_log.pack(fill="both", expand=True, pady=(0, scaled(12)))
        self.call_log.tag_configure("time", foreground="#9aa8bd", font=font(8))
        self.call_log.tag_configure("ok", foreground=GREEN)
        self.call_log.tag_configure("name", foreground=INK, font=font(9, bold=True))
        self.call_log.tag_configure("err", foreground=RED)
        self.call_log.tag_configure("info", foreground="#5b6b82")

        right = tk.Frame(parent, bg=BG, width=scaled(330))
        right.pack(side="right", fill="y", padx=(scaled(12), 0))
        right.pack_propagate(False)
        rc = Card(right)
        rc.pack(fill="both", expand=True)
        rb = rc.body

        tk.Label(rb, text="跨网络呼叫", bg=CARD, fg=INK,
                 font=font(11, bold=True)).pack(anchor="w", padx=scaled(18),
                                                pady=(scaled(16), 0))
        tk.Label(rb, text="手机不连同一个 WiFi 也能用", bg=CARD, fg=SUB,
                 font=font(8)).pack(anchor="w", padx=scaled(18),
                                    pady=(scaled(2), scaled(14)))

        tk.Label(rb, text="通道码", bg=CARD, fg="#8494ab",
                 font=font(8)).pack(anchor="w", padx=scaled(18))
        self.room_label = tk.Label(rb, text=self.cfg["call_room"], bg=CARD,
                                   fg=ACCENT, font=("Consolas", scaled(26), "bold"))
        self.room_label.pack(anchor="w", padx=scaled(18), pady=(scaled(2), scaled(8)))
        Pill(rb, "复制通道码", height=30, padx=14, size=8, bold=False,
             bg="#f2f6fd", fg="#5b6b82", hover="#e7eefb",
             command=self._copy_room).pack(anchor="w", padx=scaled(18))

        relay_box = tk.Frame(rb, bg="#f7f9fd")
        relay_box.pack(fill="x", padx=scaled(18), pady=(scaled(16), 0))
        inner = tk.Frame(relay_box, bg="#f7f9fd")
        inner.pack(fill="x", padx=scaled(12), pady=scaled(10))
        self.relay_dot = tk.Label(inner, text="●", bg="#f7f9fd", fg="#cbd5e1",
                                  font=font(10))
        self.relay_dot.pack(side="left")
        self.relay_label = tk.Label(inner, text="正在连接公网通道…", bg="#f7f9fd",
                                    fg="#5b6b82", font=font(9))
        self.relay_label.pack(side="left", padx=(scaled(6), 0))

        tk.Label(rb, text="手机端打开 App，填通道码、姓名和目的，点「呼叫」。"
                          "电脑会自动校验名单，只在名单内才播报。",
                 bg=CARD, fg="#8494ab", font=font(8), justify="left",
                 wraplength=scaled(262)).pack(anchor="w", padx=scaled(18),
                                              pady=(scaled(14), 0))

        tk.Frame(rb, bg=LINE, height=1).pack(fill="x", padx=scaled(18),
                                             pady=(scaled(16), scaled(12)))
        tk.Label(rb, text="播报设置", bg=CARD, fg=INK,
                 font=font(9, bold=True)).pack(anchor="w", padx=scaled(18))
        self.rule_label = tk.Label(
            rb, text="重复 %d 遍 · 每 %d 秒一遍 · 语速 %+d" % (
                int(self.cfg.get("call_repeat", 5)),
                int(self.cfg.get("call_interval", 10)),
                int(self.cfg.get("call_rate", 0))),
            bg=CARD, fg=SUB, font=font(8))
        self.rule_label.pack(anchor="w", padx=scaled(18), pady=(scaled(4), 0))
        Pill(rb, "修改播报设置", height=30, padx=14, size=8, bold=False,
             bg="#f2f6fd", fg="#5b6b82", hover="#e7eefb",
             command=self.open_settings).pack(anchor="w", padx=scaled(18),
                                              pady=(scaled(10), 0))

    def _set_purpose(self, text: str) -> None:
        self.call_purpose.set(text)
        self.cfg["call_purpose"] = text
        save_config(self.cfg)

    def _manual_call(self) -> None:
        name = (self.call_name.get() or "").strip()
        purpose = (self.call_purpose.get() or "").strip()
        if not name:
            messagebox.showinfo("提示", "请先填写要呼叫的学生姓名。")
            return
        if self.call_engine.submit(name, purpose, source="本机"):
            self.call_name.set("")

    def _test_voice(self) -> None:
        def run() -> None:
            sentence = call.build_sentence("测试", self.call_purpose.get())
            self.call_engine.speaker.say(sentence)
        threading.Thread(target=run, daemon=True).start()

    def _abort_call(self) -> None:
        self.call_engine.abort()
        self._call_state("已停止播报", AMBER)

    def _copy_room(self) -> None:
        room = self.cfg.get("call_room", "")
        try:
            self.clipboard_clear()
            self.clipboard_append(room)
            self.status_label.config(text="通道码 %s 已复制到剪贴板" % room)
        except tk.TclError:
            pass

    def _call_state(self, text: str, color: str = SUB) -> None:
        self.call_state.config(text=text, fg=color)

    def _call_log(self, text: str, level: str = "info", name: str = "") -> None:
        stamp = time.strftime("%H:%M:%S")
        self.call_log.configure(state="normal")
        self.call_log.insert("end", stamp + "  ", "time")
        if name and name in text:
            head, _sep, tail = text.partition(name)
            self.call_log.insert("end", head, level)
            self.call_log.insert("end", name, "name")
            self.call_log.insert("end", tail + "\n", level)
        else:
            self.call_log.insert("end", text + "\n", level)
        self.call_log.see("end")
        self.call_log.configure(state="disabled")

    def _lookup_student(self, name: str):
        return self.att.find(name)

    # ------------------------------------------------------------ 中继
    def _start_relay(self) -> None:
        if not self.cfg.get("relay_on", True):
            self._on_relay_status("off", "公网中继已关闭")
            return
        self.relay = relay.Subscriber(
            self.cfg["call_room"], self._on_relay_message, self._on_relay_status)
        self.relay.start()

    def _on_relay_message(self, payload: dict) -> None:
        if payload.get("t") != "call":
            return
        name = str(payload.get("name", "")).strip()
        purpose = str(payload.get("purpose", "")).strip()
        self.events.put(("relay_call", {"name": name, "purpose": purpose}))

    def _on_relay_status(self, state: str, detail: str) -> None:
        self.events.put(("relay_status", {"state": state, "detail": detail}))

    def _apply_relay_status(self, state: str, detail: str) -> None:
        if state == "online":
            self.relay_dot.config(fg=GREEN)
            self.relay_label.config(text="公网通道已连接", fg=GREEN)
        elif state == "off":
            self.relay_dot.config(fg="#c3cddb")
            self.relay_label.config(text=detail or "公网中继已关闭", fg=SUB)
        else:
            self.relay_dot.config(fg=AMBER)
            self.relay_label.config(text="公网通道重连中…", fg=AMBER)

    # ------------------------------------------------------------ 叫号事件
    def _on_call_event(self, kind: str, payload: dict) -> None:
        self.events.put((kind, payload))

    def _handle_call_event(self, kind: str, payload: dict) -> None:
        if kind == "call_blocked":
            self._call_log("已屏蔽：%s（%s）" % (payload.get("reason", ""),
                                             payload.get("source", "")), "err")
            self._call_state("已屏蔽不在名单里的姓名：%s" % payload.get("name", ""), RED)
            return
        if kind == "call_queued":
            if payload.get("pending", 0) > 1:
                self._call_log("%s 排队中（前面还有 %d 个）" % (
                    payload.get("name", ""), payload.get("pending", 1) - 1), "info")
            return
        if kind == "call_start":
            self._open_overlay(payload)
            self._call_state("正在播报：请%s同学%s" % (
                payload.get("name", ""), payload.get("purpose") or "到办公室"), ACCENT)
            self._call_log("开始播报：%s（来源：%s）" % (
                payload.get("sentence", ""), payload.get("source") or "本机"), "ok",
                name=payload.get("name", ""))
            self.call_abort_pill.set_style(bg=RED_S, fg=RED, hover="#fbdde3")
            self.call_abort_pill.set_enabled(True)
            return
        if kind == "call_tick":
            if self._overlay and self._overlay.winfo_exists():
                self._overlay.touch(payload.get("index", 1), payload.get("total", 5),
                                    int(self.cfg.get("call_interval", 10)))
            return
        if kind == "call_end":
            self.call_abort_pill.set_style(bg="#f4f6fa", fg="#b6c1d1",
                                           hover="#f4f6fa")
            self.call_abort_pill.set_enabled(False)
            if payload.get("aborted"):
                self._call_state("播报已手动停止", AMBER)
                self._call_log("已手动停止播报", "info")
            elif payload.get("ok"):
                self._call_state("播报完成 · 共 %d 遍" % int(self.cfg.get("call_repeat", 5)),
                                 GREEN)
                self._call_log("播报完成：请%s同学%s（%d 遍）" % (
                    payload.get("name", ""), payload.get("purpose") or "到办公室",
                    int(self.cfg.get("call_repeat", 5))), "ok",
                    name=payload.get("name", ""))
            else:
                self._call_state("播报失败：%s" % (payload.get("speaker_error") or "语音不可用"), RED)
                self._call_log("播报失败：%s" % (payload.get("speaker_error") or "语音不可用"), "err")
            self._close_overlay()
            return

    def _open_overlay(self, payload: dict) -> None:
        if self._overlay is not None and self._overlay.winfo_exists():
            self._overlay.lift()
            return
        try:
            self._overlay = CallOverlay(self, self._close_overlay_now)
        except tk.TclError:
            self._overlay = None
            return
        purpose = payload.get("purpose") or "到办公室"
        if not purpose.startswith(("到", "来", "去", "回", "请")):
            purpose = "到" + purpose
        self._overlay.show_call(payload.get("name", ""), "同学" + purpose, 1,
                                payload.get("total", 5))

    def _close_overlay(self) -> None:
        overlay = self._overlay
        self._overlay = None
        if overlay is not None:
            try:
                overlay.destroy()
            except tk.TclError:
                pass

    def _close_overlay_now(self) -> None:
        """触屏点右上角 X（或按 Esc）时：立即停止播报并关闭全屏叫号。"""
        self.call_engine.abort()
        self._call_state("已停止播报", AMBER)
        self._close_overlay()

    # ------------------------------------------------------------ 名单页
    def _build_roster_page(self, parent) -> None:
        card = Card(parent)
        card.pack(fill="both", expand=True)
        b = card.body

        head = tk.Frame(b, bg=CARD)
        head.pack(fill="x", padx=scaled(18), pady=(scaled(16), scaled(4)))
        tk.Label(head, text="班级学生名单", bg=CARD, fg=INK,
                 font=font(11, bold=True)).pack(side="left")
        self.roster_count = tk.Label(head, text="共 0 人", bg=CARD, fg=SUB,
                                     font=font(8))
        self.roster_count.pack(side="left", padx=(scaled(10), 0), pady=(scaled(2), 0))
        Pill(head, "导入 .txt 名单", height=32, padx=16, size=9, bg=ACCENT,
             fg="#ffffff", hover=ACCENT_D,
             command=self.import_roster).pack(side="right")

        tools = tk.Frame(b, bg="#f7f9fd")
        tools.pack(fill="x", padx=scaled(18), pady=(scaled(8), scaled(10)))
        inner = tk.Frame(tools, bg="#f7f9fd")
        inner.pack(fill="x", padx=scaled(12), pady=scaled(9))
        tk.Label(inner, text="姓名", bg="#f7f9fd", fg=SUB,
                 font=font(8)).pack(side="left", padx=(0, scaled(6)))
        self.new_name = tk.StringVar()
        ttk.Entry(inner, textvariable=self.new_name, width=14,
                  font=font(9)).pack(side="left", padx=(0, scaled(10)))
        tk.Label(inner, text="学号", bg="#f7f9fd", fg=SUB,
                 font=font(8)).pack(side="left", padx=(0, scaled(6)))
        self.new_sid = tk.StringVar()
        ttk.Entry(inner, textvariable=self.new_sid, width=14,
                  font=font(9)).pack(side="left", padx=(0, scaled(10)))
        Pill(inner, "添加学生", height=30, padx=14, size=9, bg=ACCENT_S,
             fg=ACCENT, hover="#dbe7ff", command=self.add_student).pack(side="left")
        Pill(inner, "删除选中", height=30, padx=14, size=9, bg=RED_S, fg=RED,
             hover="#fbdde3", command=self.remove_student).pack(side="left",
                                                               padx=(scaled(8), 0))
        tk.Label(inner, text="格式：每行一个姓名，也支持「学号 姓名」", bg="#f7f9fd",
                 fg="#9aa8bd", font=font(8)).pack(side="right")

        wrap = tk.Frame(b, bg=CARD)
        wrap.pack(fill="both", expand=True, padx=scaled(18), pady=(0, scaled(16)))
        cols = ("no", "sid", "name")
        self.tree2 = ttk.Treeview(wrap, columns=cols, show="headings",
                                  selectmode="browse")
        heads = {"no": ("序号", 90, "center"), "sid": ("学号", 180, "center"),
                 "name": ("姓名", 300, "w")}
        for key, (text, width, anchor) in heads.items():
            self.tree2.heading(key, text=text)
            self.tree2.column(key, width=scaled(width), anchor=anchor,
                              stretch=(key in ("sid", "name")))
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree2.yview)
        self.tree2.configure(yscrollcommand=vsb.set)
        self.tree2.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

    # ------------------------------------------------------------ 服务
    def _start_service(self) -> None:
        self.service = net.LanService(
            self.att,
            on_call=self._on_lan_call,
            udp_port=int(self.cfg["udp_port"]), tcp_port=int(self.cfg["tcp_port"]),
        )
        try:
            self.service.start()
        except OSError as exc:
            self.service = None
            messagebox.showerror(
                "端口被占用",
                "无法监听端口 %s/UDP、%s/TCP：\n%s\n\n请在「设置」里换一个端口。" % (
                    self.cfg["udp_port"], self.cfg["tcp_port"], exc),
            )
        self._refresh_address()

    def _web_url(self) -> str:
        ips = net.local_ips()
        if not ips or not self.web_port:
            return ""
        return "http://%s:%d" % (ips[0], self.web_port)

    def _refresh_address(self) -> None:
        ips = net.local_ips()
        port = self.cfg["tcp_port"]
        web = self._web_url()
        if ips:
            self.addr_label.config(text="本机 %s : %s" % (ips[0], port))
            text = "服务已启动 · 本机地址 %s（同一 WiFi 学生端自动发现）" % (
                "，".join("%s:%s" % (ip, port) for ip in ips))
            if web:
                text += " · 网页版 %s" % web
            self.status_label.config(text=text)
        else:
            self.addr_label.config(text="未连接网络")
            self.status_label.config(text="没有检测到局域网地址，请检查 WiFi / 网线")
        hint = getattr(self, "web_hint", None)
        if hint is not None:
            if web:
                hint.config(text="手机浏览器打开 %s" % web, fg=ACCENT)
            else:
                hint.config(text="手机端填姓名和目的 → 电脑校验后自动播报", fg=SUB)

    # ------------------------------------------------------------ 网页发送端
    def _start_web(self) -> None:
        root = ""
        for base in (getattr(sys, "_MEIPASS", ""), base_dir()):
            if not base:
                continue
            candidate = os.path.join(base, "assets", "web")
            if os.path.isdir(candidate):
                root = candidate
                break
        if not root:
            return
        start = int(self.cfg.get("web_port", 45680) or 45680)
        for offset in range(6):
            port = start + offset
            if not (1 <= port <= 65535):
                break
            try:
                server = websend.WebSender(port, root, self._web_submit,
                                           self._web_roster, self._web_total)
                server.start()
            except OSError:
                continue
            self.web = server
            self.web_port = port
            self._refresh_address()
            return
        self.web = None
        self.web_port = 0
        self._status("网页版端口被占用，学生端请用 APK")

    def _stop_web(self) -> None:
        server = self.web
        self.web = None
        self.web_port = 0
        if server is not None:
            try:
                server.stop()
            except Exception:
                pass

    def _web_submit(self, name: str, purpose: str, source: str) -> bool:
        return self.call_engine.submit(name, purpose, source=source)

    def _web_roster(self) -> dict:
        students = self.att.all_students()
        return {"ok": True, "total": len(students),
                "students": [{"name": s.name, "sid": s.sid or ""} for s in students]}

    def _web_total(self) -> int:
        return len(self.att.all_students())

    def _on_lan_call(self, name: str, purpose: str, source: str) -> bool:
        return self.call_engine.submit(name, purpose, source=source)

    def _pump(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "relay_status":
                    self._apply_relay_status(payload.get("state", ""),
                                             payload.get("detail", ""))
                elif kind == "relay_call":
                    self.call_engine.submit(payload.get("name", ""),
                                            payload.get("purpose", ""),
                                            source="手机 · 公网")
                elif kind.startswith("call_"):
                    self._handle_call_event(kind, payload)
        except queue.Empty:
            pass
        self.after(100, self._pump)

    # ------------------------------------------------------------ 名单
    def import_roster(self) -> None:
        path = filedialog.askopenfilename(
            title="选择班级名单（每行一个姓名，也支持「学号 姓名」）",
            filetypes=[("文本文件", "*.txt *.csv"), ("所有文件", "*.*")],
        )
        if path:
            self._load_roster_file(path)

    def _load_roster_file(self, path: str, silent: bool = False) -> None:
        try:
            students = self.att.load_roster(path)
        except OSError as exc:
            if not silent:
                messagebox.showerror("读取失败", "无法读取名单文件：\n%s" % exc)
            return
        if not students:
            if not silent:
                messagebox.showwarning("名单为空",
                                       "文件里没有解析到姓名，请检查格式：每行一个姓名。")
            return
        self.cfg["last_roster"] = path
        save_config(self.cfg)
        self._status("已导入名单：%s（%d 人）" % (os.path.basename(path), len(students)))
        self._refresh_roster_page()

    def add_student(self) -> None:
        name = (self.new_name.get() or "").strip()
        sid = (self.new_sid.get() or "").strip()
        if not name:
            messagebox.showinfo("提示", "请先填写姓名。")
            return
        if self.att.add_student(name, sid) is None:
            messagebox.showinfo("提示", "名单里已经有「%s」了。" % name)
            return
        self.new_name.set("")
        self.new_sid.set("")
        self._status("添加学生：%s" % name)
        self._refresh_roster_page()

    def remove_student(self) -> None:
        student = self._selected_student()
        if student is None:
            messagebox.showinfo("提示", "请先在列表里选中要删除的学生。")
            return
        if not messagebox.askyesno("删除", "从名单里删除「%s」？" % student.name):
            return
        self.att.remove_student(student)
        self._status("删除学生：%s" % student.name)
        self._refresh_roster_page()

    def _selected_student(self):
        item = self.tree2.focus()
        if not item:
            return None
        values = self.tree2.item(item, "values")
        if not values:
            return None
        name = values[2]
        for s in self.att.all_students():
            if s.name == name:
                return s
        return None

    # ------------------------------------------------------------ 设置
    def open_settings(self) -> None:
        dlg = tk.Toplevel(self)
        dlg.title("设置")
        dlg.configure(bg=CARD)
        dlg.resizable(False, False)
        dlg.transient(self)
        try:
            dlg.wait_visibility()
            dlg.grab_set()
        except tk.TclError:
            pass

        pad = {"padx": scaled(18), "pady": scaled(6)}
        tk.Label(dlg, text="服务设置", bg=CARD, fg=INK,
                 font=font(12, bold=True)).grid(row=0, column=0, columnspan=2,
                                                sticky="w", padx=scaled(18),
                                                pady=(scaled(18), scaled(2)))
        tk.Label(dlg, text="学生端通过 UDP 自动发现本机，再走 TCP 提交呼叫",
                 bg=CARD, fg=SUB, font=font(8)).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=scaled(18),
            pady=(0, scaled(10)))

        udp_var = tk.StringVar(value=str(self.cfg["udp_port"]))
        tcp_var = tk.StringVar(value=str(self.cfg["tcp_port"]))

        rows = [
            ("发现端口 (UDP)", ttk.Entry(dlg, textvariable=udp_var, width=12)),
            ("呼叫端口 (TCP)", ttk.Entry(dlg, textvariable=tcp_var, width=12)),
        ]
        for i, (label, widget) in enumerate(rows, start=2):
            tk.Label(dlg, text=label, bg=CARD, fg="#42506a",
                     font=font(10)).grid(row=i, column=0, sticky="w", **pad)
            widget.grid(row=i, column=1, sticky="e", **pad)

        tk.Frame(dlg, bg=LINE, height=1).grid(row=4, column=0, columnspan=2,
                                               sticky="ew", padx=scaled(18),
                                               pady=(scaled(10), scaled(6)))
        tk.Label(dlg, text="语音叫号", bg=CARD, fg=INK,
                 font=font(10, bold=True)).grid(row=5, column=0, columnspan=2,
                                                sticky="w", padx=scaled(18),
                                                pady=(scaled(4), scaled(4)))

        repeat_var = tk.StringVar(value=str(self.cfg.get("call_repeat", 5)))
        interval_var = tk.StringVar(value=str(self.cfg.get("call_interval", 10)))
        rate_var = tk.StringVar(value=str(self.cfg.get("call_rate", 0)))
        room_var = tk.StringVar(value=self.cfg.get("call_room", ""))
        relay_var = tk.BooleanVar(value=bool(self.cfg.get("relay_on", True)))

        rows2 = [
            ("重复遍数 (1-10)", ttk.Entry(dlg, textvariable=repeat_var, width=12)),
            ("间隔秒数 (3-60)", ttk.Entry(dlg, textvariable=interval_var, width=12)),
            ("语速 (-5 ~ 5)", ttk.Entry(dlg, textvariable=rate_var, width=12)),
            ("通道码", ttk.Entry(dlg, textvariable=room_var, width=12)),
        ]
        for i, (label, widget) in enumerate(rows2, start=6):
            tk.Label(dlg, text=label, bg=CARD, fg="#42506a",
                     font=font(10)).grid(row=i, column=0, sticky="w", **pad)
            widget.grid(row=i, column=1, sticky="e", **pad)

        tk.Checkbutton(dlg, text="启用公网中继（跨网络呼叫）", variable=relay_var,
                       bg=CARD, activebackground=CARD, font=font(9), anchor="w",
                       selectcolor="#ffffff", bd=0,
                       highlightthickness=0).grid(row=10, column=0, columnspan=2,
                                                  sticky="w", padx=scaled(18))

        web_url = self._web_url()
        tip = "修改端口或通道码后会自动重启服务，学生端需重新连接。"
        if web_url:
            tip += "\n网页版（免安装）：%s —— 同一 WiFi 下手机浏览器打开即可叫号。" % web_url
        tk.Label(dlg, text=tip, bg=CARD, fg="#9aa8bd", font=font(8),
                 justify="left").grid(
            row=11, column=0, columnspan=2, sticky="w", padx=scaled(18),
            pady=(scaled(10), 0))

        def apply() -> None:
            try:
                udp = int(udp_var.get())
                tcp = int(tcp_var.get())
                if not (1 <= udp <= 65535 and 1 <= tcp <= 65535) or udp == tcp:
                    raise ValueError
            except ValueError:
                messagebox.showerror(
                    "端口无效", "端口需要是 1-65535 之间的整数，且两个端口不能相同。",
                    parent=dlg)
                return
            try:
                repeat = max(1, min(10, int(repeat_var.get())))
                interval = max(3, min(60, int(interval_var.get())))
                rate = max(-5, min(5, int(rate_var.get())))
            except ValueError:
                messagebox.showerror("数值无效",
                                     "重复遍数、间隔秒数、语速都要填整数。", parent=dlg)
                return
            room = (room_var.get() or "").strip().upper()
            if room and not room.isalnum():
                messagebox.showerror("通道码无效", "通道码只能包含字母和数字。", parent=dlg)
                return
            if not room:
                room = relay.new_room()
                room_var.set(room)
            changed = (udp != self.cfg["udp_port"] or tcp != self.cfg["tcp_port"])
            room_changed = (room != self.cfg.get("call_room"))
            self.cfg.update({
                "udp_port": udp, "tcp_port": tcp,
                "call_repeat": repeat, "call_interval": interval,
                "call_rate": rate, "call_room": room,
                "relay_on": relay_var.get(),
            })
            save_config(self.cfg)
            if changed:
                if self.service:
                    self.service.stop()
                self._start_service()
                self._status("服务端口已更新：UDP %d / TCP %d" % (udp, tcp))
            self.call_engine.repeat = repeat
            self.call_engine.interval = float(interval)
            self.call_engine.speaker.set_rate(rate)
            self.room_label.config(text=room)
            self.rule_label.config(text="重复 %d 遍 · 每 %d 秒一遍 · 语速 %+d" % (
                repeat, interval, rate))
            self._call_state("等待呼叫 · 共 %d 遍，每 %d 秒一遍" % (repeat, interval))
            if room_changed or relay_var.get() != bool(self.relay):
                if self.relay is not None:
                    self.relay.stop()
                    self.relay = None
                self._start_relay()
            dlg.destroy()

        fw = tk.Frame(dlg, bg=CARD)
        fw.grid(row=12, column=0, columnspan=2, sticky="w", padx=scaled(18),
                pady=(scaled(8), 0))
        Pill(fw, "放行 Windows 防火墙（需要管理员）", height=32, padx=14, size=8,
             bold=False, bg="#f2f6fd", fg="#5b6b82", hover="#e7eefb",
             parent_bg=CARD, command=self._allow_firewall).pack(side="left")

        btns = tk.Frame(dlg, bg=CARD)
        btns.grid(row=13, column=0, columnspan=2, sticky="e", padx=scaled(18),
                  pady=(scaled(16), scaled(18)))
        Pill(btns, "取消", height=36, padx=20, size=9, bold=False, bg="#f2f6fd",
             fg="#5b6b82", hover="#e7eefb", parent_bg=CARD,
             command=dlg.destroy).pack(side="left", padx=(0, scaled(8)))
        Pill(btns, "保存", height=36, padx=24, size=9, bg=ACCENT, fg="#ffffff",
             hover=ACCENT_D, parent_bg=CARD, command=apply).pack(side="left")

        dlg.update_idletasks()
        width = max(scaled(430), dlg.winfo_reqwidth())
        height = dlg.winfo_reqheight() + scaled(16)
        dlg.geometry("%dx%d+%d+%d" % (
            width, height,
            self.winfo_rootx() + (self.winfo_width() - width) // 2,
            self.winfo_rooty() + (self.winfo_height() - height) // 3))

    def _allow_firewall(self) -> None:
        if not sys.platform.startswith("win"):
            return
        script = (
            'netsh advfirewall firewall add rule name="ClassCall TCP" dir=in action=allow '
            'protocol=TCP localport=%s enable=yes profile=any & '
            'netsh advfirewall firewall add rule name="ClassCall UDP" dir=in action=allow '
            'protocol=UDP localport=%s enable=yes profile=any'
        ) % (self.cfg["tcp_port"], self.cfg["udp_port"])
        import ctypes
        try:
            rc = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", "cmd.exe", "/c " + script, None, 1)
            if rc <= 32:
                messagebox.showinfo("已取消", "没有获得管理员权限，端口可能仍被防火墙拦截。")
            else:
                self._status("已请求管理员权限添加防火墙规则")
        except Exception as exc:
            messagebox.showerror("失败", "添加防火墙规则失败：%s" % exc)

    # ------------------------------------------------------------ 刷新
    def _refresh_roster_page(self) -> None:
        students = self.att.all_students()
        self.roster_count.config(text="共 %d 人" % len(students))
        self.tree2.delete(*self.tree2.get_children())
        for s in students:
            self.tree2.insert("", "end", values=(s.index, s.sid or "-", s.name))

    def _status(self, text: str) -> None:
        self.status_label.config(text=text)

    def _tick(self) -> None:
        self.clock_label.config(text=time.strftime("%H:%M:%S"))
        self.after(400, self._tick)

    def _on_close(self) -> None:
        try:
            self.call_engine.stop()
            if self.relay is not None:
                self.relay.stop()
            if self.service:
                self.service.stop()
            self._stop_web()
        finally:
            self.destroy()


def run() -> None:
    try:
        app = App()
        app.mainloop()
    except Exception:
        import traceback
        log_path = os.path.join(base_dir(), "启动错误.txt")
        try:
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write(traceback.format_exc())
        except OSError:
            pass
        raise
