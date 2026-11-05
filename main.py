# -*- coding: utf-8 -*-
"""课表 App（纯 Kivy 实现，不依赖 KivyMD）。

为什么弃用 KivyMD
-----------------
KivyMD 2.0 依赖 materialyoucolor>=3.0.3 与 asynckivy<0.7，
但 python-for-android 的 recipe 装的是 materialyoucolor 2.0.10 与
asynckivy 0.12.1（版本不符），导致 App 在 import 阶段就崩溃。
KivyMD 1.2.0 虽然无外部依赖，但 API 与当前代码差异大。

因此改为纯 Kivy：只有 Kivy 本身 + SDL2，没有版本冲突问题。
界面用 Canvas 自绘（圆角卡片、色条、今日高亮），视觉上与之前一致。

运行（桌面）
-----------
    python main.py
"""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback
from datetime import date, datetime, timedelta

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.relativelayout import RelativeLayout
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import crashlog  # noqa: E402
crashlog.install()

from schedule_data import ScheduleModel, Session, make_client  # noqa: E402
from fonts_setup import register_cjk_font  # noqa: E402

FONT_PATH = None
try:
    FONT_PATH = register_cjk_font()
    crashlog.write(f"字体注册成功: {FONT_PATH}")
except Exception:
    crashlog.write("字体注册失败:\n" + traceback.format_exc())


def _font_name() -> str:
    return "Roboto" if FONT_PATH else "Roboto"


WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]

# 版本号：与 buildozer.spec 的 version 保持一致，显示在登录页的测试版标识上
APP_VERSION = "0.9.0"

PALETTE = [
    (0.26, 0.53, 0.96), (0.91, 0.34, 0.35), (0.16, 0.68, 0.51),
    (0.95, 0.61, 0.19), (0.55, 0.40, 0.87), (0.13, 0.65, 0.76),
    (0.82, 0.32, 0.60), (0.40, 0.58, 0.29), (0.45, 0.47, 0.55),
]

# 配色常量
C_BG = (0.97, 0.975, 0.985, 1)
C_TEXT = (0.12, 0.14, 0.2, 1)
C_SUB = (0.45, 0.48, 0.55, 1)
C_HINT = (0.6, 0.62, 0.68, 1)
C_CARD = (1, 1, 1, 1)
C_ACCENT = (0.26, 0.53, 0.96, 1)


def course_color(name: str):
    return PALETTE[sum(ord(c) for c in name) % len(PALETTE)]


class RoundedBox(Widget):
    """带圆角背景的容器。

    Widget 本身不布局子控件，所以这里在 add_widget 时把唯一的子控件
    铺满自身（除非它显式设置了 size_hint）。
    """

    def __init__(self, bg=C_CARD, radius=dp(12), border=None, **kw):
        super().__init__(**kw)
        self._bg = bg
        self._radius = radius
        self._border = border
        with self.canvas.before:
            self._c = Color(*bg)
            self._rect = RoundedRectangle(radius=[self._radius])
            self._bc = None
            self._line = None
            if border:
                self._bc = Color(*border)
                self._line = Line(width=dp(1))
        self.bind(pos=self._sync, size=self._sync)

    def add_widget(self, widget, *a, **kw):
        super().add_widget(widget, *a, **kw)
        # 若子控件未显式指定尺寸，则铺满本容器。
        # 注意：用默认 size_hint 判断，避免覆盖调用方已设定的布局。
        try:
            if tuple(widget.size_hint) == (1, 1) and not widget.pos_hint:
                widget.pos = self.pos
                widget.size = self.size
                self.bind(pos=widget.setter("pos"), size=widget.setter("size"))
        except Exception:
            pass

    def _sync(self, *_):
        self._rect.pos = self.pos
        self._rect.size = self.size
        if self._line:
            self._line.rounded_rectangle = (
                self.x, self.y, self.width, self.height, self._radius)


def label(text="", size=14, bold=False, color=C_TEXT, halign="left",
          valign="middle", **kw):
    lbl = Label(text=text, font_size=dp(size), color=color,
                halign=halign, valign=valign, **kw)
    if bold:
        try:
            lbl.bold = True
        except Exception:
            pass
    return lbl


