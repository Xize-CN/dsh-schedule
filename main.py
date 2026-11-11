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

from schedule_data import (ScheduleModel, Session, Settings,  # noqa: E402
                           make_client)
from fonts_setup import register_cjk_font  # noqa: E402

FONT_PATH = None
try:
    FONT_PATH = register_cjk_font()
    crashlog.write(f"字体注册成功: {FONT_PATH}")
except Exception:
    crashlog.write("字体注册失败:\n" + traceback.format_exc())


def _font_name() -> str:
    return "Roboto" if FONT_PATH else "Roboto"


def _is_android_runtime() -> bool:
    """是否运行在 Android 上（桌面调试时返回 False）。"""
    return ("ANDROID_ARGUMENT" in os.environ
            or "ANDROID_PRIVATE" in os.environ)


WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]

# 版本号：与 buildozer.spec 的 version 保持一致，显示在登录页的测试版标识上
APP_VERSION = "0.9.0"


# ---------------------------------------------------------------------------
# 全面屏 / 安全区
# ---------------------------------------------------------------------------
#
# 全面屏手机上，状态栏、刘海、底部手势条会覆盖窗口内容。Kivy 的窗口
# 默认铺满整屏，界面元素若直接贴边就会被遮住。这里读取系统栏的实际
# 高度，由各页面根布局加内边距避开。
#
# 单位说明：Android 返回的是真实像素，Kivy 布局用 dp，需用 dp() 换算。

_INSETS_CACHE = {"top": None, "bottom": None}


def read_system_insets() -> tuple[float, float]:
    """返回 (顶部安全区, 底部安全区)，单位 dp。桌面环境返回 (0, 0)。"""
    if _INSETS_CACHE["top"] is not None:
        return (_INSETS_CACHE["top"], _INSETS_CACHE["bottom"])

    try:
        from kivy.utils import platform
        if platform != "android":
            _INSETS_CACHE["top"], _INSETS_CACHE["bottom"] = 0.0, 0.0
            return (0.0, 0.0)
    except Exception:
        _INSETS_CACHE["top"], _INSETS_CACHE["bottom"] = 0.0, 0.0
        return (0.0, 0.0)

    top = bottom = 0.0
    try:
        from jnius import autoclass, cast
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity = PythonActivity.mActivity
        if activity is not None:
            Build = autoclass("android.os.Build")
            sdk = int(Build.VERSION.SDK_INT)
            context = cast("android.content.Context", activity)
            res = context.getResources()
            density = res.getDisplayMetrics().density or 1.0

            if sdk >= 30:
                # API 30+：用 WindowInsets 精确读取系统栏 + 刘海
                try:
                    WindowInsets = autoclass("android.view.WindowInsets")
                    Type = autoclass("android.view.WindowInsets$Type")
                    decor = activity.getWindow().getDecorView()
                    insets = decor.getRootWindowInsets()
                    if insets is not None:
                        bars = insets.getInsets(
                            Type.systemBars() | Type.displayCutout())
                        top = bars.top / density
                        bottom = bars.bottom / density
                except Exception:
                    crashlog.write("WindowInsets 读取失败:\n"
                                   + traceback.format_exc())

            if top <= 0:
                # 兜底：读系统资源里的状态栏高度
                try:
                    rid = res.getIdentifier("status_bar_height",
                                            "dimen", "android")
                    if rid > 0:
                        top = res.getDimensionPixelSize(rid) / density
                except Exception:
                    pass
            if bottom <= 0:
                try:
                    rid = res.getIdentifier("navigation_bar_height",
                                            "dimen", "android")
                    if rid > 0:
                        bottom = res.getDimensionPixelSize(rid) / density
                except Exception:
                    pass
    except Exception:
        crashlog.write("读取系统安全区失败:\n" + traceback.format_exc())

    # 读不到时给状态栏留一个保守值，至少不会顶到刘海下面
    if top <= 0:
        top = 24.0

    crashlog.write(f"安全区: top={top:.1f}dp bottom={bottom:.1f}dp")
    _INSETS_CACHE["top"], _INSETS_CACHE["bottom"] = top, bottom
    return (top, bottom)


def enable_edge_to_edge():
    """让内容延伸到系统栏下方，并让系统栏图标跟随主题明暗。"""
    try:
        from kivy.utils import platform
        if platform != "android":
            return
    except Exception:
        return
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity = PythonActivity.mActivity
        if activity is None:
            return
        Build = autoclass("android.os.Build")
        sdk = int(Build.VERSION.SDK_INT)
        window = activity.getWindow()

        if sdk >= 30:
            try:
                Appearance = autoclass(
                    "android.view.WindowInsetsController$Appearance")
                ctrl = window.getInsetsController()
                if ctrl is not None:
                    # 深色主题 → 系统栏用浅色图标（不加 LIGHT 标志）
                    # 浅色主题 → 系统栏用深色图标（加 LIGHT 标志）
                    light = (Appearance.APPEARANCE_LIGHT_STATUS_BARS
                             | Appearance.APPEARANCE_LIGHT_NAVIGATION_BARS)
                    flags = 0 if TH.mode == "dark" else light
                    ctrl.setSystemBarsAppearance(flags, light)
            except Exception:
                crashlog.write("设置系统栏图标颜色失败:\n"
                               + traceback.format_exc())
        crashlog.write("已启用 edge-to-edge")
    except Exception:
        crashlog.write("启用 edge-to-edge 失败:\n" + traceback.format_exc())

