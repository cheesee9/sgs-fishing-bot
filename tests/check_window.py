"""在真实 WebView2 窗口中检查页面与 Python 的通信，数据写入临时目录。"""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import webview

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
from test_desktop import VirtualBot


def until(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.08)
    raise TimeoutError(f"检查超时，条件位于第 {predicate.__code__.co_firstlineno} 行")


def check_window(config_file):
    create, start = webview.create_window, webview.start
    failures = []

    def exercise():
        window = webview.windows[0]
        js = window.evaluate_js

        def change_hold(value):
            js(f"""
                (() => {{
                    const input = document.getElementById('hold_ms')
                    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
                    setter.call(input, '{value}')
                    input.dispatchEvent(new Event('input', {{ bubbles: true }}))
                }})()
            """)
            until(lambda: (window.state.get("draft") or {}).get("timing", {}).get("hold_ms") == str(value))

        try:
            assert window.events.loaded.wait(15)
            until(lambda: js("document.querySelectorAll('[role=tab]').length") == 7)
            assert js("document.querySelector('h1').textContent") == "钓鱼控制台"
            print("WebView2 页面已加载", js("[innerWidth,innerHeight,document.documentElement.scrollHeight]"))
            assert js("Array.from(document.querySelectorAll('.topbar button'), b => b.ariaLabel)") == [
                "使用说明", "切换到深色模式",
            ]
            js("""document.querySelector('[aria-label="切换到深色模式"]').click()""")
            until(lambda: js("document.documentElement.classList.contains('dark')"))
            js("""document.querySelector('[aria-label="切换到浅色模式"]').click()""")
            until(lambda: js("!document.documentElement.classList.contains('dark')"))
            print("顶部按钮和主题切换已验证")
            js("""document.querySelector('[aria-label="使用说明"]').click()""")
            until(lambda: js("!!document.querySelector('[role=dialog] code')"))
            assert js("document.querySelector('[role=dialog] code').textContent") == str(config_file.with_name("adb.exe"))
            js("""document.querySelector('[data-slot="dialog-close"]').click()""")
            until(lambda: js("!document.querySelector('[role=dialog]')"))
            print("ADB 路径显示已验证")
            change_hold(2510)
            js("""document.querySelector('.params .panel-footer [data-variant="default"]').click()""")
            until(lambda: window.state.get("draft") is None)
            assert json.loads(config_file.read_text())["timing"]["hold_ms"] == 2510
            print("配置保存已验证")
            until(lambda: js("!document.querySelector('.action').disabled"))
            js("""document.querySelector('.params .panel-footer [data-variant="ghost"]').click()""")
            until(lambda: js("!!document.querySelector('[role=dialog]')"))
            js("""document.querySelector('[role=dialog] [data-variant="default"]').click()""")
            until(lambda: js("document.getElementById('hold_ms').value === '2300'"))
            until(lambda: js("!document.querySelector('.action').disabled"))
            assert not js("!!document.querySelector('[role=alert]')")
            assert json.loads(config_file.read_text())["timing"]["hold_ms"] == 2300
            print("保存后立即恢复默认已验证")
            js("document.querySelector('.action').click()")
            until(lambda: js("!!document.querySelector('.phase.running')"))
            assert not js("!!document.querySelector('[role=alert]')")
            js("document.querySelector('.action').click()")
            until(lambda: js("!!document.querySelector('.phase.stopped')"))
            print("模拟任务启停已验证")
            change_hold(2740)
        except Exception as exc:
            failures.append(exc)
            print(js("document.body.innerText.slice(0,600)"))
        finally:
            window.destroy()

    with (
        patch.object(webview, "create_window", side_effect=lambda *a, **kw: create(*a, **kw, hidden=True)),
        patch.object(webview, "start", side_effect=lambda **kw: start(exercise, **kw)),
        patch.object(app, "find_adb", return_value=str(config_file.with_name("adb.exe"))),
        patch.object(app, "FishingBot", VirtualBot),
        patch.object(app, "config_path", return_value=str(config_file)),
    ):
        app.main()

    if failures:
        raise failures[0]
    assert json.loads(config_file.read_text())["timing"]["hold_ms"] == 2740
    assert json.loads(config_file.read_text())["adb_path"] == str(config_file.with_name("adb.exe"))
    assert list(config_file.parent.iterdir()) == [config_file]
    print("关闭窗口自动保存已验证")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check_window(Path(directory) / "config.json")