class LessonCard(Widget):
    """课程块：白底 + 左侧色条 + 文字。"""

    def __init__(self, lesson, compact=False, **kw):
        super().__init__(**kw)
        self.lesson = lesson
        r, g, b = course_color(lesson.name)

        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._bg = RoundedRectangle(radius=[dp(7)])
            Color(r, g, b, 1)
            self._bar = RoundedRectangle(radius=[dp(2)])
            Color(r, g, b, 0.10)
            self._tint = RoundedRectangle(radius=[dp(7)])
        self.bind(pos=self._sync, size=self._sync)

        self._box = RelativeLayout(size_hint=(None, None))
        self._name = label(lesson.name, size=12, bold=True, color=C_TEXT,
                           halign="left", valign="top")
        self._name.size_hint = (None, None)
        self._box.add_widget(self._name)

        self._loc = None
        self._tea = None
        self._time = None
        if not compact:
            if lesson.teacher:
                self._tea = label(lesson.teacher, size=9, color=(0.52, 0.55, 0.62, 1),
                                  halign="left", valign="top",
                                  shorten=True, shorten_from="right")
                self._tea.size_hint = (None, None)
                self._box.add_widget(self._tea)
            if lesson.location:
                self._loc = label(lesson.location, size=9, color=C_SUB,
                                  halign="left", valign="top",
                                  shorten=True, shorten_from="right")
                self._loc.size_hint = (None, None)
                self._box.add_widget(self._loc)
            self._time = label(f"{lesson.start:%H:%M}-{lesson.end:%H:%M}",
                               size=9, color=C_HINT,
                               halign="left", valign="top")
            self._time.size_hint = (None, None)
            self._box.add_widget(self._time)

        self.add_widget(self._box)
        self._sync()

    def _sync(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._tint.pos = self.pos
        self._tint.size = self.size
        self._bar.pos = (self.x, self.y)
        self._bar.size = (dp(3), self.height)

        pad_l, pad_r, pad_t, pad_b = dp(8), dp(4), dp(3), dp(3)
        w = max(1, self.width - pad_l - pad_r)
        h = max(1, self.height - pad_t - pad_b)
        self._box.pos = (self.x + pad_l, self.y + pad_b)
        self._box.size = (w, h)

        # 自下而上排布：时间 → 教室 → 教师 → 课程名（占剩余高度）
        y = 0
        line = dp(11)
        if self._time is not None:
            self._time.text_size = (w, None)
            self._time.size = (w, line)
            self._time.pos = (0, y)
            y += line
        if self._loc is not None:
            self._loc.text_size = (w, None)
            self._loc.size = (w, line)
            self._loc.pos = (0, y)
            y += line
        if self._tea is not None:
            self._tea.text_size = (w, None)
            self._tea.size = (w, line)
            self._tea.pos = (0, y)
            y += line
        self._name.text_size = (w, None)
        self._name.size = (w, max(dp(14), h - y))
        self._name.pos = (0, y)


class FlatButton(Button):
    """圆角填充按钮。"""

    def __init__(self, text="", bg=C_ACCENT, fg=(1, 1, 1, 1), radius=dp(10), **kw):
        super().__init__(text=text, **kw)
        self.background_normal = ""
        self.background_down = ""
        self.background_color = (0, 0, 0, 0)
        self.color = fg
        self.font_size = dp(15)
        self._bgc = bg
        self._radius = radius
        with self.canvas.before:
            self._c = Color(*bg)
            self._r = RoundedRectangle(radius=[radius])
        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *_):
        self._r.pos = self.pos
        self._r.size = self.size

    def on_press(self):
        self._c.rgba = (self._bgc[0] * 0.85, self._bgc[1] * 0.85,
                        self._bgc[2] * 0.85, self._bgc[3])

    def on_release(self):
        self._c.rgba = self._bgc


class LoginScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        root = BoxLayout(orientation="vertical", padding=dp(24), spacing=dp(12))

        root.add_widget(Widget(size_hint_y=0.10))
        root.add_widget(label("学习通课表", size=26, bold=True,
                              halign="center", size_hint_y=None, height=dp(46)))

        # 测试版标识：让使用者在 App 内就能看到这是测试版，
        # 不依赖外部说明文档是否被转发。
        badge_row = BoxLayout(size_hint_y=None, height=dp(30),
                              padding=(dp(40), 0))
        badge = RoundedBox(bg=(0.98, 0.80, 0.35, 1), radius=dp(11))
        badge_lbl = label(f"测试版 v{APP_VERSION} · 功能不完整",
                          size=11, bold=True, color=(0.45, 0.30, 0.02, 1),
                          halign="center", valign="middle")
        badge_lbl.size_hint = (1, 1)
        badge.add_widget(badge_lbl)
        badge_row.add_widget(badge)
        root.add_widget(badge_row)

        root.add_widget(label("登录后课表保存在本机", size=12, color=C_SUB,
                              halign="center", size_hint_y=None, height=dp(22)))

        # 账号安全说明：对方输入自己账号前最关心的信息
        safe = label(
            "密码仅用于登录，不会保存到手机\n"
            "课表直连学习通官方服务器，不经过第三方",
            size=10, color=(0.50, 0.53, 0.60, 1),
            halign="center", valign="top",
            size_hint_y=None, height=dp(32))
        safe.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        root.add_widget(safe)

        root.add_widget(Widget(size_hint_y=0.03))

        self.phone = TextInput(
            hint_text="手机号", multiline=False, input_type="number",
            size_hint_y=None, height=dp(48), font_size=dp(15),
            background_normal="", background_color=(1, 1, 1, 1),
            foreground_color=C_TEXT, cursor_color=C_ACCENT,
            padding=[dp(12), dp(14), dp(12), dp(12)])
        root.add_widget(self.phone)

        self.pwd = TextInput(
            hint_text="密码", multiline=False, password=True,
            size_hint_y=None, height=dp(48), font_size=dp(15),
            background_normal="", background_color=(1, 1, 1, 1),
            foreground_color=C_TEXT, cursor_color=C_ACCENT,
            padding=[dp(12), dp(14), dp(12), dp(12)])
        root.add_widget(self.pwd)

        self.btn = FlatButton(text="登 录", size_hint_y=None, height=dp(48))
        self.btn.bind(on_release=lambda *a: self.do_login())
        root.add_widget(self.btn)

        self.tip = label("", size=12, color=(0.85, 0.25, 0.25, 1),
                         halign="center", size_hint_y=None, height=dp(24))
        root.add_widget(self.tip)

        # 诊断入口：点开显示日志内容，便于用户截图反馈。
        # （日志文件位于应用私有目录，用户无法用文件管理器找到，
        #   所以在界面里直接展示。）
        self.diag_btn = Button(text="诊断信息", size_hint=(None, None),
                               size=(dp(88), dp(28)), font_size=dp(11),
                               background_normal="",
                               background_color=(0.93, 0.94, 0.96, 1),
                               color=(0.45, 0.48, 0.55, 1))
        self.diag_btn.bind(on_release=lambda *a: self.show_diagnostics())
        diag_row = BoxLayout(size_hint_y=None, height=dp(32))
        diag_row.add_widget(Widget())
        diag_row.add_widget(self.diag_btn)
        diag_row.add_widget(Widget())
        root.add_widget(diag_row)
        root.add_widget(Widget())

        self.add_widget(root)

    def show_diagnostics(self):
        """弹出诊断信息，可长按选择复制，或截图反馈。"""
        try:
            from kivy.uix.popup import Popup

            text = ""
            try:
                p = crashlog.log_path()
                if os.path.exists(p):
                    with open(p, encoding="utf-8", errors="replace") as f:
                        data = f.read()
                    # 只取最后 6000 字符，避免界面卡顿
                    text = data[-6000:]
                else:
                    text = "（暂无日志）"
            except Exception as e:
                text = f"读取日志失败: {e}"

            info = [f"版本 {APP_VERSION}",
                    f"日志: {crashlog.log_path()}",
                    "-" * 30, text]

            content = BoxLayout(orientation="vertical", spacing=dp(6),
                                padding=dp(8))
            # Popup 默认深色底，整体铺白避免文字看不清
            from kivy.graphics import Color as _Color, Rectangle as _Rect
            with content.canvas.before:
                _Color(0.97, 0.975, 0.985, 1)
                c_rect = _Rect(pos=content.pos, size=content.size)
            content.bind(pos=lambda w, v: setattr(c_rect, "pos", v),
                         size=lambda w, v: setattr(c_rect, "size", v))

            sv = ScrollView()
            lbl = Label(
                text="\n".join(info),
                font_size=dp(9),
                color=(0.12, 0.14, 0.2, 1),
                size_hint_y=None,
                halign="left",
                valign="top",
            )
            lbl.text_size = (None, None)
            lbl.bind(
                width=lambda w, v: setattr(w, "text_size", (v, None)),
                texture_size=lambda w, v: setattr(w, "height", v[1]),
            )
            sv.add_widget(lbl)
            content.add_widget(sv)

            btns = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
            close_b = FlatButton(text="关闭", bg=(0.92, 0.93, 0.95, 1),
                                 fg=C_TEXT)
            copy_b = FlatButton(text="复制全部")
            btns.add_widget(copy_b)
            btns.add_widget(close_b)
            content.add_widget(btns)

            popup = Popup(title="诊断信息", content=content,
                          size_hint=(0.94, 0.86), auto_dismiss=True,
                          separator_color=(0.9, 0.9, 0.92, 1))
            close_b.bind(on_release=lambda *a: popup.dismiss())
            copy_b.bind(on_release=lambda *a: self._copy_diag("\n".join(info)))
            popup.open()
        except Exception:
            crashlog.write("打开诊断界面失败:\n" + traceback.format_exc())

    def _copy_diag(self, text):
        try:
            from kivy.core.clipboard import Clipboard
            Clipboard.copy(text)
            self.tip.color = (0.20, 0.60, 0.35, 1)
            self.tip.text = "已复制到剪贴板"
        except Exception:
            crashlog.write("复制诊断信息失败:\n" + traceback.format_exc())

    def do_login(self):
        phone = (self.phone.text or "").strip()
        pwd = self.pwd.text or ""
        if not phone or not pwd:
            self.tip.text = "请填写手机号和密码"
            return
        self.btn.disabled = True
        self.btn.text = "登录中…"
        self.tip.text = ""
        App.get_running_app().login_async(phone, pwd, self._done)

    def _done(self, ok, msg):
        self.btn.disabled = False
        self.btn.text = "登 录"
        app = App.get_running_app()
        if ok:
            app.goto_main()
        else:
            self.tip.text = msg


