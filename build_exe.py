"""在 Windows 上编译前端并验证桌面窗口，通过后生成单文件 EXE。"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def main():
    if sys.platform != "win32":
        raise SystemExit("请在 Windows 上打包。")
    run("npm.cmd", "--prefix", "frontend", "run", "build")
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests")
    run(sys.executable, "tests/check_window.py")
    run(
        sys.executable, "-m", "PyInstaller",
        "--onefile", "--windowed", "--name", "阿超钓鱼助手",
        "--distpath", ".", "--workpath", "build/pack", "--specpath", "build",
        "--paths", "tools", "--icon", str(ROOT / "frontend/app.ico"),
        "--add-data", f"{ROOT / 'frontend/dist'}:frontend/dist",
        "--add-data", f"{ROOT / 'tpl'}:tpl",
        str(ROOT / "app.py"),
    )


if __name__ == "__main__":
    main()
