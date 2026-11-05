# 接手说明

> 给**下一个接手这个项目的人（或 AI）**看的。
> 读完应知道：这东西干什么、代码怎么组织、哪些地方有坑、现在有什么问题没解决、下一步做什么。
>
> 最后更新：2026-11-06　当前提交：`7af5960`

---

## 0. 三十秒了解

一个**安卓课表 App**。用户输入学习通账号密码，App 直接连学习通官方接口拉课表，周视图展示。

- 用途：作者自用 + 小范围给同学测试
- 不做：服务端中转、数据收集、作业/考试功能
- 技术栈：**纯 Kivy**（不是 KivyMD，原因见 §5）+ Python
- 构建：**GitHub Actions 云端打包**（本机无 Android 工具链）

```
用户手机 ──HTTPS──> kb.chaoxing.com（学习通官方）
     │
     └─ 课表存手机本地，无网也能看
```

---

## 1. 五分钟跑起来

### 1.1 电脑上跑（改代码用这个）

```powershell
$py = 'C:\Users\Xi\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\python.exe'

& $py -m pip install --user kivy==2.3.1 requests pycryptodome pyyaml fonttools   # 首次

cd D:\dsh-work\app
& $py main.py
```

首次运行停在**登录页**，输入学习通账号密码。

### 1.2 打包成 APK

**不要本地打包** —— 本机 WSL 未装、下载仅 326 KB/s，装齐 Android SDK+NDK 需 8-10 小时。

推到 GitHub 由 Actions 打包（15-20 分钟）：

```
https://github.com/Xize-CN/dsh-schedule/actions
```

- 推送 `main` 自动触发，也可手动点 **Run workflow**
- 产物在运行页底部 **Artifacts → xuexitong-app-apk**

### 1.3 装手机 / 看日志

```powershell
$adb = 'D:\dsh-work\platform-tools\adb.exe'
$env:TMP = 'D:\dsh-work\adb-tmp'; $env:TEMP = 'D:\dsh-work\adb-tmp'   # 必须设，否则 daemon 起不来

adb devices                                            # 确认设备
adb install -r <apk路径>                                # 小米手机需先开「开发者选项 → USB 安装」
adb shell run-as cn.xize.schedule cat files/crash.log   # 看日志（最关键）
```

**测试机是 Redmi（HyperOS），logcat 输出极不完整。用 `run-as` 读私有目录，别指望 logcat。**

---

## 2. 代码结构

```
app/
├── main.py            界面，约 950 行。Kivy 原生组件 + Canvas 自绘
├── schedule_data.py   数据层，约 450 行。不依赖 Kivy，可单独测
├── crashlog.py        崩溃日志 + 全局异常钩子
├── fonts_setup.py     中文字体注册
├── fonts/             Noto Sans SC（GB2312 子集，2.32MB × 2）
├── xuexitong_mcp/     学习通客户端
├── buildozer.spec     打包配置
└── .github/workflows/build-apk.yml   构建流程
```

### main.py 的类

| 类 | 作用 |
|---|---|
| `RoundedBox` | 圆角背景容器（Widget 不布局子控件，这里手动铺满） |
| `LessonCard` | 课程卡片：白底 + 左色条 + 课名/教师/教室/时间 |
| `FlatButton` | 圆角填充按钮 |
| `LoginScreen` | 登录页 |
| `WeekScreen` | 周视图：表头 + 7 列 × N 节，横向滚动 |
| `MainScreen` | 主界面：标题栏 + 下一节课条 + 周切换 + 课表 |
| `ScheduleApp` | 入口，管 Screen 切换与后台线程 |

### schedule_data.py

| 类/函数 | 作用 |
|---|---|
| `app_data_dir()` | 数据目录（Android: `ANDROID_PRIVATE`；桌面: `%LOCALAPPDATA%\xuexitong-app`） |
| `Session` | 会话（cookie），`load/save/clear` |
| `Lesson` | 一节课（日期+起止+课名+教室+教师+节次+周次） |
| `ScheduleModel` | 课表模型，`from_raw()` / `prune_past()` / `save_cache()` |
| `_parse_section_times_aligned()` | **节次解析，有坑，见 §5.2** |
| `make_client()` | 构造客户端，config_dir 指向可写目录 |

