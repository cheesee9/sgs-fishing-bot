"""
bot.py — 阿超钓鱼自动脚本 v4（纯时序驱动）

设计原则（按用户要求）：
    动作全部由固定节拍驱动，不每帧读图。
    读图只出现在三个点：
        1) 缓慢点击阶段的定时微调（默认每 1000ms 一次）
        2) 斩杀 QTE（只在微调那次读图里顺带判断）
        3) 结算 / 待机 / 鱼饵耗尽（每轮首尾各一次）

对外暴露的四个时序参数（见 DEFAULT_TIMING，可用 -c config.json 或命令行覆盖）：
    cast_to_lift_ms   抛竿后多少毫秒点提竿
    lift_to_hold_ms   提竿后多少毫秒开始长按收线
    hold_ms           长按收线多少毫秒（把力度条顶到阈值线）
    click_per_sec     到竖线后每秒点击几次（缓慢点击）
    adjust_every_ms   缓慢点击阶段每隔多少毫秒读一次图微调

实测数据（2026-11-28 真机）：
    抛竿（上滑）后约 5.7s 出现提竿窗口（竖条 + 提竿钮），窗口约 4s
    提竿钮 / 收线钮 同在右下，约 (1320,722) / (1356,700)
    力度条 x458-1102，阈值竖线 x≈970（上方 ▼），满到 1102 = 拖线
    按住 motionevent 约 +220px/s，松手约 -123px/s
"""
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mumu import MuMu, AdbError, tpl_root


# ---------- 配置加载（exe 同目录 config.json，用户可编辑） ----------
def config_path():
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "config.json")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")


_DEFAULT_JSON = r"""
{
    "timing": {
        "cast_to_lift_ms": 6200,
        "lift_to_hold_ms": 800,
        "hold_ms": 2300,
        "adjust_every_ms": 650,
        "cast_verify_ms": 1200,
        "settle_timeout_s": 30
    },
    "freq": {
        "swing_period_ms": 300,
        "click_per_sec": 4.2,
        "click_ms": 80,
        "swing_ms": 80,
        "swing_dx": 150,
        "reel_swipe_ms": 300
    },
    "comp": {
        "enabled": true,
        "pause_s": 0.5,
        "pause_cooldown_s": 3.0,
        "boost_cps": 4.2,
        "boost_s": 1.0,
        "high_px": 1045,
        "low_px": 950
    },
    "taps": {
        "lift": [
            1320,
            722
        ],
        "reel": [
            1356,
            700
        ],
        "again": [
            1130,
            754
        ],
        "cast_tap": [
            1350,
            679
        ],
        "bait_icon": [
            1103,
            740
        ],
        "swing_center": [
            297,
            661
        ]
    },
    "swipes": {
        "cast": [
            1344,
            760,
            1344,
            360,
            260
        ],
        "reel": [
            1356,
            720,
            1356,
            650,
            50
        ]
    },
    "bar": {
        "thr_line": 970,
        "safe_max": 1085
    },
    "thr": {
        "tpl": 0.72,
        "panel_cream": 0.18
    }
}
"""


def default_config():
    """打包进 exe 的默认参数。直接内嵌 config.json 的内容，
    避免出现「代码里一份、配置文件一份」导致打包后参数不对。"""
    import copy
    return copy.deepcopy(json.loads(_DEFAULT_JSON))


def load_config(path=None):
    """深度合并：文件里缺的键用默认值补齐，坏值不炸。"""
    cfg = default_config()
    p = path or config_path()
    if p and os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                user = json.load(f)
            for sec, val in user.items():
                if sec.startswith("_"):
                    continue
                if isinstance(val, dict) and isinstance(cfg.get(sec), dict):
                    cfg[sec].update(val)
                else:
                    cfg[sec] = val          # 顶层标量键也要收
        except Exception:
            pass
    return cfg


def apply_config(cfg):
    """把配置写进模块级常量，供所有方法使用。"""
    g = globals()
    t, f, c = cfg["timing"], cfg["freq"], cfg["comp"]
    taps, sw, bar, thr = cfg["taps"], cfg["swipes"], cfg["bar"], cfg["thr"]

    g["DEFAULT_TIMING"] = {
        "cast_to_lift_ms": int(t["cast_to_lift_ms"]),
        "lift_to_hold_ms": int(t["lift_to_hold_ms"]),
        "hold_ms": int(t["hold_ms"]),
        "adjust_every_ms": int(t["adjust_every_ms"]),
    }
    g["CAST_VERIFY_S"] = float(t["cast_verify_ms"]) / 1000.0
    g["SETTLE_TIMEOUT"] = float(t["settle_timeout_s"])

    g["SWING_PERIOD_MS"] = int(f["swing_period_ms"])
    g["REEL_SWIPE_MS"] = int(f.get("reel_swipe_ms", 100))
    g["CLICK_CPS"] = float(f["click_per_sec"])
    g["CLICK_MS"] = int(f["click_ms"])
    g["SWING_MS"] = int(f["swing_ms"])
    g["SWING_DX"] = int(f["swing_dx"])
    # 偏高/偏低阈值属于补偿组，GUI「补偿」页可直接改
    g["HIGH_FILL"] = int(c.get("high_px", HIGH_FILL))
    g["LOW_FILL"] = int(c.get("low_px", LOW_FILL))

    g["COMP_ENABLED"] = bool(c.get("enabled", True))
    g["PAUSE_S"] = float(c.get("pause_s", PAUSE_S))
    g["PAUSE_COOLDOWN"] = float(c.get("pause_cooldown_s", PAUSE_COOLDOWN))
    g["BOOST_CPS"] = float(c.get("boost_cps", BOOST_CPS))
    g["BOOST_S"] = float(c.get("boost_s", BOOST_S))

    g["PT_LIFT"] = tuple(taps["lift"])
    g["PT_REEL"] = tuple(taps["reel"])
    g["PT_AGAIN"] = tuple(taps["again"])
    g["PT_CAST_TAP"] = tuple(taps["cast_tap"])
    g["BAIT_ICON"] = tuple(taps["bait_icon"])
    g["SWING_CENTER"] = tuple(taps["swing_center"])

    g["SWIPE_CAST"] = tuple(sw["cast"])
    g["SWIPE_REEL"] = tuple(sw.get("reel", [1356, 720, 1356, 560, 200]))

    g["THR_LINE"] = int(bar["thr_line"])
    g["SAFE_MAX"] = int(bar["safe_max"])

    g["TPL_THR"] = float(thr["tpl"])
    g["PANEL_CREAM_THR"] = float(thr["panel_cream"])


