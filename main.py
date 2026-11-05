# -*- coding: utf-8 -*-
"""课表 App 主程序（KivyMD 2.0）。

兼容说明
--------
KivyMD 2.0 的 API 与 1.x 差异很大：
* 没有 MDFlatButton / MDFillRoundFlatButton，改用 MDButton + MDButtonText
* MDTextField 用 MDTextFieldHintText 子组件而非 hint_text 参数
* MDCard 的 radius 是 VariableListProperty
* MDLabel 保留 font_style / role / text_color

运行（桌面）
-----------
    python D:\\dsh-work\\app\\main.py
"""

from __future__ import annotations

import os
import sys
import threading
import traceback
from datetime import date, datetime, timedelta

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.relativelayout import RelativeLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText, MDIconButton
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 必须在一切之前安装异常钩子：Android 上没有控制台，
# 未捕获异常会让进程直接消失，用户只看到"闪退"。
import crashlog  # noqa: E402
crashlog.install()

from schedule_data import ScheduleModel, Session, app_data_dir, make_client  # noqa: E402
from fonts_setup import register_cjk_font  # noqa: E402

# 字体注册：放在模块导入期执行，但必须容忍失败。
# Android 上图形上下文可能尚未就绪，注册抛异常会导致整个进程退出（闪退）。
# 失败时退回系统默认字体（中文可能显示为方块，但至少不崩）。
FONT_PATH = None
try:
    FONT_PATH = register_cjk_font()
    crashlog.write(f"字体注册成功: {FONT_PATH}")
except Exception:
    crashlog.write("字体注册失败:\n" + __import__("traceback").format_exc())
    FONT_PATH = None

WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]

PALETTE = [
    (0.26, 0.53, 0.96), (0.91, 0.34, 0.35), (0.16, 0.68, 0.51),
    (0.95, 0.61, 0.19), (0.55, 0.40, 0.87), (0.13, 0.65, 0.76),
    (0.82, 0.32, 0.60), (0.40, 0.58, 0.29), (0.45, 0.47, 0.55),
]


def course_color(name: str):
    return PALETTE[sum(ord(c) for c in name) % len(PALETTE)]


def L(text="", size=None, bold=False, color=None, halign="left", **kw):
    """构造 MDLabel。KivyMD 2.0 用 text_color 设色。"""
    lbl = MDLabel(text=text, halign=halign, **kw)
    if color is not None:
        lbl.text_color = color
    if size is not None:
        try:
            lbl.font_size = size
        except Exception:
            pass
    if bold:
        try:
            lbl.bold = True
        except Exception:
            pass
    return lbl


