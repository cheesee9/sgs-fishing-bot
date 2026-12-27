"""用虚拟时钟回放收线阶段，不连接模拟器。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import bot


class Replay:
    """帧格式为 (开始截图的秒数, 力度, 界面, 截图耗时)。"""

    def __init__(self, frames, seconds, *, step=0.12, feedback=(), next_frame=None, **settings):
        self.now = 100.0
        self.frames = list(frames)
        self.feedback = iter(feedback)
        self.next_frame = next_frame
        self.after_release = None
        self.actions = []
        self.logs = []
        self.requests = 0
        fb = bot.FishingBot.__new__(bot.FishingBot)
        fb.running = True
        fb.t = {"adjust_every_ms": 650}
        fb.log = self.logs.append
        fb.swing = lambda right: self.action("swing", step)
        fb.swipe_reel = lambda: self.action("swipe", step)
        fb.click_reel = lambda count: self.action("tap", step / 2)
        fb.hold = lambda ms: self.action("hold", ms / 1000, ms)
        fb.is_settle = lambda img: img == "end"
        fb._try_qte = lambda img: img == "qte"
        fb.reel_button_score = lambda img: 0.98 if img == "reel" else 0
        config = dict(LOW_FILL=960, HIGH_FILL=1045, SAFE_MAX=1085,
                      CLICK_CPS=3.2, BOOST_CPS=100.0, BOOST_S=1.5,
                      SWING_PERIOD_MS=300, REEL_SWIPE_MS=300,
                      REEL_TOTAL_MS=int(seconds * 1000), COMP_ENABLED=True)
        config.update(settings)
        clock = SimpleNamespace(perf_counter=self.clock, sleep=self.advance)
        with patch.multiple(bot, time=clock, **config):
            fb._maintain_reel(self)

    @property
    def latest(self):
        for start, fill, screen, delay in reversed(self.frames):
            if 100 + start + delay <= self.now:
                return fill, screen, 100 + start
        return None

    def request_frame(self):
        self.requests += 1
        if self.after_release:
            fill, delay = self.after_release
            released = self.now - 100 + .002
            self.frames.append((released, fill, "reel", delay))
            if self.next_frame:
                offset, fill, screen = self.next_frame
                self.frames.append((released + offset, fill, screen, delay))

    def advance(self, seconds):
        self.now += seconds

    def clock(self):
        self.now += 0.001
        return self.now

    def action(self, kind, duration, ms=None):
        self.actions.append((kind, round(self.now - 100, 3), ms))
        self.advance(duration)
        if kind == "hold":
            feedback = next(self.feedback, None)
            self.after_release = None
            if feedback:
                overhead, fill, delay = feedback
                self.advance(overhead)
                self.after_release = fill, delay

    @property
    def holds(self):
        return [(at, ms) for kind, at, ms in self.actions if kind == "hold"]


class ReelTests(unittest.TestCase):
    def test_deep_low_after_a_gap(self):
        run = Replay([(0, 998, "reel", .2), (22, 553, "reel", .2),
                      (24, 547, "reel", .2), (26, 976, "reel", .2)], 28)
        self.assertEqual(len(run.holds), 2, run.logs)
        self.assertLess(run.holds[0][0], 23)
        self.assertEqual([ms for _, ms in run.holds], [900, 900])
        self.assertEqual(run.requests, 2)

    def test_normal_boost_and_moderate_recovery(self):
        run = Replay([(0, 948, "reel", .2), (.85, 930, "reel", .2),
                      (1.7, 862, "reel", .2), (3, 985, "reel", .2)], 5)
        self.assertEqual([ms for _, ms in run.holds], [350], run.logs)

    def test_no_repeat_from_frames_taken_during_hold(self):
        run = Replay([(0, 553, "reel", .2), (.6, 606, "reel", .8),
                      (2, 1010, "reel", .2)], 5)
        self.assertEqual(len(run.holds), 1, run.logs)

    def test_invalid_frames(self):
        for fill, screen, delay in [(553, "end", .1), (547, "qte", .1),
                                    (None, "reel", .1), (553, "reel", 1.6),
                                    (547, "other", .1), (981, "reel", .1)]:
            with self.subTest(fill=fill, screen=screen, delay=delay):
                run = Replay([(0, fill, screen, delay)], 4)
                self.assertFalse(run.holds, run.logs)

    def test_disabled(self):
        for config in [{"COMP_ENABLED": False}, {"BOOST_CPS": 0}]:
            run = Replay([(0, 553, "reel", .1), (.85, 547, "reel", .1)], 4, **config)
            self.assertFalse(run.holds, run.logs)

    def test_priority_over_slow_actions(self):
        run = Replay([(0, 553, "reel", .2)], 4, step=.52)
        self.assertEqual(len(run.holds), 1, run.logs)
        self.assertLess(run.holds[0][0], 1.0)

    def test_thresholds_and_headroom(self):
        with patch.multiple(bot, LOW_FILL=960, HIGH_FILL=1045, SAFE_MAX=1085):
            levels = (960, 896, 895, 806, 805, 716, 715, 553)
            self.assertEqual([bot.recovery_hold_ms(x) for x in levels],
                             [0, 0, 350, 350, 600, 600, 900, 900])
            with patch.object(bot, "SAFE_MAX", 1020):
                self.assertEqual(bot.recovery_hold_ms(880), 0)

    def test_two_fresh_readings_if_button_is_obscured(self):
        run = Replay([(0, 853, "other", .2), (.65, 770, "other", .2)], 3)
        self.assertEqual([ms for _, ms in run.holds], [600], run.logs)
        run = Replay([(0, 853, "other", .2), (.65, None, "other", .2),
                      (1.3, 770, "other", .2)], 3)
        self.assertFalse(run.holds, run.logs)

    def test_pause_and_recheck(self):
        run = Replay([(0, 1055, "reel", .12), (.25, 705, "reel", .12),
                      (.95, 705, "reel", .12), (2.2, 750, "reel", .1),
                      (2.9, 977, "reel", .1)], 4, PAUSE_S=.7)
        self.assertGreaterEqual(run.holds[0][0], .95)
        self.assertEqual(len(run.holds), 2, run.logs)
        self.assertEqual(run.requests, 2)
        self.assertTrue(any("长按复测" in line for line in run.logs))

    def test_recheck_without_losing_a_frame(self):
        # 第 37 轮，复测时仍然偏低，使用松开后的新图继续补压，无需再等一帧。
        for before, first_ms, cost, after, delay in [
                (849, 350, .54, 874, .54), (831, 350, .57, 886, .56),
                (831, 350, .61, 868, .57), (812, 350, .54, 849, .54),
                (714, 900, 1.09, 819, .62), (874, 350, .55, 905, .55)]:
            with self.subTest(before=before, after=after):
                run = Replay([(0, before, "reel", .46)], 4,
                             feedback=[(cost - first_ms / 1000, after, delay)])
                self.assertEqual(len(run.holds), 2, run.logs)
                start, ms = run.holds[0]
                self.assertEqual(ms, first_ms)
                self.assertLess(run.holds[1][0] - start - cost, delay + .15)
                between = [k for k, at, _ in run.actions if start < at < run.holds[1][0]]
                self.assertIn("swing", between)

    def test_flat_then_recovered(self):
        run = Replay([(0, 788, "reel", .47)], 6,
                     feedback=[(.23, 788, .65), (.19, 965, .54)])
        self.assertEqual([ms for _, ms in run.holds], [600, 900], run.logs)

    def test_follow_up_stops_near_upper_limit(self):
        for after in (955, 960, 1048, None):
            with self.subTest(after=after):
                run = Replay([(0, 874, "reel", .43)], 4, feedback=[(.20, after, .55)])
                self.assertEqual(len(run.holds), 1, run.logs)

    def test_follow_up_allows_for_read_time_only_after_release(self):
        with patch.multiple(bot, LOW_FILL=960, HIGH_FILL=1045, SAFE_MAX=1085):
            self.assertEqual(bot.recovery_hold_ms(905, follow_up=True, age=.15), 350)
            self.assertEqual(bot.recovery_hold_ms(905, follow_up=True, age=.55), 500)
            for fill in range(500, 1100):
                for age in (0.1, 0.55, 1.0):
                    ms = bot.recovery_hold_ms(fill, follow_up=True, age=age)
                    if ms:
                        self.assertLess(fill, 950)
                        self.assertTrue(200 <= ms <= 900)
                        self.assertLessEqual(fill + ms * 220 / 1000, 1020)

    def test_recovery_stops_if_post_frame_missing_or_old(self):
        for after, delay in ((None, .4), (788, 1.32)):
            run = Replay([(0, 788, "reel", .42)], 5, feedback=[(.2, after, delay)])
            self.assertEqual([ms for _, ms in run.holds], [600])
            self.assertTrue(any(act == "swipe" and t > 3 for act, t, _ in run.actions))

    def test_drop_after_reaching_target(self):
        # 刚恢复到目标又迅速掉到 905 时，不能继续等它跌破 895。
        for screen, delay, expected in (("reel", .65, 2), ("reel", 2.4, 1),
                                        ("qte", .65, 1), ("end", .65, 1)):
            with self.subTest(screen=screen, delay=delay):
                run = Replay([(0, 849, "reel", .46)], 6,
                             feedback=[(.19, 966, .54)], next_frame=(delay, 905, screen))
                self.assertEqual(len(run.holds), expected, run.logs)
                if expected == 2:
                    self.assertEqual(run.holds[1][1], 350)

    def test_interruption_clears_recovery(self):
        for screen in ("qte", "end"):
            run = Replay([(0, 874, "reel", .43), (1.2, 810, screen, .3),
                          (1.9, 905, "reel", .3)], 4)
            self.assertEqual(len(run.holds), 1, run.logs)

    def test_boost_preserves_other_actions(self):
        run = Replay([(0, 928, "reel", .2), (.65, 920, "reel", .2)], 2)
        self.assertFalse(run.holds)
        self.assertEqual({kind for kind, _, _ in run.actions}, {"swing", "tap", "swipe"})


if __name__ == "__main__":
    unittest.main()
