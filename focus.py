import argparse
import contextlib
import getpass
import json
import math
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import psutil
from PIL import ImageTk
from tkinterdnd2 import DND_FILES, TkinterDnD

from focus_tray import FocusTray, app_icon


ROOT = Path(__file__).resolve().parent
FROZEN = getattr(sys, "frozen", False)
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
if not FROZEN:
    DATA_DIR = ROOT
elif WINDOWS:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "FocusPeriod"
elif MAC:
    DATA_DIR = Path.home() / "Library/Application Support/FocusPeriod"
else:
    DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "FocusPeriod"
SETTINGS = DATA_DIR / "settings.json"
MIN_MINUTES, MAX_MINUTES = 15, 1440
LEAGUE_PROGRAMS = (
    "WeGameLauncher/launcher.exe",
    "LeagueClient/LeagueClient.exe",
    "LeagueClient/LeagueClientUx.exe",
    "LeagueClient/LeagueClientUxRender.exe",
    "Game/League of Legends.exe",
)
BG, DARK, TEXT, ACCENT = "#edf4ee", "#234638", "#203c30", "#c7e7c7"
CARD, TIMER_BG, TIMER_BORDER = "#f9fcf7", "#e1f3e3", "#bddbc7"

if WINDOWS:
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    )
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def process_executable(process):
    if not WINDOWS:
        return process.exe()
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process.pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        path = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(path))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        return path.value
    finally:
        kernel32.CloseHandle(handle)


def powershell(command, **values):
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        env={**os.environ, **values}, capture_output=True, check=True, text=True,
        encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW, timeout=12,
    ).stdout.strip()


def executable_path(value):
    path = Path(os.path.expandvars(value.strip().strip('"'))).expanduser()
    if not path.is_absolute():
        raise ValueError("请输入应用的完整路径。")
    path = path.resolve()
    if WINDOWS and path.suffix.lower() == ".lnk":
        target = powershell(
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            "(New-Object -ComObject WScript.Shell).CreateShortcut($env:FOCUS_LINK).TargetPath",
            FOCUS_LINK=str(path),
        )
        if not target or not Path(target).is_absolute():
            raise ValueError("快捷方式必须指向可执行文件。")
        path = Path(target).resolve()
    if MAC and path.suffix.lower() in {".app", ".appex", ".xpc"}:
        bundle = path
        with (bundle / "Contents" / "Info.plist").open("rb") as contents:
            name = plistlib.load(contents).get("CFBundleExecutable")
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError("找不到应用包的主可执行文件。")
        path = (bundle / "Contents" / "MacOS" / name).resolve()
    if not path.is_file() or (WINDOWS and path.suffix.lower() != ".exe") or (
        not WINDOWS and not os.access(path, os.X_OK)
    ):
        raise ValueError("请选择可执行文件或受支持的应用快捷方式。")
    system_roots = ()
    if WINDOWS:
        system_roots = (Path(os.environ.get("WINDIR", r"C:\Windows")).resolve(),)
    elif MAC:
        system_roots = (Path("/System"), Path("/usr/bin"), Path("/bin"), Path("/usr/libexec"))
    if path == Path(sys.executable).resolve() or any(path.is_relative_to(p) for p in system_roots):
        raise ValueError("请选择娱乐应用。系统程序无法加入名单。")
    return str(path)