### xuexitong_mcp/（只保留客户端层）

| 文件 | 说明 |
|---|---|
| `client.py` | 核心：登录、AES 加密、调接口、解析。**命脉** |
| `weekgrid.py` | **未被使用**，可删 |
| `__init__.py` | 版本号 |

原 `server.py`（MCP Server）、`widget.py`（PySide6）、`cli.py` 已移除。

---

## 3. 一次刷新的数据流

```
用户点「刷新」
  └─> ScheduleApp.refresh_async()（后台线程）
        ├─ make_client() ──> ensure_login()
        └─ fetch_schedule_full()
              ├─ fetch_schedule()              拿 curriculum
              └─ for w in 1..maxWeek:          逐周拉，拉满不提前停
                    └─ 按 (lessonId,day,节次,教室,老师,课名) 聚合
  └─> ScheduleModel.from_raw()   ← _parse_section_times_aligned 在此
  └─> prune_past()               删上周一之前的课（保留本周+上周）
  └─> save_cache()               写 schedule_cache.json
  └─> 主线程 WeekScreen.render()  重绘
```

本地文件（都在 `app_data_dir()` 下）：`schedule_cache.json`、`session.json`、
`session_cookies.json`、`crash.log`。

---

## 4. 界面要点（改 UI 必读）

界面全是 Kivy 原生组件 + `canvas` 自绘，没用任何 UI 库。

### 4.1 Widget 不布局子控件

`RoundedBox` 继承 `Widget`，不会给子控件分配尺寸。子控件 `size_hint` 默认 `(1,1)`
但没人给实际尺寸 → 文字按原始宽度绘制、跑出屏幕。
解决：`RoundedBox.add_widget()` 里把 `size_hint==(1,1)` 的子控件设成与容器同尺寸。

### 4.2 不要用 FloatLayout 定位子控件

`FloatLayout` 会按 `pos_hint` 重排子控件，覆盖绝对 `pos`。要精确定位用 `RelativeLayout`。

### 4.3 卡片文字用 RelativeLayout + 手动排版

`LessonCard` 内部是 `RelativeLayout`，四行由低到高摆：时间 → 教室 → 教师 → 课名（占剩余高度）。
改顺序就改 `_sync()` 里的 `y +=` 逻辑。

### 4.4 表头必须放进 ScrollView

星期表头和网格都放 `WeekScreen.host` 里，**共用同一套 `col_w`/`gap`/`axis_w` 参数**，
横滚天然同步。放外面必错位。

### 4.5 滚动位置会被 Kivy 重算

`host` 尺寸变化后 `ScrollView` 会按比例重算 `scroll_x`，画面会横向跳动。
现方案：`render()` 后 1.5 秒内把 `scroll_x` 钉在 0，用户一触摸即停止干预（`WeekScreen._pin_tick()`）。

### 4.6 字体是子集，不是全字库

`fonts/NotoSansSC-*.ttf` 是 **GB2312 子集 + 常用符号**（2.32MB）。
**字符可能缺失**（踩过：`‹` `›` 不在字体里、`政` 被裁剪脚本漏掉）。加新字符前先验证：

```python
from fontTools.ttLib import TTFont
cmap = TTFont('fonts/NotoSansSC-Regular.ttf').getBestCmap()
print(ord('要') in cmap)
```

---

## 5. 已知的坑

### 5.1 不要用 KivyMD

KivyMD 2.0 依赖 `materialyoucolor>=3.0.3`、`asynckivy<0.7`，
但 p4a 的 recipe 装的是 `2.0.10` 和 `0.12.1`。版本不匹配 → `import kivymd` 直接崩，
App 闪退且**连日志都来不及写**。

### 5.2 节次表必须按下标对齐解析

学习通下发的 `lessonTimeConfigArray` 因校而异：11/12/13 节、45/50 分钟、**末项可能是空串**。

自带的 `parse_section_times` 会**跳过空项**，导致：
- 后续节次下标前移 → 时间整体错位
- 少解析一节 → 最后一节被误判越界丢弃

**用项目自己的 `_parse_section_times_aligned()`**：严格按下标对齐，空缺位置用相邻节次的众数时长推算。

### 5.3 p4a 不自动解析依赖

`buildozer.spec` 的 `requirements` 里**每个包都要显式写**。

