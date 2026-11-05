# -*- coding: utf-8 -*-
"""课表 App 的数据层：与界面框架无关，可在桌面直接测试。

职责
----
1. 登录与课表拉取（复用 xuexitong_mcp.client，其在 Android 上可运行）
2. 把原始 lessons 展平成「按日期排列的课程实例」，供界面直接渲染
3. 本地缓存与登录态持久化（Android 上目录不同于桌面）

设计要点
--------
* 不导入 kivy，保证可在无图形环境（CI、桌面终端）下测试。
* 所有路径通过 paths 模块解析，自动适配 Android 的 app 私有目录。
* 网络失败时返回缓存，界面不至于空白。
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta, time

# ---------------------------------------------------------------------------
# 路径解析：Android 与桌面不同
# ---------------------------------------------------------------------------


def _is_android() -> bool:
    return "ANDROID_ARGUMENT" in os.environ or "ANDROID_PRIVATE" in os.environ


def app_data_dir() -> str:
    """App 私有数据目录。

    Android 上**只能**写应用自己的私有目录（ANDROID_PRIVATE）。
    之前用 os.path.expanduser("~") 兜底是错的：Android 上 HOME 可能未设置，
    展开成 "/" 或空串，makedirs 会抛 PermissionError 导致启动即闪退。
    这里改为逐级尝试、全部失败也返回一个存在且可写的路径。
    """
    candidates: list[str] = []

    if _is_android():
        for key in ("ANDROID_PRIVATE", "ANDROID_APP_PATH"):
            v = os.environ.get(key)
            if v:
                candidates.append(v)
        # python-for-android 的约定：私有目录在 app 目录下的 files 子目录
        app = os.environ.get("ANDROID_APP_PATH")
        if app:
            candidates.append(os.path.join(app, "files"))
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        candidates.append(os.path.join(base, "xuexitong-app"))
        # 桌面兜底：用户主目录下（而不是 cwd）
        candidates.append(os.path.join(os.path.expanduser("~"), ".xuexitong-app"))

    # 最后的兜底：当前工作目录（Android 上通常可写）
    try:
        candidates.append(os.getcwd())
    except Exception:
        pass

    for c in candidates:
        try:
            os.makedirs(c, exist_ok=True)
            # 实际写一次，确认可写（makedirs 成功不代表能写文件）
            probe = os.path.join(c, ".write_probe")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            return c
        except Exception:
            continue

    # 全部失败时返回临时目录，至少不抛异常
    import tempfile
    return tempfile.gettempdir()


def _cache_file() -> str:
    return os.path.join(app_data_dir(), "schedule_cache.json")


def _session_file() -> str:
    return os.path.join(app_data_dir(), "session.json")


# ---------------------------------------------------------------------------
# 凭据与会话
# ---------------------------------------------------------------------------


@dataclass
class Session:
    """本地保存的登录状态。密码不落盘，仅存 cookie 与必要元信息。"""
    cookies: dict
    saved_at: str
    expired_hint: str = ""

    @staticmethod
    def load() -> "Session | None":
        try:
            with open(_session_file(), encoding="utf-8") as f:
                d = json.load(f)
            return Session(cookies=d.get("cookies") or {},
                           saved_at=d.get("saved_at") or "",
                           expired_hint=d.get("expired_hint") or "")
        except Exception:
            return None

    def save(self) -> None:
        try:
            with open(_session_file(), "w", encoding="utf-8") as f:
                json.dump(asdict(self), f)
        except Exception:
            pass

    @staticmethod
    def clear() -> None:
        try:
            os.remove(_session_file())
        except OSError:
            pass


# ---------------------------------------------------------------------------
# 课表模型
# ---------------------------------------------------------------------------


@dataclass
class Lesson:
    """一次具体的上课安排（某天、某周次）。"""
    day: date
    start: time
    end: time
    name: str
    location: str
    teacher: str
    begin: int
    length: int
    week: int

    def to_dict(self) -> dict:
        d = asdict(self)
        d["day"] = self.day.isoformat()
        d["start"] = self.start.strftime("%H:%M")
        d["end"] = self.end.strftime("%H:%M")
        return d

    @staticmethod
    def from_dict(d: dict) -> "Lesson":
        return Lesson(
            day=date.fromisoformat(d["day"]),
            start=datetime.strptime(d["start"], "%H:%M").time(),
            end=datetime.strptime(d["end"], "%H:%M").time(),
            name=d["name"], location=d["location"], teacher=d["teacher"],
            begin=d["begin"], length=d["length"], week=d["week"],
        )

    @property
    def start_dt(self) -> datetime:
        return datetime.combine(self.day, self.start)

    @property
    def end_dt(self) -> datetime:
        return datetime.combine(self.day, self.end)


class ScheduleModel:
    """把原始课表数据转成按日期索引的课程列表。"""

    def __init__(self, lessons: list[Lesson], first_monday: date | None,
                 section_times: list[tuple[time, time]], school_year: str = ""):
        self.lessons = lessons
        self.first_monday = first_monday
        self.section_times = section_times
        self.school_year = school_year

    # ---- 构建
    @staticmethod
    def from_raw(raw: dict) -> "ScheduleModel":
        """从 xuexitong_mcp 的 fetch_schedule_full 返回值构建。"""
        sys.path.insert(0, _project_root())
        from xuexitong_mcp.client import (parse_section_times, expand_weeks,
                                          ms_to_date)

        cur = raw.get("curriculum") or {}
        sec = parse_section_times(cur.get("lessonTimeConfigArray"))

        first = cur.get("firstWeekDate") or cur.get("firstWeekDateReal")
        first_monday = ms_to_date(first) if first else None

        out: list[Lesson] = []
        for les in raw.get("lessons") or []:
            begin = int(les.get("beginNumber") or 1)
            length = int(les.get("length") or 1)
            if not (1 <= begin <= len(sec)):
                continue
            st = sec[begin - 1][0]
            en = sec[min(begin + length - 2, len(sec) - 1)][1]
            dow = int(les.get("dayOfWeek") or 1)
            name = les.get("name") or les.get("displayCourseName") or "课程"
            loc = les.get("location") or les.get("onlineLocation") or ""
            tea = les.get("teacherName") or ""
            for w in expand_weeks(les.get("weeks")):
                if not first_monday:
                    continue
                day = first_monday + timedelta(days=(w - 1) * 7 + dow - 1)
                out.append(Lesson(day, st, en, name, loc, tea, begin, length, w))

        out.sort(key=lambda x: (x.day, x.start))
        return ScheduleModel(out, first_monday, sec,
                             str(cur.get("schoolYear") or ""))

    # ---- 查询
    def on_day(self, d: date) -> list[Lesson]:
        return [x for x in self.lessons if x.day == d]

    def in_week(self, monday: date) -> list[Lesson]:
        end = monday + timedelta(days=6)
        return [x for x in self.lessons if monday <= x.day <= end]

    def current_week_number(self, today: date | None = None) -> int | None:
        if not self.first_monday:
            return None
        t = today or date.today()
        delta = (t - self.first_monday).days
        return delta // 7 + 1

    def week_monday(self, offset: int = 0, today: date | None = None) -> date:
        """第 offset 周（0=本周）的周一。"""
        if not self.first_monday:
            t = today or date.today()
            return t - timedelta(days=t.weekday())
        t = today or date.today()
        cur_monday = t - timedelta(days=t.weekday())
        return cur_monday + timedelta(weeks=offset)

    def next_lesson(self, now: datetime | None = None) -> Lesson | None:
        n = now or datetime.now()
        for x in self.lessons:
            if x.end_dt > n:
                return x
        return None

    def ongoing(self, now: datetime | None = None) -> Lesson | None:
        n = now or datetime.now()
        for x in self.lessons:
            if x.start_dt <= n <= x.end_dt:
                return x
        return None

    # ---- 缓存（存原始 lessons 展平结果，避免依赖原始接口结构）
    def to_dict(self) -> dict:
        return {
            "lessons": [x.to_dict() for x in self.lessons],
            "first_monday": self.first_monday.isoformat() if self.first_monday else None,
            "section_times": [[a.strftime("%H:%M"), b.strftime("%H:%M")]
                              for a, b in self.section_times],
            "school_year": self.school_year,
        }

    @staticmethod
    def from_dict(d: dict) -> "ScheduleModel":
        fm = d.get("first_monday")
        sec = [(datetime.strptime(a, "%H:%M").time(),
                datetime.strptime(b, "%H:%M").time())
               for a, b in d.get("section_times") or []]
        return ScheduleModel(
            [Lesson.from_dict(x) for x in d.get("lessons") or []],
            date.fromisoformat(fm) if fm else None,
            sec, d.get("school_year") or "",
        )

    def prune_past(self, today: date | None = None, keep_weeks: int = 2) -> int:
        """丢弃「较早周次」的课程实例，返回删除条数。

        按**整周**判断，而不是按天：
        * 本周（周一~周日）全部保留，包括已经过去的周一、周二…
        * 再往前保留 keep_weeks - 1 周（默认共保留 2 周：本周 + 上周），
          方便回看刚上过的课
        * 更早的周次被清理，避免缓存无限增长

        keep_weeks=1 时等价于「只保留本周」。
        """
        t = today or date.today()
        this_monday = t - timedelta(days=t.weekday())
        # 保留窗口的起始周一：keep_weeks=2 -> 上周一
        cutoff = this_monday - timedelta(weeks=max(0, keep_weeks - 1))
        keep = [x for x in self.lessons if x.day >= cutoff]
        removed = len(self.lessons) - len(keep)
        if removed > 0:
            self.lessons = keep
        return removed

    def save_cache(self) -> None:
        try:
            with open(_cache_file(), "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, ensure_ascii=False)
        except Exception:
            pass

    @staticmethod
    def load_cache() -> "ScheduleModel | None":
        try:
            with open(_cache_file(), encoding="utf-8") as f:
                m = ScheduleModel.from_dict(json.load(f))
            # 启动时也清理一次：长期未打开 App 的情况下，
            # 缓存里可能残留大量已过去的课程。
            if m.prune_past() > 0:
                m.save_cache()
            return m
        except Exception:
            return None


def make_client():
    """构造 ChaoxingClient，并把 cookie/config 目录指向可写位置。

    Android 上 APK 内部目录（site-packages / app 目录）是只读的，
    ChaoxingClient 默认会把 session_cookies.json 写到包旁边——写入会
    静默失败（内部 try/except 吞掉异常），导致每次启动都要重新登录。
    这里显式把 config_dir 指向应用私有可写目录。
    """
    sys.path.insert(0, _project_root())
    from xuexitong_mcp.client import ChaoxingClient

    d = app_data_dir()
    return ChaoxingClient(config_dir=d)


def _project_root() -> str:
    """定位 xuexitong_mcp 包所在目录。Android 打包时由 buildozer 一并包含。"""
    here = os.path.dirname(os.path.abspath(__file__))
    for c in (os.environ.get("XUEXITONG_HOME"),
              here,
              os.path.join(here, "libs"),
              os.path.join(here, "xuexitong_mcp_pkg"),
              r"D:\Downloads\Xuexitong-mcp"):
        if c and os.path.isdir(os.path.join(c, "xuexitong_mcp")):
            return os.path.abspath(c)
    return here
