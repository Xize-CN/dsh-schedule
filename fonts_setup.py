# -*- coding: utf-8 -*-
"""中文字体注册。

Kivy 默认字体（Roboto/DejaVu）不含中文字形，直接显示中文会出现方块。
这里把内置的 Noto Sans SC 注册为默认字体。

字体授权
--------
本项目内置的字体为 **Noto Sans SC**（Google/Adobe 出品，基于 Source Han Sans），
遵循 **SIL Open Font License 1.1**，可自由使用、修改、随软件分发，
包括商业用途。许可全文见同目录 `fonts/OFL.txt`（若随包分发，请一并保留）。

Android 打包注意
----------------
字体文件必须随 APK 一起打包。buildozer.spec 中应包含：
    source.include_exts = py,ttf,ttc,otf
    source.include_patterns = fonts/*.ttf

若想减小包体，可用 pyftsubset 裁剪常用汉字，能把 10MB 压到 2-3MB：
    pip install fonttools brotli
    pyftsubset NotoSansSC-Regular.ttf --text-file=常用字.txt --output-file=sub.ttf
"""

from __future__ import annotations

import os

from kivy.core.text import LabelBase

_registered = False
_used_regular: str | None = None

# 候选：优先 Noto Sans SC，其次其它开源字体
_REGULAR_CANDIDATES = [
    "NotoSansSC-Regular.ttf",
    "NotoSansSC-Regular.otf",
    "NotoSansCJK.ttf",
    "SourceHanSansSC-Regular.otf",
    "wqy-microhei.ttc",
]
_BOLD_CANDIDATES = [
    "NotoSansSC-Bold.ttf",
    "NotoSansSC-Bold.otf",
    "NotoSansCJK-Bold.ttf",
    "SourceHanSansSC-Bold.otf",
]


def register_cjk_font() -> str | None:
    """注册中文字体为 Kivy 默认字体（name="Roboto"，即全局默认）。

    同时注册粗体，使 bold=True 的 Label 也能正确显示中文，
    否则粗体会回退到无中文的 Roboto-Bold 而显示方块。

    返回实际使用的常规字体路径；找不到则返回 None。
    """
    global _registered, _used_regular
    if _registered:
        return _used_regular

    regular = _find(_REGULAR_CANDIDATES)
    if not regular:
        return None

    bold = _find(_BOLD_CANDIDATES)

    try:
        if bold:
            LabelBase.register(
                name="Roboto",
                fn_regular=regular,
                fn_bold=bold,
            )
        else:
            # 没有独立粗体文件时，用同一个文件顶替，避免回退到 DejaVu 显示方块
            LabelBase.register(name="Roboto", fn_regular=regular, fn_bold=regular)
        _registered = True
        _used_regular = regular
        return regular
    except Exception:
        return None


def _search_roots() -> list[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [
        os.path.join(here, "fonts"),
        os.path.join(here, "data", "fonts"),
    ]
    # Android 打包后资源可能在私有目录下
    priv = os.environ.get("ANDROID_PRIVATE")
    if priv:
        roots += [os.path.join(priv, "fonts"), priv]
    # 桌面开发时的常见回退
    roots += [
        r"C:\Windows\Fonts",
        os.path.expanduser("~/.fonts"),
        "/usr/share/fonts/truetype/noto",
    ]
    return roots


def _find(names: list[str]) -> str | None:
    for root in _search_roots():
        if not root or not os.path.isdir(root):
            continue
        for name in names:
            p = os.path.join(root, name)
            if os.path.isfile(p) and os.path.getsize(p) > 0:
                return p
    return None
