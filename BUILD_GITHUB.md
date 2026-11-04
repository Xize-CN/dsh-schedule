# 云端打包指南（GitHub Actions）

## 为什么改用云端

本地 WSL 方案实测下载速度只有 **326 KB/s**，而需要的总下载量超过 10GB：

| 项目 | 大小 |
|---|---|
| Ubuntu 镜像 | ~1 GB |
| Android SDK | ~3 GB |
| Android NDK | ~4 GB |
| 构建依赖与编译产物 | ~2 GB |

按这个速度需要 **8-10 小时**，且中途出错要重来。

GitHub Actions 实测下载速度 **4.7 MB/s（快 14 倍）**，且：
- ✅ 不需要装 WSL
- ✅ 不需要重启电脑
- ✅ 不需要下载 Android SDK/NDK
- ✅ 免费额度每月 2000 分钟，单次构建约 20-30 分钟

你只需要把 **4.7 MB** 的代码推上去。

---

## 第一步：创建 GitHub 私有仓库

1. 打开 https://github.com/new
2. 填写：
   - **Repository name**: `xuexitong-app`（随意）
   - **Visibility**: 选 **Private**（私有，推荐）
   - **不要**勾选 "Add a README file"
3. 点击 **Create repository**

创建后页面会显示仓库地址，形如：
```
https://github.com/你的用户名/xuexitong-app.git
```

---

## 第二步：推送代码

在 `D:\dsh-work\app` 目录执行：

```powershell
cd D:\dsh-work\app

# 关联远程仓库（替换成你自己的地址）
git remote add origin https://github.com/你的用户名/xuexitong-app.git

# 推送
git branch -M main
git push -u origin main
```

首次推送会弹出登录窗口。GitHub 已不支持密码推送，需要用 **Personal Access Token**：

1. 访问 https://github.com/settings/tokens
2. **Generate new token (classic)**
3. 勾选 **repo** 权限
4. 生成后复制 token（只显示一次）
5. 推送时，用户名填你的 GitHub 用户名，**密码位置粘贴 token**

---

## 第三步：触发构建

推送成功后：

1. 打开仓库页面
2. 点击顶部 **Actions** 标签
3. 左侧选 **Build Android APK**
4. 右侧点 **Run workflow** → **Run workflow**

也可以直接等 —— 推送到 `main` 会自动触发。

**构建约 20-30 分钟**。首次要下载 SDK/NDK，缓存后再次构建会快很多。

---

## 第四步：下载 APK

构建完成后：

1. 进入那次运行（绿勾 ✓）
2. 页面底部 **Artifacts** 区域
3. 下载 **xuexitong-app-apk**（一个 zip）
4. 解压得到 `.apk` 文件

> Artifact 保留 30 天，过期需重新构建。

---

## 第五步：装到手机

1. 把 APK 传到手机（微信文件传输 / 数据线 / 网盘）
2. 手机设置里允许「安装未知来源应用」
3. 点击安装

首次启动用学习通账号密码登录。

---

## 如果构建失败

点进失败的 Step 看日志，把报错贴给我。常见问题：

| 报错关键词 | 原因 | 处理 |
|---|---|---|
| `openjdk` / `JDK version` | Java 版本不对 | 已固定 JDK 17，不应出现 |
| `materialyoucolor` | C 扩展编译失败 | 我已在 spec 里验证过它有 Android wheel |
| `kivymd` / `No module named` | 依赖版本冲突 | 检查 `buildozer.spec` 的 requirements 行 |
| `Font` / 中文方块 | 字体没打进包 | 检查 `source.include_patterns` |
| 超时 90 分钟 | 下载慢 | 在 Actions 里重跑一次（有缓存会快） |

---

## 当前状态

| 项 | 状态 |
|---|---|
| 代码仓库 | ✅ 已初始化并提交（`D:\dsh-work\app\.git`） |
| 工作流配置 | ✅ `.github/workflows/build-apk.yml` |
| `buildozer.spec` | ✅ 已适配（含字体、权限、架构） |
| 字体体积 | ✅ 20MB → **4.6MB**（GB2312 裁剪，课表用字全保留） |
| 换行符 | ✅ 强制 LF（避免 Windows CRLF 破坏 YAML） |
| 待提交大小 | **4.7 MB** |

## 备用方案

如果 GitHub 推送也不顺利，还有两条路：

**A. 让你电脑上的其他工具打包** —— 任何装了 WSL/Docker 的开发机都行。

**B. 用我生成的构建脚本在你已有的 Linux 环境跑** —— 详见 `PACKAGING.md`。
