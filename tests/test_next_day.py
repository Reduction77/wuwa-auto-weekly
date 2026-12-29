import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import main
from PIL import Image, ImageDraw
from garden.play import ready_board_turn
from garden.vision import VisionDriver


def board(day=18, x=900):
    return [('本周游园', .99, (70, 60)), ('阶段：4/7', .99, (90, 110)),
            (f'第{day}天', .99, (80, 150)), ('乐园详情', .99, (70, 220)),
            ('21/20', .99, (200, 320)), ('进入下一天', .99, (x, 880))]


class NextDayTests(unittest.TestCase):
    def setUp(self):
        self.lit = Image.new('RGB', (1000, 1000), 'gray')
        ImageDraw.Draw(self.lit).rectangle((840, 850, 960, 910), fill=(246, 169, 79))
        self.dim = Image.new('RGB', (1000, 1000), (49, 34, 16))
        self.notice = [('场地上的声骸数量超过20只时，已征聘的声骸将会随机出场', .99, (490, 845))]

    def test_overlay_and_dim_button_each_block_next_day(self):
        point = (.9, .88)
        self.assertIsNone(ready_board_turn(self.lit, board()+self.notice, point))
        self.assertIsNone(ready_board_turn(self.dim, board(), point))
        self.assertIsNone(ready_board_turn(self.lit, board()+board(19), point))
        self.assertEqual(ready_board_turn(self.lit, board(), point), (4, 18))

    def replay(self, frame_at, error):
        driver = VisionDriver.__new__(VisionDriver)
        driver.window = Mock()
        driver.profile = {}
        driver.control = Mock()
        now = 0
        clicks = []

        def wait(seconds):
            nonlocal now
            now += seconds
            self.assertLess(now, 60, 'retry loop did not terminate')

        def capture():
            image, driver.rows = frame_at(now)
            return image

        driver.control.wait.side_effect = wait
        driver.window.capture.side_effect = capture
        driver.window.click.side_effect = lambda x,y: clicks.append(now)
        driver.texts = lambda: driver.rows
        with tempfile.TemporaryDirectory() as folder, patch('garden.vision.time.monotonic', new=lambda: now):
            driver.evidence_dir = Path(folder)
            with self.assertRaisesRegex(RuntimeError, error):
                driver.run_garden()
            log = next(Path(folder).glob('*/actions.jsonl'), None)
            records = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()] if log else []
        self.assertEqual(len(records), len(clicks))
        return clicks, records

    def test_wait_for_tutorial_then_bound_retries_despite_ocr_jitter(self):
        def frame_at(now):
            if now < 5:
                return self.dim, board()+self.notice
            return self.lit, board(x=900 if now < 8 else 910)

        clicks, records = self.replay(frame_at, '下一天 后页面没有变化')
        self.assertGreaterEqual(clicks[0], 5.7)
        self.assertTrue(all(b-a >= 4 for a,b in zip(clicks, clicks[1:])))
        self.assertEqual([r['attempt'] for r in records], [1, 2, 3])

    def test_day_change_resets_retry_counter(self):
        _, records = self.replay(lambda t: (self.lit, board(18 if t < 3 else 19)), '下一天 后页面没有变化')
        self.assertEqual([(r['day'],r['attempt']) for r in records], [(18,1),(19,1),(19,2),(19,3)])

    def test_permanent_overlay_times_out_without_input(self):
        clicks, _ = self.replay(lambda t: (self.dim, board()+self.notice), '未能确认棋盘')
        self.assertEqual(clicks, [])

    def test_no_retries_for_other_buttons(self):
        shop = [('乐园商店', .99, (220, 60)), ('购买', .99, (750, 690))]
        clicks, _ = self.replay(lambda t: (self.lit, shop), '商店购买 后页面没有变化')
        self.assertEqual(len(clicks), 1)
