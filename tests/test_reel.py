"""用虚拟时钟回放收线阶段，不连接模拟器。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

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
            fill, delay, screen = self.after_release
            released = self.now - 100 + .002
            self.frames.append((released, fill, screen, delay))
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
                overhead, fill, delay, *screen = feedback
                self.advance(overhead)
                self.after_release = fill, delay, screen[0] if screen else "reel"

    @property
    def holds(self):
        return [(at, ms) for kind, at, ms in self.actions if kind == "hold"]


class ReelTests(unittest.TestCase):
    def test_opening_frame_enters_controller_with_original_timestamp(self):
        fb = bot.FishingBot.__new__(bot.FishingBot)
        fb.t = bot.default_config()["timing"]
        fb.log = fb.cast = fb.tap = fb.hold = lambda *args: None
        fb.is_idle = lambda img: False
        fb.wait_settle = lambda start: True
        clock = SimpleNamespace(now=100., sleep=lambda delay: None)
        clock.perf_counter = lambda: clock.now
        images = iter(["cast", "lift", "reel"])

        def shot():
            clock.now += .5
            return next(images)

        fb.shot = shot
        fb._maintain_reel = Mock()
        with patch.multiple(bot, time=clock, cream_ratio=lambda img: 0,
                            bar_state=lambda img: 819), patch.object(bot, "VisionWorker"):
            fb.one_cycle()
        vision, = fb._maintain_reel.call_args.args
        self.assertEqual(vision.latest, (819, "reel", 101.))

    def test_deep_low_uses_headroom_but_stops_after_recovery(self):
        run = Replay([(0, 819, "reel", .51)], 4, LOW_FILL=980, HIGH_FILL=1050,
                     feedback=[(.24, 986, .59)])
        self.assertEqual([ms for _, ms in run.holds], [600], run.logs)
        for limits in ({"SAFE_MAX": 1050}, {"HIGH_FILL": 1020}, {"LOW_FILL": 960}):
            with self.subTest(limits=limits):
                config = dict(LOW_FILL=980, HIGH_FILL=1050)
                config.update(limits)
                run = Replay([(0, 819, "reel", .51)], 4, **config)
                self.assertEqual([ms for _, ms in run.holds], [350], run.logs)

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

    def test_obscured_button_during_confirmed_recovery(self):
        # 日志：930 长按 400ms，按键共耗时 0.64s，松开后 0.59s 复测 917。
        # 这张新图本身就是第二次低压，不能再等下一帧跌到 843。
        run = Replay([(0, 865, "reel", .25)], 5, LOW_FILL=980, HIGH_FILL=1050,
                     feedback=[(.19, 930, .51), (.24, 917, .59, "other"),
                               (.20, 990, .52)])
        self.assertEqual(len(run.holds), 3, run.logs)
        _, (start, ms), (follow_up, duration) = run.holds
        self.assertEqual(ms, 400)
        self.assertLess(follow_up - start - .64, .75)
        self.assertLessEqual(917 + duration * .22, 1020)
        self.assertFalse(any(start < at < follow_up and kind in ("tap", "swipe")
                             for kind, at, _ in run.actions))

    def test_recheck_confirmation_expires(self):
        for fill, screen, delay in [(917, "qte", .59), (917, "end", .59),
                                    (917, "other", 1.1), (None, "other", .5),
                                    (1000, "other", .5)]:
            with self.subTest(fill=fill, screen=screen, delay=delay):
                run = Replay([(0, 865, "reel", .22)], 4, LOW_FILL=980, HIGH_FILL=1050,
                             feedback=[(.20, fill, delay, screen)])
                self.assertEqual(len(run.holds), 1, run.logs)

    def test_slow_rechecks_do_not_repeat_an_ineffective_hold(self):
        # 模拟读图和按键开销正好抵消 450ms 的涨幅。先确认连续停滞，
        # 再适当延长，读数恢复后立即退出。
        run = Replay([(0, 819, "reel", .51)], 8, LOW_FILL=980, HIGH_FILL=1050,
                     feedback=[(.2, 915, .59), (.2, 914, .59), (.2, 914, .59),
                               (.2, 989, .59)])
        durations = [ms for _, ms in run.holds]
        self.assertEqual(durations[:3], [600, 450, 450], run.logs)
        self.assertEqual(len(durations), 4, run.logs)
        self.assertGreater(durations[-1], durations[-2])
        self.assertLessEqual(914 + durations[-1] * .22, 1040)

    def test_fast_rechecks_do_not_extrapolate_extra_decay(self):
        run = Replay([(0, 819, "reel", .51)], 8, LOW_FILL=980, HIGH_FILL=1050,
                     feedback=[(.2, 915, .15), (.2, 914, .15), (.2, 914, .15),
                               (.2, 989, .15)])
        self.assertEqual([ms for _, ms in run.holds], [600, 300, 300, 300], run.logs)

    def test_short_recovery_near_target_does_not_cost_another_slow_frame(self):
        # 948 的续压只有 300ms，涨幅约 66px，比 0.59s 复测等待的损失还小。
        for swipe in (True, False):
            with self.subTest(swipe=swipe):
                run = Replay([(0, 819, "reel", .51)], 4, LOW_FILL=980, HIGH_FILL=1050,
                             feedback=[(.2, 948, .59)], next_frame=(.65, 986, "reel"),
                             SWIPE_ENABLED=swipe)
                self.assertEqual([ms for _, ms in run.holds], [600], run.logs)
                ready = run.holds[0][0] + .6 + .2 + .59
                resume = next(t for k, t, _ in run.actions if k in ("tap", "swipe") and t >= ready)
                self.assertLess(resume - ready, .035)

    def test_intervene_before_falling_through_recovery_threshold(self):
        for levels in ((1000, 930), (969, 925), (942, 935, 933)):
            with self.subTest(levels=levels):
                frames = [(.65 * i, fill, "reel", .48) for i, fill in enumerate(levels)]
                run = Replay(frames, 4, LOW_FILL=980, HIGH_FILL=1050,
                             feedback=[(.21, 991, .5)])
                self.assertEqual(len(run.holds), 1, run.logs)
                at, ms = run.holds[0]
                self.assertGreaterEqual(at, frames[-1][0] + .48)
                self.assertLess(at, frames[-1][0] + .48 + .2)
                self.assertTrue(200 <= ms <= 350)
                self.assertLessEqual(levels[-1] + ms * .22, 990)

    def test_early_intervention_requires_continuous_valid_readings_and_headroom(self):
        for series in (((0, 1000, "reel"), (2.5, 930, "reel")),
                       ((0, 1000, "reel"), (.65, 930, "other")),
                       ((0, 1000, "reel"), (.65, 960, "reel")),
                       ((0, 1000, "reel"), (.65, None, "other"), (1.3, 930, "reel")),
                       ((0, 1000, "reel"), (.65, 900, "qte"), (1.3, 930, "reel")),
                       ((0, 925, "reel"), (.65, 930, "reel"), (1.3, 935, "reel"))):
            with self.subTest(series=series):
                run = Replay([(*frame, .2) for frame in series], 4, LOW_FILL=980, HIGH_FILL=1050)
                self.assertFalse(run.holds, run.logs)


if __name__ == "__main__":
    unittest.main()
