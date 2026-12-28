"""斩杀提示条、字形匹配和按键顺序的离线回归测试。"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import qte


class FirePromptTests(unittest.TestCase):
    def setUp(self):
        qte.reset()
        self.addCleanup(qte.reset)
        # 保存的是原尺寸提示条。第一个按钮中心约为 (116, 85)，间距为 120。
        path = Path(__file__).with_name("fixtures") / "qte_fire.png"
        strip = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        self.frame = np.full((900, 1600, 3), 35, np.uint8)
        self.frame[88:259, 264:1354] = strip

    def test_fire_with_offset_center(self):
        for dx, dy in ((0, 0), (4, 1), (-3, 3), (2, -3)):
            with self.subTest(dx=dx, dy=dy):
                key, _, margin, _ = qte.classify_full(self.frame, 380 + dx, 173 + dy)
                self.assertEqual(key, "火")
                self.assertGreaterEqual(margin, qte.MIN_CONF)

    def test_complete_prompt_keeps_first_fire_and_last_three_keys(self):
        points, keys, confidence, seen = qte.solve_ex(self.frame)
        expected = list("火下右下下雷右左")
        self.assertTrue(seen)
        self.assertEqual(keys, expected)
        self.assertGreaterEqual(confidence, qte.MIN_CONF)
        self.assertEqual(points, [qte.PAD_PT[key] for key in expected])

    def test_shorter_group_does_not_override_verified_buttons(self):
        changes = (
            (1.15, 0, 0), (1.0, -2, -3), (0.8, 3, 0),
            (1.3, -4, -4), (1.3, -4, -2), (1.3, -4, 0),
        )
        for brightness, dx, dy in changes:
            with self.subTest(brightness=brightness, dx=dx, dy=dy):
                qte.reset()
                frame = np.roll(self.frame, (dy, dx), axis=(0, 1))
                frame = cv2.convertScaleAbs(frame, alpha=brightness)
                _, keys, _, seen = qte.solve_ex(frame)
                self.assertTrue(seen)
                self.assertEqual(keys, list("火下右下下雷右左"))

    def test_fire_in_second_slot_before_two_thunder_keys(self):
        # 用实拍的火、雷和合成的上、风组合出此前漏键的五字序列。
        frame = np.full_like(self.frame, 35)
        for x, key in zip((560, 680, 800, 920, 1040), "上火雷雷风"):
            if key in "火雷":
                src = 380 if key == "火" else 980
                frame[119:227, x - 54:x + 54] = self.frame[119:227, src - 54:src + 54]
            else:
                cv2.circle(frame, (x, 173), 48, (180, 170, 140), 2)
                glyph = cv2.resize(qte._templates()[qte.KEYS.index(key)], (44, 44))
                frame[151:195, x - 22:x + 22] = (glyph * 210 + 35)[:, :, None]
        points, keys, _, seen = qte.solve_ex(frame)
        self.assertTrue(seen)
        self.assertEqual(keys, list("上火雷雷风"))
        self.assertEqual(points[1], qte.PAD_PT["火"])

    def test_four_buttons_between_empty_circles_stay_four(self):
        frame = np.full_like(self.frame, 35)
        frame[119:227, 560:1040] = self.frame[119:227, 440:920]
        for x in (500, 1100):
            cv2.circle(frame, (x, 173), 48, (180, 170, 140), 2)
        _, keys, _, seen = qte.solve_ex(frame)
        self.assertTrue(seen)
        self.assertEqual(keys, list("下右下下"))


class ReelVisionTests(unittest.TestCase):
    def test_one_circle_detection_for_both_paths(self):
        qte.reset()
        self.addCleanup(qte.reset)
        frame = np.zeros((900, 1600, 3), dtype=np.uint8)
        with patch.object(qte, "_all_circles", return_value=[]) as detect:
            self.assertEqual(qte.solve_ex(frame), ([], [], 0.0, False))
        self.assertEqual(detect.call_count, 1)

    def test_batched_glyph_scores_match_opencv(self):
        templates = qte._templates()
        rng = np.random.default_rng(12)
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        for template in templates:
            patch_gray = cv2.resize(template, (64, 64), interpolation=cv2.INTER_NEAREST)
            frame[:] = (patch_gray * 190 + rng.integers(0, 50, (64, 64)))[:, :, None]
            glyphs = qte._glyphs(frame)
            self.assertTrue(glyphs)
            scores = [max(float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0, 0])
                          for g in glyphs) for t in templates]
            with patch.object(cv2, "matchTemplate", wraps=cv2.matchTemplate) as match:
                actual = qte._single_vec(frame, 32, 32)
            np.testing.assert_allclose(actual, scores, atol=1e-5)
            self.assertEqual(match.call_count, 0)

    def test_reel_still_recognizes_four_to_eight_keys(self):
        self.addCleanup(qte.reset)
        for n in range(4, 9):
            with self.subTest(length=n):
                qte.reset()
                frame = np.full((900, 1600, 3), 35, np.uint8)
                y = qte.BAR_Y
                for i, x in enumerate(qte._grid_xs(110, n)):
                    cv2.circle(frame, (x, y), 48, (180, 170, 140), 2)
                    glyph = cv2.resize(qte._templates()[i], (44, 44))
                    frame[y - 22:y + 22, x - 22:x + 22] = (glyph * 210 + 35)[:, :, None]
                points, keys, confidence, seen = qte.solve_ex(frame)
                self.assertTrue(seen)
                self.assertGreaterEqual(confidence, qte.MIN_CONF)
                self.assertEqual(keys, qte.KEYS[:n])
                self.assertEqual(points, [qte.PAD_PT[key] for key in keys])
