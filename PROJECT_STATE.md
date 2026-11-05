# 项目状态（供新会话快速恢复上下文）

> 最后更新：2026-11-05 22:25
> 当前版本：0.9.1（测试版，待出包）
> 最新提交：`173d3c0` + 工作区未提交改动（`xuexitong_mcp/client.py` 客户端健壮性修复、`PROJECT_STATE.md`）

---

## 一、这是什么

安卓课表 App，用 **纯 Kivy** 编写，通过 Python 直连学习通官方接口拉取课表。

- **包名**：`cn.xize.schedule`
- **产物**：`schedule-0.9.0-arm64-v8a-debug.apk`
- **源码**：`D:\dsh-work\app`
- **远程仓库**：https://github.com/Xize-CN/dsh-schedule（私有）
- **构建方式**：GitHub Actions 云端打包（本地无 Android 工具链）

### 为什么用 GitHub Actions

本机 WSL 下载速度仅 326 KB/s，装 Android SDK+NDK（10GB+）需 8-10 小时；
GitHub Actions 实测 4.7 MB/s，且无需本地环境。配置文件：
`.github/workflows/build-apk.yml`

---

## 二、技术架构

```
main.py           界面（纯 Kivy，Canvas 自绘卡片/圆角/色条）
schedule_data.py  数据层（拉取、解析、缓存、会话）
crashlog.py       全局崩溃日志 + 诊断导出
fonts_setup.py    中文字体注册
xuexitong_mcp/    学习通客户端（client.py 保留，其余已移除）
fonts/            Noto Sans SC（GB2312 裁剪版，2.32MB×2，SIL OFL 授权）
```

### 关键技术决策

| 决策 | 原因 |
|---|---|
| **弃用 KivyMD** | KivyMD 2.0 要求 `materialyoucolor>=3.0.3`、`asynckivy<0.7`，但 python-for-android 的 recipe 装的是 2.0.10 / 0.12.1，版本不兼容导致导入即崩溃。改纯 Kivy 彻底避开。 |
| **拉满 25 周不做止损** | 曾有「连续 4 周无课就停止」的逻辑，导致前几周无课的学校（新生军训等）整份课表拿不到。现拉满 25 周，实测仅 4.1 秒。 |
| **节次表按下标对齐解析** | 各校节次配置差异大（11/12/13 节、45/50 分钟、含空项）。`parse_section_times` 会跳过空项导致下标错位，改用 `_parse_section_times_aligned` 严格对齐，空缺项用相邻节次的众数时长推算。 |
| **清理保留本周+上周** | 按天清理会删掉本周已过的周一~周三；改为按周，保留 2 周窗口。 |
| **拉取到 0 条不覆盖缓存** | 防止接口异常时用空数据覆盖有效课表。 |
| **HTTP 会话必须能在真机上吃得开** | `Retry(allowed_methods=tuple)`（别用 frozenset）、base 页走 `_fetch_base_html()` 而不是裸 `get`、登录时 `cookies.set_lock(None)`。详见第四节。 |

---

## 三、已修复的重要 bug（按发现顺序）

| 提交 | 问题 | 根因 |
|---|---|---|
| `fe639ef` | 包名是 org.example | 占位符改为 cn.xize |
| `8f51186` | 无测试版标识 | 登录页加橙色标签 |
| `e195571` | 无登出按钮 | 新增登出 |
| `85b8f55` | 课表消失 | 拉取空数据仍保存，覆盖缓存 |
| `c44eee3` | 本周已过的天被删 | 按天清理，改为按周 |
| `5a0f0cb` | 上周看不到 | 清理窗口改为 2 周 |
| `7e43c5b` | 启动时画面横向漂移 | ScrollView 在布局后重算 scroll_x |
| `34b1ef8` | 节次配置有空项导致丢课 | 按课程最大节次补齐 |
| `8a9c8f8` | 空项在中间导致时间错位 | 按下标对齐解析 |
| `56316b4` | 登录 B 账号显示 A 课表 | 登录前未清除旧 cookie |
| `7e2d708` | 前几周空导致整份课表丢失 | 止损门槛过高 |
| `1cbb264` | 同上（彻底解决） | 改为拉满不停止 |
| `757aff0` | 用户无法提供日志 | 新增诊断信息界面 |
| `23cc5bc` | 登出后仍是登录态 | 未删 `session_cookies.json` |
| 未提交 | 同学账号 25 周全 0 条 | **尚未定位**；已修复一批会让请求整体失败或误判登录态的客户端问题（见第四节） |

---

## 四、当前未解决的问题