PALETTE = [
    (0.26, 0.53, 0.96), (0.91, 0.34, 0.35), (0.16, 0.68, 0.51),
    (0.95, 0.61, 0.19), (0.55, 0.40, 0.87), (0.13, 0.65, 0.76),
    (0.82, 0.32, 0.60), (0.40, 0.58, 0.29), (0.45, 0.47, 0.55),
]

# 配色：两套主题 + 动态解析
#
# 界面里到处写的是 TH.TEXT / TH.BG 这类名字。为了支持主题切换又不改动
# 上百处引用，这里不用模块级常量，而用一个轻量对象按当前主题解析。
# 注意：读取颜色必须发生在「构建控件时」，切换主题后需要重建界面
# （见 ScheduleApp.apply_appearance）。
_THEMES = {
    "light": {
        "BG": (0.97, 0.975, 0.985, 1),
        "TEXT": (0.12, 0.14, 0.2, 1),
        "SUB": (0.45, 0.48, 0.55, 1),
        "HINT": (0.6, 0.62, 0.68, 1),
        "CARD": (1, 1, 1, 1),
        "ACCENT": (0.26, 0.53, 0.96, 1),
        "LINE": (0.90, 0.91, 0.93, 1),
        "PANEL": (0.97, 0.975, 0.985, 1),
        "CHIP": (0.93, 0.95, 1, 1),
        "CHIP_TEXT": (0.45, 0.48, 0.55, 1),
    },
    "dark": {
        "BG": (0.09, 0.10, 0.13, 1),
        "TEXT": (0.92, 0.93, 0.96, 1),
        "SUB": (0.62, 0.65, 0.72, 1),
        "HINT": (0.46, 0.49, 0.56, 1),
        "CARD": (0.14, 0.15, 0.19, 1),
        "ACCENT": (0.36, 0.62, 1.0, 1),
        "LINE": (0.22, 0.24, 0.29, 1),
        "PANEL": (0.12, 0.13, 0.17, 1),
        "CHIP": (0.18, 0.20, 0.26, 1),
        "CHIP_TEXT": (0.68, 0.72, 0.80, 1),
    },
}


class _Theme:
    """按当前主题解析颜色名。用法与原来的 TH.TEXT 完全一致。"""

    def __init__(self):
        self.mode = "light"      # 实际生效的 light / dark

    def get(self, key: str):
        return _THEMES[self.mode].get(key, (1, 0, 1, 1))

    # 兼容原有写法
    @property
    def BG(self):
        return self.get("BG")

    @property
    def TEXT(self):
        return self.get("TEXT")

    @property
    def SUB(self):
        return self.get("SUB")

    @property
    def HINT(self):
        return self.get("HINT")

    @property
    def CARD(self):
        return self.get("CARD")

    @property
    def ACCENT(self):
        return self.get("ACCENT")

    @property
    def LINE(self):
        return self.get("LINE")

    @property
    def PANEL(self):
        return self.get("PANEL")

    @property
    def CHIP(self):
        return self.get("CHIP")

    @property
    def CHIP_TEXT(self):
        return self.get("CHIP_TEXT")


TH = _Theme()

C_BG = TH.BG
C_TEXT = TH.TEXT
C_SUB = TH.SUB
C_HINT = TH.HINT
C_CARD = TH.CARD
C_ACCENT = TH.ACCENT


def course_color(name: str):
    return PALETTE[sum(ord(c) for c in name) % len(PALETTE)]


class RoundedBox(Widget):
    """带圆角背景的容器。

    Widget 本身不布局子控件，所以这里在 add_widget 时把唯一的子控件
    铺满自身（除非它显式设置了 size_hint）。
    """

    def __init__(self, bg=None, radius=dp(12), border=None, **kw):
        super().__init__(**kw)
        if bg is None:
            bg = TH.CARD        # 运行时取值，跟随主题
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