class WeekView(Widget):
    """周视图网格：自绘 7 列 × N 节次。"""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.model = None
        self.offset = 0
        self.bind(pos=self._redraw, size=self._redraw)

    def set_model(self, model):
        self.model = model
        self._redraw()

    def _redraw(self, *_):
        self.canvas.clear()
        if not self.model:
            return
        m = self.model
        n_sec = max(1, len(m.section_times))
        today = date.today()
        monday = m.week_monday(self.offset)
        # 只画网格线，卡片由外部 FloatLayout 管理
        w = self.width
        h = self.height
        if w <= 10 or h <= 10:
            return
        with self.canvas:
            # 今日列高亮
            for i in range(7):
                day = monday + timedelta(days=i)
                if day == today:
                    col_w = w / 7.0
                    Color(0.26, 0.53, 0.96, 0.06)
                    RoundedRectangle(
                        pos=(self.x + col_w * i + dp(1), self.y),
                        size=(col_w - dp(2), h), radius=[dp(4)])
            # 横向分隔线
            Color(0.90, 0.91, 0.93, 1)
            for i in range(1, n_sec):
                y = self.y + h - (h / n_sec) * i
                Line(points=[self.x + dp(16), y, self.right, y], width=dp(0.6))


class WeekScreen(Widget):
    """一整周课表：可滚动的网格与卡片。"""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.offset = 0
        self._cards = []
        self._suppress_scroll = False
        # 渲染后短时间内的「钉住」状态，见 render() / _pin_tick()
        self._pin_until = 0.0
        self._user_touched = False

        # ScrollView 必须作为子控件挂进来，否则不会获得尺寸也不会绘制。
        # 只允许横向滚动：7 列在手机上放不下需要左右滑动，
        # 但纵向固定显示全部节次（内容高度已等于控件高度，纵向本无可滚动空间，
        # 关闭后也避免误触时上下抖动）。
        self.sv = ScrollView(do_scroll_x=True, do_scroll_y=False,
                             scroll_x=0, scroll_y=1,
                             bar_width=dp(2), pos=self.pos, size=self.size)
        self.host = FloatLayout(size_hint=(None, None),
                                size=(dp(800), dp(600)))
        self.sv.add_widget(self.host)
        self.add_widget(self.sv)
        self.bind(pos=self._layout, size=self._layout)

    def _layout(self, *_):
        self.sv.pos = self.pos
        self.sv.size = self.size
        if time.time() <= self._pin_until and not self._user_touched:
            self.sv.scroll_x = 0
        self.sv.scroll_y = 1

    def on_touch_down(self, touch):
        # 用户一触摸就停止干预，保证手动滑动不受影响
        if self.collide_point(*touch.pos):
            self._user_touched = True
        return super().on_touch_down(touch)

    def build_layout(self, model):
        self.model = model
        self.host.clear_widgets()
        self._cards = []
        self.render()

    def render(self):
        m = getattr(self, "model", None)
        if not m:
            return

        # 列表几何参数：表头与网格共用同一套，保证严格对齐
        n_sec = max(1, len(m.section_times))
        axis_w = dp(20)
        col_w = dp(100)
        gap = dp(3)
        row_h = dp(54)
        head_h = dp(22)
        grid_h = row_h * n_sec
        total_w = axis_w + (col_w + gap) * 7 + dp(4)
        total_h = head_h + grid_h

        today = date.today()
        monday = m.week_monday(self.offset)

        # 关键顺序：先锁定 host 尺寸，再清空并重新填充。
        # 若先 clear_widgets()，host 会短暂变成 0 尺寸，
        # ScrollView 据此重算 scroll_x，导致画面跳动。
        old_w = self.host.width
        self.host.size = (total_w, total_h)
        self._suppress_scroll = True
        self.host.clear_widgets()
        self._cards = []

        # ---- 星期表头（与列同宽、同 x 偏移）
        # 放在 host 内，因此横向滚动时和下面的列一起移动，不会错位。
        for i in range(7):
            day = monday + timedelta(days=i)
            is_today = (day == today)
            x = axis_w + (col_w + gap) * i
            hl = label(WEEKDAYS[i], size=11,
                       bold=is_today,
                       color=C_ACCENT if is_today else C_HINT,
                       halign="center", valign="middle")
            hl.size_hint = (None, None)
            hl.size = (col_w, head_h)
            hl.text_size = (col_w, None)
            hl.pos = (x, grid_h)
            self.host.add_widget(hl)

        # 表头下分隔线
        sep = Widget(size_hint=(None, None), size=(total_w, dp(1)),
                     pos=(0, grid_h - dp(1)))
        with sep.canvas.before:
            Color(0.90, 0.91, 0.93, 1)
            RoundedRectangle(pos=(0, grid_h - dp(1)),
                             size=(total_w, dp(1)))
        self.host.add_widget(sep)

        # ---- 节次轴
        for i in range(n_sec):
            lbl = label(str(i + 1), size=9, color=C_HINT, halign="right")
            lbl.size_hint = (None, None)
            lbl.size = (axis_w - dp(4), row_h)
            lbl.pos = (0, grid_h - row_h * (i + 1))
            self.host.add_widget(lbl)

        # ---- 每天一列
        for i in range(7):
            day = monday + timedelta(days=i)
            x = axis_w + (col_w + gap) * i
            if day == today:
                hl = Widget(size_hint=(None, None), size=(col_w, grid_h),
                            pos=(x, 0))
                with hl.canvas.before:
                    Color(0.26, 0.53, 0.96, 0.07)
                    RoundedRectangle(pos=(x, 0), size=(col_w, grid_h),
                                     radius=[dp(6)])
                self.host.add_widget(hl)

            for ls in m.on_day(day):
                top = grid_h - row_h * (ls.begin - 1)
                h = row_h * max(1, ls.length) - dp(2)
                card = LessonCard(ls, compact=(ls.length == 1))
                card.size_hint = (None, None)
                card.size = (col_w, h)
                card.pos = (x, top - h)
                self.host.add_widget(card)
                self._cards.append(card)

        # 重建 host 后，ScrollView 会根据新旧尺寸比例重算 scroll_x：
        # 实测先跳到 +1.0 以上，稍后又漂成 -0.13，表现为画面横向跳动。
        # 在接下来 1.5 秒内持续把位置钉在 0（仅当用户未触摸时），
        # 覆盖 Kivy 分散在多帧里完成的布局；之后不再干预。
        self._pin_until = time.time() + 1.5
        self._user_touched = False
        self._reset_scroll()
        Clock.schedule_interval(self._pin_tick, 0.05)

    def _pin_tick(self, dt):
        if self._user_touched or time.time() > self._pin_until:
            Clock.unschedule(self._pin_tick)
            return
        try:
            if self.sv.scroll_x != 0:
                self.sv.scroll_x = 0
        except Exception:
            Clock.unschedule(self._pin_tick)

    def _reset_scroll(self):
        try:
            self.sv.scroll_x = 0
            self.sv.scroll_y = 1
        except Exception:
            pass

    def shift(self, d):
        self.offset += d
        self.render()


class MainScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self._built = False

    def build_ui(self):
        self.clear_widgets()
        root = BoxLayout(orientation="vertical")

        # 顶部
        # 标题要"真正居中于整行"，而不是居中于(整行 - 刷新按钮)。
        # BoxLayout 会把标题挤到左侧，所以用 FloatLayout 覆盖定位：
        # 标题横跨整行居中，刷新按钮浮在右端，二者互不影响。
        top = FloatLayout(size_hint_y=None, height=dp(52))
        title_lbl = label("我的课表", size=18, bold=True, halign="center")
        title_lbl.size_hint = (1, None)
        title_lbl.height = dp(28)
        title_lbl.pos_hint = {"center_x": 0.5, "center_y": 0.5}

        def _fix_title_width(*_):
            # 给标题留出左右各 70dp（避开刷新按钮），保证文字不会被挤到换行
            title_lbl.text_size = (max(dp(80), top.width - dp(140)), None)
        top.bind(size=_fix_title_width, width=_fix_title_width)
        top.add_widget(title_lbl)

        self.sync_btn = Button(text="刷新", size_hint=(None, None),
                               size=(dp(60), dp(32)), font_size=dp(13),
                               background_normal="",
                               background_color=(0.26, 0.53, 0.96, 0.12),
                               color=C_ACCENT)
        self.sync_btn.pos_hint = {"right": 0.96, "center_y": 0.5}
        self.sync_btn.bind(on_release=lambda *a: self.do_sync())
        top.add_widget(self.sync_btn)

        # 登出按钮放在左侧，与右侧刷新对称
        self.logout_btn = Button(text="登出", size_hint=(None, None),
                                 size=(dp(60), dp(32)), font_size=dp(13),
                                 background_normal="",
                                 background_color=(0.93, 0.93, 0.95, 1),
                                 color=(0.42, 0.45, 0.52, 1))
        self.logout_btn.pos_hint = {"x": 0.04, "center_y": 0.5}
        self.logout_btn.bind(on_release=lambda *a: self.do_logout())
        top.add_widget(self.logout_btn)

        root.add_widget(top)

        # 下一节课条
        # 踩过的坑：
        #   1) Label 直接放进 Widget（RoundedBox）时，Label 的 size_hint
        #      默认 (1,1) 但 Widget 不布局子控件，导致尺寸未定、文字绘制偏移。
        #   2) 中间加 RelativeLayout 再用绝对坐标，会被 RelativeLayout 的
        #      pos_hint 重置，文字跑到左下角并被 shorten 截断。
        # 现在：让 Label 自己铺满（RoundedBox.add_widget 会把 size_hint=(1,1)
        # 的子控件设为与容器同尺寸），再用 padding 控制内边距。
        nb = BoxLayout(size_hint_y=None, height=dp(56),
                       padding=(dp(14), dp(2), dp(14), dp(6)))
        bar = RoundedBox(bg=(0.26, 0.53, 0.96, 0.10))
        self.next_lbl = label("", size=12, color=C_TEXT, halign="center",
                              valign="middle", shorten=True, shorten_from="right")
        self.next_lbl.padding_x = dp(12)
        self.next_lbl.size_hint = (1, 1)
        bar.add_widget(self.next_lbl)
        # Label 拿到尺寸后再设置 text_size（否则 shorten 会按 0 宽截断）
        self.next_lbl.bind(size=self._sync_next)
        self._next_bar = bar
        nb.add_widget(bar)
        root.add_widget(nb)
        self._nb = nb

        # 周切换
        # 注意：用 ASCII 的 < > 而非 ‹ ›。
        # 字体是 GB2312 裁剪版（Noto Sans SC），不含 U+2039/203A，
        # 那些字符会渲染成空白，看起来像按钮没有图标。
        nav = BoxLayout(size_hint_y=None, height=dp(36),
                        padding=(dp(10), 0), spacing=dp(4))
        prev_btn = FlatButton(text="<", bg=(0.92, 0.94, 0.97, 1), fg=C_TEXT,
                              size_hint_x=None, width=dp(44))
        prev_btn.font_size = dp(18)
        prev_btn.bind(on_release=lambda *a: self._shift(-1))
        nav.add_widget(prev_btn)
        self.title = label("", size=13, bold=True, halign="center")
        nav.add_widget(self.title)
        next_btn = FlatButton(text=">", bg=(0.92, 0.94, 0.97, 1), fg=C_TEXT,
                              size_hint_x=None, width=dp(44))
        next_btn.font_size = dp(18)
        next_btn.bind(on_release=lambda *a: self._shift(1))
        nav.add_widget(next_btn)
        root.add_widget(nav)

        # 星期表头与课表一起放进 WeekScreen 的滚动内容里，
        # 这样横向滚动时表头跟着列一起移动，始终保持对齐。
        # （之前表头放在 ScrollView 外面，滚动后就和列错位了。）
        # 尺寸同步由 WeekScreen 自己的 _layout 处理，勿在此重复绑定，
        # 否则一次布局会触发两次 sv.size 赋值，ScrollView 多次重算
        # scroll_x 从而出现跳动。
        self.week = WeekScreen()
        root.add_widget(self.week)

        self.add_widget(root)
        self._built = True
        self._refresh_view()

    def _sync_next(self, lbl, *_):
        """Label 尺寸变化时同步 text_size。

        shorten=True 的 Label 若 text_size 宽度为 None，会把文字缩到
        原始宽度并截断；这里显式给出可用宽度（减去左右 padding）。
        """
        try:
            w = max(1, lbl.width - dp(24))
            lbl.text_size = (w, None)
        except Exception:
            pass

    def _shift(self, d):
        self.week.shift(d)
        self._refresh_view()

    def _refresh_view(self):
        app = App.get_running_app()
        m = getattr(app, "model", None)
        if not m:
            return
        mon = m.week_monday(self.week.offset)
        wk = m.current_week_number(mon + timedelta(days=1))
        tag = "本周" if self.week.offset == 0 else f"{self.week.offset:+d}周"
        wn = f"第{wk}周 " if wk else ""
        self.title.text = f"{wn}{mon:%m/%d}-{(mon+timedelta(days=6)):%m/%d} {tag}"
        # 星期表头已移入 WeekScreen 内部（随横向滚动一起移动、保持对齐），
        # 其高亮由 WeekScreen.render() 自行处理，这里无需再设置。
        self.week.build_layout(m)

    def tick(self, _dt):
        app = App.get_running_app()
        m = getattr(app, "model", None)
        if not m:
            return
        now = datetime.now()
        on = m.ongoing(now)
        nx = m.next_lesson(now)
        if on:
            secs = int((on.end_dt - now).total_seconds())
            mm, ss = divmod(max(0, secs), 60)
            self.next_lbl.text = f"正在上 · {on.name} · 剩余 {mm}:{ss:02d}"
        elif nx:
            secs = int((nx.start_dt - now).total_seconds())
            if secs < 0:
                self.next_lbl.text = ""
                return
            hh, rem = divmod(secs, 3600)
            mm, ss = divmod(rem, 60)
            when = f"{hh}小时{mm}分" if hh else f"{mm}分{ss:02d}秒"
            self.next_lbl.text = f"下一节 · {nx.name} · {when}后 ({nx.start:%H:%M})"
        else:
            self.next_lbl.text = "本学期已无后续课程"

    def do_sync(self):
        self.sync_btn.disabled = True
        App.get_running_app().refresh_async(self._synced)

    def _synced(self, ok, msg):
        self.sync_btn.disabled = False
        if ok:
            self._refresh_view()
        self.toast("已更新" if ok else f"同步失败: {msg}")

    def do_logout(self):
        """登出前二次确认，避免误触丢课表。"""
        content = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        content.add_widget(label("确定要登出吗？", size=15, bold=True,
                                 halign="center", size_hint_y=None, height=dp(28)))
        content.add_widget(label(
            "登出会清除本机的登录状态和已缓存的课表。\n"
            "重新登录后可再次获取，但离线时将无法查看。",
            size=11, color=C_SUB, halign="center", valign="top",
            size_hint_y=None, height=dp(40)))

        try:
            from kivy.uix.popup import Popup
            btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            cancel = FlatButton(text="取消", bg=(0.92, 0.93, 0.95, 1),
                                fg=C_TEXT)
            okb = FlatButton(text="确定登出", bg=(0.91, 0.34, 0.35, 1))
            btns.add_widget(cancel)
            btns.add_widget(okb)
            content.add_widget(btns)

            popup = Popup(title="", content=content, size_hint=(0.86, None),
                          height=dp(180), auto_dismiss=False,
                          separator_color=(0.9, 0.9, 0.92, 1))
            cancel.bind(on_release=lambda *a: popup.dismiss())
            okb.bind(on_release=lambda *a: (popup.dismiss(), self._logout_now()))
            popup.open()
        except Exception:
            crashlog.write("登出弹窗失败:\n" + traceback.format_exc())
            self._logout_now()

    def _logout_now(self):
        """登出：清除所有与登录相关的本地数据。

        必须同时删除两处：
          - session.json        （本 App 自己记录的会话快照）
          - session_cookies.json（ChaoxingClient 持久化的 cookie）
        只删前者会导致下次启动时 client 又从 cookie 文件恢复登录态，
        表现为「已登出但仍处于登录状态」，甚至串到上一个账号的数据。
        """
        try:
            Session.clear()
        except Exception:
            crashlog.write("清除会话失败:\n" + traceback.format_exc())
        try:
            from schedule_data import _cache_file, app_data_dir
            # 删课表缓存
            p = _cache_file()
            if os.path.exists(p):
                os.remove(p)
            # 删 client 的 cookie 文件（关键：否则登出不彻底）
            ck = os.path.join(app_data_dir(), "session_cookies.json")
            if os.path.exists(ck):
                os.remove(ck)
                crashlog.write("登出：已删除 session_cookies.json")
            # 删可能存在的旧凭据文件
            cfg = os.path.join(app_data_dir(), "config.json")
            if os.path.exists(cfg):
                os.remove(cfg)
        except Exception:
            crashlog.write("清除本地数据失败:\n" + traceback.format_exc())
        App.get_running_app().logout_reset()

    def toast(self, text):
        crashlog.write(f"[toast] {text}")