### ⚠️ 同学账号拉不到课表（根因待验证）

**现象**：他在手机上 25 周全部返回 0 条，但学习通网页端能看到课表。

#### 账号实测数据（2026-11-05 22:20 更新，以本节为准）

| 项 | 值 | 来源 |
|---|---|---|
| **我的账号** | | |
| 手机号 | `173****7597` | Windows 凭据管理器 `xuexitong:phone` |
| **UID (`puid`)** | **`469452621`** | 接口返回，实测 |
| **`userFid`** | **`356`** | 接口返回，实测（用户真实学校） |
| **`fid`（当前单位）** | **`1969`** ← ⚠️ 见下 | 接口返回，实测 |
| 姓名 | `王雨泽` | 接口 `curriculum.userName` |
| 学校 | 重庆电子科技职业大学 | |
| `uuid` | `30a2f0bb-54ee-46c7-9878-d9bdf12c057a` | |
| 首周 | `2026-08-31`（`firstWeekDate=1788105600000`） | |
| `maxWeek` | 25 | |
| 节次数 | 12（末项为空串） | `08:30-09:15` 起，45 分钟一节 |
| 课程特征 | 11 门通用课：通用英语1、高等数学1、大学体育1、思想道德与法治、创新创业基础、文献检索与写作、电子信息导论、职业生涯与发展规划、国家安全与军事理论 | |

| 项 | 值 | 来源 |
|---|---|---|
| **他的账号** | | |
| UID | `462137112` | 旧版日志，**未核实** |
| fid | `254073` | 旧版日志，**未核实** |
| 课程名带括号 | 「高等数学A1（理论）」「物联网工程导论（理论）」 | 他本人确认 |
| 节次 | `8:00-8:50` 起，**50 分钟一节**，12 节 | 手机日志实测 |
| 学期配置 | `maxWeek=25`、`firstWeekDate=1788105600000`、`semester=1`、节次项数 12 —— **与我的完全相同** | 手机日志实测 |

> ⚠️ **重要更正（覆盖此前所有记录）**：
> `王雨泽 / UID=469452621 / userFid=356` 是**我的账号**，
> 之前「用他的账号复现」「太原工业学院」「fid=356 是他的」等说法**全部作废**。
>
> 我的账号 `fid` 与 `userFid` **不一致**：
> - `userFid=356`（我的学校，有课）
> - `fid=1969`（当前单位，`lessonLength=0`，无课）
>
> 手机上同一账号显示 `当前周课程数=14`、总计 170 条 → 说明手机会话的
> 当前单位是 356；电脑上反复登录后变成 1969，可能触发风控或单位锁定。
> **不要在电脑上频繁登录该账号。**

#### 他的账号日志（`23cc5bc` 版本，手机实测）

```
curriculum: maxWeek=25 firstWeekDate=1788105600000 schoolYear='2026'
            semester=1 节次项数=12 当前周课程数=0 字段数=37
逐周结果(1-25): 1:0 2:0 ... 25:0 | 合并后=0
```

**`curriculum` 完全正常**，`lessonArray` 为空。不是学期配置、不是节次解析、
不是登录失败，而是**接口返回了成功的空列表**。

他浏览器能看课表的地址：
`https://kb.chaoxing.com/res/pc/curriculum/schedule.html?s=21bfb2406c9c5db6b7a2a941ec9479ce`
（同一域名 `kb.chaoxing.com`，**不是独立部署**）

**已做（客户端层修复，尚未在真机/他的账号上验证）**：修了一批会让请求整体
失败或误判登录态的问题，理论上能解决「全 0」里很大一类：

1. **`Retry(allowed_methods=frozenset(...))` 在 urllib3 上让所有 HTTPS 请求
   直接失败**：urllib3 把 `method_whitelist` 当 tuple，赋成 frozenset 后
   `x not in ` 抛 TypeError，又被 `Retry.increment` 吞掉。已改为 tuple。
2. **`i.chaoxing.com/base` 的跳转链会丢 cookie**：`/base → /base?ws=1(302) →
   i.chaoxing.com?ws=1(301) → /base?t=…(302) → 200`，301 那一跳后 cookie 不再
   随请求发送，于是被踢回登录页，`ensure_login` 误判「未登录」→ 重登 →
   又是同一循环。已改为 `_fetch_base_html()`：取不回含登录态的页面时改走
   `https://i.chaoxing.com/base?t=<毫秒>` 这个确定可用的入口，并缓存结果。
3. `cookiejar` 在多目标重定向时的锁断言 → `RuntimeError`，登录时
   `set_lock(None)`。
