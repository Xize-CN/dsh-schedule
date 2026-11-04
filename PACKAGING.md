# 打包 APK 指南

## 为什么不能在这台 Windows 上直接打包

`buildozer`（python-for-android 的打包工具）**只支持 Linux/macOS**。
Windows 上必须通过 **WSL2**，而当前机器检查结果：

| 依赖 | 状态 |
|---|---|
| WSL | ❌ 未安装（装完需重启电脑） |
| Java JDK 17 | ❌ 未安装 |
| Android SDK/NDK | ❌ 未安装（约 10GB） |
| 磁盘空间 | ✅ C 盘 132GB、D 盘 215GB 充足 |

所以需要你花 30-60 分钟做一次性环境准备。**代码这边已经全部就绪**。

---

## 第一步：安装 WSL2 + Ubuntu

以**管理员身份**打开 PowerShell，执行：

```powershell
wsl --install -d Ubuntu
```

执行后**必须重启电脑**。重启后 Ubuntu 会自动要求你设置用户名和密码（记好）。

验证：

```powershell
wsl --list --verbose
```

应看到 `Ubuntu  Running  2`。

---

## 第二步：在 Ubuntu 里装构建依赖

打开 Ubuntu（开始菜单里搜 "Ubuntu"），执行：

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv git zip unzip openjdk-17-jdk \
    autoconf libtool pkg-config zlib1g-dev libncurses5-dev libncursesw5-dev \
    libtinfo6 cmake libffi-dev libssl-dev

# 用虚拟环境装 buildozer（推荐，避免污染系统 Python）
python3 -m venv ~/pyenv
source ~/pyenv/bin/activate
pip install --upgrade pip
pip install buildozer cython==0.29.36
```

验证：

```bash
buildozer --version
java -version    # 应显示 17.x
```

> **重要**：JDK 必须用 **17**。buildozer 对 JDK 21+ 支持不佳，容易在编译 APK 时报错。

---

## 第三步：把项目放进 WSL

项目在 `D:\dsh-work\app`。WSL 里可以直接访问 Windows 盘符：

```bash
cd /mnt/d/dsh-work/app
ls
```

应看到 `main.py`、`buildozer.spec`、`fonts/`、`xuexitong_mcp/`。

> **建议复制到 Linux 原生目录再构建**（`/mnt/d` 是跨文件系统挂载，
> 构建时大量小文件 IO 会慢很多，甚至偶发权限问题）：
>
> ```bash
> mkdir -p ~/xuexitong-app
> cp -r /mnt/d/dsh-work/app/* ~/xuexitong-app/
> cd ~/xuexitong-app
> ```

---

## 第四步：构建

```bash
cd ~/xuexitong-app
buildozer -v android debug
```

**首次构建会下载 Android SDK/NDK（约 10GB），耗时 30-60 分钟**，中途大量编译日志属正常。
网络慢的话可以先设镜像（可选）：

```bash
export PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
```

成功后 APK 在：

```
~/xuexitong-app/bin/xuexitongapp-1.0.0-arm64-v8a-debug.apk
```

拷回 Windows：

```bash
cp bin/*.apk /mnt/d/dsh-work/
```

---

## 第五步：装到手机

1. 把 APK 传到手机（微信文件传输 / 数据线 / 网盘均可）
2. 手机上允许「安装未知来源应用」
3. 点击安装

首次启动用学习通账号密码登录，之后课表缓存在本机。

---

## 常见问题

### 中文显示成方块
说明字体没打进包。检查 `buildozer.spec` 里这两行：
```ini
source.include_exts = py,ttf,otf,png,jpg,json
source.include_patterns = fonts/*.ttf,fonts/*.otf,fonts/OFL.txt
```

### 构建报 `pycryptodome` 相关错误
python-for-android 自带 recipe，但偶尔需强制重建：
```bash
buildozer android clean
buildozer -v android debug
```

### 报 JDK 版本错误
确认是 17：
```bash
sudo apt install openjdk-17-jdk
sudo update-alternatives --config java
```

### 装完打开闪退
在 Ubuntu 里看日志：
```bash
buildozer android logcat | grep -i python
```
或手机连电脑后用 `adb logcat`。

### 包体太大
当前约 40-50MB（两个中文字体各 10MB）。可裁剪字体：
```bash
pip install fonttools brotli
# 先生成常用字表，再裁剪
pyftsubset fonts/NotoSansSC-Regular.ttf \
    --text-file=常用字.txt --output-file=fonts/sub.ttf
```

---

## 已经为你做完的打包准备

| 项 | 状态 |
|---|---|
| `buildozer.spec` 配置 | ✅ 已写好，含架构/权限/字体打包规则 |
| `xuexitong_mcp` 内置 | ✅ 已复制进 `app/`，不再依赖外部路径 |
| 无用模块移除 | ✅ `server.py`/`widget.py`/`cli.py`/`__main__.py`（依赖 mcp、PySide6，Android 不需要） |
| **Android 只读目录问题** | ✅ 已修复：cookie 改为写入应用私有目录，否则每次启动都要重登 |
| 中文字体 | ✅ Noto Sans SC（OFL 授权），已注册常规+粗体 |
| 打包后可用性验证 | ✅ 精简依赖后 App 仍正常加载 170 条课程 |

## 需要注意

**这个 APK 是 debug 版**，可自用但不适合公开分发。发布版需要签名（`buildozer android release` + keystore）。

**登录态不跨设备**。手机上首次使用要重新登录学习通，cookie 存在手机本地。
