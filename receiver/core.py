"""点名核心逻辑：名单解析与维护。

只做「名单」这一件事：解析 .txt 名单、增删学生、按姓名/学号查找，
供「语音叫号」校验姓名使用。不依赖任何第三方库。
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030")
_SEP_RE = re.compile(r"[\t,，;；|、]+")
_SPACE_RE = re.compile(r"[\s\u3000]+")
_HEADER_WORDS = {"姓名", "名字", "学生姓名", "学生", "name"}
_HEADER_SID = {"学号", "序号", "编号", "id", "no", "no."}


def read_text_file(path: str) -> str:
    """按常见编码读取文本，兼容 GBK / UTF-8(BOM) / UTF-16。"""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    for enc in _ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("gb18030", errors="replace")


@dataclass
class Student:
    index: int
    sid: str
    name: str


def parse_roster(text: str) -> list[Student]:
    """解析名单文本：每行一个学生，支持「学号 姓名」「姓名,学号」等写法。"""
    students: list[Student] = []
    seen: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip().replace("\ufeff", "").strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if _SEP_RE.search(line):
            parts = [p.strip() for p in _SEP_RE.split(line) if p.strip()]
        else:
            parts = [p for p in _SPACE_RE.split(line) if p.strip()]
        if not parts:
            continue
        if len(parts) >= 2:
            a, b = parts[0], parts[1]
            if a.isdigit() and not b.isdigit():
                sid, name = a, b
            elif b.isdigit() and not a.isdigit():
                sid, name = b, a
            else:
                sid, name = a, b
        else:
            sid, name = "", parts[0]
        if name.lower() in _HEADER_WORDS and (not sid or sid.lower() in _HEADER_SID):
            continue
        if sid.lower() in _HEADER_SID:
            continue
        if not name or name in seen:
            continue
        seen.add(name)
        students.append(Student(index=len(students) + 1, sid=sid, name=name))
    return students


class Attendance:
    """名单容器，所有方法都可从网络线程调用。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.students: list[Student] = []
        self.roster_path = ""

    def load_roster(self, path: str) -> list[Student]:
        text = read_text_file(path)
        students = parse_roster(text)
        with self._lock:
            self.students = students
            self.roster_path = path
        return students

    def all_students(self) -> list[Student]:
        with self._lock:
            return list(self.students)

    def total(self) -> int:
        with self._lock:
            return len(self.students)

    def add_student(self, name: str, sid: str = "") -> Student | None:
        """手动添加一名学生；重名返回 None。"""
        name = (name or "").strip()
        if not name:
            return None
        with self._lock:
            if any(s.name == name for s in self.students):
                return None
            student = Student(index=len(self.students) + 1,
                              sid=(sid or "").strip(), name=name)
            self.students.append(student)
            return student

    def remove_student(self, student: Student) -> None:
        """从名单里删掉一名学生，并重排序号。"""
        with self._lock:
            if student in self.students:
                self.students.remove(student)
            for i, s in enumerate(self.students, start=1):
                s.index = i

    def find(self, name: str) -> Student | None:
        """按姓名或学号查找（供叫号校验）。"""
        name = (name or "").strip()
        if not name:
            return None
        with self._lock:
            for s in self.students:
                if s.name == name:
                    return s
            for s in self.students:
                if s.sid and s.sid == name:
                    return s
        return None