4. 诊断日志补齐：登录结果、课表接口网络异常/非 JSON/result≠1、全学期 0 条时
   一次性打印 uid/fid/当前周/学期/逐周明细。

**已完成的验证（注意范围）**：只用**我的账号**在桌面跑通——App 自己的
`client.py` 从零登录 → 逐周拉取 → 解析：`170` 课次 / `11` 门课 / 日期
`2026-09-16 ~ 2027-01-08`，节次表（12 项，末项为空）正确、时间无错位；
`mcp-server/tests/run_tests.py` 全部通过。这只说明代码路径没坏，
**不构成他的账号问题已解决的证据**。

**下一步（要他的配合）**：
1. 出 0.9.1 包给他装上，登录后进「诊断信息」，看是否出现
   `登录: 登录成功` 和 `逐周结果(1-25): …`；
2. 若仍是全 0，日志里现在会带
   `curriculum: maxWeek=? firstWeekDate=? 节次项数=?` 和
   `课表接口请求异常 / 返回非 JSON / result!=1`，直接截图即可定位卡在哪一步；
3. 若登录就失败，说明是账号侧（需验证码、独立部署等），按屏幕上的提示处理。

---

### 2026-11-05 晚 诊断记录（重要，含一次错误的自我纠正）

#### 已从他手机拿到的真实日志（`23cc5bc` 版本）

```
curriculum: maxWeek=25 firstWeekDate=1788105600000 schoolYear='2026'
            semester=1 节次项数=12 当前周课程数=0 字段数=37
逐周结果(1-25): 1:0 2:0 ... 25:0 | 合并后=0
```

**结论：`curriculum` 完全正常**（maxWeek/首周/节次都对），
**只有 `lessonArray` 为空**。所以不是学期配置问题、不是节次解析问题、
不是登录失败——是「接口返回了成功的空列表」。

他浏览器里能看到课表，地址是：
`https://kb.chaoxing.com/res/pc/curriculum/schedule.html?s=21bfb2406c9c5db6b7a2a941ec9479ce`
（同一个域名 `kb.chaoxing.com`，**不是独立部署**）

#### 我用他的凭据在电脑上复现时发现的矛盾

请求 `POST /pc/curriculum/getMyLessons`（不带 week）返回：

```
fid          = 1969    ← 当前单位（lessonLength=0，没课）
userFid      = 356     ← 用户真实学校（有课）
lessonLength = 170     ← 服务端说「有 170 节课」
lessonArray  = []      ← 但数组是空的
schools      = []      ← 单位列表也为空
```

**`lessonLength=170` 与 `lessonArray=[]` 矛盾**，说明数据是存在的，
只是这个单位（`fid=1969`）下没返回。

而早前（同日）同样请求返回的是 `fid=356`、`lessonLength=170`、170 条课程，
即**服务端的「当前单位」在两个值之间切换过**。

#### 已尝试且全部无效的方案（不要重复）

| 尝试 | 结果 |
|---|---|
| `POST {"week": N}` | 0 条 |
| `GET ?curTime=<ts>` | 0 条 |
| `GET/POST + kd_fidenc=BBFC81F40F0DCF76` | 切到 `fid=1969`，0 条 |
| `POST {"fid": 356}` / `userFid` / `fidenc` / `schoolFid` / `curFid` | 均无效，返回仍是 `fid=1969` |
| 清除 cookie 重新登录 | `fid` 仍是 1969，`userFid=356` |
| 先访问 `schedule.html` 再请求 | 0 条 |
| `/curriculum/getOtherLessons` | `result=0 非法请求,参数不能为空` |

#### 从 `schedule.pc.js`（92KB，已下载到 `D:\dsh-work\adb-tmp\`）读到的协议

1. **请求只带两个参数**：
   ```javascript
   url = '/pc/curriculum/getMyLessons'
   requestParam.curTime = new Date().getTime();
   if (week) { requestParam.week = week; }
   ```
   **没有 `kd_fidenc`** —— 那个参数只用于「切换单位」后改 URL 重新加载页面。

2. **`kd_fidenc` 的来源**：服务端下发的单位列表里的字段
   （`val.kd_fidenc` / `item.kd_fidenc`），不是前端计算的。

3. **另一条路径**：若 URL 里含 `curriculumUuid=`，则改走
   `/curriculum/getOtherLessons`（共享课表/他人转发）。

#### 下一步唯一有效的方法

**不要再穷举参数**。需要让他在浏览器里拿到真实请求：

F12 → Network → 筛选 `getMyLessons` → 点开那条请求，记录：
- **Request URL**（含全部 query）
- **Request Method**
- **请求体（Payload / Form Data）**
- **Response 前 200 字符**