### 5.4 buildozer 的三个硬编码

| 问题 | 现象 | 已在 workflow 中解决 |
|---|---|---|
| 只认 spec 的 `android.sdk_path` | 设 `ANDROID_HOME` 无效 | sed 写进 spec |
| 硬编码 `tools/bin/sdkmanager` | 新版只有 `cmdline-tools/latest/` | 生成包装脚本 |
| `yes \| buildozer` 不退出 | 卡到超时且吞退出码 | 改 `PIPESTATUS` |

### 5.5 改 workflow 前先本地验 YAML

```python
import yaml; yaml.safe_load(open('.github/workflows/build-apk.yml', encoding='utf-8'))
```

---

## 6. 当前状态

### 已完成

登录、拉课表、周视图、切周、刷新、下一节课倒计时、测试版标识与安全说明、
中文与教师名显示、缓存清理（保留本周+上周）、启动不横漂、节次自动适配、拉满全学期。

### 已移除（不要加回来）

| 功能 | 原因 |
|---|---|
| 登出按钮 | 作者要求删除 |
| 诊断信息界面 | 同上 |
| 登录前清 cookie（串号修复） | 同上 |
| 外校额外适配补丁 | 只留节次解析 |

> ⚠️ `login()` 里目前**没有** `session.cookies.clear()`。
> 同一设备来回登录不同账号可能出现「登录 B 显示 A 的课表」。
> 修复只需在 `login()` 开头加一行 `self.session.cookies.clear()`。

---

## 7. 未解决的问题（最重要）

### ⚠️ 课表有时拉不到（返回 0 条）

**现象**：登录成功、`curriculum` 字段齐全（`maxWeek=25`、首周、节次表都对），
但 `lessonArray` 为空，25 周全 0。

**已确认**：
1. 不是登录问题
2. 不是学期配置问题
3. 不是节次解析问题（用缓存验证过）
4. 网页端能看到课表，App 拉不到

**关键线索**：`curriculum` 里有两个 fid：

| 字段 | 含义 | 正常值 |
|---|---|---|
| `fid` | **当前单位**（会变） | 356 |
| `userFid` | **真实学校**（固定） | 356 |
| `lessonLength` | 服务端认为的课程数 | 170 |

出问题时 `fid=1969`、`lessonLength=0`、`lessonArray=[]`，但 `userFid` 仍是 356。

**推测**：账号关联多个单位（学校 + 网课之类），服务端把当前单位切到了没课的那个。
频繁登录/反复清 cookie 后更易触发。

**已试过且无效（不要再试）**：
请求带 `curTime`/`kd_fidenc`/`fid`/`userFid`/`fidenc`/`schoolFid`/`curFid`、
GET 与 POST、先访问 `schedule.html`、清 cookie 重登、`/curriculum/getOtherLessons`。

**下一步唯一有效方向**：

> **不要在客户端穷举参数。**
> 让用户在学习通网页端打开课表 → F12 → Network → 筛 `getMyLessons`，
> 取该请求的**完整 URL、方法、请求体、响应前 200 字符**。
> 有这四项才能确定差异；没有就别改代码。

**缓解**：账号冷却几小时，重登后 `fid` 通常自己回到 356。

### 其他待办

| 项 | 说明 |
|---|---|
| 免责声明与隐私说明页 | 方案已定：主界面顶部按钮 + 首次登录前必须勾选同意 |
| 上课提醒 | 需 `plyer` + 后台任务 |
| 界面美化 | 作者表示自己抽时间做 |
| iOS 版 | 倾向 PWA（纯前端） |

---

## 8. 调试手册

### 看日志

```powershell
$adb shell run-as cn.xize.schedule cat files/crash.log
```

| 日志 | 含义 |
|---|---|
| `字体注册成功: ...` | 启动正常 |
| `应用启动（纯 Kivy 版）` | 进入 App |
| `fetch_schedule_full 返回 N 条原始课程` | 拉取成功 |
| `已清理过期课程 N 条` | 缓存清理生效 |

`crash.log` **不存在** → Python 代码一行都没执行到，问题更底层（依赖/打包）。

### 判断「拉不到课」坏在哪

在 `fetch_schedule_full` 里临时加：

