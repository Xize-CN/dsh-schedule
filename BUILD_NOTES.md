# 构建成功记录

首次成功构建时间：2026-11-05

## 产物

在 GitHub Actions 运行页面底部 **Artifacts** 下载：
- `xuexitong-app-apk.zip` → 解压得到 `xuexitongapp-1.0.0-arm64-v8a-debug.apk`
- `build-log` → 完整构建日志（排查问题用）

## 安装到手机

1. APK 传到手机（微信文件传输助手 / 数据线 / 网盘）
2. 设置里允许「安装未知来源应用」
3. 点击 APK 安装

**仅支持 arm64-v8a**（2016 年后的绝大多数安卓手机）。若安装时报「应用与设备不兼容」，说明手机是 32 位架构，需在 `buildozer.spec` 的 `android.archs` 加上 `armeabi-v7a` 重新构建。

## 首次使用

1. 打开 App，进入登录页
2. 填学习通手机号和密码
3. 登录成功后自动加载课表

登录态（cookie）保存在手机应用私有目录，**不含密码**。下次打开免登录。
课表缓存在本地，无网络时也能查看。

## 已知限制

| 项 | 说明 |
|---|---|
| 上课提醒 | **尚未实现**（本次版本没有） |
| 仅 tools | 只显示课表，不含作业/考试 |
| 横屏 | 固定竖屏 |
| 包体 | 约 40-50MB（含 4.6MB 中文字体） |
| debug 版 | 可自用，不适合公开分发 |

---

## 构建踩坑记录（供以后参考）

这次从零到出包，在 Android SDK 环节卡了 6 轮。根因是
**buildozer 1.6.0 的目录结构假设停留在 2019 年，与新版 Android SDK 不兼容。**

### 1. `yes | buildozer` 会卡死
`yes` 无限输出，buildozer 结束后管道不关闭，任务卡到 90 分钟超时。
且 `| tail` 吞掉退出码，失败也显示成功。

**结论**：用进程替换 + `PIPESTATUS`，或直接不用 `yes`。

### 2. SDKM 许可未接受 → `Aidl not found`
`sdkmanager` 弹 `Accept? (y/N)`，CI 无人应答 → 跳过安装 build-tools。

**结论**：预写 `$SDK/licenses/android-sdk-license`（含哈希），
sdkmanager 读到即视为已接受。

### 3. 自建 SDK 空壳目录
我曾 `rm -rf` 后立刻 `mkdir -p "$SDK/licenses"`，把一个只有 `licenses/`
的空目录又建了回来，再让 `ANDROID_HOME` 指向它。
buildozer 见目录存在就判定「已安装」，跳过下载，随后找不到 sdkmanager。

**结论**：不要自建 SDK 目录。

### 4. buildozer 不认环境变量（关键发现）
源码 `buildozer/targets/android.py`：

```python
@property
def android_sdk_dir(self):
    d = config.getdefault('app', 'android.sdk_path', '')
    if d: return realpath(d)
    return join(global_platform_dir, 'android-sdk')
```

**buildozer 只读 spec 的 `android.sdk_path`，不读 `ANDROID_HOME` / `ANDROIDSDK`。**

**结论**：用 sed 把路径写进 `buildozer.spec`。

### 5. sdkmanager 路径硬编码
```python
sdkmanager_path = join(android_sdk_dir, 'tools', 'bin', 'sdkmanager')
```
只认旧式 `tools/bin/`，不认 `cmdline-tools/latest/bin/`。

**三种方案实测：**
| 方案 | SDK 根识别 | classpath | 结果 |
|---|---|---|---|
| `cp -a` 复制到 tools/ | ❌ | — | Could not determine SDK root |
| `ln -s` 符号链接 | ✅ | ❌ | ClassNotFoundException |
| **包装脚本 exec** | ✅ | ✅ | **成功** |

**结论**：生成包装脚本，路径在 `tools/bin/sdkmanager`，
内容 `exec` 真实 sdkmanager。

### 6. YAML heredoc 缩进陷阱
```yaml
run: |
  cat > f <<EOF
#!/bin/bash        # 顶格 → 破坏 YAML 块缩进 → Invalid workflow file
EOF
```
**结论**：改用 `printf` 逐行写入，或给 heredoc 结束标记加缩进（`<<-` 仅去 tab）。

### 经验

- **改工作流前先在本地校验 YAML**（`python -c "import yaml; yaml.safe_load(open(...))"`）
- **遇到工具行为不符预期，直接读它的源码**，不要按「常见做法」猜
- 日志里 `Error: Process completed with exit code 1` 只是结论，
  真正原因藏在它上面几十行
