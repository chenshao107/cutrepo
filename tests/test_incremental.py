"""Exercise two independent renderer processes, including cold vs warm pixels."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moviepy.config import FFMPEG_BINARY
from cutrepo.incremental import Preview


PROJECT = """
from pathlib import Path
from moviepy import ColorClip
from PIL import Image
from cutrepo import preview_cache, ui

@preview_cache(depends_on=['shade.txt'])
def build():
    return ColorClip((40,32), color=(int(Path('shade.txt').read_text()), 0, 0), duration=1).with_fps(10)

@preview_cache()
def draw(doc):
    return Image.new('RGBA', doc.size, doc.text)

ui.source_layer('text', 'Two cues', {0: ('one', 'red'), .5: ('two', 'blue')},
                size=(12,10), render=draw)
ui.video('a','Left', 'source.mp4', crop=(0,0,24,24), end=.5)
ui.video('b','Right', 'source.mp4', crop=(8,0,24,24), end=.5)
ui.audio('audio', 'Voice', 'source.mp4', end=.5)
"""


class IncrementalTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = dict(os.environ, CUTREPO_PREVIEW_CACHE_MB='32')
        self.main = self.root/'main.py'
        self.main.write_text(PROJECT)
        (self.root/'shade.txt').write_text('10')

    def footage(self, color='blue'):
        subprocess.run([FFMPEG_BINARY,'-v','error','-y','-f','lavfi','-i',
                        f'color=c={color}:s=48x32:r=10:d=1', '-f','lavfi','-i',
                        'sine=duration=1', '-c:v','libx264','-c:a','aac',
                        str(self.root/'source.mp4')], check=True)

    def render(self, name, interactive=True):
        command = [sys.executable, '-B', '-m', 'cutrepo.render', name+'.mp4']
        if interactive:
            command += ['--preview', '--interactive']
        subprocess.run(command, cwd=self.root, env=self.env, check=True)
        if interactive:
            return json.loads((self.root/(name+'.json')).read_text())['build']['stages']

    def test_layer_and_input_changes(self):
        self.footage()
        cold = self.render('cold')
        self.assertEqual(cold['plate']['miss'], 1)
        self.assertEqual(cold['video']['miss'], 2)
        self.assertEqual(cold['document']['miss'], 2)
        self.assertEqual(cold['waveform']['miss'], 1)
        self.main.write_text(PROJECT.replace("'one', 'red'", "'one', 'green'"))
        changed = self.render('changed')
        for kind, n in [('plate',1), ('waveform',1), ('video',2), ('document',1)]:
            self.assertEqual(changed[kind]['hit'], n)
        self.assertEqual(changed['document']['miss'], 1)
        for suffix in ['.mp4', '.jpg', '.0.1.webp', '.2.0.webp']:
            self.assertEqual((self.root/('changed'+suffix)).read_bytes(),
                             (self.root/('cold'+suffix)).read_bytes())
        self.assertNotEqual((self.root/'changed.0.0.webp').read_bytes(),
                            (self.root/'cold.0.0.webp').read_bytes())
        self.main.write_text(PROJECT.replace('crop=(8,','crop=(6,'))
        crop = self.render('crop')
        self.assertEqual(crop['video']['hit'], 1)
        self.assertEqual(crop['video']['miss'], 1)
        self.assertEqual(crop['plate']['hit'], 1)
        (self.root/'shade.txt').write_text('90')
        dep = self.render('dep')
        self.assertEqual(dep['plate']['miss'], 1)
        self.assertEqual(dep['video']['hit'], 2)
        inputs = json.loads((self.root/'dep.inputs.json').read_text())
        self.assertIn('shade.txt', inputs)
        self.footage('green')
        replaced = self.render('replaced')
        self.assertEqual(replaced['waveform']['miss'], 1)
        self.assertEqual(replaced['video']['miss'], 2)
        self.assertEqual(replaced['plate']['hit'], 1)
        self.assertNotEqual((self.root/'dep.1.0.webp').read_bytes(),
                            (self.root/'replaced.1.0.webp').read_bytes())

    def test_unknown_code_and_export(self):
        self.main.write_text(PROJECT.split('@preview_cache()')[0].replace(
            "@preview_cache(depends_on=['shade.txt'])", ''))
        self.assertEqual(self.render('first')['plate']['skipped'], 1)
        self.main.write_text(PROJECT.split('@preview_cache()')[0])
        self.render('opted')
        self.assertEqual(self.render('second')['plate']['hit'], 1)
        self.main.write_text(self.main.read_text().replace('0, 0)', '150, 0)'))
        self.assertEqual(self.render('code')['plate']['miss'], 1)
        self.env['CUTREPO_PREVIEW_CACHE_MB'] = '0'
        self.assertEqual(self.render('off')['plate']['skipped'], 1)
        self.assertEqual((self.root/'off.mp4').read_bytes(), (self.root/'code.mp4').read_bytes())
        self.env['CUTREPO_PREVIEW_CACHE_MB'] = '32'
        self.main.write_text("""from cutrepo import preview_cache
