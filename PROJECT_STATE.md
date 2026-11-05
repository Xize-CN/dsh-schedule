# 项目状态（供新会话快速恢复上下文）

> 最后更新：2026-11-05 21:55
> 当前版本：0.9.0（测试版）
> 最新提交：`23cc5bc`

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

---

## 四、当前未解决的问题

### ⚠️ 同学账号拉不到课表（进行中）

**现象**：他的账号在手机上 25 周全部返回 0 条，但在学习通网页端能看到课表。

**已知信息**：
- 他的账号：`UID=469452621`，`fid=356`（太原工业学院）
- 你的账号：`UID=462137112`，`fid=254073`
- 他的课程名带括号后缀，如「高等数学A1（理论）」「物联网工程导论（理论）」
- 他的日志（`757aff0` 版本）：
  ```
  逐周结果(1-25): 全部 0 | 合并后=0
  ```

**下一步**：`23cc5bc` 版本增加了诊断日志，装上后能看到：
- `curriculum: maxWeek=? firstWeekDate=? 节次项数=?`
- 接口返回是否为 JSON（非 JSON 会记录状态码和内容片段）

**可能原因（待验证）**：
1. 他学校使用独立部署，接口路径或字段不同
2. 他的账号学期数据异常（maxWeek 为 0 等）
3. 某个字段缺失导致逐周请求参数不对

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

---

## 七、凭据与备份

**本地测试用的凭据**存于 Windows 凭据管理器：
- 目标名：`xuexitong:phone`、`xuexitong:password`

读取工具原本是 `manage_credentials.py`（**已删除**），
备份在：`D:\dsh-work\backup\before-cleanup-20261105-211239\pc-subscription\manage_credentials.py`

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
