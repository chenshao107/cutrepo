"""The public CLI never overwrites a source, sibling metadata or old delivery."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from cutrepo.cli import publish


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root/'main.py').write_text(
            'from moviepy import ColorClip\n'
            'def build(): return ColorClip((24,24), color=(120,0,1), duration=1).with_fps(10)\n')

    def render(self, *options, check=True):
        return subprocess.run([sys.executable, '-m', 'cutrepo', 'render', *options],
                              cwd=self.root, capture_output=True, text=True, check=check)

    def test_default_demo_exports_both_impacts(self):
        import shutil
        import numpy as np
        from moviepy.config import FFMPEG_BINARY

        demo = Path(__file__).resolve().parents[1] / 'examples/moon'
        shutil.copy(demo / 'main.py', self.root)
        shutil.copytree(demo / 'assets', self.root / 'assets')
        self.render('moon.mp4')
        rate = 48000
        data = subprocess.check_output([FFMPEG_BINARY, '-v', 'error', '-i', 'moon.mp4',
                                        '-ac', '1', '-ar', str(rate), '-f', 'f32le', 'pipe:1'],
                                       cwd=self.root)
        pcm = np.frombuffer(data, dtype='<f4')
        self.assertAlmostEqual(len(pcm) / rate, 9, delta=.05)
        self.assertLess(abs(pcm[:3*rate]).max(), .01)
        for t in (4, 7):
            self.assertGreater(abs(pcm[t*rate:t*rate + rate//4]).max(), .05)

    def test_sidecars_and_temporary_audio(self):
        original = self.root/'scene.json'
        original.write_text('{"format": 1, "parameters": {}, "timeline": null, '
                            '"images": [], "removed": [], "copies": {}, "overrides": {}}')
        data = original.read_bytes()
        audio = self.root/'scene.tmp.mp3'
        audio.write_bytes(b'not temporary')
        result = self.render('scene.mp4','--preview')
        self.assertEqual(Path(result.stdout.strip()), self.root/'scene (2).mp4')
        self.assertTrue((self.root/'scene (2).json').exists())
        self.assertEqual(original.read_bytes(), data)
        self.assertEqual(audio.read_bytes(), b'not temporary')
        self.assertFalse((self.root/'scene.mp4').exists())

    def test_no_clobber_and_no_partial_frame(self):
        original = self.root/'photo.png'
        original.write_bytes(b'keep')
        (self.root/'cover.png').symlink_to(original)
        result = self.render('cover.png','--frame','0')
        self.assertEqual(Path(result.stdout.strip()), self.root/'cover (2).png')
        self.assertEqual(original.read_bytes(), b'keep')
        self.assertTrue((self.root/'cover.png').is_symlink())
        self.assertNotEqual(self.render('cover.png','--frame','10',check=False).returncode, 0)
        self.assertFalse((self.root/'cover (3).png').exists())
        self.assertEqual(list(self.root.glob('.cutrepo-*')), [])

    def test_two_writers(self):
        target = self.root/'film.mp4'
        target.write_bytes(b'keep')
        def deliver(n):
            staged = self.root/f'{n}.mp4'
            staged.write_text(str(n))
            staged.with_suffix('.json').write_text(str(n))
            return publish(staged, target)
        with ThreadPoolExecutor(2) as pool:
            paths = set(pool.map(deliver, [1,2]))
        self.assertEqual(paths, {self.root/'film (2).mp4', self.root/'film (3).mp4'})
        self.assertEqual(target.read_bytes(), b'keep')
        self.assertFalse(target.with_suffix('.json').exists())
        for path in paths:
            self.assertEqual(path.read_bytes(), path.with_suffix('.json').read_bytes())