有了这四项就能确定差异。若他是通过「切换单位」进入的，
那 URL 上会带 `kd_fidenc=<真实学校的值>`，那个值才是关键。

#### 关于「凭据管理器里是谁的账号」

凭据管理器 `xuexitong:phone` 存的是我的手机号 `173****7597`，登录返回
`puid=469452621 / userName=王雨泽` —— **这是我的账号**。
诊断期间曾误判为「凭据被换成了他的账号」，已作废。

注意 `fid` 与 `userFid` 的区别：前者是**当前单位**（会变），
后者是**用户真实学校**（固定）。判断账号归属时看 `userFid` / `puid`，不要看 `fid`。

---

## 五、待做功能

| 功能 | 状态 |
|---|---|
| 免责声明与隐私说明独立页 | 未开始 |
| 首次启动勾选同意 | 未开始 |
| 上课提醒 | 未开始 |
| iOS 版 | 讨论过，倾向 PWA 方案 |

### 已确定的 UI 方案（免责声明页）

- 入口：**主界面顶部按钮**
- 首次同意：**必须勾选才能登录**
- 联系渠道：GitHub 仓库链接

---

## 六、调试方法

### 用户侧：诊断信息

登录页 → **「诊断信息」** 按钮 → 显示完整日志，可「复制全部」或截图。

### 开发侧：adb

```powershell
# adb 位置
D:\dsh-work\platform-tools\adb.exe

# 必须设置临时目录，否则沙箱下无法启动 daemon
$env:TMP = 'D:\dsh-work\adb-tmp'; $env:TEMP = 'D:\dsh-work\adb-tmp'

# 查看日志
adb -s <serial> shell run-as cn.xize.schedule cat files/crash.log

# 查看登录的账号
adb shell run-as cn.xize.schedule cat files/session_cookies.json
# 关注 UID 和 fid 字段

# 安装
adb install -r <apk>
# 小米手机需先开启「开发者选项 → USB 安装」
```

### 日志关键行

| 日志 | 含义 |
|---|---|
| `逐周结果(1-25): 1:0 2:0 3:4 ... \| 合并后=170` | 正常，能看出哪周有多少课 |
| `合并后=0` + 全 0 | 拉不到数据 |
| `curriculum: maxWeek=...` | 学期配置 |
| `登录前已清除旧 cookie 文件` | 登录清理逻辑执行了 |
| `登出：已删除 session_cookies.json` | 登出清理执行了 |
| `跳过越界课程: begin=N` | 节次表不够长 |
| `登录: 登录成功 / 未登录...` | 每次登录的结果（新增） |
| `课表接口请求异常 (week=N): ...` | 网络层失败（重定向过多、连接重置，新增） |
| `警告：全学期一条课都没拉到 \| uid=... fid=...` | 账号/学校侧问题的完整上下文（新增） |

### 桌面复现脚本

`D:\dsh-work\tmp-diag2\e2e.py`：用 App 自己的 `client.py` 从零登录 →
拉全学期 → 解析。凭据从 `D:\dsh-work\mcp-server\config.json` 读，只注入内存。
运行前需要：

```powershell
$sp='C:\Users\Xi\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\local-packages\Python313\site-packages'
$env:PYTHONPATH="D:\dsh-work\app;$sp;$sp\win32;$sp\win32\lib;$sp\pywin32_system32"
python -X utf8 D:\dsh-work\tmp-diag2\e2e.py
```

协议层单测（保持全绿）：

```powershell
python -X utf8 D:\dsh-work\mcp-server\tests\run_tests.py
```

---

## 七、凭据与备份

**本地测试用的凭据**存于 Windows 凭据管理器：
- 目标名：`xuexitong:phone`、`xuexitong:password`
- 注意：两个条目的**用户名都是 `xuexitong`**，手机号在 `xuexitong:phone`
  的**密码字段**里（用 `Get-StoredCredential` 读出来的 UserName 是错的）

读取工具原本是 `manage_credentials.py`（**已删除**），
备份在：`D:\dsh-work\backup\before-cleanup-20261105-211239\pc-subscription\manage_credentials.py`

### MCP 服务器（开发工具，非 App 依赖）

