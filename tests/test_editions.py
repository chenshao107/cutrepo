"""Named delivery is isolated from the open cut and other jobs."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from cutrepo import Delivery, Project, editions


SCRIPT = """
from moviepy import ColorClip
from cutrepo import ui, Delivery

DELIVERIES = {
    'short': Delivery(size=(96,96), start=.1, end=.4, cover=.2),
    'broken': Delivery(end=20),
    '完整': Delivery('review', cover=0),
}
def build():
    color = (255,0,0) if ui.edition == 'short' else (0,255,0)
    return ColorClip((128,64), color=color, duration=.6).with_fps(10)
"""


class EditionTest(unittest.TestCase):
    def test_batch(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'main.py').write_text(SCRIPT)
            p = Project.open(root)
            for names in ([], ['bad'], ['short', 'short']):
                with self.assertRaises(ValueError):
                    editions.selected(p, names)
            cmd = [sys.executable, '-m', 'cutrepo', 'deliver', '--project', str(root)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            a, b, c = json.loads(result.stdout)
            self.assertIn('error', b)
            self.assertNotIn('error', a)
            self.assertNotIn('error', c)
            output = root/'output'
            self.assertFalse((output/'broken.mp4').exists())
            self.assertFalse((root/'scene.json').exists())
            with Image.open(output/a['cover']) as cover:
                self.assertEqual(cover.size, (96, 96))
                self.assertEqual(cover.getpixel((48,48)), (255,0,0))
            with Image.open(output/c['cover']) as cover:
                self.assertEqual(cover.getpixel((48,32)), (0,255,0))
            from moviepy import VideoFileClip
            with VideoFileClip(str(output/a['file'])) as clip:
                self.assertEqual(clip.size, [96,96])
                self.assertAlmostEqual(clip.duration, .3, places=2)
            retry, = json.loads(subprocess.check_output([*cmd, '完整']))
            self.assertEqual(retry['file'], '完整 (2).mp4')
            self.assertEqual(retry['cover'], '完整 (2).png')

    def test_invalid(self):
        for params in [dict(size=(0, 90)), dict(start=-2), dict(cover=2, end=2),
                       dict(preset='lossless', crf=17)]:
            with self.assertRaises(ValueError):
                Delivery(**params)
        with self.assertRaises(ValueError):
            editions.describe(type('Main', (), {'DELIVERIES': {'../bad': Delivery()}}))