```python
import crashlog
crashlog.write(f"curriculum: maxWeek={cur.get('maxWeek')} "
               f"fid={cur.get('fid')} userFid={cur.get('userFid')} "
               f"lessonLength={cur.get('lessonLength')}")
```

- `lessonLength=170` 但 `lessonArray=[]` → §7 那个问题
- `maxWeek=None` / `lessonLength=0` → 学期配置异常
- 抛异常 → 看异常类型

### 本地验证解析（不联网）

```python
import sys; sys.path.insert(0, r'D:\dsh-work\app')
from schedule_data import ScheduleModel
m = ScheduleModel.load_cache(); print(len(m.lessons), len(m.section_times))
```

### 调接口（需凭据）

凭据在 Windows 凭据管理器，目标名 `xuexitong:phone` / `xuexitong:password`。
读取工具在备份中：
`D:\dsh-work\backup\before-cleanup-20261105-211239\pc-subscription\manage_credentials.py`

```python
import importlib.util
spec = importlib.util.spec_from_file_location('mc', r'<上面路径>')
mc = importlib.util.module_from_spec(spec); spec.loader.exec_module(mc)
from schedule_data import make_client
c = make_client()
c.login(mc.load(mc.TARGET_PHONE), mc.load(mc.TARGET_PASSWORD))
raw = c.fetch_schedule_full()
```

⚠️ **不要频繁调用** —— 短时间多次登录/清 cookie 会触发单位锁定（§7）。

---

## 9. 在电脑上跑界面并截图

改 UI 时最有用的手段：**在电脑上把 App 跑起来，用代码自动截图**，
不用每次打包 20 分钟再装到手机看效果。

### 9.1 能正常显示图形的关键设置

Kivy 在 Windows 上起窗口需要几样东西，缺一个就会报 `Unable to get Window provider`
或者弹出一个尺寸不对 / 看不清的窗口。下面是可靠的一套：

```powershell
# 1) 让 Kivy 的配置/缓存写到工作区，不污染用户目录，也便于清理
$env:KIVY_HOME = 'D:\dsh-work\.kivy'

# 2) 避免 Kivy 解析命令行参数（否则 pytest / 自定义 argv 会被吃掉）
$env:KIVY_NO_ARGS = '1'

# 3) 中文输出不乱码
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
```

```python
# 4) 窗口尺寸必须在 import kivy.core.window 之前设定，
#    而且要用 Config，不是直接改 Window.size（后者会被重新计算覆盖）
from kivy.config import Config
Config.set('graphics', 'width', '400')
Config.set('graphics', 'height', '820')
Config.set('graphics', 'resizable', '0')   # 固定尺寸，截图才稳定
```

> 400×820 是刻意选的：接近手机竖屏比例（约 1:2.05），
> 布局效果与真机上一致，不会出现电脑上好看、手机上挤爆的情况。

**⚠️ 高 DPI 屏幕上 Config 的宽高会被放大**

实测：设 `Config.set('graphics','width','400')`，`Window.size` 报出来却是 `(600, 1230)`。
这是 Windows 显示缩放（这台机器 150%）导致的 —— Kivy 按物理像素换算，乘了 1.5。

**截图前先打印 `Window.size` 确认实际尺寸**，不要假设等于 Config 里写的值。
若要精确控制像素，用 `Config.set('graphics','dpi','96')` 抵消缩放，
或直接在 `Window.size` 上做后处理。

**SDL2 依赖**：Kivy 的 `kivy_deps.sdl2` 把 DLL 放在
`<local-packages>\share\sdl2\bin`，**不在 `site-packages\kivy_deps\sdl2\` 里面**。
所以「搜包目录里没有 DLL」不等于装不上。要判断是否可用，直接问运行时：

```python
from kivy.core.window import Window
print(Window.__class__.__name__)     # 能打印 WindowSDL 就是正常的
# 或
import kivy_deps.sdl2 as s; print(s.dep_bins)   # 真实的 DLL 目录
```

### 9.2 自动截图的模板

`Window.screenshot(name=...)` **会自动追加 `0001` 这样的序号**，
所以文件名不能当确切路径用，写完要按前缀去找。

```python
import os, sys
sys.path.insert(0, r'D:\dsh-work\app')
os.environ['KIVY_NO_ARGS'] = '1'

