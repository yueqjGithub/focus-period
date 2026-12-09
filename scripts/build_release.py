from importlib.metadata import distribution
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from focus_tray import app_icon


def main():
    windows = sys.platform == "win32"
    if not windows and sys.platform != "darwin":
        raise SystemExit("Build Windows packages on Windows and macOS packages on macOS.")
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64"}[platform.machine().lower()]
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    build, dist = ROOT / "build", ROOT / "dist"
    build.mkdir(exist_ok=True)
    icon = build / ("focus.ico" if windows else "focus.icns")
    app_icon().save(icon)
    notices = build / "third-party-notices"
    notices.mkdir(exist_ok=True)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copyfile(python_license, notices / "Python-LICENSE.txt")
    for package in ("pillow", "psutil", "pystray", "six", "tkinterdnd2"):
        dependency = distribution(package)
        for file in dependency.files or ():
            if "licenses" in file.parts or file.name.lower().startswith(("license", "copying", "notice")):
                source = dependency.locate_file(file)
                if source.is_file():
                    shutil.copyfile(source, notices / f"{package}-{file.name}")
    backend = "win32" if windows else "darwin"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
        "--name", "FocusPeriod", "--icon", str(icon), "--osx-bundle-identifier",
        "local.focus-period.desktop", "--add-data", f"{notices}:third-party-notices", "--hidden-import",
        f"pystray._{backend}", "--exclude-module", "pytest", "--workpath", str(build),
        "--specpath", str(build), "--distpath", str(dist), str(ROOT / "focus.py"),
    ], cwd=ROOT, check=True)

    archive = dist / f"FocusPeriod-v{version}-{'windows' if windows else 'macos'}-{arch}"
    if windows:
        shutil.make_archive(str(archive), "zip", root_dir=dist, base_dir="FocusPeriod")
    else:
        subprocess.run([
            "ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
            str(dist / "FocusPeriod.app"), f"{archive}.zip",
        ], check=True)
    print(f"{archive}.zip")


if __name__ == "__main__":
    main()