`D:\Downloads\Xuexitong-mcp` 在清理时被清空（只剩空目录），已从备份恢复到
`D:\dsh-work\mcp-server\`，并同步到 DSH 的 `C:\Users\Xi\.dsh\mcp-center.json`：

- `cwd` 指向 `D:\dsh-work\mcp-server`
- `PYTHONPATH` 包含 Store Python 的 local-packages（mcp、requests、pywin32
  装在那里，Store 版 Python 默认不加载）
- 凭据放在 `D:\dsh-work\mcp-server\config.json`（不进 git）

**该 MCP 服务器在本会话里未真正连上**（工具仍报「未提供凭据」），所以本次
排查全部走上面的 e2e 脚本；下次会话如要改用 MCP 工具，先确认 DSH 已重启并
加载新配置。`mcp-center.json` 原始备份：`D:\dsh-work\backup\mcp-center.json.bak`


### 备份位置

| 内容 | 路径 |
|---|---|
| 删除 PC 端前的完整源码 | `D:\dsh-work\backup\app-20261105-205636\` |
| PC 脚本 + 桌面版 | `D:\dsh-work\backup\before-cleanup-20261105-211239\` |
| Git tag | `v0.9.0-before-fullfetch` |
| Git 分支 | `backup/before-full-fetch-20261105-205629` |

---

## 八、已知限制

- **仅 arm64-v8a**（2016 年后手机）
- **只有安卓版**，无 iOS
- 只显示课表，不含作业/考试
- debug 签名，自用可以，公开发布需正式签名
- 中文字体是 GB2312 子集，生僻字可能显示为方块（已在字符集里补充常用符号）

---

## 九、构建注意事项（踩过的坑）

1. **buildozer 只认 spec 的 `android.sdk_path`**，不读 `ANDROID_HOME`/`ANDROIDSDK` 环境变量
2. **buildozer 硬编码 `tools/bin/sdkmanager`**，新版 SDK 只有 `cmdline-tools/latest/`，需生成包装脚本
3. **不能用 `yes | buildozer`**，`yes` 不退出会导致任务卡到超时，且吞掉退出码
4. **YAML 里 heredoc 必须注意缩进**，`#!/bin/bash` 顶格会破坏块结构
5. **python-for-android 不自动解析纯 Python 依赖**，每个包都要显式列在 `requirements`

---

## 十、排查方法论（血泪教训）

这台机器上排查问题时，下面几条是反复踩过后总结出来的，下次直接照做：

### 1. 先读源码，再猜行为

buildozer 的 SDK 路径问题花了 4 轮才解决，前 3 轮都在按「常见做法」设环境变量。
第 4 轮下载 buildozer 源码一看，`android_sdk_dir` 属性两行就定位了：

```python
d = config.getdefault('app', 'android.sdk_path', '')
if d: return realpath(d)
return join(global_platform_dir, 'android-sdk')   # 从不读环境变量
```

**结论：工具行为不符预期时，直接读它的源码，不要试。**

### 2. 拿数据要用「能证明」的方式，不要穷举参数

同学账号问题在后期演变成穷举 `curTime`/`kd_fidenc`/`fid`/`userFid` 等参数，
6 轮全部无效。正确做法是第一轮就要求用户提供浏览器里**真实请求**的：
URL、方法、请求体、响应片段。

**穷举参数是在猜协议；读 JS / 看真实请求是在读协议。后者才有效。**

### 3. 手机端日志：adb 读私有目录，别指望 logcat

这台测试机（Redmi，小米 HyperOS）的 logcat 输出极不完整，
`adb logcat` 几乎抓不到 App 的内容。但：

```powershell
adb shell run-as cn.xize.schedule cat files/crash.log
adb shell run-as cn.xize.schedule cat files/session_cookies.json
```

可以完整读取应用私有目录 —— **这比 logcat 有效得多**。

注意：`$adb shell` 时 PowerShell 会解析 `$`，含 `$` 的命令要单引号或转义。

### 4. `crash.log 不存在` 是有力证据

闪退排查早期，「crash.log 根本不存在」这一条直接证明 **Python 代码一行都没执行到**，
把方向从「日志钩子」转到「依赖缺失」，随后发现 KivyMD 依赖未打包。

**文件系统的"不存在"往往比日志内容更有信息量。**

### 5. adb 在沙箱里要指定临时目录

```powershell
$env:TMP = 'D:\dsh-work\adb-tmp'; $env:TEMP = 'D:\dsh-work\adb-tmp'
adb start-server
```

否则报 `cannot open ...\Temp\adb.log: Permission denied`。

### 6. 改工作流前先在本地验 YAML

`Invalid workflow file` 完全可以在本地发现：

```powershell
python -c "import yaml; yaml.safe_load(open('.github/workflows/build-apk.yml',encoding='utf-8'))"
```

不要用 GitHub Actions 的运行时间当测试环境。
