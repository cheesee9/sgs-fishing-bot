"""桌面面板的字段定义和配置校验。数值类型与默认值以 bot 为准。"""
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from bot import default_config


# 分组、名称、字段（键、显示名、单位）
GROUPS = [
    ("timing", "时序", [
        ("cast_to_lift_ms", "抛竿到提竿", "ms"),
        ("lift_to_hold_ms", "提竿到长按", "ms"),
        ("hold_ms", "开局长按收线", "ms"),
        ("adjust_every_ms", "读图微调间隔", "ms"),
        ("cast_verify_ms", "抛竿后校验等待", "ms"),
        ("settle_timeout_s", "结算超时", "s"),
    ]),
    ("freq", "频率", [
        ("swing_period_ms", "摆杆间隔", "ms"),
        ("reel_swipe_ms", "收线上滑间隔", "ms"),
        ("click_per_sec", "主力点击频率", "次/秒"),
        ("click_ms", "单次点击时长", "ms"),
        ("swing_ms", "摆杆滑动时长", "ms"),
        ("swing_dx", "左右摆杆幅度", "px"),
    ]),
    ("comp", "补偿", [
        ("enabled", "启用力度补偿", ""),
        ("high_px", "偏高阈值", "px"),
        ("low_px", "偏低阈值", "px"),
        ("pause_s", "降压停手时长", "s"),
        ("pause_cooldown_s", "降压冷却时间", "s"),
        ("boost_cps", "增压频率（0 关闭）", "次/秒"),
        ("boost_s", "增压时长", "s"),
    ]),
    ("taps", "点击坐标", [
        ("lift", "提竿按钮", ""),
        ("reel", "收线按钮", ""),
        ("again", "再钓一次", ""),
        ("cast_tap", "开始钓鱼", ""),
        ("bait_icon", "鱼饵图标", ""),
        ("swing_center", "摆杆盘中心", ""),
    ]),
    ("swipes", "滑动轨迹", [
        ("cast", "抛竿上滑", ""),
        ("reel", "收线上滑", ""),
    ]),
    ("bar", "力度条", [
        ("thr_line", "阈值竖线位置", "px"),
        ("safe_max", "安全上限位置", "px"),
    ]),
    ("thr", "阈值", [
        ("tpl", "模板匹配阈值", ""),
        ("panel_cream", "鱼饵面板判定", ""),
    ]),
]


class InvalidField(ValueError):
    def __init__(self, section, key, message):
        super().__init__(message)
        self.field = f"{section}.{key}"


def _number(raw, integer):
    if isinstance(raw, bool):
        raise ValueError
    number = float(raw)
    if not math.isfinite(number) or number < 0 or (integer and not number.is_integer()):
        raise ValueError
    return int(number) if integer else number


def validate(draft):
    result = default_config()
    for section, title, fields in GROUPS:
        for key, label, _ in fields:
            default = result[section][key]
            try:
                raw = draft[section][key]
                if isinstance(default, list):
                    if not isinstance(raw, list) or len(raw) != len(default):
                        raise ValueError
                    value = [_number(item, True) for item in raw]
                    for i in range(0, len(value) - 1, 2):
                        if value[i] >= 1600 or value[i + 1] >= 900:
                            raise ValueError
                elif isinstance(default, bool):
                    if not isinstance(raw, bool):
                        raise ValueError
                    value = raw
                else:
                    integer = isinstance(default, int) and key != "settle_timeout_s"
                    value = _number(raw, integer)
                    if section == "thr" and value > 1:
                        raise ValueError
                    if key in ("click_per_sec", "swing_period_ms", "adjust_every_ms") and not value:
                        raise ValueError
                result[section][key] = value
            except (KeyError, ValueError, TypeError, OverflowError):
                if isinstance(default, list):
                    hint = "坐标需在 1600 × 900 内，时长需为非负整数"
                elif section == "thr":
                    hint = "请输入 0 到 1 之间的数值"
                elif key in ("click_per_sec", "swing_period_ms", "adjust_every_ms"):
                    hint = "请输入正数" if key == "click_per_sec" else "请输入正整数"
                elif isinstance(default, int) and key != "settle_timeout_s":
                    hint = "请输入非负整数"
                else:
                    hint = "请输入有效的非负数"
                raise InvalidField(section, key, f"{title} · {label}，{hint}") from None
    return result


def read_settings(path: Path):
    cfg = default_config()
    if not path.exists():
        return cfg, None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError
    except (OSError, ValueError):
        return cfg, "无法读取 config.json，已显示默认参数。请检查原文件或确认后保存。"

    warnings = []
    for section, title, _ in GROUPS:
        values = data.get(section, {})
        if isinstance(values, dict):
            cfg[section].update(values)
        else:
            warnings.append(title)

    # 损坏的字段不能让其余组丢失。用户确认前，不把回退值写回原文件。
    defaults = default_config()
    while True:
        try:
            config = validate(cfg)
            break
        except InvalidField as exc:
            section, key = exc.field.split(".")
            cfg[section][key] = defaults[section][key]
            warnings.append(str(exc).split("，")[0])
    if warnings:
        return config, f"以下参数无效，已显示默认值，请确认后保存。{'、'.join(warnings)}"
    if isinstance(data.get("adb_path"), str):
        config["adb_path"] = data["adb_path"]
    return config, None


def write_settings(path: Path, config, adb_path=None):
    if adb_path:
        config = {**config, "adb_path": adb_path}
    # 同目录原子替换，写入中途失败时保留旧配置。
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
            temp = Path(f.name)
            json.dump(config, f, ensure_ascii=False, indent=4, allow_nan=False)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def remember_adb(path: Path, adb_path):
    """首次定位或安装位置变更时只更新路径，保留已有参数和额外字段。"""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("配置文件格式错误")
    write_settings(path, data, adb_path)
