"""Static layout, SVG, source mapping and actual compositing."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from cutrepo import Project, ui
from cutrepo.markup import asset, draw

SVG = """<svg viewBox="0 0 100 50" xmlns="http://www.w3.org/2000/svg">
<defs>
  <linearGradient id="fill"><stop stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient>
  <clipPath id="window"><circle cx="50" cy="25" r="20"/></clipPath>
</defs>
<path fill="url(#fill)" clip-path="url(#window)" d="M0 0h100v50H0Z"/>
</svg>"""


class MarkupTest(unittest.TestCase):
    def test_unsupported_asset_and_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'assets').mkdir()
            image = root/'assets/图.png'
            image.touch()
            (root/'private.png').touch()
            (root/'assets/link.png').symlink_to(root/'private.png')
            origin = 'https://cutrepo.invalid/'
            self.assertEqual(asset(root, origin+'assets/%E5%9B%BE.png'), image)
            for url in (origin+'assets/link.png', origin+'assets/../private.png',
                        origin+'private.png', 'file:///etc/passwd', 'https://other.invalid/assets/图.png'):
                self.assertIsNone(asset(root, url))
            with self.assertRaises(ValueError):
                ui.html('bad', 'bad', root/'file.html', size=(20, 20))
        self.assertIsNone(draw('', size=(20, 20), kind='svg').getbbox())

    @unittest.skipUnless(os.getenv('CUTREPO_TEST_HTML'), 'optional Chromium test')
    def test_static_grid_and_assets(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'assets').mkdir()
            Image.new('RGB', (20,20), 'blue').save(root/'assets/photo.png')
            (root/'assets/text.css').write_text('.row {display:flex} b {width:15px;background:#00ff00}')
            doc = """<!doctype html><html><head>
            <link rel="stylesheet" href="../assets/text.css">
            <style>main {display:grid;grid-template-columns:20px 50px}
            .row::after {content:'';width:10px;background:red}</style></head>
            <body><main><img src="../assets/photo.png"><div class="row"><b></b></div></main>
            <script>document.body.style.background='red'</script></body></html>"""
            with patch('cutrepo.markup.Path.cwd', return_value=root):
                im = draw(doc, size=(100,50), kind='html', source_path='scenes/card.html')
                self.assertEqual(im.getpixel((2, 2)), (0,0,255,255))
                self.assertEqual(im.getpixel((25, 2)), (0,255,0,255))
                self.assertEqual(im.getpixel((40, 2)), (255,0,0,255))
                self.assertEqual(im.getpixel((75, 25))[3], 0)
                with self.assertRaisesRegex(ValueError, '资源'):
                    draw('<img src="/assets/missing.png">', size=(100,50), kind='html')

    @unittest.skipUnless(os.getenv('CUTREPO_TEST_HTML'), 'optional Chromium test')
    def test_svg_and_errors(self):
        im = draw(SVG, size=(200,100), kind='svg')
        self.assertEqual(im.getpixel((10,10))[3], 0)
        self.assertTrue(70 < im.getpixel((100,50))[0] < 180)
        self.assertEqual(im.getbbox(), (60,10,140,90))
        for invalid in ('<svg><path></svg>', '<div/>'):
            with self.assertRaisesRegex(ValueError, 'SVG'):
                draw(invalid, size=(20,20), kind='svg')

    @unittest.skipUnless(os.getenv('CUTREPO_TEST_HTML'), 'optional Chromium test')
    def test_path_copy_edit_render(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'panel.html').write_text('<section style="background:blue;height:100%"></section>')
            (root/'arrow.svg').write_text(SVG)
            (root/'main.py').write_text("""from cutrepo import ui
from pathlib import Path
from moviepy import ColorClip
ui.html('panel', 'Panel', Path('panel.html'), size=(100,50))
ui.svg('arrow', 'Arrow', {0:None, .5:('first',Path('arrow.svg'))}, size=(100,50), z=1)
def build():
    return ColorClip((100,50), color=(1,2,3), duration=2).with_fps(10)
""")
            project = Project.open(root)
            self.assertEqual(project.sources('panel',text='html')['内容']['path'], 'panel.html')
            dup = project.objects['arrow'].duplicate()
            dup.texts.first = SVG.replace('url(#fill)', '#ff00ff')
            project.save()
            self.assertEqual(project.sources(dup.id,text='first')['原文']['path'], 'arrow.svg')
            self.assertEqual(project.objects['arrow'].texts.first, SVG)
            self.assertEqual((root/'arrow.svg').read_text(), SVG)
            subprocess.run([sys.executable, '-m', 'cutrepo.render', 'sample.png', '--frame', '1'],
                           cwd=root, check=True)
            with Image.open(root/'sample.png') as frame:
                self.assertEqual(frame.getpixel((50,25)), (255,0,255))
                self.assertEqual(frame.getpixel((5,5)), (0,0,255))