def label(text="", size=14, bold=False, color=None, halign="left",
          valign="middle", **kw):
    # color 默认值不能写成 color=TH.TEXT —— 那是函数定义时求值，
    # 主题切换后不会更新。必须在调用时取。
    if color is None:
        color = TH.TEXT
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
            Color(*TH.CARD)
            self._bg = RoundedRectangle(radius=[dp(7)])
            Color(r, g, b, 1)
            self._bar = RoundedRectangle(radius=[dp(2)])
            Color(r, g, b, 0.10)
            self._tint = RoundedRectangle(radius=[dp(7)])
        self.bind(pos=self._sync, size=self._sync)

        # 列宽约 77dp、单节课高度约 52dp。实测在这个尺寸下，
        # 「课程名 + 教室 + 时间」三行即使坐标分开，字号 8pt 时
        # 视觉上仍会粘连（行距不足）。因此改为：
        #   课程名（10pt，可换行，占主要空间）
        #   底部一行（8pt）：时间 · 教室，过长自动省略
        #
        # Label 直接挂在卡片上并用绝对坐标，避免 RelativeLayout 叠加偏移。
        self._name = label(lesson.name, size=10, bold=True, color=TH.TEXT,
                           halign="left", valign="top")
        self._name.size_hint = (None, None)
        self.add_widget(self._name)

        self._loc = None
        self._tea = None
        self._time = None
        if not compact:
            # 只有一行放辅助信息，列宽约 64dp（含内边距后），
            # 时间占 5 字符约 25dp，剩下约 39dp 能给教室。
            # 用 7pt 让教室至少能显示两三个字。
            tail = f"{lesson.start:%H:%M}"
            if lesson.location:
                tail += f" {lesson.location}"
            self._time = label(tail, size=7, color=TH.SUB,
                               halign="left", valign="middle",
                               shorten=True, shorten_from="right")
            self._time.size_hint = (None, None)
            self.add_widget(self._time)

        self._sync()

    def _sync(self, *_):
        """按绝对坐标排布背景与文字。"""
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._tint.pos = self.pos
        self._tint.size = self.size
        self._bar.pos = (self.x, self.y)
        self._bar.size = (dp(3), self.height)

        # 左内边距要避开左侧色条（3dp）+ 一点留白
        pad_l, pad_r, pad_t, pad_b = dp(6), dp(3), dp(3), dp(2)
        w = max(1, self.width - pad_l - pad_r)
        h = max(1, self.height - pad_t - pad_b)
        base_x = self.x + pad_l
        base_y = self.y + pad_b

        # 底部一行放「时间 教室」，课程名占其余空间。
        # 全部使用绝对坐标：Label 直接挂在卡片上，不放进
        # RelativeLayout（那会再叠加一次父容器偏移，导致错位）。
        line = dp(14)

        y = 0
        if self._time is not None and self._time.text:
            self._time.text_size = (w, None)
            self._time.size = (w, line)
            self._time.pos = (base_x, base_y + y)
            y += line

        self._name.text_size = (w, None)
        self._name.size = (w, max(dp(20), h - y))
        self._name.pos = (base_x, base_y + y)

    def on_touch_down(self, touch):
        """点击卡片弹出课程详情。

        只在按下并抬起都落在卡片内时才算点击（避免滑动误触）；
        返回 True 吃掉事件，防止穿透到底层容器。
        """
        if not self.collide_point(*touch.pos):
            return False
        touch.grab(self)
        self._pressed = True
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        if getattr(self, "_pressed", False) and self.collide_point(*touch.pos):
            self._pressed = False
            self.show_detail()
            return True
        self._pressed = False
        return False

    def show_detail(self):
        """弹出该课程详情：课名、教师、时间（含教室与节次）。"""
        try:
            from kivy.uix.popup import Popup

            ls = self.lesson
            r, g, b = course_color(ls.name)

            content = BoxLayout(orientation="vertical", padding=dp(12),
                                spacing=dp(6))

            from kivy.graphics import Color as _Color, Rectangle as _Rect
            with content.canvas.before:
                _Color(*TH.PANEL)
                bg = _Rect(pos=content.pos, size=content.size)
            content.bind(pos=lambda w, v: setattr(bg, "pos", v),
                         size=lambda w, v: setattr(bg, "size", v))

            # 顶部色条，与卡片颜色呼应
            bar = Widget(size_hint_y=None, height=dp(4))
            with bar.canvas.before:
                _Color(r, g, b, 1)
                br = RoundedRectangle(radius=[dp(2)])
            bar.bind(pos=lambda w, v: setattr(br, "pos", v),
                     size=lambda w, v: setattr(br, "size", v))
            content.add_widget(bar)

            content.add_widget(label(ls.name, size=17, bold=True,
                                     color=TH.TEXT, halign="left",
                                     size_hint_y=None, height=dp(34)))

            def row(k, v):
                if not v:
                    return
                box = BoxLayout(size_hint_y=None, height=dp(26), spacing=dp(6))
                box.add_widget(label(k, size=12, color=TH.HINT,
                                     halign="left", size_hint_x=0.28))
                vl = label(v, size=12, color=TH.SUB, halign="left",
                           valign="middle")
                box.add_widget(vl)
                content.add_widget(box)

            row("教师", ls.teacher)
            row("时间", f"{ls.start:%H:%M} - {ls.end:%H:%M}")
            row("教室", ls.location)
            row("节次", f"第 {ls.begin}-{ls.begin + max(1, ls.length) - 1} 节")
            row("周次", f"第 {ls.week} 周")

            content.add_widget(Widget(size_hint_y=None, height=dp(4)))

            close_b = FlatButton(text="关闭", bg=TH.CHIP, fg=TH.TEXT,
                                 size_hint_y=None, height=dp(42))
            content.add_widget(close_b)

            popup = Popup(title="", content=content, size_hint=(0.86, None),
                          height=dp(340), auto_dismiss=True,
                          separator_color=TH.LINE)
            close_b.bind(on_release=lambda *a: popup.dismiss())
            popup.open()
        except Exception:
            crashlog.write("显示课程详情失败:\n" + traceback.format_exc())
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._tint.pos = self.pos
        self._tint.size = self.size
        self._bar.pos = (self.x, self.y)
        self._bar.size = (dp(3), self.height)

        # 左内边距要避开左侧色条（3dp）+ 一点留白
        pad_l, pad_r, pad_t, pad_b = dp(6), dp(3), dp(3), dp(2)
        w = max(1, self.width - pad_l - pad_r)
        h = max(1, self.height - pad_t - pad_b)
        base_x = self.x + pad_l
        base_y = self.y + pad_b

        # 自上而下：底部一行放「时间 · 教室」，课程名占其余空间。
        #
        # 全部使用绝对坐标。之前把 Label 放进 RelativeLayout 并设
        # pos=(0,y)，RelativeLayout 会再叠加自身偏移，导致文字画到
        # 别的位置（看起来重叠）。卡片本身就是 Widget，直接按屏幕
        # 坐标摆放最可靠。
        line = dp(14)
        w_name = w

        y = 0
        if self._time is not None and self._time.text:
            self._time.text_size = (w, None)
            self._time.size = (w, line)
            self._time.pos = (base_x, base_y + y)
            y += line

        self._name.text_size = (w_name, None)
        self._name.size = (w_name, max(dp(20), h - y))
        self._name.pos = (base_x, base_y + y)


