"""Check the packaged example in isolation, including actual encoded audio."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from moviepy import VideoFileClip
from imageio_ffmpeg import get_ffmpeg_exe

import ui


class RenderTest(unittest.TestCase):
    def test_validation(self):
        spec = dict(kind='slider', id='power', min=0, max=100)
        for value in (-1, 101, True, float('nan'), '5'):
            with self.assertRaises(ValueError):
                ui.validate(spec, value)
        self.assertEqual(ui.validate(spec, 0), 0)
        with self.assertRaises(ValueError):
            ui.validate_all([spec], {'wrong': 10})

    def test_object_ranges(self):
        for span in (dict(start=-1), dict(start=2, end=2), dict(start=1, at=0),
                     dict(end=5, at=5), dict(end=float('nan'))):
            with self.assertRaises(ValueError):
                with ui.object('invalid', 'Invalid', **span):
                    pass
        with ui.object('test', 'Scope', start=1, at=1):
            with self.assertRaises(ValueError):
                with ui.object('nested', 'Nested'):
                    pass
        with self.assertRaises(ValueError):
            with ui.object('test', 'Duplicate'):
                pass

    def test_shared_parameter(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for filename in ('project.py','scene.py','layers.py','timeline.py','main.py','render.py','ui.py'):
                shutil.copy(filename, root)
            shutil.copytree('assets', root/'assets')

            def render(power):
                (root/'parameters.json').write_text(json.dumps({'hit.power':power}))
                subprocess.run([sys.executable, 'render.py', 'sample.mp4',
                                '--start', '4', '--end', '4.5'], cwd=root, check=True)
                with VideoFileClip(str(root/'sample.mp4'), audio=False) as clip:
                    pcm = subprocess.check_output([get_ffmpeg_exe(), "-v", "error", "-i",
                                                   str(root/"sample.mp4"), "-f", "f32le", "-vn", "-"])
                    audio = np.frombuffer(pcm, dtype="<f4")
                    return clip.get_frame(1/24).mean(), np.sqrt(np.mean(audio**2))

            dark, quiet = render(20)
            bright, loud = render(90)
            self.assertGreater(bright, dark+15)
            self.assertGreater(quiet, 0)
            self.assertGreater(loud, quiet*3)


if __name__ == '__main__':
    unittest.main()