def windows_companions(path):
    # WeGame's League launcher, lobby and match executables have different product metadata.
    root = path.parent.parent
    league = [root / relative for relative in LEAGUE_PROGRAMS]
    if path in league and league[1].is_file() and league[-1].is_file():
        return [candidate for candidate in league
                if candidate.is_file() and candidate.resolve().is_relative_to(root)]

    root = path.parent
    directories = [root, *(root / name for name in ("bin", "client", "game", "launcher"))]
    candidates = [path]
    for directory in directories:
        for candidate in directory.glob("*.exe"):
            if len(candidates) >= 64:
                break
            if candidate != path and candidate.resolve().is_relative_to(root):
                candidates.append(candidate)
    if len(candidates) == 1:
        return []
    matches = powershell(
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$source = (Get-Item -LiteralPath $env:FOCUS_SOURCE).VersionInfo; "
        "$paths = ConvertFrom-Json -InputObject $env:FOCUS_CANDIDATES; "
        "$matchesByProduct = @(foreach ($candidate in $paths) { "
        "$info = (Get-Item -LiteralPath $candidate -ErrorAction SilentlyContinue).VersionInfo; "
        "if ($source.CompanyName -and $source.ProductName -and "
        "$info.CompanyName -eq $source.CompanyName -and $info.ProductName -eq $source.ProductName) "
        "{ $candidate } }); ConvertTo-Json -InputObject $matchesByProduct -Compress",
        FOCUS_SOURCE=str(path), FOCUS_CANDIDATES=json.dumps([str(item) for item in candidates[1:]]),
    )
    return [Path(item) for item in json.loads(matches)]


def application_paths(value):
    primary = executable_path(value)
    path = Path(primary)
    companions = []
    if WINDOWS:
        try:
            companions = windows_companions(path)
        except (OSError, ValueError, subprocess.SubprocessError):
            return [primary]
    elif MAC:
        bundle = next((parent for parent in path.parents if parent.suffix.lower() == ".app"), None)
        if bundle:
            for folder in ("Helpers", "Frameworks", "PlugIns", "XPCServices", "Library/LoginItems"):
                for candidate in (bundle / "Contents" / folder).glob("*"):
                    if candidate.suffix.lower() in {".app", ".appex", ".xpc"}:
                        companions.append(candidate)
    paths = [primary]
    for companion in companions:
        try:
            candidate = executable_path(str(companion))
            if MAC and not Path(candidate).is_relative_to(bundle):
                continue
            if candidate != primary:
                paths.append(candidate)
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
    return paths


def startup_path():
    if WINDOWS:
        return (Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
                / "FocusPeriod.Desktop.lnk")
    if MAC:
        return Path.home() / "Library/LaunchAgents/local.focus-period.desktop.plist"
    config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config / "autostart/focus-period.desktop"


def set_startup(enabled):
    path = startup_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    python = Path(sys.executable)
    args = ["--minimized"] if FROZEN else [str(ROOT / "focus.py"), "--minimized"]
    working_directory = python.parent if FROZEN else ROOT
    if WINDOWS:
        pythonw = python.with_name("pythonw.exe")
        powershell(
            "$ErrorActionPreference = 'Stop'; "
            "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:FOCUS_LINK); "
            "$link.TargetPath = $env:FOCUS_PYTHON; $link.Arguments = $env:FOCUS_ARGS; "
            "$link.WorkingDirectory = $env:FOCUS_ROOT; $link.WindowStyle = 7; $link.Save()",
            FOCUS_LINK=str(path), FOCUS_PYTHON=str(pythonw if pythonw.exists() else python),
            FOCUS_ARGS=subprocess.list2cmdline(args), FOCUS_ROOT=str(working_directory),
        )
    elif MAC:
        path.write_bytes(plistlib.dumps({
            "Label": "local.focus-period.desktop",
            "ProgramArguments": [str(python), *args],
            "WorkingDirectory": str(working_directory), "RunAtLoad": True,
            "LimitLoadToSessionType": "Aqua",
        }))
    else:
        def quote(arg):
            escaped = str(arg).replace("\\", "\\\\\\\\").replace('"', '\\\\"')
            escaped = escaped.replace("`", "\\\\`").replace("$", "\\\\$").replace("%", "%%")
            return f'"{escaped}"'

        command = " ".join(map(quote, [python, *args]))
        path.write_text(f"[Desktop Entry]\nType=Application\nName=Focus Period\nExec={command}\n",
                        encoding="utf-8")


def load_settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
        minutes, apps = data["Minutes"], data["Apps"]
        if type(minutes) is not int or not isinstance(apps, list):
            raise ValueError("invalid settings")
        minutes = min(MAX_MINUTES, max(MIN_MINUTES, minutes))
        return minutes, [path for path in apps if isinstance(path, str) and Path(path).is_absolute()]
    except FileNotFoundError:
        return 25, []
    except (OSError, ValueError, KeyError, TypeError):
        return 25, []


