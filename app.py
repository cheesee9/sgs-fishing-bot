"""阿超钓鱼助手的桌面窗口与本地 Python 接口。"""
import os
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "tools"))

from bot import FishingBot, config_path, default_config
from mumu import AdbError, find_adb
from settings import GROUPS, InvalidField, read_settings, remember_adb, validate, write_settings


class DesktopApi:
    """公开方法直接供本地页面调用。pywebview 会在独立线程上执行每次调用。"""

    def __init__(self):
        self._path = Path(config_path())
        self._lock = threading.RLock()
        self._messages = deque(maxlen=600)
        self._bot = None
        self._phase = "idle"
        self._started = None
        self._elapsed = self._cycles = self._actions = 0
        self._target = 10
        self._warning = None
        self._adb_path = None

    def _log(self, text):
        with self._lock:
            self._messages.append([time.strftime("%H:%M:%S"), str(text).strip()])

    def _detect_adb(self):
        try:
            path = find_adb(self._adb_path)
        except AdbError as exc:
            self._adb_path = None
            self._log(f"! {exc}")
            return str(exc)
        if path != self._adb_path:
            self._log(f"已识别 MuMu ADB · {path}")
        self._adb_path = path
        return None

    def initialize(self):
        with self._lock:
            config, warning = read_settings(self._path)
            cached = config.pop("adb_path", None)
            self._adb_path = cached
            self._detect_adb()
            if self._adb_path and self._adb_path == cached:
                self._log(f"已载入 MuMu ADB · {cached}")
            if not self._path.exists():
                try:
                    write_settings(self._path, config, self._adb_path)
                    self._log("已创建默认配置 config.json")
                except OSError as exc:
                    warning = f"配置文件创建失败，{exc}"
            elif not warning:
                self._log("已加载本地配置 config.json")
                if self._adb_path and self._adb_path != cached:
                    try:
                        remember_adb(self._path, self._adb_path)
                    except (OSError, ValueError) as exc:
                        self._log(f"! ADB 路径仅本次有效，未能记住路径，{exc}")
            self._warning = warning
            if warning:
                self._log(f"! {self._warning}")
            if self._phase == "idle" and self._adb_path and not warning:
                self._log("准备就绪，等待开始钓鱼")
            return {
                "groups": GROUPS,
                "config": config,
                "warning": self._warning,
                "defaults": default_config(),
                "status": self.poll(),
            }

    def poll(self):
        with self._lock:
            if self._bot is not None:
                self._cycles, self._actions = self._bot.cycles, self._bot.actions
            elapsed = self._elapsed if self._started is None else time.monotonic() - self._started
            messages = list(self._messages)
            self._messages.clear()
            return {
                "phase": self._phase,
                "adbPath": self._adb_path,
                "target": self._target,
                "cycles": self._cycles,
                "actions": self._actions,
                "seconds": int(elapsed),
                "messages": messages,
            }

    def open_config(self):
        try:
            if not self._path.exists():
                write_settings(self._path, default_config(), self._adb_path)
            try:
                subprocess.Popen(["notepad.exe", str(self._path)])
            except OSError:
                os.startfile(self._path)
            return {}
        except OSError as exc:
            return {"error": f"打开配置失败，{exc}"}

    def _save(self, draft, *, explicit=False):
        with self._lock:
            if self._warning and not explicit:
                return {"error": self._warning}
            try:
                config = validate(draft)
                write_settings(self._path, config, self._adb_path)
            except InvalidField as exc:
                return {"error": str(exc), "field": exc.field}
            except OSError as exc:
                return {"error": f"保存配置失败，{exc}"}
            self._warning = None
            if explicit:
                self._log("参数已保存，下次启动任务时生效")
            return {"config": config}

    def save(self, draft):
        return self._save(draft, explicit=True)

    def start(self, cycles, draft):
        with self._lock:
            if self._started is not None:
                return {"error": "已有任务在运行"}
            if type(cycles) is not int or not 1 <= cycles <= 999:
                return {"error": "目标轮次应为 1 到 999 之间的整数"}
            error = self._detect_adb()
            if error:
                return {"error": error}
            result = self._save(draft)
            if "error" in result:
                return result
            self._target = cycles
            self._cycles = self._actions = 0
            self._started = time.monotonic()
            self._phase = "connecting"
            self._log(f"开始任务，目标 {cycles} 轮，正在连接模拟器…")
            task_config = {**result["config"], "adb_path": self._adb_path}
            threading.Thread(target=self._work, args=(task_config,), daemon=True).start()
            return result

    def _work(self, config):
        final = "stopped"
        try:
            bot = FishingBot(logger=self._log, config=config)
            with self._lock:
                if self._phase == "stopping":
                    bot.stop()
                    return
                self._bot = bot
            height, width = bot.m.shot().shape[:2]
            self._log(f"设备 {bot.m.serial} · 画面 {width} × {height}")
            if (width, height) != (1600, 900):
                raise ValueError("请先将模拟器分辨率设为 1600 × 900")
            with self._lock:
                if self._phase == "stopping":
                    return
                self._phase = "running"
            bot.run(max_cycles=self._target)
            if bot.cycles >= self._target:
                final = "completed"
        except Exception as exc:
            final = "error"
            self._log(f"✗ {exc}")
        finally:
            with self._lock:
                if self._bot is not None:
                    self._cycles, self._actions = self._bot.cycles, self._bot.actions
                    self._bot = None
                self._phase = "stopped" if self._phase == "stopping" else final
                self._elapsed = time.monotonic() - self._started
                self._started = None

    def stop(self):
        with self._lock:
            if self._started is not None and self._phase != "stopping":
                self._phase = "stopping"
                self._log("收到停止指令，正在结束任务…")
                if self._bot is not None:
                    self._bot.stop()
        return {}


def main():
    import webview

    page = HERE / "frontend" / "dist" / "index.html"
    if not page.exists():
        raise SystemExit("请先在 frontend 目录执行 npm ci 和 npm run build")
    api = DesktopApi()
    width, height = 1140, 828
    if sys.platform == "win32":
        primary = next((s for s in webview.screens if s.x == s.y == 0), None)
        if primary and primary.frame:
            width = max(760, min(width, primary.frame.Width - 24))
            height = max(600, min(height, primary.frame.Height - 24))
    window = webview.create_window(
        "阿超钓鱼助手", html=page.read_text(encoding="utf-8"), js_api=api,
        width=width, height=height, min_size=(760, 600), text_select=True,
        background_color="#f5f7f7",
    )

    def on_closing():
        api.stop()
        draft = window.state.get("draft")
        if draft is not None:
            api._save(draft)

    window.events.closing += on_closing
    icon = HERE / "frontend" / "app.ico"
    webview.start(
        gui="edgechromium" if sys.platform == "win32" else None,
        icon=str(icon) if icon.exists() else None,
    )


if __name__ == "__main__":
    main()