class RoundedInput(TextInput):
    """圆角背景的输入框。

    TextInput 的 background_color 只能画直角矩形。这里把自身背景设为
    透明，再用 canvas.before 画一个圆角矩形垫底。

    ⚠️ 绘制顺序很关键：TextInput 会把 hint_text 的文字也画在
    canvas.before 里，若把圆角矩形追加在后面，会正好盖住提示文字
    （实测整个输入框变成空白）。因此必须 insert 到 canvas.before
    的**最前面**。
    """

    def __init__(self, bg=None, border=None, radius=dp(12), **kw):
        kw.setdefault("background_normal", "")
        kw.setdefault("background_color", (0, 0, 0, 0))
        kw.setdefault("background_active", "")
        kw.setdefault("background_disabled_normal", "")
        super().__init__(**kw)
        if bg is None:
            bg = TH.CARD
        self._bgc = bg
        self._radius = radius
        self._border = border or TH.LINE

        from kivy.graphics import InstructionGroup
        self._bg_group = InstructionGroup()
        self._bg_group.add(Color(*self._border))
        self._outline = RoundedRectangle(radius=[radius])
        self._bg_group.add(self._outline)
        self._bg_group.add(Color(*bg))
        self._round = RoundedRectangle(radius=[radius])
        self._bg_group.add(self._round)
        self.canvas.before.insert(0, self._bg_group)

        self.bind(pos=self._sync_bg, size=self._sync_bg)
        self._sync_bg()

    def _sync_bg(self, *_):
        ow = dp(1)
        self._outline.pos = self.pos
        self._outline.size = self.size
        self._round.pos = (self.x + ow, self.y + ow)
        self._round.size = (max(0, self.width - ow * 2),
                            max(0, self.height - ow * 2))


