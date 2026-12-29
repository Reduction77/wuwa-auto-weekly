import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import main
from PIL import Image, ImageDraw

from garden.core import Halt
from garden.evidence import GardenEvidence
from garden.play import choose_reward, reward_candidates
from garden.quick import BOARD_TEXT, REGIONS, _templates, board_rows, fast_page, reward_button
from garden.vision import VisionDriver


def screen(*names):
    image = Image.new('RGB',(1280,720),'gray')
    for name in names:
        x,y,_,_ = REGIONS[name]
        template = Image.fromarray(_templates()[name])
        if name == 'next':
            # Restore the orange background behind the white letters.
            mask = template.point(lambda v:max(0,min(255,(v-175)*3)))
            template = Image.composite(Image.new('RGB',template.size,'white'),
                                       Image.new('RGB',template.size,(245,169,82)),mask)
        image.paste(template,(x//2,y//2))
    return image


def cards(color):
    image = screen('skip','refresh')
    draw = ImageDraw.Draw(image)
    draw.rectangle((890,555,1080,596),fill=color)
    for center,top,title in [(346,(156,114,193),(235,194,255)),
                             (947,(237,171,95),(255,229,120))]:
        draw.rectangle((center-105,114,center+105,126),fill=top)
        draw.rectangle((center-105,127,center+105,154),fill=title)
    return image


class SpeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.off = cards((115,139,81))
        self.on = cards((169,204,120))
        self.driver = VisionDriver.__new__(VisionDriver)
        self.driver.window = Mock()
        self.driver.control = Mock()
        self.driver.evidence_dir = self.root
        self.driver.profile = {}
        self.driver.texts = Mock(side_effect=AssertionError('unexpected full OCR'))

    def test_fast_page_requires_independent_anchors(self):
        self.assertIsNone(fast_page(screen('skip')))
        self.assertIsNone(fast_page(screen('next','week')))
        self.assertEqual(fast_page(self.off),'reward')
        self.assertEqual(fast_page(screen('next','week','details')),'board')
        self.assertEqual(reward_button(self.off),'inactive')
        self.assertEqual(reward_button(self.on),'active')
        self.assertIsNone(reward_button(screen('skip','refresh')))
        self.assertEqual(choose_reward(reward_candidates(self.off)),(.74,.2))

    def test_board_reads_only_turn_region(self):
        image = screen('next','week','details')
        self.driver.window.capture.return_value = image
        self.driver.texts = Mock(return_value=[('阶段：4/7',1,(114,77)),('第18天',1,(105,110))])
        self.assertEqual(self.driver._garden_view(0)[3],'board_roi')
        self.driver.texts.assert_called_once_with(BOARD_TEXT)

    def test_unreadable_turn_falls_back_to_full_ocr(self):
        image = screen('next','week','details')
        self.driver.window.capture.return_value = image
        self.driver.texts = Mock(side_effect=[[],[]])
        self.assertEqual(self.driver._garden_view(0)[3],'ocr')
        self.assertEqual(self.driver.texts.call_count,2)

    def test_split_stage_needs_label_and_correct_position(self):
        rows = [('4/7',.99,(140,77)),('1/7',.99,(160,120))]
        self.assertEqual(board_rows(screen(),rows),rows)
        fixed = board_rows(screen('stage'),rows)
        self.assertEqual([r[0] for r in fixed],['阶段：4/7','1/7'])

    def test_missing_template_uses_full_ocr_for_rewards(self):
        self.driver.window.capture.return_value = self.off
        self.driver.texts = Mock(return_value=[('确认',1,(986,576)),('刷新',1,(310,576)),
                                               ('跳过',1,(753,576))])
        with patch('garden.quick._templates',return_value={}):
            page,_,_,source = self.driver._garden_view(0)
        self.assertEqual((page,source),('reward','ocr'))

    def replay(self, frame_at, expected):
        now = 0
        clicks = []
        def wait(delay):
            nonlocal now
            now += delay
            self.assertLess(now,40)
        def capture():
            return frame_at(now)
        self.driver.window.capture.side_effect = capture
        self.driver.window.click.side_effect = lambda x,y: clicks.append((now,round(x),round(y)))
        self.driver.control.wait.side_effect = wait
        with patch('garden.vision.time.monotonic',new=lambda:now), self.assertRaises(expected):
            self.driver.run_garden()
        return clicks

    def test_waits_for_active_confirm_and_does_not_double_submit(self):
        def frame_at(now):
            if now >= 4:
                raise Halt()
            return self.off if now < 2 else self.on
        clicks = self.replay(frame_at,Halt)
        self.assertEqual([(x,y) for _,x,y in clicks],[(947,144),(986,576)])
        self.assertGreaterEqual(clicks[0][0],1)
        self.assertGreaterEqual(clicks[1][0],2)
        self.assertFalse(list(self.root.rglob('*.png')))
        records = next(self.root.rglob('actions.jsonl')).read_text(encoding='utf-8').splitlines()
        self.assertEqual([json.loads(line)['source'] for line in records],['template']*2)

    def test_failed_selection_retries_only_once_and_never_confirms(self):
        clicks = self.replay(lambda now:self.off,RuntimeError)
        self.assertEqual([(x,y) for _,x,y in clicks],[(947,144)]*2)
        self.assertTrue(list(self.root.rglob('*.png')))

    def test_already_selected_card_only_retries_confirm_after_four_seconds(self):
        clicks = self.replay(lambda now:self.on,RuntimeError)
        self.assertEqual([(x,y) for _,x,y in clicks],[(986,576)]*2)
        self.assertGreaterEqual(clicks[1][0]-clicks[0][0],4)

    def test_interrupted_card_animation_resets_selection_wait(self):
        def frame_at(now):
            if now >= 3:
                raise Halt()
            return self.off if now < .7 else cards_with_no_rare_option
        cards_with_no_rare_option = self.off.copy()
        ImageDraw.Draw(cards_with_no_rare_option).rectangle((0,90,1279,200),fill='gray')
        clicks = self.replay(frame_at,Halt)
        self.assertEqual(len(clicks),1)
        self.assertGreaterEqual(clicks[0][0],1.7)
        self.assertEqual(clicks[0][1:],(640,144))

    def test_debug_mode_keeps_state_changes_even_without_text_changes(self):
        evidence = GardenEvidence(self.root/'debug',debug=True)
        for image in [self.off,self.off,self.on]:
            evidence.observe(image,[],'reward','template',reward_button(image))
        self.assertEqual(len(list(evidence.folder.glob('*.png'))),2)

    def test_failure_buffer_is_bounded_and_checkpoints_survive(self):
        evidence = GardenEvidence(self.root/'normal')
        for i in range(8):
            evidence.observe(self.off,[],'reward','template',i)
            if i == 0:
                evidence.action('开始游戏',(.9,.9))
        self.assertEqual(len(list(evidence.folder.glob('*.png'))),1)
        evidence.save_failure()
        self.assertEqual(sorted(int(p.stem) for p in evidence.folder.glob('*.png')),[1,5,6,7,8])