def save_settings(minutes, paths):
    temp = SETTINGS.with_suffix(".json.tmp")
    temp.write_text(json.dumps({"Minutes": minutes, "Apps": paths}, ensure_ascii=False),
                    encoding="utf-8")
    temp.replace(SETTINGS)


def restrict_apps(paths, username, *, wait_for_exit=False):
    targets = {os.path.normcase(os.path.realpath(path)) for path in paths}
    if not targets:
        return False
    names = {Path(path).name for path in targets}
    denied = False
    terminated = []
    for process in psutil.process_iter(["name", "username"]):
        try:
            info = process.info
            if process.pid == os.getpid() or info["username"] != username:
                continue
            path = os.path.normcase(process_executable(process))
            if path in targets or (
                Path(path).name in names and os.path.normcase(os.path.realpath(path)) in targets
            ):
                process.kill()
                terminated.append(process)
        except (PermissionError, psutil.AccessDenied):
            denied |= os.path.normcase(process.info["name"] or "") in names
        except (OSError, psutil.NoSuchProcess):
            pass
    if wait_for_exit and terminated:
        try:
            _, still_running = psutil.wait_procs(terminated, timeout=1)
            denied |= bool(still_running)
        except psutil.AccessDenied:
            denied = True
    return denied


class FocusApp:
    def __init__(self, root, minimized=False):
        self.root = root
        self.root.title("专注时段")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.deadline = None
        self.tray = None
        self.username = psutil.Process().username() or getpass.getuser()
        minutes, self.paths = load_settings()
        self.minutes = tk.StringVar(value=str(minutes))
        self.startup = tk.BooleanVar(value=startup_path().exists())
        self.notice = tk.StringVar()
        self.show_main()
        if minimized:
            self.root.iconify()

    def panel(self, width, height, color, compact=False):
        self.root.withdraw()
        for child in self.root.winfo_children():
            child.destroy()
        self.root.overrideredirect(compact)
        self.root.attributes("-topmost", compact)
        self.root.attributes("-alpha", 0.93 if compact else 1.0)
        if WINDOWS:
            self.root.attributes("-transparentcolor", color if compact else "")
        elif MAC:
            self.root.attributes("-transparent", compact)
        self.root.resizable(False, False)
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2
        self.root.geometry(f"{width}x{height}+{max(x, 0)}+{max(y, 0)}")
        frame = tk.Frame(self.root, bg=color, padx=0 if compact else 24, pady=0 if compact else 20)
        frame.pack(fill="both", expand=True)
        self.root.deiconify()
        return frame

    def show_main(self):
        body = self.panel(610, 510, BG)
        tk.Label(body, text="专注时段", bg=BG, fg=TEXT,
                 font=("TkDefaultFont", 25, "bold")).pack(anchor="w")
        controls = tk.Frame(body, bg=BG, pady=14)
        controls.pack(fill="x")
        tk.Label(controls, text="专注分钟", bg=BG).pack(side="left")
        tk.Spinbox(controls, from_=MIN_MINUTES, to=MAX_MINUTES, width=6,
                   textvariable=self.minutes).pack(side="left", padx=8)
        tk.Button(controls, text="开始专注", command=self.begin, bg=ACCENT).pack(side="left", padx=8)
        tk.Checkbutton(controls, text="登录时启动", variable=self.startup,
                       command=self.toggle_startup, bg=BG).pack(side="right")
        card = tk.Frame(body, bg=CARD, padx=14, pady=12,
                        highlightthickness=1, highlightbackground="#d8e7db")
        card.pack(fill="both", expand=True)
        tk.Label(card, text="受限应用", bg=CARD, fg=TEXT,
                 font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        hint = "拖入 .exe 或 .lnk，或输入完整路径。" if WINDOWS else (
            "从 Finder 拖入 .app，或输入完整路径。" if MAC else "拖入可执行文件，或输入完整路径。"
        )
        tk.Label(card, text=hint, bg=CARD, fg="#496759").pack(anchor="w", pady=(3, 7))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", pady=(0, 8))
        entry = tk.Entry(row)
        entry.pack(side="left", expand=True, fill="x")
        entry.bind("<Return>", lambda _: self.add_paths([entry.get()]))
        tk.Button(row, text="添加", command=lambda: self.add_paths([entry.get()])).pack(side="left", padx=6)
        tk.Button(row, text="浏览", command=self.browse).pack(side="left")
        results = tk.Frame(card, bg=CARD)
        results.pack(fill="both", expand=True)
        scrollbar = tk.Scrollbar(results, orient="horizontal")
        self.listbox = tk.Listbox(results, height=8, activestyle="none", bg="white", fg=TEXT,
                                  relief="flat", highlightthickness=1, highlightbackground="#dae8de",
                                  selectbackground="#c9e6ce", selectforeground=TEXT,
                                  xscrollcommand=scrollbar.set)
        scrollbar.configure(command=self.listbox.xview)
        scrollbar.pack(side="bottom", fill="x")
        self.listbox.pack(fill="both", expand=True)
        for widget in (body, card, entry, self.listbox):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", lambda event: self.add_paths(self.root.tk.splitlist(event.data)))
        self.refresh_list()
        tk.Button(card, text="移除所选", command=self.remove).pack(anchor="w", pady=(8, 0))
        self.notice.set("受限程序只会在专注计时期间被关闭，请先保存工作。")
        tk.Label(body, textvariable=self.notice, bg=BG, fg=TEXT, wraplength=550,
                 justify="left").pack(anchor="w", pady=(10, 0))

    def refresh_list(self):
        self.listbox.delete(0, "end")
        for path in self.paths:
            self.listbox.insert("end", path)

    def duration(self):
        try:
            minutes = int(self.minutes.get())
        except ValueError:
            minutes = 0
        if not MIN_MINUTES <= minutes <= MAX_MINUTES:
            raise ValueError(f"请输入 {MIN_MINUTES} 到 {MAX_MINUTES} 之间的整数分钟。")
        return minutes

    def toggle_startup(self):
        try:
            set_startup(self.startup.get())
            self.notice.set("已开启登录自启。" if self.startup.get() else "已关闭登录自启。")
        except (OSError, subprocess.SubprocessError) as error:
            self.startup.set(startup_path().exists())
            self.notice.set(f"无法更改自启设置：{error}")

    def browse(self):
        selected = (filedialog.askopenfilename(title="选择 .app 应用包", initialdir="/Applications")
                    if MAC else filedialog.askopenfilename(title="选择应用"))
        if selected:
            self.add_paths([selected])

    def add_paths(self, values):
        paths = self.paths.copy()
        existing = {os.path.normcase(path) for path in paths}
        errors = []
        for value in values:
            try:
                for path in application_paths(value):
                    key = os.path.normcase(path)
                    if key not in existing:
                        paths.append(path)
                        existing.add(key)
            except (OSError, ValueError, plistlib.InvalidFileException, subprocess.SubprocessError) as error:
                errors.append(str(error))
        added = len(paths) - len(self.paths)
        if added:
            self.update_paths(paths)
            if self.paths == paths:
                self.notice.set(f"已添加 {added} 个可执行文件。")
        if errors:
            self.notice.set(errors[0])

    def update_paths(self, paths):
        try:
            save_settings(self.duration(), paths)
        except (OSError, ValueError) as error:
            self.notice.set(str(error))
            return
        self.paths = paths
        self.refresh_list()
        self.notice.set("已更新受限应用。")

    def remove(self):
        if selected := self.listbox.curselection():
            self.update_paths([path for index, path in enumerate(self.paths) if index != selected[0]])

    def begin(self):
        if self.deadline is not None:
            return
        try:
            minutes = self.duration()
            save_settings(minutes, self.paths)
        except (OSError, ValueError) as error:
            self.notice.set(str(error))
            return
        self.denied = restrict_apps(self.paths, self.username, wait_for_exit=True)
        self.deadline = time.monotonic() + minutes * 60
        self.show_countdown()
        if self.tray:
            self.tray.refresh()
        self.tick(enforce=False)

    def show_countdown(self):
        width, height, radius = 268, 110, 29
        backing = "#ff00fe" if WINDOWS else ("systemTransparent" if MAC else TIMER_BG)
        body = self.panel(width, height, backing, compact=True)
        self.clock = tk.Canvas(body, bg=backing, highlightthickness=0, cursor="fleur")
        self.clock.pack(fill="both", expand=True)
        edge = 2
        x, y = width - edge, height - edge
        outline = (
            edge, radius, edge, edge, radius, edge, x - radius, edge, x, edge,
            x, radius, x, y - radius, x, y, x - radius, y, radius, y, edge, y,
            edge, y - radius,
        )
        self.clock.create_polygon(outline, smooth=True, splinesteps=24,
                                  fill=TIMER_BG, outline=TIMER_BORDER, width=2)
        self.clock_text = self.clock.create_text(width / 2, height / 2, fill=DARK,
                                                 font=("TkFixedFont", 39, "bold"))
        self.clock.bind("<ButtonPress-1>", self.grab_clock)
        self.clock.bind("<B1-Motion>", self.move_clock)

    def grab_clock(self, event):
        self.drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def move_clock(self, event):
        x = max(0, event.x_root - self.drag_offset[0])
        y = max(0, event.y_root - self.drag_offset[1])
        self.root.geometry(f"+{x}+{y}")

    def tick(self, *, enforce=True):
        remaining = math.ceil(self.deadline - time.monotonic())
        if remaining <= 0:
            self.deadline = None
            self.show_complete()
            if self.tray:
                self.tray.refresh()
            return
        minutes, seconds = divmod(remaining, 60)
        self.clock.itemconfigure(self.clock_text, text=f"{minutes:02d}:{seconds:02d}")
        if enforce:
            self.denied |= restrict_apps(self.paths, self.username)
        self.root.after(400, self.tick)

    def show_complete(self):
        body = self.panel(380, 190, DARK)
        tk.Label(body, text="恭喜你又进步了", bg=DARK, fg="white",
                 font=("TkDefaultFont", 22, "bold")).pack(expand=True)
        if self.denied:
            tk.Label(body, text="部分受限应用未能关闭，请检查运行权限。",
                     bg=DARK, fg="white").pack(pady=(0, 8))
        tk.Button(body, text="展开主面板", command=self.show_main, bg=ACCENT).pack(pady=(0, 8))
        self.root.deiconify()
        self.root.lift()
        self.root.bell()

    def close(self):
        if self.deadline is None:
            if self.tray and self.tray.ready and self.tray.icon.HAS_MENU:
                self.root.withdraw()
            else:
                self.root.destroy()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()


@contextlib.contextmanager
def single_instance():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (DATA_DIR / ".focus.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if WINDOWS:
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minimized", action="store_true")
    parser.add_argument("--check-package", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.check_package:
        import pystray

        root = TkinterDnD.Tk()
        root.withdraw()
        root.destroy()
        args.check_package.write_text("OK\n", encoding="utf-8")
        return
    with single_instance() as acquired:
        if not acquired:
            return
        try:
            root = TkinterDnD.Tk()
        except RuntimeError as error:
            messagebox.showerror("专注时段", f"无法加载文件拖放支持：{error}")
            return
        app = FocusApp(root, minimized=args.minimized)
        image = app_icon()
        with contextlib.suppress(tk.TclError):
            root.iconphoto(True, ImageTk.PhotoImage(image, master=root))
        try:
            app.tray = FocusTray(app, image)
        except (ImportError, OSError):
            app.notice.set("当前桌面无法显示托盘图标。")
        try:
            root.mainloop()
        finally:
            if app.tray:
                app.tray.stop()


if __name__ == "__main__":
    main()