class FlatButton(Button):
    """圆角填充按钮。"""

    def __init__(self, text="", bg=None, fg=(1, 1, 1, 1), radius=dp(10), **kw):
        super().__init__(text=text, **kw)
        if bg is None:
            bg = TH.ACCENT      # 延迟到构造时取，才能跟随主题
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
        # 全面屏：左右各留 24dp，上下避开状态栏/导航栏
        ins_top, ins_bottom = read_system_insets()
        root = BoxLayout(orientation="vertical",
                         padding=(dp(24), ins_bottom + dp(12),
                                  dp(24), ins_top + dp(8)),
                         spacing=dp(12))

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

        root.add_widget(label("登录后课表保存在本机", size=12, color=TH.SUB,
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

        self.phone = RoundedInput(
            hint_text="手机号", multiline=False, input_type="number",
            size_hint_y=None, height=dp(48), font_size=dp(15),
            foreground_color=TH.TEXT, cursor_color=TH.ACCENT,
            hint_text_color=TH.HINT,
            padding=[dp(14), dp(14), dp(12), dp(12)])
        root.add_widget(self.phone)

        self.pwd = RoundedInput(
            hint_text="密码", multiline=False, password=True,
            size_hint_y=None, height=dp(48), font_size=dp(15),
            foreground_color=TH.TEXT, cursor_color=TH.ACCENT,
            hint_text_color=TH.HINT,
            padding=[dp(14), dp(14), dp(12), dp(12)])
        root.add_widget(self.pwd)

        self.btn = FlatButton(text="登 录", size_hint_y=None, height=dp(48))
        self.btn.bind(on_release=lambda *a: self.do_login())
        root.add_widget(self.btn)

        self.tip = label("", size=12, color=(0.85, 0.25, 0.25, 1),
                         halign="center", size_hint_y=None, height=dp(24))
        root.add_widget(self.tip)

        hint = ""
        try:
            prev = crashlog.read_previous()
            if prev and "未捕获异常" in prev:
                tail = [ln for ln in prev.strip().splitlines() if ln.strip()][-1]
                hint = f"上次崩溃: {tail[:70]}"
            else:
                hint = f"日志: {crashlog.log_path()}"
        except Exception:
            pass
        h = label(hint, size=8, color=TH.HINT, halign="center",
                  size_hint_y=None, height=dp(30))
        root.add_widget(h)
        root.add_widget(Widget())

        self.add_widget(root)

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
            Color(*TH.LINE)
            for i in range(1, n_sec):
                y = self.y + h - (h / n_sec) * i
                Line(points=[self.x + dp(16), y, self.right, y], width=dp(0.6))


class WeekScreen(Widget):
    """一整周课表：节次轴固定在左，7 天平分剩余宽度。

    布局说明（与旧版差异）：
      - 旧版用 ScrollView 横向滚动 7 列（每列固定 100dp，手机放不下）。
      - 现在**去掉横向滚动**：7 天按可用宽度平分，全周一眼看全。
        节次轴不再参与滚动，永远贴在左侧。
      - 没有 ScrollView 后，之前那些「钉住 scroll_x 防止漂移」的逻辑
        一并删除——没有滚动就没有漂移。
    """

    # 节次轴宽度（含左右留白）
    AXIS_W = dp(14)
    # 列间与行间的缝
    GAP = dp(2)
    # 表头高度
    HEAD_H = dp(24)
    # 单节行高
    ROW_H = dp(52)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.offset = 0
        self._cards = []
        # 内容容器：不用 ScrollView，直接铺满本控件
        self.host = FloatLayout(size_hint=(None, None),
                                size=(dp(400), dp(600)))
        self.add_widget(self.host)
        self.bind(pos=self._layout, size=self._layout)

    def _layout(self, *_):
        self.host.pos = self.pos
        self.host.size = self.size
        # 列宽由可用宽度算出，尺寸变化（首次布局、旋转屏幕）需重排
        if getattr(self, "model", None) is not None:
            self.render()

    def on_touch_down(self, touch):
        return super().on_touch_down(touch)

    def build_layout(self, model):
        self.model = model
        self.render()

    def _metrics(self):
        """按当前宽度计算列宽等几何参数，保证 7 列正好铺满。"""
        m = getattr(self, "model", None)
        n_sec = max(1, len(m.section_times)) if m else 12
        avail = max(dp(240), self.width if self.width > 10 else dp(360))
        col_w = (avail - self.AXIS_W - self.GAP * 7) / 7.0
        col_w = max(dp(30), col_w)
        grid_h = self.ROW_H * n_sec
        return n_sec, col_w, grid_h

    def render(self):
        m = getattr(self, "model", None)
        if not m:
            return

        n_sec, col_w, grid_h = self._metrics()
        axis_w = self.AXIS_W
        gap = self.GAP
        row_h = self.ROW_H
        head_h = self.HEAD_H
        total_w = axis_w + (col_w + gap) * 7
        total_h = head_h + grid_h
        grid_origin_y = head_h       # 网格区域从表头下方开始

        today = date.today()
        monday = m.week_monday(self.offset)

        self.host.size = (total_w, total_h)
        self.host.clear_widgets()
        self._cards = []

        # ---- 星期表头（不随任何滚动，直接铺在顶部）
        for i in range(7):
            day = monday + timedelta(days=i)
            is_today = (day == today)
            x = axis_w + (col_w + gap) * i
            hl = label(WEEKDAYS[i], size=11,
                       bold=is_today,
                       color=TH.ACCENT if is_today else TH.HINT,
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
            Color(*TH.LINE)
            RoundedRectangle(pos=(0, grid_h - dp(1)),
                             size=(total_w, dp(1)))
        self.host.add_widget(sep)

        # ---- 节次轴（固定在左侧，不参与横向排布）
        for i in range(n_sec):
            lbl = label(str(i + 1), size=9, color=TH.HINT, halign="right")
            lbl.size_hint = (None, None)
            lbl.size = (axis_w - dp(2), row_h)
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
                card = LessonCard(ls, compact=(ls.length <= 1))
                card.size_hint = (None, None)
                card.size = (col_w, h)
                card.pos = (x, top - h)
                self.host.add_widget(card)
                self._cards.append(card)

    def shift(self, d):
        self.offset += d
        self.render()


class MainScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self._built = False

    def build_ui(self):
        self.clear_widgets()
        # 全面屏安全区：内容避开状态栏/刘海与底部手势条。
        # 背景仍由 Window.clearcolor 铺满整屏，只有控件不贴边。
        ins_top, ins_bottom = read_system_insets()
        pad_bottom = ins_bottom + dp(4) if ins_bottom > 0 else 0
        root = BoxLayout(orientation="vertical",
                         padding=(0, pad_bottom, 0, ins_top))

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

        # 更多操作入口：刷新 / 清除本地缓存 收进二级菜单，
        # 避免顶栏按钮越加越多。
        self.sync_btn = FlatButton(text="···", bg=TH.CHIP, fg=TH.ACCENT,
                                   size_hint=(None, None),
                                   size=(dp(60), dp(32)), font_size=dp(16))
        self.sync_btn.pos_hint = {"right": 0.96, "center_y": 0.5}
        self.sync_btn.bind(on_release=lambda a: self.open_menu())
        top.add_widget(self.sync_btn)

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
        self.next_lbl = label("", size=12, color=TH.TEXT, halign="center",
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
        prev_btn = FlatButton(text="<", bg=TH.CHIP, fg=TH.TEXT,
                              size_hint_x=None, width=dp(44))
        prev_btn.font_size = dp(18)
        prev_btn.bind(on_release=lambda *a: self._shift(-1))
        nav.add_widget(prev_btn)
        self.title = label("", size=13, bold=True, halign="center")
        nav.add_widget(self.title)
        next_btn = FlatButton(text=">", bg=TH.CHIP, fg=TH.TEXT,
                              size_hint_x=None, width=dp(44))
        next_btn.font_size = dp(18)
        next_btn.bind(on_release=lambda *a: self._shift(1))
        nav.add_widget(next_btn)
        root.add_widget(nav)

        # 星期表头与网格都在 WeekScreen 内部，由同一个 host 承载，
        # 7 列按可用宽度平分，不再横向滚动。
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

    def open_menu(self):
        """顶部「···」的二级菜单：刷新 / 外观 / 日志 / 清除缓存。"""
        try:
            from kivy.uix.popup import Popup

            content = BoxLayout(orientation="vertical", padding=dp(10),
                                spacing=dp(8))

            # 弹窗默认深色底，这里铺主题面板色，保证按钮与文字可读
            from kivy.graphics import Color as _Color, Rectangle as _Rect
            with content.canvas.before:
                _Color(*TH.PANEL)
                bg = _Rect(pos=content.pos, size=content.size)
            content.bind(pos=lambda w, v: setattr(bg, "pos", v),
                         size=lambda w, v: setattr(bg, "size", v))

            content.add_widget(label("更多操作", size=14, bold=True,
                                     color=TH.TEXT, halign="center",
                                     size_hint_y=None, height=dp(30)))

            refresh_b = FlatButton(text="刷新课表", size_hint_y=None,
                                   height=dp(44))
            theme_b = FlatButton(text="外观 · " + self._appearance_label(),
                                 bg=TH.CHIP, fg=TH.TEXT,
                                 size_hint_y=None, height=dp(44))
            log_b = FlatButton(text="导出日志",
                               bg=TH.CHIP, fg=TH.ACCENT,
                               size_hint_y=None, height=dp(44))
            clear_b = FlatButton(text="清除本地缓存",
                                 bg=TH.CHIP, fg=(0.85, 0.28, 0.30, 1),
                                 size_hint_y=None, height=dp(44))
            cancel_b = FlatButton(text="取消", bg=TH.CHIP,
                                  fg=TH.SUB, size_hint_y=None, height=dp(40))
            content.add_widget(refresh_b)
            content.add_widget(theme_b)
            content.add_widget(log_b)
            content.add_widget(clear_b)
            content.add_widget(cancel_b)

            popup = Popup(title="", content=content, size_hint=(0.86, None),
                          height=dp(330), auto_dismiss=True,
                          separator_color=TH.LINE)

            def _refresh(*_):
                popup.dismiss()
                self.do_sync()

            def _clear(*_):
                popup.dismiss()
                self.confirm_clear_cache()

            def _log(*_):
                popup.dismiss()
                self.share_log()

            def _theme(*_):
                popup.dismiss()
                self.open_appearance_menu()

            refresh_b.bind(on_release=_refresh)
            theme_b.bind(on_release=_theme)
            log_b.bind(on_release=_log)
            clear_b.bind(on_release=_clear)
            cancel_b.bind(on_release=lambda *a: popup.dismiss())
            popup.open()
        except Exception:
            crashlog.write("打开菜单失败:\n" + traceback.format_exc())
            # 退化：直接刷新，保证核心功能可用
            self.do_sync()

    def _appearance_label(self) -> str:
        """当前外观的中文描述。"""
        try:
            mode = App.get_running_app().settings.appearance
        except Exception:
            mode = "system"
        return {"system": "跟随系统", "light": "白天", "dark": "黑夜"}.get(
            mode, "跟随系统")

    def open_appearance_menu(self):
        """外观选择：跟随系统 / 白天 / 黑夜。"""
        try:
            from kivy.uix.popup import Popup

            app = App.get_running_app()
            cur = app.settings.appearance

            content = BoxLayout(orientation="vertical", padding=dp(10),
                                spacing=dp(8))
            from kivy.graphics import Color as _Color, Rectangle as _Rect
            with content.canvas.before:
                _Color(*TH.PANEL)
                bg = _Rect(pos=content.pos, size=content.size)
            content.bind(pos=lambda w, v: setattr(bg, "pos", v),
                         size=lambda w, v: setattr(bg, "size", v))

            content.add_widget(label("外观", size=14, bold=True,
                                     color=TH.TEXT, halign="center",
                                     size_hint_y=None, height=dp(30)))

            popup = Popup(title="", content=content, size_hint=(0.86, None),
                          height=dp(310), auto_dismiss=True,
                          separator_color=TH.LINE)

            def make_pick(value, text):
                is_cur = (value == cur)
                b = FlatButton(
                    text=("✓ " if is_cur else "   ") + text,
                    bg=TH.CHIP if not is_cur else TH.ACCENT,
                    fg=TH.ACCENT if not is_cur else (1, 1, 1, 1),
                    size_hint_y=None, height=dp(44))

                def _pick(*_):
                    popup.dismiss()
                    try:
                        app.apply_appearance(value)
                    except Exception:
                        crashlog.write("应用外观失败:\n" + traceback.format_exc())
                b.bind(on_release=_pick)
                return b

            content.add_widget(make_pick("system", "跟随系统"))
            content.add_widget(make_pick("light", "白天"))
            content.add_widget(make_pick("dark", "黑夜"))

            cancel_b = FlatButton(text="取消", bg=TH.CHIP, fg=TH.SUB,
                                  size_hint_y=None, height=dp(40))
            cancel_b.bind(on_release=lambda *a: popup.dismiss())
            content.add_widget(cancel_b)
            popup.open()
        except Exception:
            crashlog.write("打开外观菜单失败:\n" + traceback.format_exc())

    def share_log(self):
        """把运行日志用系统分享面板发出去。

        实现取舍：
          - 不走「生成 .txt + ACTION_SEND 附件」，因为那需要
            FileProvider（<provider> + file_paths.xml），而
            buildozer/python-for-android 对自定义 ContentProvider
            支持很弱，容易在打包阶段失败。
          - 改用 EXTRA_TEXT 直接分享文本：无需任何权限、
            无需额外配置，用户可在微信/QQ/邮件里直接粘贴发送。
          - 文本较长时可能被目标 App 截断，因此同时在应用私有目录
            留一份完整备份，并在分享文本里注明版本与时间。
        """
        try:
            import datetime as _dt
            src = crashlog.log_path()
            text = ""
            if os.path.exists(src):
                with open(src, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            if not text.strip():
                text = "（暂无日志）"

            stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            header = (f"学习通课表 运行日志\n"
                      f"导出时间: {stamp}\n"
                      f"版本: {APP_VERSION}\n"
                      f"{'-' * 30}\n")
            body = header + text

            # 桌面调试：没有系统分享面板，写到数据目录并提示路径
            if not _is_android_runtime():
                from schedule_data import app_data_dir
                fn = _dt.datetime.now().strftime("log_%Y%m%d_%H%M%S.txt")
                out = os.path.join(app_data_dir(), fn)
                with open(out, "w", encoding="utf-8") as f:
                    f.write(body)
                crashlog.write(f"日志已导出: {out}")
                self.toast(f"已导出到 {fn}")
                return

            from jnius import autoclass, cast
            from android import mActivity

            # 控制单次分享长度，避免目标 App 截断或卡顿
            limit = 8000
            shared = body
            if len(shared) > limit:
                shared = (shared[:limit]
                          + f"\n\n...（已截断，完整日志共 {len(text)} 字符）")

            # 同时存一份完整副本，便于以后取
            try:
                from schedule_data import app_data_dir
                fn = _dt.datetime.now().strftime("log_%Y%m%d_%H%M%S.txt")
                with open(os.path.join(app_data_dir(), fn), "w",
                          encoding="utf-8") as f:
                    f.write(body)
            except Exception:
                pass

            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity or mActivity
            Intent = autoclass("android.content.Intent")
            String = autoclass("java.lang.String")

            intent = Intent(Intent.ACTION_SEND)
            intent.setType(str("text/plain"))
            intent.putExtra(Intent.EXTRA_SUBJECT,
                            cast("java.lang.CharSequence", String("课表日志")))
            intent.putExtra(Intent.EXTRA_TEXT,
                            cast("java.lang.CharSequence", String(shared)))
            chooser = Intent.createChooser(
                intent, cast("java.lang.CharSequence", String("分享日志")))
            activity.startActivity(chooser)
            crashlog.write("日志已通过系统分享发出")
        except Exception:
            crashlog.write("分享日志失败:\n" + traceback.format_exc())
            self.toast("分享失败，详情见日志")

    def confirm_clear_cache(self):
        """清除本地缓存前二次确认。"""
        try:
            from kivy.uix.popup import Popup

            content = BoxLayout(orientation="vertical", padding=dp(10),
                                spacing=dp(6))

            from kivy.graphics import Color as _Color, Rectangle as _Rect
            with content.canvas.before:
                _Color(*TH.PANEL)
                bg = _Rect(pos=content.pos, size=content.size)
            content.bind(pos=lambda w, v: setattr(bg, "pos", v),
                         size=lambda w, v: setattr(bg, "size", v))

            content.add_widget(label("清除本地缓存？", size=15, bold=True,
                                     color=TH.TEXT, halign="center",
                                     size_hint_y=None, height=dp(30)))
            content.add_widget(label(
                "将删除本机保存的课表与登录状态。\n"
                "再次打开时需要重新登录。",
                size=11, color=TH.SUB, halign="center", valign="top",
                size_hint_y=None, height=dp(44)))

            btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            cancel_b = FlatButton(text="取消", bg=TH.CHIP,
                                  fg=TH.TEXT)
            ok_b = FlatButton(text="确定清除", bg=(0.91, 0.34, 0.35, 1))
            btns.add_widget(cancel_b)
            btns.add_widget(ok_b)
            content.add_widget(btns)

            popup = Popup(title="", content=content, size_hint=(0.86, None),
                          height=dp(190), auto_dismiss=False,
                          separator_color=(0.9, 0.9, 0.92, 1))
            cancel_b.bind(on_release=lambda *a: popup.dismiss())
            ok_b.bind(on_release=lambda *a: (popup.dismiss(),
                                             self.do_clear_cache()))
            popup.open()
        except Exception:
            crashlog.write("清除缓存确认框失败:\n" + traceback.format_exc())

    def do_clear_cache(self):
        """删除本地课表缓存与登录状态，回到登录页。"""
        try:
            from schedule_data import (_cache_file, _session_file,
                                       app_data_dir)
            removed = []
            for p in (_cache_file(), _session_file(),
                      os.path.join(app_data_dir(), "session_cookies.json")):
                if os.path.exists(p):
                    os.remove(p)
                    removed.append(os.path.basename(p))
            crashlog.write(f"已清除本地缓存: {removed}")
            App.get_running_app().reset_to_login()
        except Exception:
            crashlog.write("清除缓存失败:\n" + traceback.format_exc())

    def do_sync(self):
        self.sync_btn.disabled = True
        App.get_running_app().refresh_async(self._synced)

    def _synced(self, ok, msg):
        self.sync_btn.disabled = False
        if ok:
            self._refresh_view()
        self.toast("已更新" if ok else f"同步失败: {msg}")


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
        self.settings = Settings()
        self._system_dark = None        # 系统当前是否深色（None=未知）
        self._theme_listener = None     # Android 配置变化监听器引用

    # ---- 外观 ----

    def read_system_dark(self) -> bool | None:
        """读取系统当前是否为深色模式。

        Kivy 本身没有主题 API，桌面端也拿不到，因此：
          - Android：读 Configuration.uiMode 的 UI_MODE_NIGHT_* 位
          - 其它平台：返回 None，由调用方决定兜底策略
        """
        try:
            from kivy.utils import platform
            if platform != "android":
                return None
        except Exception:
            return None
        try:
            from jnius import autoclass, cast
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            if activity is None:
                return None
            Configuration = autoclass("android.content.res.Configuration")
            context = cast("android.content.Context", activity)
            config = context.getResources().getConfiguration()
            mask = config.uiMode & Configuration.UI_MODE_NIGHT_MASK
            return mask == Configuration.UI_MODE_NIGHT_YES
        except Exception:
            crashlog.write("读取系统深色模式失败:\n" + traceback.format_exc())
            return None

    def _start_system_theme_watch(self):
        """监听系统深色模式切换，在「跟随系统」时自动换肤。

        Android 的深色模式变化会触发 Configuration 变更。
        这里用 ComponentCallbacks.onConfigurationChanged 捕获，
        注册到 Application 上（比注册到 Activity 更稳定，
        Activity 重建后监听不会丢）。
        """
        try:
            from kivy.utils import platform
            if platform != "android":
                return
            from jnius import autoclass, PythonJavaClass, java_method

            app_self = self

            class _ThemeWatcher(PythonJavaClass):
                __javainterfaces__ = ["android/content/ComponentCallbacks"]
                __javacontext__ = "app"

                @java_method("(Landroid/content/res/Configuration;)V")
                def onConfigurationChanged(self, new_config):
                    try:
                        Configuration = autoclass(
                            "android.content.res.Configuration")
                        mask = (new_config.uiMode
                                & Configuration.UI_MODE_NIGHT_MASK)
                        dark = (mask == Configuration.UI_MODE_NIGHT_YES)
                        if app_self._system_dark == dark:
                            return
                        app_self._system_dark = dark
                        crashlog.write(f"系统外观变化: dark={dark}")
                        # 仅当用户选择「跟随系统」时才重建界面
                        if app_self.settings.appearance == "system":
                            Clock.schedule_once(
                                lambda dt: app_self.apply_appearance(None),
                                0)
                    except Exception:
                        crashlog.write(
                            "处理系统外观变化失败:\n" + traceback.format_exc())

                @java_method("()V")
                def onLowMemory(self):
                    pass

            watcher = _ThemeWatcher()
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            if activity is None:
                return
            context = activity.getApplicationContext()
            context.registerComponentCallbacks(watcher)
            self._theme_listener = watcher      # 保持引用，避免被回收
            crashlog.write("已注册系统外观监听")
        except Exception:
            crashlog.write("注册系统外观监听失败:\n" + traceback.format_exc())

    def resolve_theme(self) -> str:
        """把 appearance 设置解析成实际生效的 "light" / "dark"。"""
        mode = self.settings.appearance
        if mode == "light":
            return "light"
        if mode == "dark":
            return "dark"

        # 跟随系统：真实读取 Android 的夜间模式位
        if self._system_dark is None:
            self._system_dark = self.read_system_dark()

        if self._system_dark is not None:
            return "dark" if self._system_dark else "light"

        # 非 Android（桌面调试）拿不到系统设置，按时间粗略判断，
        # 便于在电脑上预览两种配色。
        try:
            import datetime as _dt
            h = _dt.datetime.now().hour
            return "dark" if (h >= 19 or h < 7) else "light"
        except Exception:
            return "light"

    def apply_appearance(self, mode: str | None = None, rebuild: bool = True):
        """切换外观并重建界面。

        颜色是在构建控件时读取的，所以切换主题必须重建界面，
        否则已经画好的卡片、文字仍是旧配色。
        """
        try:
            if mode is not None:
                self.settings.appearance = mode
            resolved = self.resolve_theme()
            TH.mode = resolved
            Window.clearcolor = TH.BG
            crashlog.write(f"外观: 设置={self.settings.appearance} 生效={resolved}")
            if rebuild:
                self._rebuild_current_screen()
        except Exception:
            crashlog.write("切换外观失败:\n" + traceback.format_exc())

    def _rebuild_current_screen(self):
        """重建当前页面，使新配色生效，同时保留登录态与课表数据。"""
        try:
            if self.sm is None:
                return
            current = self.sm.current
            if current == "main" and self.model is not None:
                self._main = None
                self.goto_main()
            elif current == "login":
                self._login = None
                self.goto_login()
            else:
                self.goto_login()
        except Exception:
            crashlog.write("重建界面失败:\n" + traceback.format_exc())

    def build(self):
        # 先应用一次外观，保证首帧配色正确
        try:
            self.settings = Settings.load()
            TH.mode = self.resolve_theme()
        except Exception:
            TH.mode = "light"
        Window.clearcolor = TH.BG
        self.sm = ScreenManager()
        return self.sm

    def on_start(self):
        try:
            # 全面屏：先启用 edge-to-edge 并读一次安全区，
            # 再构建界面，保证首帧内边距就正确
            enable_edge_to_edge()
            read_system_insets()
            # 先注册系统外观监听，保证「跟随系统」能实时响应切换
            self._start_system_theme_watch()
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

    def reset_to_login(self):
        """清除缓存后回到登录页：丢弃内存状态与旧 client。"""
        self.model = None
        self._client = None
        self._main = None
        if self._login is not None:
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
            # 连旧缓存都没有：保持空状态，但**绝不写盘**。
            # 以前这里没有 return，会继续走到 save_cache()，
            # 把「空课表」落盘，导致下次启动连旧数据都读不到。
            crashlog.write("无可用旧缓存，保持当前空状态（不写入缓存）")
            return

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