from moviepy import ColorClip
from pathlib import Path
@preview_cache()
def build():
    return ColorClip((40,32), color=(int(Path('shade.txt').read_text()),0,0), duration=1).with_fps(10)
""")
        self.render('declared')
        (self.root/'shade.txt').write_text('210')
        self.render('final', interactive=False)
        raw = subprocess.check_output([FFMPEG_BINARY, '-v', 'error', '-i', str(self.root/'final.mp4'),
                                       '-frames:v', '1', '-pix_fmt', 'rgb24','-f','rawvideo','-'])
        self.assertGreater(raw[0], 190)

    def test_plain_media_and_timeline(self):
        self.footage()
        self.main.write_text("""from cutrepo import MediaSource
def build():
    return MediaSource('source.mp4').clip(fps=10)
""")
        self.render('first')
        self.assertEqual(self.render('second')['plate']['hit'], 1)
        (self.root/'timeline.json').write_text(json.dumps(dict(fps=10, frames=10, segments=[[2,8]])))
        self.assertEqual(self.render('shorter')['plate']['miss'], 1)
        self.main.write_text(self.main.read_text().replace('fps=10)', 'fps=10).without_audio()'))
        self.assertEqual(self.render('effect')['plate']['skipped'], 1)

    @unittest.skipUnless(os.getenv('CUTREPO_TEST_HTML'), 'requires Chromium')
    def test_html_asset_revalidation(self):
        (self.root/'assets').mkdir()
        css = self.root/'assets/style.css'
        css.write_text('body { background: red }')
        self.main.write_text(PROJECT.split('@preview_cache()')[0] + """
ui.html('card','Card', '<link rel="stylesheet" href="assets/style.css">', size=(16,16),layout=True)
""")
        self.render('one')
        self.assertEqual(self.render('two')['document']['hit'], 1)
        self.assertIn('assets/style.css', json.loads((self.root/'two.inputs.json').read_text()))
        css.write_text('body { background: blue }')
        self.assertEqual(self.render('three')['document']['miss'], 1)
        self.assertNotEqual((self.root/'one.0.0.webp').read_bytes(), (self.root/'three.0.0.webp').read_bytes())

    def test_declared_factories_and_processing(self):
        self.footage()
        code = PROJECT.split('@preview_cache()')[0] + """
from functools import partial

@preview_cache(version=1)
def sprite(i):
    return Image.new('RGB', (12,8), (i*3, 0, 0))

@preview_cache()
def effect(rgb):
    return 255-rgb

ui.layer('moving', 'Moving', {i/10: partial(sprite, i) for i in range(10)})
ui.video('decal', 'Decal', 'source.mp4', process=effect)
"""
        self.main.write_text(code)
        self.render('first')
        hot = self.render('hot')
        self.assertEqual(hot['sequence']['hit'], 1)
        self.assertEqual(hot['video']['hit'], 1)
        self.main.write_text(code.replace('version=1','version=2').replace('return 255-rgb','return rgb'))
        changed = self.render('changed')
        self.assertEqual(changed['sequence']['miss'], 1)
        self.assertEqual(changed['video']['miss'], 1)
        self.assertEqual(changed['plate']['hit'], 1)
        self.main.write_text(code.replace('@preview_cache()', ''))
        self.assertEqual(self.render('opaque')['video']['skipped'], 1)

    def test_imported_helper_is_watched_on_hits(self):
        outside = self.root/'lib'
        outside.mkdir()
        helper = outside/'shade.py'
        helper.write_text('def shade(): return 8\n')
        self.main.write_text("""from moviepy import ColorClip
from cutrepo import preview_cache
from lib.shade import shade
@preview_cache(depends_on=[shade])
def build():
    return ColorClip((40,32), color=(shade(),0,0), duration=1).with_fps(10)
""")
        self.render('cold')
        self.assertEqual(self.render('warm')['plate']['hit'], 1)
        self.assertIn('lib/shade.py', json.loads((self.root/'warm.inputs.json').read_text()))
        helper.write_text('def shade(): return 240\n')
        self.assertEqual(self.render('modified')['plate']['miss'], 1)

    def test_corruption_and_size_cap(self):
        with patch.dict(os.environ, CUTREPO_PREVIEW_CACHE_MB='1'):
            cache = Preview(self.root)
        target = self.root/'output'
        def generate():
            target.write_bytes(b'1'*600000)
        cache.files('plate', 'a', [target], generate)
        next(cache.root.glob('*.zip')).write_bytes(b'broken')
        cache.files('plate', 'a', [target], generate)
        cache.files('plate', 'b', [target], generate)
        report = cache.report()
        self.assertEqual(report['stages']['plate']['miss'], 3)
        self.assertLess(report['bytes'], 1024**2)
        self.assertEqual(len(list(cache.root.glob('*.zip'))), 1)