# ---------- 对外暴露的时序参数 ----------
DEFAULT_TIMING = {
    "cast_to_lift_ms": 6200,    # 抛竿后多久点提竿
    "lift_to_hold_ms": 800,     # 提竿后多久开始长按收线
    "hold_ms": 1500,            # 长按收线时长（顶到竖线）
    "click_per_sec": 6.0,       # 竖线处每秒点击次数（基准频率）
    "adjust_every_ms": 650,    # 收线阶段读图间隔（只用于调频率/检斩杀/检箭头）
}

# ---------- 坐标（设备 1600x900） ----------
SWIPE_CAST = (1344, 760, 1344, 360, 260)   # 抛竿 = 上滑
PT_LIFT = (1320, 722)                      # 提竿
PT_REEL = (1356, 700)                      # 收线（长按/点击同点）
PT_AGAIN = (1130, 754)                     # 结算「再钓一次」
PT_CAST_TAP = (1328, 691)                  # 「开始钓鱼」按钮中心（点击式）
BAIT_ICON = (1103, 740)                    # 待机时鱼饵大图标（点它开鱼饵面板）

# 摆杆（收线过程中左下角方向盘）：左滑 / 右滑 一直交替，不设间隔、不读图
SWING_CENTER = (297, 661)
SWING_DX = 150                             # 从中心向左/右滑出距离
SWING_MS = 80                              # 单次滑动时长（再快会触发 adb 注入限流）

# 收线阶段总时长（纯时序，到点就进等结算）
REEL_TOTAL_MS = 110000  # 收线上限 110 秒（游戏单场上限）

# 收线 = 上滑（上滑本身就覆盖了「爆发」进阶，不再需要读图判断箭头）
SWIPE_REEL = (1356, 720, 1356, 650, 50)    # 收线上滑：极短极快，为了上高频

# ---------- 内部实现常量 ----------
LIFT_TAPS = 3            # 到点后连点几次提竿（跨越约 0.4s，抵掉加载抖动）
LIFT_TAP_GAP = 0.18
CLICK_MS = 80            # 「缓慢点击」每次按住时长
SETTLE_TIMEOUT = 45.0    # 等结算超时

BAR_X0, BAR_X1 = 458, 1102
BAR_MID0, BAR_MID1 = 78, 98
THR_LINE = 970           # 阈值竖线
SAFE_MAX = 1085
BAR_MIN_RUN = 40        # 填充段最短连续列数（待机反光 23 / 战斗最短条 45 / 常规 435+）
SWING_PERIOD_MS = 200    # 摆杆间隔（独立节奏，一直摆）
REEL_SWIPE_MS = 100      # 收线上滑间隔（独立节奏，小幅补充）
CLICK_BURST = 1          # 单发即可（press 仅 57ms），批量会让频率设置失效
CLICK_CPS = 3.0          # 主力点击频率（由 config.freq.click_per_sec 覆盖）
COMP_ENABLED = True      # 补偿总开关：降压 + 增压（config 覆盖）
HIGH_FILL = 1045         # 偏高阈值 px（comp.high_px）
LOW_FILL = 950           # 偏低阈值 px（comp.low_px）：降压下界 / 增压上界
PAUSE_S = 0.5            # 降压：暂停点击/上滑的秒数（摆杆继续）
PAUSE_COOLDOWN = 3.0     # 降压：两次暂停最小间隔
BOOST_CPS = 4.2          # 增压：条偏低时启用的点击频率，<=0 关闭增压
BOOST_S = 1.0            # 增压：单次持续秒数，仍偏低会自动续期
MAX_REEL_FRAME_AGE = 1.0  # 超过一秒的截图不用于力度补偿
HOLD_PX_PER_SEC = 220    # 按住收线的实测增速
DECAY_PX_PER_SEC = 123   # 松手等待的实测衰减
SWIPE_ENABLED = True     # 上滑保留：固定时序项
TARGET_FILL = 1002       # 参考：小格中间

TPL_THR = 0.72
SCREEN = (1600, 900)
BAND_HI_ON = 35          # 条 > 竖线+此值(1005) 就降速：爆线约 1045，惯性要吃 40px
START_OVER = 12          # 开局目标 = 竖线+此值（稍微过一点，落在小格内）
SHOT_DELAY_LOSS = 20     # 截图 179ms 期间衰减的量，读到的值要加回这个才是峰值
CAST_VERIFY_S = 1.2      # 抛竿后多久校验是否生效

# ---------- 斩杀去重 ----------
# 提示条会在屏幕上停留约 2.6s，而读图每 650ms 一次 —— 不去重会把同一串点 4 遍。
QTE_SAME_SEQ_COOLDOWN = 3.5   # 同一串序列的冷却（略长于提示条停留时间）
QTE_ANY_COOLDOWN = 2.0        # 任意两次斩杀点击的最小间隔（防字形抖动换串重判；
                              # 从点击开始计时，要盖住「点击耗时 + 一次读图间隔」）
QTE_TAP_GAP = 0.18            # 按序点击间隔
QTE_ERR_LOG_GAP = 5.0         # 识别异常日志限流，别每 650ms 刷屏


