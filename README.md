# 专注时段

> **下载 [Release](https://github.com/yueqjGithub/focus-period/releases/latest) 里的 ZIP，解压就能用，无需安装 Python 或 uv。只有从源码运行时才需要 Python 和 uv，uv 可以自动准备 Python。**

专注计时助手，面向 Windows 10、Windows 11 和 macOS。

## 下载发行版

在 Release 页面展开 **Assets**，按系统下载下表中的 ZIP。

| 系统 | 下载文件 | 解压后 |
| --- | --- | --- |
| Windows 10 / 11（x64） | `*-windows-x64.zip` | 保留整个解压文件夹，双击 `FocusPeriod.exe` |
| macOS（Apple 芯片） | `*-macos-arm64.zip` | 将 `FocusPeriod.app` 移到「应用程序」，再打开 |
| macOS（Intel 芯片） | `*-macos-x64.zip` | 将 `FocusPeriod.app` 移到「应用程序」，再打开 |

发布包没有做 Windows 代码签名或 macOS 公证，系统首次打开时可能提示确认。每个 Release 会提供 `SHA256SUMS.txt`。

## 从源码运行

- **Windows**：安装 uv 后双击 `Start.cmd`。从旧版升级时，先退出旧版窗口。
- **macOS**：安装 uv 后，在终端进入项目目录，执行 `uv run --python 3.13 python focus.py`。Intel Mac 使用带 Tcl/Tk 8.6 的 Python；如果所选 Python 缺少 Tk，可用 `python -m tkinter` 检查。
- **Linux**：可在带 Tk 的图形桌面尝试执行 `uv run python focus.py`。桌面拖放和登录自启依赖发行版的桌面环境。

首次启动时，uv 会准备 Python 3.13 和项目依赖。之后可以勾选「登录时启动」，下次登录后应用会最小化启动。取消勾选即可关闭自启。

## 使用

1. 在「受限应用」中加入需要限制的娱乐应用。Windows 支持拖入 `.exe` 或 `.lnk`，macOS 支持从 Finder 拖入 `.app`。也可以输入完整路径或使用「浏览」。
2. 设置时长。默认 25 分钟，可输入 **15 到 1440 分钟**。旧版保存的时长如果低于 15 分钟，会自动调整到 15 分钟。
3. 点击「开始专注」。助手先检查并结束名单中已运行的应用，再收起主面板，显示可拖动的半透明圆角倒计时。
4. 时间到后立即解除应用限制。完成面板显示「恭喜你又进步了」，点击「展开主面板」继续。

源码版把设置保存在项目目录的 `settings.json`。发布包把设置保存在当前用户的数据目录中，Windows 使用 `%LOCALAPPDATA%\FocusPeriod`，macOS 使用 `~/Library/Application Support/FocusPeriod`。源码版和发布版各自保存名单。

## 托盘与菜单栏

程序启动后会在 Windows 通知区域显示图标，也可能收在任务栏的折叠区。macOS 入口位于屏幕顶部菜单栏。关闭主窗口后，可从图标重新打开；计时期间，图标会唤回倒计时浮窗。专注结束后，可以从图标菜单退出程序。Linux 上的托盘图标取决于桌面环境。

## 应用限制

限制仅在专注计时期间有效。助手会结束当前用户启动的、路径与名单匹配的进程，请先保存受限应用中的工作。权限较高的进程可能无法结束。

添加应用时会同时登记可确认的关联可执行文件。Windows 会识别 WeGame 版《英雄联盟》的启动器、大厅和对局程序，并尝试用同一目录范围内的产品与发行商信息匹配其他应用。macOS 会查找应用包内的辅助程序。已发现的路径会分别显示在名单中，可单独移除。无法识别的路径仍可手动添加。网页和网址快捷方式不在限制范围内。

## 构建和发布

在 Windows 或 macOS 执行 `uv run --locked python scripts/build_release.py`，ZIP 会生成在 `dist/`。发布新版本时，更新 `pyproject.toml` 的版本号并执行 `uv lock`，提交后推送匹配的 Git 标签（例如 `v0.2.0`）。GitHub Actions 会在三个平台构建完成后发布 ZIP 和校验文件。