class LessonCard(Widget):
    """课程块。

    改用相对定位自绘：卡片的 canvas 矩形始终跟随 widget 的 pos/size，
    文字用浅底深字保证可读性。
    """

    def __init__(self, lesson, compact=False, **kw):
        super().__init__(**kw)
        self.lesson = lesson
        r, g, b = course_color(lesson.name)
        # 浅色背景 + 左侧色条：比整块深色更易读
        self._tint = (r, g, b, 1)

        with self.canvas.before:
            Color(0.96, 0.97, 0.99, 1)
            self._bg = RoundedRectangle(radius=[dp(7)])
            Color(*self._tint)
            self._bar = RoundedRectangle(radius=[dp(2)])
        self.bind(pos=self._sync, size=self._sync)

        # 用 RelativeLayout：它不对子元素做任何自动排布，
        # 子元素坐标(+x/+y)相对本容器，可精确控制。FloatLayout 会按
        # pos_hint 重置位置，导致手动定位失效。
        box = RelativeLayout(size_hint=(None, None))
        self._name_lbl = L(lesson.name, bold=True,
                           color=(0.12, 0.14, 0.2, 1),
                           font_size=dp(12), halign="left", valign="top")
        self._name_lbl.padding_x = 0
        self._name_lbl.padding_y = 0
        self._name_lbl.size_hint = (None, None)
        box.add_widget(self._name_lbl)

        self._loc_lbl = None
        self._time_lbl = None
        if not compact:
            if lesson.location:
                self._loc_lbl = L(lesson.location, color=(0.42, 0.45, 0.52, 1),
                                  font_size=dp(9), halign="left", valign="top")
                self._loc_lbl.padding_x = 0
                self._loc_lbl.size_hint = (None, None)
                box.add_widget(self._loc_lbl)
            self._time_lbl = L(f"{lesson.start:%H:%M}-{lesson.end:%H:%M}",
                               color=(0.55, 0.58, 0.65, 1),
                               font_size=dp(9), halign="left", valign="top")
            self._time_lbl.padding_x = 0
            self._time_lbl.size_hint = (None, None)
            box.add_widget(self._time_lbl)
        self.add_widget(box)
        self._box = box
        self._sync()

    def _sync(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._bar.pos = (self.x, self.y)
        self._bar.size = (dp(4), self.height)

        box = getattr(self, "_box", None)
        if box is None:
            return
        pad_l, pad_r, pad_t, pad_b = dp(9), dp(5), dp(4), dp(3)
        w = max(1, self.width - pad_l - pad_r)
        h = max(1, self.height - pad_t - pad_b)
        box.pos = (self.x + pad_l, self.y + pad_b)
        box.size = (w, h)

        # RelativeLayout 内：自下而上排布
        y = 0
        line = dp(13)
        if self._time_lbl is not None:
            self._time_lbl.text_size = (w, None)
            self._time_lbl.size = (w, line)
            self._time_lbl.pos = (0, y)
            y += line
        if self._loc_lbl is not None:
            self._loc_lbl.text_size = (w, None)
            self._loc_lbl.size = (w, line)
            self._loc_lbl.pos = (0, y)
            y += line
        name_h = max(dp(15), h - y)
        self._name_lbl.text_size = (w, None)
        self._name_lbl.size = (w, name_h)
        self._name_lbl.pos = (0, y)


class LoginScreen(MDScreen):
    def __init__(self, **kw):
        super().__init__(**kw)
        root = MDBoxLayout(orientation="vertical", padding=dp(24), spacing=dp(12))

        root.add_widget(Widget(size_hint_y=0.15))
        root.add_widget(L("学习通课表", halign="center", bold=True,
                          size_hint_y=None, height=dp(48)))
        root.add_widget(L("登录后课表保存在本机", halign="center",
                          color=(0.45, 0.45, 0.45, 1),
                          size_hint_y=None, height=dp(24)))
        root.add_widget(Widget(size_hint_y=0.05))

        self.phone = MDTextField(mode="outlined", size_hint_y=None, height=dp(60))
        self.phone.add_widget(MDTextFieldHintText(text="手机号"))
        root.add_widget(self.phone)

        self.pwd = MDTextField(mode="outlined", password=True,
                               size_hint_y=None, height=dp(60))
        self.pwd.add_widget(MDTextFieldHintText(text="密码"))
        root.add_widget(self.pwd)

        self.btn = MDButton(style="filled", size_hint_y=None, height=dp(48))
        self.btn.add_widget(MDButtonText(text="登 录"))
        self.btn.bind(on_release=lambda *a: self.do_login())
        root.add_widget(self.btn)

        self.tip = L("", halign="center", color=(0.85, 0.25, 0.25, 1),
                     size_hint_y=None, height=dp(24))
        root.add_widget(self.tip)

        # 显示崩溃日志路径；若上次崩溃过，直接给出错误摘要，便于手机上排查
        log_hint = ""
        try:
            prev = crashlog.read_previous()
            if prev and "未捕获异常" in prev:
                # 取最后一个 traceback 的末行（通常是 "XxxError: 具体原因"）
                tail = [ln for ln in prev.strip().splitlines() if ln.strip()][-1]
                log_hint = f"上次崩溃: {tail[:80]}"
            else:
                log_hint = f"日志: {crashlog.log_path()}"
        except Exception:
            pass
        self.log_lbl = L(log_hint, halign="center", color=(0.55, 0.55, 0.55, 1),
                         size_hint_y=None, height=dp(36))
        self.log_lbl.font_size = dp(9)
        root.add_widget(self.log_lbl)
        root.add_widget(Widget())

        self.add_widget(root)

    def do_login(self):
        phone = (self.phone.text or "").strip()
        pwd = self.pwd.text or ""
        if not phone or not pwd:
            self.tip.text = "请填写手机号和密码"
            return
        self.btn.disabled = True
        self.tip.text = ""
        MDApp.get_running_app().login_async(phone, pwd, self._done)

    def _done(self, ok, msg):
        self.btn.disabled = False
        if ok:
            MDApp.get_running_app().goto_main()
        else:
            self.tip.text = msg


class WeekScreen(MDScreen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.offset = 0
        root = MDBoxLayout(orientation="vertical")

        # 工具栏
        bar = MDBoxLayout(size_hint_y=None, height=dp(48), padding=(dp(4), 0))
        bar.add_widget(MDIconButton(icon="chevron-left",
                                    on_release=lambda *a: self.shift(-1)))
        self.title = L("", halign="center", bold=True)
        bar.add_widget(self.title)
        bar.add_widget(MDIconButton(icon="chevron-right",
                                    on_release=lambda *a: self.shift(1)))
        root.add_widget(bar)

        # 下一节课
        nb = MDBoxLayout(padding=(dp(12), 0, dp(12), dp(6)),
                         size_hint_y=None, height=dp(48))
        self.next_card = MDCard(radius=[dp(10)], elevation=0,
                                md_bg_color=(0.26, 0.53, 0.96, 0.10),
                                padding=dp(10))
        self.next_label = L("", valign="center")
        self.next_card.add_widget(self.next_label)
        nb.add_widget(self.next_card)
        root.add_widget(nb)

        # 表头与课表一同滚动，保证列对齐（周一..周日由 render 生成）
        self.scroll = ScrollView(do_scroll_y=True, do_scroll_x=True)
        self.host = MDBoxLayout(size_hint=(None, None), orientation="vertical")
        self.scroll.add_widget(self.host)
        root.add_widget(self.scroll)

        self.add_widget(root)
        Clock.schedule_interval(self.tick, 1.0)

    def shift(self, d):
        self.offset += d
        self.render()

    def tick(self, _dt):
        m = MDApp.get_running_app().model
        if not m:
            return
        now = datetime.now()
        on = m.ongoing(now)
        nx = m.next_lesson(now)
        if on:
            secs = int((on.end_dt - now).total_seconds())
            mm, ss = divmod(max(0, secs), 60)
            self.next_label.text = f"正在上 · {on.name} · 剩余 {mm}:{ss:02d}"
        elif nx:
            secs = int((nx.start_dt - now).total_seconds())
            if secs < 0:
                self.next_label.text = ""
                return
            hh, rem = divmod(secs, 3600)
            mm, ss = divmod(rem, 60)
            when = f"{hh}小时{mm}分" if hh else f"{mm}分{ss:02d}秒"
            self.next_label.text = f"下一节 · {nx.name} · {when}后 ({nx.start:%H:%M})"
        else:
            self.next_label.text = "本学期已无后续课程"

    def render(self):
        m = MDApp.get_running_app().model
        if not m:
            return
        self.host.clear_widgets()
        monday = m.week_monday(self.offset)
        wk_no = m.current_week_number(monday + timedelta(days=1))
        tag = "本周" if self.offset == 0 else f"{self.offset:+d}周"
        wn = f"第{wk_no}周 " if wk_no else ""
        self.title.text = f"{wn}{monday:%m/%d}-{(monday + timedelta(days=6)):%m/%d} {tag}"

        n_sections = max(1, len(m.section_times))
        col_w = dp(104)
        gap = dp(3)
        axis_w = dp(18)
        row_h = dp(54)
        head_h = dp(24)
        grid_h = row_h * n_sections
        total_w = axis_w + (col_w + gap) * 7 + dp(6)
        today = date.today()

        # 表头
        head = BoxLayout(orientation="horizontal", spacing=gap,
                         size_hint=(None, None), height=head_h, width=total_w,
                         padding=(dp(3), 0))
        head.add_widget(Widget(size_hint=(None, 1), width=axis_w))
        for i in range(7):
            day = monday + timedelta(days=i)
            it = day == today
            head.add_widget(L(
                WEEKDAYS[i], halign="center",
                color=(0.26, 0.53, 0.96, 1) if it else (0.45, 0.45, 0.45, 1),
                bold=it, font_size=dp(13),
                size_hint=(None, 1), width=col_w,
            ))

        # 网格：用 FloatLayout 绝对定位，课程按节次槽位摆放
        grid = FloatLayout(size_hint=(None, None),
                           width=total_w, height=grid_h + dp(4))
        grid.pos_hint = {}

        # 节次轴标签
        for i in range(n_sections):
            lbl = L(str(i + 1), halign="right", color=(0.62, 0.62, 0.62, 1),
                    font_size=dp(11))
            lbl.size_hint = (None, None)
            lbl.size = (axis_w, row_h)
            # 从头到脚是自上而下，Kivy 原点在左下
            lbl.pos = (dp(3), grid_h - row_h * (i + 1))
            grid.add_widget(lbl)

        # 每天一列
        for i in range(7):
            day = monday + timedelta(days=i)
            x = axis_w + dp(3) + (col_w + gap) * i
            if day == today:
                hl = Widget(size_hint=(None, None), size=(col_w, grid_h),
                            pos=(x, 0))
                with hl.canvas.before:
                    Color(0.26, 0.53, 0.96, 0.06)
                    RoundedRectangle(pos=hl.pos, size=hl.size, radius=[dp(6)])
                hl.bind(pos=lambda w, _v: setattr(w.canvas.before.children[-1], "pos", w.pos))
                grid.add_widget(hl)

            for ls in m.on_day(day):
                top = grid_h - row_h * (ls.begin - 1)
                h = row_h * max(1, ls.length) - dp(2)
                card = LessonCard(ls, compact=(ls.length == 1))
                card.size_hint = (None, None)
                card.size = (col_w, h)
                card.pos = (x, top - h)
                grid.add_widget(card)

        self.host.add_widget(head)
        self.host.add_widget(grid)
        self.host.width = total_w
        self.host.height = head_h + grid_h + dp(8)


class MainScreen(MDScreen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.built = False

    def build_ui(self):
        self.clear_widgets()
        root = MDBoxLayout(orientation="vertical")

        top = MDBoxLayout(size_hint_y=None, height=dp(52), padding=(dp(16), 0))
        top.add_widget(L("我的课表", bold=True))
        self.sync = MDIconButton(icon="refresh",
                                 on_release=lambda *a: self.do_sync())
        top.add_widget(self.sync)
        root.add_widget(top)

        self.week = WeekScreen()
        root.add_widget(self.week)
        self.add_widget(root)
        self.built = True
        self.week.render()

    def do_sync(self):
        self.sync.disabled = True
        MDApp.get_running_app().refresh_async(self._synced)

    def _synced(self, ok, msg):
        self.sync.disabled = False
        if ok:
            self.week.render()
        MDApp.get_running_app().toast("已更新" if ok else f"同步失败: {msg}")


class ScheduleApp(MDApp):
    title = "学习通课表"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.model = None
        self._client = None
        self.sm = None
        self._login = None
        self._main = None

    def build(self):
        # KivyMD 2.0 的主题属性名与 1.x 不同，逐个容错设置，
        # 任何一个不存在都不应导致启动失败。
        try:
            self.theme_cls.theme_style = "Light"
        except Exception:
            crashlog.write("设置 theme_style 失败:\n" + traceback.format_exc())
        try:
            self.theme_cls.primary_palette = "Blue"
        except Exception:
            crashlog.write("设置 primary_palette 失败:\n" + traceback.format_exc())
        self.sm = MDScreenManager()
        return self.sm

    def on_start(self):
        # 启动流程整体包一层：任何异常都记录并降级到登录页，
        # 而不是让 App 直接闪退。
        try:
            self._bootstrap()
        except Exception:
            crashlog.write("启动流程异常:\n" + traceback.format_exc())
            try:
                self.goto_login()
            except Exception:
                crashlog.write("回退登录页也失败:\n" + traceback.format_exc())

    def _bootstrap(self):
        crashlog.write("应用启动")
        prev = crashlog.read_previous()
        # read_previous 会把本次"应用启动"也读进来，去掉最后一条避免误报
        if prev and "未捕获异常" in prev:
            crashlog.write("检测到上次崩溃，已降级启动（详情见 crash.log）")

        cached = ScheduleModel.load_cache()
        sess = Session.load()
        if cached:
            self.model = cached
        if cached and sess and sess.cookies:
            self.goto_main()
            self.refresh_async(lambda ok, m: self.toast("已同步" if ok else f"同步失败: {m}"))
        else:
            self.goto_login()

    def goto_login(self):
        if self._login is None:
            self._login = LoginScreen(name="login")
        self.sm.clear_widgets()
        self.sm.add_widget(self._login)

    def goto_main(self):
        if self._main is None:
            self._main = MainScreen(name="main")
        self.sm.clear_widgets()
        self.sm.add_widget(self._main)
        self._main.build_ui()

    # ---- 网络（后台线程）
    def _client_get(self):
        if self._client is None:
            # 用 make_client：把 cookie 目录指向可写的应用私有目录，
            # 否则 Android 上写入只读的 APK 目录会失败、每次启动都要重登
            self._client = make_client()
        return self._client

    def _save_session(self, c):
        try:
            ck = {k.name: k.value for k in c.session.cookies}
            Session(cookies=ck,
                    saved_at=datetime.now().isoformat(timespec="seconds")).save()
        except Exception:
            pass

    def login_async(self, phone, pwd, cb):
        def work():
            try:
                c = self._client_get()
                res = c.login(phone, pwd)
                if not res.ok:
                    Clock.schedule_once(lambda *_: cb(False, res.msg), 0)
                    return
                raw = c.fetch_schedule_full()
                self.model = ScheduleModel.from_raw(raw)
                self.model.save_cache()
                self._save_session(c)
                Clock.schedule_once(lambda *_: cb(True, "ok"), 0)
            except Exception as e:
                msg = " ".join(str(e).split())[:120]
                Clock.schedule_once(lambda *_: cb(False, msg), 0)
        threading.Thread(target=work, daemon=True).start()

    def refresh_async(self, cb):
        def work():
            try:
                c = self._client_get()
                lg = c.ensure_login()
                if not lg.ok:
                    Clock.schedule_once(lambda *_: cb(False, "登录已失效"), 0)
                    return
                raw = c.fetch_schedule_full()
                self.model = ScheduleModel.from_raw(raw)
                self.model.save_cache()
                self._save_session(c)
                Clock.schedule_once(lambda *_: cb(True, "ok"), 0)
            except Exception as e:
                msg = " ".join(str(e).split())[:120]
                Clock.schedule_once(lambda *_: cb(False, msg), 0)
        threading.Thread(target=work, daemon=True).start()

    def toast(self, text):
        try:
            from kivymd.uix.snackbar import MDSnackbar, MDSnackbarText
            sb = MDSnackbar()
            sb.add_widget(MDSnackbarText(text=text))
            sb.open()
        except Exception:
            print("[toast]", text)


if __name__ == "__main__":
    try:
        ScheduleApp().run()
    except Exception:
        crashlog.write("主循环异常退出:\n" + traceback.format_exc())
        raise