from kivy.config import Config
Config.set('graphics', 'width', '400')
Config.set('graphics', 'height', '820')
Config.set('graphics', 'resizable', '0')

from kivy.clock import Clock
from kivy.core.window import Window
import main

print('Window provider:', Window.__class__.__name__)
print('窗口尺寸:', Window.size)      # 务必确认，高 DPI 下不等于 Config 里的值

app = main.ScheduleApp()

def check(dt):
    print('屏幕:', app.sm.current)
    m = app._main
    if m and hasattr(m, 'week'):
        print('标题:', m.title.text)
        print('卡片:', len(m.week._cards))

def shot(dt):
    Window.screenshot(name=r'D:\dsh-work\shot.png')   # 实际生成 shot0001.png
    print('SHOT')

Clock.schedule_once(check, 8)     # 8 秒后再查：此时布局和字体都已就绪
Clock.schedule_once(shot, 10)
Clock.schedule_once(lambda d: app.stop(), 12)
app.run()
```

### 9.3 三个容易踩的点

**① 截图必须延迟**

`app.run()` 之后立刻截图会得到空白或半成品 —— 字体还在加载、布局还没算完。
经验值：**至少等 5 秒**，涉及联网拉课表则等 8-10 秒。

**② 截完要自己 stop**

不加 `Clock.schedule_once(lambda d: app.stop(), N)` 的话进程会一直挂着，
在脚本里跑会卡住不返回。

**③ 别用 `Config.set('graphics', 'fullscreen', ...)`**

全屏模式下截图会把桌面其他窗口也拍进去，且分辨率不固定，对比版本时不可靠。

### 9.4 手机端截图

```powershell
$adb shell screencap -p /sdcard/shot.png
$adb pull /sdcard/shot.png D:\dsh-work\shot-phone.png
$adb shell rm /sdcard/shot.png
```

### 9.5 用 git worktree 对比历史版本

想看某个旧版长什么样，**不要 `git checkout`**（会让工作区处于游离状态，
而且容易把当前分支指针搞乱）。用 worktree：

```powershell
cd D:\dsh-work\app
git worktree add D:\dsh-work\wt-old <提交哈希> --detach
# 在 D:\dsh-work\wt-old 里跑截图脚本（sys.path 指向那个目录）
git worktree remove D:\dsh-work\wt-old --force    # 用完删掉
```

> ⚠️ 踩过的坑：`git worktree add` 如果在主仓库里执行且没指定 `--detach`，
> 有可能把主仓库的 HEAD 一起带走。**一定要加 `--detach`，用完 `git worktree list` 确认。**

---

## 10. 参考数据

作者账号（重庆电子科技职业大学）：

| 项 | 值 |
|---|---|
| `userFid` | 356 |
| `uuid` | `30a2f0bb-54ee-46c7-9878-d9bdf12c057a` |
| 首周 | 2026-08-31（`firstWeekDate=1788105600000`） |
| `maxWeek` | 25 |
| 节次 | 12 节，`08:30-09:15` 起，45 分钟一节，**第 12 项为空串** |
| 课程 | 11 门通用课（通用英语1、高等数学1、大学体育1…） |

同学账号（太原工业学院）：12 节，`8:00-8:50` 起，**50 分钟一节**，课名带「（理论）」后缀。
该账号目前也拉不到课表。

---

## 11. 三条建议

1. **先读 §7，别先改代码。** 唯一未解问题卡在协议层，客户端乱试参数是浪费时间。
2. **改 UI 前先看 §4。** Kivy 布局规则与 Web/Flutter 差别大，`Widget` 不布局子控件尤其反直觉。
3. **改动先本地跑一遍再打包。** 打包 20 分钟，`& $py main.py` 几秒。
   配合 §9 的自动截图，可以在不看屏幕的情况下确认界面没坏。

---

## 附：备份位置

| 内容 | 位置 |
|---|---|
| 强推前的远程状态 | 分支 `backup-before-cleanup-20261106-001645` |
| 桌面版 + PC 订阅脚本（已删功能） | `D:\dsh-work\backup\before-cleanup-20261105-211239\` |
| 旧源码快照 | `D:\dsh-work\backup\app-20261105-205636\` |
| Git tag | `v0.9.0-before-fullfetch` |
