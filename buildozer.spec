[app]
# ---------------------------- 基本信息
title = 学习通课表
package.name = xuexitongapp
package.domain = org.example

# 入口目录（相对本文件）
source.dir = .

# ---------------------------- 打包内容
# 字体必须包含，否则中文显示为方块
source.include_exts = py,ttf,otf,png,jpg,json,txt

# 显式包含字体与许可
source.include_patterns = fonts/*.ttf,fonts/*.otf,fonts/OFL.txt

# 排除开发期文件，减小包体
source.exclude_dirs = __pycache__, .git, tests, _fonttmp, .venv, bin, .buildozer
source.exclude_patterns = *.pyc, shot*.png, _shot.py, _fonttmp

version = 1.0.0

# ---------------------------- 依赖
#
# 重要：python-for-android **不会自动解析并打包纯 Python 依赖**，
# 每个包都必须显式列出，否则运行时 ImportError。
#
# 曾经的闪退原因：只写了 kivymd，导致 kivymd 的依赖
# materialyoucolor / materialshapes / asynckivy 全部缺失，
# 而 kivymd/theming.py 在模块顶层 import materialyoucolor，
# 于是 App 在导入阶段就崩溃（连 crashlog 都来不及运行）。
# 实测设备上 site-packages 里确实没有这三个包。
#
# KivyMD 2.0 的完整依赖：
#   kivy>=2.3.0       -> 有 recipe
#   pillow            -> 有 recipe
#   materialyoucolor  -> 含 C 扩展，p4a 会用 sdist 编译
#   materialshapes    -> 纯 Python
#   asynckivy>=0.6,<0.7 -> 纯 Python
requirements = python3,kivy==2.3.1,kivymd==2.0.0,materialyoucolor,materialshapes,asynckivy,plyer,requests,pycryptodome

# ---------------------------- Android
android.archs = arm64-v8a

# API 级别与 build-tools 必须配套。
# 日志显示 buildozer 会自行选择最新的 build-tools（37.0.0），
# 与 api=33 不匹配容易在打包阶段报错，这里显式钉住 33.0.2。
android.api = 33
android.minapi = 21
android.ndk_api = 21
android.build_tools_version = 33.0.2

# 关键：buildozer **不读取** ANDROID_HOME / ANDROIDSDK 环境变量，
# 它只看 android.sdk_path 这一项（见 buildozer/targets/android.py 的
# android_sdk_dir 属性）。不设置时默认用
# ~/.buildozer/android/platform/android-sdk。
#
# GitHub Actions 的 ubuntu-22.04 runner 预装了完整 Android SDK，
# 指向它可省去约 1GB 重复下载，并避免自建空目录导致
# "build-tools folder not found" / "Aidl not found"。
# 该值由 workflow 在构建前用 sed 写入（本地构建时保持注释状态）。
# android.sdk_path = /usr/local/lib/android/sdk

# 联网（登录学习通）+ 网络状态检测
android.permissions = INTERNET, ACCESS_NETWORK_STATE

orientation = portrait

# 应用图标（如需，放 512x512 png 后取消注释）
# icon.filename = %(source.dir)s/icon.png

[buildozer]
log_level = 2
warn_on_root = 1

# ---------------------------- 备注
# 构建：buildozer -v android debug
# 首次构建下载 SDK/NDK 约 10GB，耗时 30-60 分钟。
#
# 关于 xuexitong_mcp：
#   已内置在本目录，不需从 PyPI 下载。只保留了 client.py（网络与解析），
#   已移除 server.py（依赖 mcp）、widget.py（依赖 PySide6）、cli.py。
