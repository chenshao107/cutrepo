import base64
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave
from PIL import Image

from cutrepo import Conflict
from cutrepo.checkpoints import Checkpoints
from cutrepo.comparison import compare

SCRIPT = """
from cutrepo import ui, MediaSource
from moviepy import ColorClip
from PIL import Image
from pathlib import Path
assert Path('../shared').exists()
with ui.group_object('group', '标记'):
    ui.layer('picture', '贴图', 'assets/red.png', position=(POS, 10))
    ui.audio('sound', '声音', 'assets/tick.wav', volume=GAIN)
with ui.object('card','卡片'):
    ui.source('card.label', '标签', 'SECRET', language='html')
def build():
    return ColorClip((40,20), color=(0,0,0), duration=1).with_fps(10)
"""


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/'工程'
        (self.root/'assets').mkdir(parents=True)
        (self.root.parent/'shared').touch()
        Image.new('RGB', (6, 6), 'red').save(self.root/'assets/red.png')
        with wave.open(str(self.root/'assets/tick.wav'), 'wb') as audio:
            audio.setparams((1, 2, 8000, 8000, 'NONE', 'NONE'))
            audio.writeframes(bytes(16000))
        self.main = self.root/'main.py'
        self.main.write_text(SCRIPT.replace('POS', '10').replace('GAIN', '.35'))
        self.cp = Checkpoints(self.root)
        self.key = self.cp.run('create', label='old')['id']
        self.main.write_text(SCRIPT.replace('POS', '30').replace('GAIN', '.75').replace('SECRET','UPDATED'))

    def test_compare_working_and_history(self):
        current = self.main.read_bytes()
        result = compare(self.root, id=self.key, time=.6)
        self.assertTrue(result['left'].get('image'), result['left'].get('error'))
        self.assertNotIn('SECRET', json.dumps(result['changes']))
        self.assertEqual({r['id'] for r in result['changes']}, {'picture','sound','card'})
        for side, x in [('left',10),('right',30)]:
            raw = base64.b64decode(result[side]['image'].split(',')[1])
            with Image.open(BytesIO(raw)) as image:
                self.assertEqual(image.getpixel((x, 10)), (255,0,0))
                self.assertEqual(image.getpixel((40-x, 10)), (0,0,0))
        self.assertEqual(self.main.read_bytes(), current)
        key = self.cp.run('create', label='new')['id']
        self.main.write_text('raise RuntimeError')
        historical = compare(self.root, id=self.key, other=key, time=3)
        self.assertEqual(result['changes'], historical['changes'])
        self.assertIn('已结束', historical['left']['error'])
        self.assertEqual(list(self.root.parent.glob('.cutrepo-compare-*')), [])

    def test_stale_and_invalid_script(self):
        with self.assertRaises(Conflict):
            compare(self.root, id=self.key, time=0, against='stale')
        self.main.write_text('raise RuntimeError("no source")')
        result = compare(self.root, id=self.key, time=0)
        self.assertIn('image',result['left'])
        self.assertIn('RuntimeError',result['right']['error'])
        self.assertIsNone(result['changes'])
        self.assertFalse((self.root/'scene.json').exists())