def imread_any(path, flags=cv2.IMREAD_COLOR):
    """读图片，兼容中文路径。

    Windows 上 cv2.imread 内部走 ANSI fopen，路径含中文直接返回 None
    （源码方式运行时项目目录就是中文，模板会全部加载失败）。
    np.fromfile + cv2.imdecode 走内存解码，不受路径编码影响。
    """
    try:
        data = np.fromfile(path, dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, flags)


def should_pause(fill, high=None, low=None):
    """降压：条偏高就停手几秒，靠固定衰减压回理想区。

    high_px / low_px 都在 GUI「补偿」页可调。low_px 是降压的下界保护：条必须
    高于它才允许降压；同时它也是增压的上界（低于它就改用增压频率）。
    把它调到 high_px 以上即可整体关掉降压。确定性系统，不按距离算次数。
    """
    hi = HIGH_FILL if high is None else high
    lo = LOW_FILL if low is None else low
    return lo < fill and fill >= hi


def recovery_hold_ms(fill, *, follow_up=False, age=0.0, stalled=False):
    """第一次按低压程度分档，后续只用松开后的新读数估算下一段时长。"""
    ceiling = min(LOW_FILL + 30, HIGH_FILL - 55, SAFE_MAX - 95)
    if follow_up:
        # 复测期间不点按或上滑。通常只计入 0.2 秒以后的部分衰减。
        if fill >= ceiling - 40:
            return 0
        loss = min(30, max(0, int(age * 100) - 20))
        if stalled:
            # 连续两次慢复测都没有明显回升，最多再补 20px 的等待损失。
            loss = min(50, int(age * 100))
        target = min(ceiling + loss, HIGH_FILL - 10, SAFE_MAX - 45)
        duration = (target - fill) * 1000 // HOLD_PX_PER_SEC
        duration = min(900, duration // 50 * 50)
        # 已接近下界且这一小段抵不过再等一帧的衰减，直接恢复增压点击。
        if fill > LOW_FILL - 60 and duration * HOLD_PX_PER_SEC / 1000 <= age * DECAY_PX_PER_SEC:
            return 0
        return duration if duration >= 200 else 0

    margin = min(LOW_FILL - 60, HIGH_FILL - 150, SAFE_MAX - 150) - fill
    if margin < 0:
        return 0
    if margin >= 180:
        return 900
    # 600ms 再预留一个 MOVE 周期（100ms）仍低于目标下界和保护线时，
    # 直接用中档，避免 350ms 的涨幅全被读图等待抵消。
    projected = fill + (600 + 100) * HOLD_PX_PER_SEC / 1000
    if margin >= 90 or projected < min(LOW_FILL, ceiling):
        return 600
    return 350


def find_use_button(img):
    """在鱼饵面板里找第一个真正可点的「使用」按钮。
    关键：第一行往往是「使用中」（当前已选中），它只有文字没有金色填充块
          —— 面积约 2300、宽约 95；真「使用」按钮是整块金色，面积约 10400、宽 170。
    所以按面积 + 宽度过滤，跳过「使用中」。
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (8, 110, 140), (38, 255, 255))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, st, ct = cv2.connectedComponentsWithStats(m, 8)
    cands = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a > 5000 and 140 < w < 250 and 40 < h < 100 and 950 < ct[i][0] < 1250:
            cands.append((int(ct[i][1]), int(ct[i][0])))
    cands.sort()                      # 按 y 从小到大 = 从上到下
    return (cands[0][1], cands[0][0]) if cands else None


# ============================================================
# VisionWorker — 后台线程持续截图+识别
#
# 主线程不再自己 shot() 然后干等 200ms，而是从这里取最新结果。
# 截图期间主线程可以继续排点击命令，逻辑上不被阻塞。
# 注意：adb 是单通道，截图仍占用通道带宽，这里解决的是"主线程空等"。
# ============================================================
import threading


class VisionWorker(threading.Thread):
    def __init__(self, bot, interval_ms=650):
        super().__init__(daemon=True)
        self.bot = bot
        self.interval = max(0.2, interval_ms / 1000.0)
        self.latest = None
        self._stopped = threading.Event()
        self._wake = threading.Event()
        self.count = 0

    def run(self):
        next_warning = 0.0
        while not self._stopped.is_set() and getattr(self.bot, "running", True):
            captured_at = time.perf_counter()
            try:
                # 只缩短维持阶段的截图超时，单帧卡住时尽早重新采样。
                img = self.bot.shot(timeout=2)
                fill = bar_state(img)
                self.latest = (fill, img, captured_at)
                self.count += 1
            except Exception as exc:
                if not self._stopped.is_set() and time.perf_counter() >= next_warning:
                    self.bot.log(f"    ! 收线截图失败（{type(exc).__name__}），重新读图")
                    next_warning = time.perf_counter() + 5
            # 按两次开始截图的时间计间隔，长按结束时可提前唤醒复测。
            elapsed = time.perf_counter() - captured_at
            self._wake.wait(max(0.05, self.interval - elapsed))
            self._wake.clear()

    def request_frame(self):
        self._wake.set()

    def stop(self):
        self._stopped.set()
        self._wake.set()


def cream_ratio(img):
    """鱼饵面板是米色大矩形，用它的占比判断面板开/关。
    实测：待机 0.085~0.099，面板打开 0.232。"""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (15, 15, 140), (40, 95, 255))
    m[:80, :] = 0
    return m.mean() / 255.0


PANEL_CREAM_THR = 0.18   # 米色占比超过这个值 = 鱼饵面板打开（战斗帧实测 ≤0.159）


def bar_state(img):
    """读顶部收线力度条填充右边缘 x。没有条返回 None。

    只信固定窄带 (y78:98 / x458:1102)：力度条是所有地图都一样的 UI。
    不再用全帧米色占比无条件排除 —— 亮色地图和「张力过高」全屏亮光实测
    能把 cream_ratio 拉到 0.24~0.34，但力度条仍清晰可读，旧逻辑会把这些
    关键帧误判成「鱼饵面板打开」直接丢弃读数（实测 3 帧：run2/f0246、
    run2/f0290、demo/f0346，连续高亮段都是 491 列）。
    面板真的打开时战斗 HUD 被盖住，窄带读不到条，靠 BAR_MIN_RUN 自然返回 None。
    """
    band = img[BAR_MID0:BAR_MID1, BAR_X0:BAR_X1]
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    # 判据：力度条是一整段【连续】的高亮高饱和填充。
    # 旧判据用"暗色占比"在夜晚钓点会误判（背景深蓝占比 0.75），已废弃。
    # 实测：新钓点待机最长连续段 23 列（零星反光），真实力度条 435~491 列。
    rv = np.median(hsv[:, :, 2], axis=0)
    rs = np.median(hsv[:, :, 1], axis=0)
    bits = ((rv > 150) & (rs > 85)).astype(np.int8)
    best = cur = 0
    start = best_start = 0
    for i, b in enumerate(bits):
        if b:
            if cur == 0:
                start = i
            cur += 1
            if cur > best:
                best, best_start = cur, start
        else:
            cur = 0
    if best < BAR_MIN_RUN:
        return None                     # 没有连续填充段 → 不是力度条
    # 右边缘 = 从最长连续段起点向右扫，允许累计 ≤25px 间隙的最后一列。
    # 旧写法只取 seg_end+20 以内的高亮列：阈值竖线/刻度会把填充切成两段，
    # 最长段往往是左半段，右半段被整段丢弃 —— 真机实测报 1005、真实右边缘
    # 1059，偏低 54px，条已越过 1045 爆线点，脚本还当它在理想区继续 5/s 加力。
    # 竖线只有几列宽，25px 间隙足够跨过；空槽里的零星反光离主段更远，
    # 会被截断，不会把条读成满的。
    last, gap = best_start + best - 1, 0
    for i in range(best_start + best, len(bits)):
        if bits[i]:
            last, gap = i, 0
        else:
            gap += 1
            if gap > 25:
                break
    return int(last + BAR_X0)


class StopBot(Exception):
    pass


class FishingBot:
    def __init__(self, logger=print, dry=False, timing=None, config=None):
        cfg_in = config if config else load_config()
        apply_config(cfg_in)
        self.m = MuMu(adb_path=cfg_in.get("adb_path"))
        self.log = logger
        self.dry = dry
        self.t = dict(DEFAULT_TIMING)
        if timing:
            self.t.update(timing)
        self.tpl = {}
        for name in ("cast", "start2", "start3", "again", "reel"):
            p = os.path.join(tpl_root(), f"{name}.png")
            img = imread_any(p, cv2.IMREAD_GRAYSCALE)
            if img is None:
                raise FileNotFoundError(f"缺模板 {p}")
            self.tpl[name] = img
        self.cycles = 0
        self.actions = 0
        self.max_cycles = 10
        self.running = True
        self._last_bgr = None
        # 斩杀去重状态：提示条「出现→消失」算一轮，一轮只点一次。
        # 不能只靠序列字符串去重：读错一个字就变新串，会对同一串再点一遍。
        self._qte_last_seq = None
        self._qte_last_at = 0.0
        self._qte_err_at = 0.0
        self._qte_done = False
        self.m.wake()

    # ---------- 基础动作 ----------
    def shot(self, timeout=20):
        img = self.m.shot(timeout=timeout)
        h, w = img.shape[:2]
        if (w, h) != SCREEN:
            raise StopBot(f"画面 {w}x{h} ≠ 1600x900，坐标体系已变（可能切到竖屏界面）")
        self._last_bgr = img
        return img

    def tap(self, pt, ms=50):
        self.actions += 1
        if self.dry:
            return
        self.m.press(pt[0], pt[1], int(ms))

    def hold(self, ms):
        """按住收线 ms。必须走 motionevent（input swipe 原地按住游戏不认）。"""
        self.actions += 1
        if self.dry:
            return
        self.m.press(PT_REEL[0], PT_REEL[1], int(ms))

    def cast(self):
        self.actions += 1
        if self.dry:
            return
        self.m.swipe(*SWIPE_CAST)

    def score(self, gray, name):
        t = self.tpl[name]
        if gray.shape[0] < t.shape[0] or gray.shape[1] < t.shape[1]:
            return 0.0
        return float(cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED).max())

    def is_settle(self, img):
        return self.score(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), "again") >= TPL_THR

    def is_idle(self, img):
        """待机：两个钓点各有不同按钮 —— 老钓点「抛竿」，孟渚泽「开始钓鱼」"""
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return max(self.score(g, "cast"), self.score(g, "start2"),
                   self.score(g, "start3")) >= TPL_THR

    def reel_button_score(self, img):
        """只在右下角收线按钮附近匹配，避免把其他区域的图案当成按钮。"""
        x, y = PT_REEL
        if not (0 <= x < img.shape[1] and 0 <= y < img.shape[0]):
            return 0.0
        radius = 140
        crop = img[max(0, y - radius):y + radius, max(0, x - radius):x + radius]
        return self.score(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), "reel")

    def close_panel(self):
        """关闭鱼饵面板。实测：点鱼饵大图标、BACK 键都关不掉，
        唯一入口是点一个能用的「使用」按钮（读图定位，跳过「使用中」）。"""
        img = self.shot()
        pt = find_use_button(img)
        if pt is not None:
            self.tap(pt, 60)
            time.sleep(1.5)
            if cream_ratio(self.shot()) < PANEL_CREAM_THR:
                return True
        # 没有可用「使用」按钮（鱼饵耗尽）时，点面板外的空白也能关掉
        for blank in ((150, 450), (1500, 450), (800, 860)):
            self.log(f"    → 点面板外空白 {blank} 关闭")
            self.tap(blank, 50)
            time.sleep(1.0)
            if cream_ratio(self.shot()) < PANEL_CREAM_THR:
                return True
        return False

    # ---------- 换鱼饵 ----------
    def change_bait(self):
        """鱼饵耗尽时换饵：点鱼饵大图标开面板 → 从第 1 行起试「使用」。
        用光的那一行会被游戏整行移除，所以按行序试、用“面板是否关闭”做结果校验。"""
        self.log("    → 打开鱼饵面板")
        self.tap(BAIT_ICON, 60)
        time.sleep(1.4)
        img = self.shot()
        if cream_ratio(img) < 0.18:
            self.log("    ! 面板未打开，再点一次")
            self.tap(BAIT_ICON, 60)
            time.sleep(1.5)
            img = self.shot()
            if cream_ratio(img) < 0.18:
                self.log("    ✗ 鱼饵面板打不开")
                return False

        img = self.shot()
        pt = find_use_button(img)
        if pt is None:
            self.log("    ✗ 面板里找不到可用的「使用」按钮 → 真的没有鱼饵了")
            return False
        self.log(f"    → 点「使用」{pt}（读图定位，已跳过「使用中」）")
        self.tap(pt, 60)
        time.sleep(1.6)
        img = self.shot()
        if cream_ratio(img) < PANEL_CREAM_THR:
            self.log("    ✓ 换饵成功")
            return True
        # 再试一次
        pt2 = find_use_button(img)
        if pt2 and pt2 != pt:
            self.log(f"    → 再点「使用」{pt2}")
            self.tap(pt2, 60)
            time.sleep(1.6)
            if cream_ratio(self.shot()) < PANEL_CREAM_THR:
                self.log("    ✓ 换饵成功（第二次）")
                return True
        self.log("    ✗ 换饵失败，面板关不掉")
        return False

    # ---------- 单轮：纯时序 ----------
    def one_cycle(self):
        t = self.t
        t0 = time.perf_counter()
        self._battle_t0 = None
        self._last_fill = None

        # 每轮重置斩杀状态：上一轮若在斩杀后直接结算，可能没读到「提示条消失」帧，
        # 不复位会锁住下一轮，导致整轮斩杀不点。
        import qte
        qte.reset()
        self._qte_done = False

        # --- 1. 抛竿：先上滑，无效再点击（两种钓点按钮操作不同）---
        casted = False
        t_cast = time.perf_counter()
        for kind in ("上滑", "点击", "上滑"):
            t_cast = time.perf_counter()
            self.log(f"  ↑ 抛竿（{kind}）")
            if kind == "上滑":
                self.cast()
            else:
                self.tap(PT_CAST_TAP, 60)
            time.sleep(CAST_VERIFY_S)
            img = self.shot()
            if cream_ratio(img) > PANEL_CREAM_THR:
                # 鱼饵面板 = 换饵流程：默认选第一个可用鱼饵，选完面板自动关
                self.log("  · 鱼饵面板 → 换饵（第一个可用鱼饵）后重试")
                self.close_panel()
                continue
            if not self.is_idle(img):
                casted = True
                self.log(f"  ✓ {kind}生效")
                break
            self.log(f"  ! {kind}无效（按钮还在）")

        if not casted:
            self.log("  ! 上滑和点击都无效 → 判定鱼饵耗尽")
            if self.change_bait():
                t_cast = time.perf_counter()
                self.cast()
                time.sleep(CAST_VERIFY_S)
                if not self.is_idle(self.shot()):
                    casted = True
                    self.log("  ✓ 换饵后上滑生效")
        if not casted:
            raise StopBot("抛竿失败：上滑/点击都无效，换饵也没解决")

        # --- 2. 等提竿窗口（从抛竿时刻起算，扣掉上面校验已用掉的时间）---
        elapsed = time.perf_counter() - t_cast
        wait = max(0.0, t["cast_to_lift_ms"] / 1000.0 - elapsed)
        time.sleep(wait)
        self.log(f"  ✋ 提竿（抛竿后 {t['cast_to_lift_ms']}ms，连点 {LIFT_TAPS} 下）")
        for i in range(LIFT_TAPS):
            self.tap(PT_LIFT)
            if i < LIFT_TAPS - 1:
                time.sleep(LIFT_TAP_GAP)

        # --- 3. 等战斗界面，确认进了战斗再长按收线 ---
        time.sleep(t["lift_to_hold_ms"] / 1000.0)
        best_reel_score = 0.0
        for retry in range(4):
            if retry:
                time.sleep(0.5)
            img = self.shot()
            fill0 = bar_state(img)
            if fill0 is not None:
                if retry:
                    self.log(f"  · 提竿后重试 {retry} 次读到力度条 {fill0}")
                break
            # 开局力度条可能太短，右下角的「收线」按钮也能确认已经进战斗。
            reel_score = self.reel_button_score(img)
            best_reel_score = max(best_reel_score, reel_score)
            if reel_score >= TPL_THR:
                self.log(f"  · 识别到「收线」按钮（{reel_score:.2f}）→ 开始收线")
                break
        else:
            if cream_ratio(img) > PANEL_CREAM_THR:
                self.log("  ! 疑似鱼饵面板未关 → 跳过收线，等结算")
                self.close_panel()
            else:
                self.log(f"  ! 未确认战斗：未读到力度条，「收线」最高相似度 "
                         f"{best_reel_score:.2f} → 跳过收线，等结算")
            return self.wait_settle(t0)
        # 开局按配置长按一次，落点截图也作为维持阶段的第一帧。
        target_start = THR_LINE + START_OVER
        self.log(f"  ⟳ 长按收线 {t['hold_ms']}ms 一次到位（当前条 {fill0}）")
        self.hold(t["hold_ms"])
        captured_at = time.perf_counter()
        img = self.shot()
        raw = bar_state(img)
        # 峰值估计只用于日志，补偿使用原始读数和实际截图时间。
        fill0 = raw + SHOT_DELAY_LOSS if raw is not None else None
        if fill0 is not None:
            self.log(f"  · 开局落点 {fill0}（读数 {raw}+延迟补偿{SHOT_DELAY_LOSS}，目标 {target_start}）")

        if fill0 is not None and fill0 < SAFE_MAX - 5:
            self.log(f"  · 进入维持，条{fill0}")

        # --- 4. 缓慢点击 + 定时微调 ---
        self.reel_phase(initial_frame=(raw, img, captured_at))

        # --- 5. 等结算 ---
        return self.wait_settle(t0)

    def _try_qte(self, img):
        """斩杀：黄条位置出现 上/下/左/右/风/火/电/雷 的有序序列。
        只读这一串字符；按键坐标固定，不用读图。

        返回 "click" / "cooldown" / False：
          "click"    已按序点击
          "cooldown" 识别到序列但正在冷却，不点 —— 但仍是斩杀帧，
                     主流程要按斩杀处理，否则会被误判成「条掉光」触发长按
          False      这一帧不是斩杀
        """
        try:
            import qte
            pts, seq, conf, bar = qte.solve_ex(img)
        except Exception as e:
            # 别静默吞：模板缺失 / 模块导入失败 / 数组越界都要看得见，但限流防刷屏
            now = time.time()
            if now - getattr(self, "_qte_err_at", 0.0) > QTE_ERR_LOG_GAP:
                self._qte_err_at = now
                self.log(f"    ! 斩杀识别异常 {type(e).__name__}: {e}")
            return False
        if not bar:
            # 提示条消失 → 解锁下一轮
            self._qte_done = False
            return False
        if self._qte_done:
            return "cooldown"
        if not seq or conf < qte.MIN_CONF:
            # 圆钮在但字形置信不够（变色/光环动画帧）：这帧仍算斩杀，
            # 但绝不按错键，等下一帧跨帧投票补齐。
            now = time.time()
            if now - getattr(self, "_qte_err_at", 0.0) > QTE_ERR_LOG_GAP:
                self._qte_err_at = now
                self.log(f"    · 斩杀置信不足（{conf:.2f}），等下一帧确认")
            return "cooldown"
        key = "".join(seq)
        now = time.perf_counter()
        last_at = getattr(self, "_qte_last_at", 0.0)
        if last_at and now - last_at < QTE_ANY_COOLDOWN:
            return "cooldown"
        if (last_at and key == getattr(self, "_qte_last_seq", None)
                and now - last_at < QTE_SAME_SEQ_COOLDOWN):
            return "cooldown"
        self._qte_last_seq = key
        self._qte_last_at = now
        self._qte_done = True
        self.log(f"    ✦ 斩杀 {' '.join(seq)}（置信 {conf:.2f}）→ 按序点击")
        for pt in pts:
            self.tap(pt, 70)
            time.sleep(QTE_TAP_GAP)
        return "click"

    def swipe_reel(self):
        """收线上滑（每 reel_swipe_ms 一次的小幅补充）"""
        self.actions += 1
        if self.dry:
            return
        self.m.swipe(*SWIPE_REEL)

    def click_reel(self, n=1):
        """收线点击（主力，也是补偿动作）。
        n>1 时把 n 次点击塞进一条 adb shell，省掉 n-1 次进程启动开销，
        这是提高真实频率的唯一有效办法（单发 input 约 150ms/次，封顶 6.7/s）。"""
        self.actions += n
        if self.dry:
            return
        x, y = PT_REEL
        if n <= 1:
            self.m.press(x, y, CLICK_MS)
            return
        seg = f"input motionevent DOWN {x} {y}; sleep {CLICK_MS/1000:.3f}; input motionevent UP {x} {y}"
        self.m._run(["shell", "; ".join([seg] * n)], timeout=30)

    def swing(self, right):
        """摆杆：向左/右滑，一直摆，不设间隔。"""
        cx, cy = SWING_CENTER
        dx = SWING_DX if right else -SWING_DX
        self.actions += 1
        if self.dry:
            return
        self.m.swipe(cx, cy, cx + dx, cy, SWING_MS)

    def reel_phase(self, initial_frame=None):
        """收线阶段。

        力度条是确定性系统：点击 +a、长按 +b/s、衰减 -c/s，全是固定值。
        所以本阶段：
            摆杆  ：固定周期，一直摆（游戏机制要求，不加力）
            点击  ：主力 CLICK_CPS；条偏低时切到 BOOST_CPS 持续 BOOST_S 秒
            上滑  ：固定 reel_swipe_ms 节奏，不受读数门控（加力是固定值，计入平衡）
            读图  ：记录条位 + 检斩杀/结算 + 两处补偿判定
        补偿（共用 high_px / low_px）：
            降压：条 >= high_px 且 > low_px → 停手 PAUSE_S 秒压回去
            增压：条 <  low_px            → 点击频率切到 BOOST_CPS，持续 BOOST_S 秒
                  期间若仍偏低会自动续期，条回到 low_px 即恢复主力频率
            恢复：明显低压、快速下跌或持续偏低时，分段长按并立即复测。
        """
        vision = VisionWorker(self, self.t["adjust_every_ms"])
        vision.latest = initial_frame
        self._vision = vision
        try:
            vision.start()
            self._maintain_reel(vision)
        finally:
            vision.stop()
            self._vision = None

    def _maintain_reel(self, vision):
        self._battle_t0 = time.perf_counter()
        end = self._battle_t0 + REEL_TOTAL_MS / 1000.0
        adj_gap = max(200, self.t["adjust_every_ms"]) / 1000.0
        max_sample_gap = max(1.0, 2 * adj_gap)
        swing_gap = max(60, SWING_PERIOD_MS) / 1000.0
        swipe_gap = REEL_SWIPE_MS / 1000.0 if SWIPE_ENABLED else float("inf")
        click_gap = 1.0 / max(0.2, CLICK_CPS)

        swing_right = False
        clicks = swings = adj_n = swipes = 0
        pause_until = last_pause = boost_until = 0.0
        low_reads = 0
        previous_fill = None
        last_ts = recovery_check_until = 0.0
        pending_recovery = None
        watch_next = False
        next_warning = 0.0
        next_swing = next_click = self._battle_t0
        next_swipe = self._battle_t0 if SWIPE_ENABLED else float("inf")

        while time.perf_counter() < end and self.running:
            # 由截图线程控制采样间隔。每次 adb 动作之间先检查新帧，避免再等一个周期。
            v = vision.latest
            if v is not None and v[2] > last_ts:
                fill, img, captured_at = v
                if last_ts and captured_at - last_ts > max_sample_gap:
                    low_reads = 0
                    previous_fill = None
                    watch_next = False
                    if captured_at - last_ts > max(2.0, 3 * adj_gap):
                        self.log(f"    ! 两次读图间隔 {captured_at - last_ts:.1f}s，当前条 {fill}")
                last_ts = captured_at
                adj_n += 1

                if self.is_settle(img):
                    self.log(f"    · 战斗结束（摆杆{swings} 点击{clicks} 上滑{swipes} 微调{adj_n}）")
                    return

                # 斩杀期间不补压，丢掉点按期间的截图，避免醒来后补一波动作。
                if self._try_qte(img):
                    low_reads = 0
                    previous_fill = None
                    boost_until = 0.0
                    pending_recovery = None
                    recovery_check_until = 0.0
                    watch_next = False
                    now = last_ts = time.perf_counter()
                    next_swing = now + swing_gap
                    next_click = now + click_gap
                    next_swipe = now + swipe_gap
                    continue

                now = time.perf_counter()
                age = now - captured_at
                if age > MAX_REEL_FRAME_AGE or fill is None:
                    low_reads = 0
                    previous_fill = None
                    boost_until = 0.0
                    pending_recovery = None
                    watch_next = False
                    if now >= next_warning:
                        reason = f"截图已过 {age:.1f}s" if age > MAX_REEL_FRAME_AGE else "条读不到"
                        self.log(f"    · 读图 {reason}，跳过补偿")
                        next_warning = now + 3.0
                    continue

                drop = previous_fill - fill if previous_fill is not None else 0
                previous_fill = self._last_fill = fill
                # last_ts 已排除松开前的图。刚恢复后再观察一帧，防止马上回落。
                recheck = pending_recovery is not None and now <= recovery_check_until
                follow_up = recheck or watch_next
                watch_next = recheck and fill < min(HIGH_FILL, SAFE_MAX)
                recovery_check_until = 0.0
                slow_gain = stalled = False
                if pending_recovery is not None:
                    before, pressed_at, released_at, previous_slow_gain = pending_recovery
                    slow_gain = recheck and age >= .4 and fill - before <= 10
                    stalled = slow_gain and previous_slow_gain
                    self.log(f"    · 长按复测 条{before} → {fill}（{fill - before:+d}px，"
                             f"按键耗时 {released_at - pressed_at:.2f}s，松开后 {now - released_at:.2f}s）")
                    pending_recovery = None

                low_boost = COMP_ENABLED and BOOST_CPS > 0 and fill < LOW_FILL
                if low_boost:
                    low_reads += 1
                    # 只有刚松开时的截图能确保期间没有点击，后续帧不额外补衰减。
                    hold_ms = recovery_hold_ms(fill, follow_up=follow_up,
                                               age=age if recheck else 0.0, stalled=stalled)
                    action = "复测续压" if follow_up else "低压恢复"
                    if stalled:
                        action = "持续低压补偿"
                    # 一帧下降 30px，或连续三帧低压还没回升时，点击可能已经跟不上。
                    # 常规动作仍可能在生效，提前介入只用短段，不额外补读图衰减。
                    if not follow_up and not hold_ms and (drop >= 30 or (low_reads >= 3 and drop >= 0)):
                        hold_ms = min(350, recovery_hold_ms(fill, follow_up=True))
                        action = "提前补压"
                    if hold_ms and now >= pause_until:
                        # 按前已确认低压，松开后一秒内的有效新图就是第二次确认。
                        confirmed = recheck or low_reads >= 2 or self.reel_button_score(img) >= TPL_THR
                        pressed_at = time.perf_counter()
                        age = pressed_at - captured_at
                        if confirmed and self.running and pressed_at < end and age <= MAX_REEL_FRAME_AGE:
                            self.log(f"    · {action} 条{fill} → 长按 {hold_ms}ms（截图距今 {age:.2f}s）")
                            self.hold(hold_ms)
                            now = last_ts = time.perf_counter()
                            pending_recovery = (fill, pressed_at, now, slow_gain)
                            watch_next = False
                            vision.request_frame()
                            low_reads = 0
                            previous_fill = None
                            boost_until = 0.0
                            # 趁复测截图期间摆杆。暂缓叠加点击和上滑，读图卡住时恢复基础操作。
                            recovery_check_until = now + MAX_REEL_FRAME_AGE
                            next_click = now + click_gap
                            next_swipe = now + swipe_gap
                            continue
                        if not confirmed and now >= next_warning:
                            self.log(f"    · 低压条{fill}，未匹配收线按钮，等下一帧确认")
                            next_warning = now + 3.0
                    if recheck:
                        # 复测结束即恢复增压，不再空等下一个点击周期。
                        next_click = min(next_click, now)
                    if now >= boost_until:
                        self.log(f"    · 增压 条{fill} → 目标点击 {BOOST_CPS:.2f}/s"
                                 f"  持续 {BOOST_S:.1f}s（仍偏低会续期）")
                    boost_until = now + BOOST_S
                else:
                    low_reads = 0
                    boost_until = 0.0
                if (COMP_ENABLED and should_pause(fill)
                        and now - last_pause >= PAUSE_COOLDOWN):
                    pause_until = now + PAUSE_S
                    last_pause = now
                    self.log(f"    · 降压 条{fill} → 停手 {PAUSE_S:.1f}s")
                elif not low_boost and (adj_n == 1 or adj_n % 4 == 0):
                    self.log(f"    · 读图{adj_n:>2}: 条{fill}  点击{CLICK_CPS:.2f}/s"
                             f"  上滑{REEL_SWIPE_MS}ms  （未触发补偿）")

            # 一次只执行最早到期的动作。即使目标点击频率很高，也给读图和摆杆留机会。
            now = time.perf_counter()
            due = min(next_swing, next_click, next_swipe)
            if not self.running or now >= end:
                break
            if now < due:
                time.sleep(min(0.01, due - now))
            elif due == next_swing:
                self.swing(swing_right)
                swing_right = not swing_right
                swings += 1
                # 复测时只摆一次，避免第二次摆杆恰好挡住刚返回的截图。
                next_swing = max(time.perf_counter() + swing_gap, recovery_check_until)
            elif due == next_click:
                if now >= max(pause_until, recovery_check_until):
                    self.click_reel(CLICK_BURST)
                    clicks += CLICK_BURST
                gap = 1.0 / max(0.2, BOOST_CPS) if now < boost_until else click_gap
                next_click = now + gap
            else:
                if now >= max(pause_until, recovery_check_until):
                    self.swipe_reel()
                    swipes += 1
                next_swipe = now + swipe_gap

        self.log(f"    · 收线到时（摆杆{swings} 点击{clicks} 上滑{swipes} 微调{adj_n}）")

    def wait_settle(self, t0):
        """轮询等结算弹窗（0.5s 一次），到了就点「再钓一次」。"""
        deadline = time.perf_counter() + SETTLE_TIMEOUT
        while time.perf_counter() < deadline and self.running:
            img = self.shot()
            if self.is_settle(img):
                return True
            if self.is_idle(img):
                self.log("    ! 回到待机，本轮未钓到（脱钩/超时）")
                return False
            time.sleep(0.5)
        self.log("    ! 等结算超时")
        return False

    # ---------- 主循环 ----------
    def stop(self):
        """停止：置标志 + 立即掐掉后台视觉线程，让长循环下一轮就退出。"""
        self.running = False
        v = getattr(self, "_vision", None)
        if v is not None:
            v.stop()

    def run(self, max_cycles=10, duration=None):
        self.max_cycles = max_cycles
        t0 = time.time()
        self.log("启动 %s  时序 %s" % (self.m.serial,
                 " ".join(f"{k}={v}" for k, v in self.t.items())))
        try:
            # 启动对齐：确保停在待机（不是结算页）
            img = self.shot()
            if self.is_settle(img):
                self.log("启动时停在结算页 → 点掉，不计轮")
                self.tap(PT_AGAIN)
                time.sleep(1.8)
                img = self.shot()
            if not self.is_idle(img):
                self.log("! 当前不在待机界面（没有抛竿按钮），仍按时序执行")

            while self.running and self.cycles < self.max_cycles:
                if duration and time.time() - t0 > duration:
                    self.log("✓ 到时")
                    break
                if self.m.foreground() not in ("com.bf.sgs.hdexp", "com.bf.sgs.hdexp.m4399", ""):
                    raise StopBot("前台不是游戏")
                got = self.one_cycle()
                if got:
                    self.cycles += 1
                    if self._battle_t0 is None or self._last_fill is None:
                        self.log(f"  [{self.cycles}/{self.max_cycles}] 已结算，本轮收线数据不足，结果未确认")
                    else:
                        dur = time.perf_counter() - self._battle_t0
                        last_f = self._last_fill
                        burst = last_f >= THR_LINE + 90
                        if burst or dur < 8.0:
                            self.log(f"  [{self.cycles}/{self.max_cycles}] ⚠ 疑似爆线失败"
                                     f"（战斗 {dur:.1f}s，结束前条 {last_f}）")
                        else:
                            self.log(f"  [{self.cycles}/{self.max_cycles}] ★ 钓到鱼"
                                     f"（战斗 {dur:.1f}s，结束前条 {last_f}）")
                else:
                    self.log("  [--] 本轮失败")
                # 回到待机：点「再钓一次」
                if self.is_settle(self.shot()):
                    self.tap(PT_AGAIN)
                    time.sleep(1.6)
        except StopBot as e:
            self.log(f"■ 停止: {e}")
        except AdbError as e:
            self.log(f"✗ adb: {e}")
        finally:
            v = getattr(self, "_vision", None)
            if v is not None:
                v.stop()
                self._vision = None
            self.log(f"结束: {self.cycles} 轮, {self.actions} 次操作")


def load_timing(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if k in DEFAULT_TIMING}
    return {}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", "--cycles", type=int, default=3)
    ap.add_argument("-d", "--duration", type=float, default=0)
    ap.add_argument("-c", "--config", default="", help="配置文件 json（默认用同目录 config.json）")
    ap.add_argument("--cast-to-lift", type=int, default=None, help="抛竿后多少ms提竿")
    ap.add_argument("--lift-to-hold", type=int, default=None, help="提竿后多少ms长按")
    ap.add_argument("--hold", type=int, default=None, help="开局长按多少ms")
    ap.add_argument("--adjust", type=int, default=None, help="读图微调间隔ms")
    ap.add_argument("--dry", action="store_true", help="空跑不点击")
    a = ap.parse_args()

    cfg = load_config(a.config or None)
    if a.cast_to_lift is not None:
        cfg["timing"]["cast_to_lift_ms"] = a.cast_to_lift
    if a.lift_to_hold is not None:
        cfg["timing"]["lift_to_hold_ms"] = a.lift_to_hold
    if a.hold is not None:
        cfg["timing"]["hold_ms"] = a.hold
    if a.adjust is not None:
        cfg["timing"]["adjust_every_ms"] = a.adjust

    FishingBot(logger=lambda m: print(time.strftime("%H:%M:%S"), m, flush=True),
               dry=a.dry, config=cfg).run(max_cycles=a.cycles, duration=a.duration or None)