class ScheduleApp(App):
    title = "学习通课表"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.model = None
        self._client = None
        self.sm = None
        self._login = None
        self._main = None
        self._toast_lbl = None

    def build(self):
        Window.clearcolor = C_BG
        self.sm = ScreenManager()
        return self.sm

    def on_start(self):
        try:
            self._bootstrap()
            Clock.schedule_interval(self._tick_all, 1.0)
        except Exception:
            crashlog.write("启动流程异常:\n" + traceback.format_exc())
            try:
                self.goto_login()
            except Exception:
                crashlog.write("回退登录页也失败:\n" + traceback.format_exc())

    def _bootstrap(self):
        crashlog.write("应用启动（纯 Kivy 版）")
        cached = ScheduleModel.load_cache()
        sess = Session.load()
        if cached:
            self.model = cached
        if cached and sess and sess.cookies:
            self.goto_main()
            self.refresh_async(lambda ok, m: None)
        else:
            self.goto_login()

    def _tick_all(self, dt):
        try:
            if self._main is not None and self.sm and self.sm.current == "main":
                self._main.tick(dt)
        except Exception:
            crashlog.write("tick 异常:\n" + traceback.format_exc())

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

    def logout_reset(self):
        """登出后清空内存状态并回到登录页。

        需要重建 MainScreen，否则旧的课表控件仍留在内存里，
        下次登录会看到残留数据；同时释放 network client，
        使下一次登录使用全新的会话（不带旧 cookie）。
        """
        self.model = None
        self._client = None
        self._main = None
        if self._login is not None:
            # 清空输入框与提示，避免残留上一个人的手机号
            try:
                self._login.phone.text = ""
                self._login.pwd.text = ""
                self._login.tip.text = ""
                self._login.btn.disabled = False
                self._login.btn.text = "登 录"
            except Exception:
                pass
        self.goto_login()

    def _client_get(self):
        if self._client is None:
            self._client = make_client()
        return self._client

    def _save_session(self, c):
        try:
            ck = {k.name: k.value for k in c.session.cookies}
            Session(cookies=ck,
                    saved_at=datetime.now().isoformat(timespec="seconds")).save()
        except Exception:
            crashlog.write("保存会话失败:\n" + traceback.format_exc())

    def _apply_schedule(self, raw):
        """构建模型 → 清理已过去的课 → 写入缓存。

        清理放在保存之前：每次登录/刷新都会丢弃日期早于今天的课程实例，
        使缓存不会无限增长；今天与未来的课全部保留，不影响当前周的浏览。
        """
        try:
            n_raw = len((raw or {}).get("lessons") or [])
            crashlog.write(f"fetch_schedule_full 返回 {n_raw} 条原始课程")
        except Exception:
            pass

        self.model = ScheduleModel.from_raw(raw)

        # 防御：如果拉取结果为空，**不要**覆盖已有缓存。
        # 之前的问题：某次拉取异常返回空列表，随后照样 save_cache，
        # 把本地好数据覆盖成了空的，用户看到课表全没了。
        if not self.model.lessons:
            crashlog.write("警告：拉取到 0 条课程，保留旧缓存不覆盖")
            old = ScheduleModel.load_cache()
            if old and old.lessons:
                crashlog.write(f"已回退到旧缓存（{len(old.lessons)} 条）")
                self.model = old
                return
            crashlog.write("无可用旧缓存，保持当前空状态")

        try:
            removed = self.model.prune_past()
            if removed:
                crashlog.write(f"已清理过期课程 {removed} 条")
        except Exception:
            crashlog.write("清理过期课程失败:\n" + traceback.format_exc())
        self.model.save_cache()

    def login_async(self, phone, pwd, cb):
        def work():
            try:
                # 登录前必须彻底清除上一个账号的登录痕迹，否则会串号：
                #   1) 丢弃缓存的 client —— 其 requests.Session 里有旧 cookie；
                #   2) 删除磁盘上的 session_cookies.json ——
                #      新建 client 时会从该文件恢复 cookie，
                #      学习通见到旧 cookie 可能判定「已登录」而忽略本次凭据，
                #      表现为登录 B 账号却显示 A 账号的课表。
                self._client = None
                try:
                    from schedule_data import app_data_dir
                    import os as _os
                    ck = _os.path.join(app_data_dir(), "session_cookies.json")
                    if _os.path.exists(ck):
                        _os.remove(ck)
                        crashlog.write("登录前已清除旧 cookie 文件")
                except Exception:
                    crashlog.write("清除旧 cookie 失败:\n" + traceback.format_exc())

                c = self._client_get()
                res = c.login(phone, pwd)
                if not res.ok:
                    Clock.schedule_once(lambda *_: cb(False, res.msg), 0)
                    return
                raw = c.fetch_schedule_full()
                self._apply_schedule(raw)
                self._save_session(c)
                Clock.schedule_once(lambda *_: cb(True, "ok"), 0)
            except Exception as e:
                crashlog.write("登录异常:\n" + traceback.format_exc())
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
                self._apply_schedule(raw)
                self._save_session(c)
                Clock.schedule_once(lambda *_: cb(True, "ok"), 0)
            except Exception as e:
                crashlog.write("刷新异常:\n" + traceback.format_exc())
                msg = " ".join(str(e).split())[:120]
                Clock.schedule_once(lambda *_: cb(False, msg), 0)
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    try:
        ScheduleApp().run()
    except Exception:
        crashlog.write("主循环异常退出:\n" + traceback.format_exc())
        raise
