from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cutrepo import Project


DEMO = """from cutrepo import ui
from moviepy import ColorClip
from subtitles import first

with ui.object('effect', 'Effect'):
    ui.source('effect.data', 'Data', '{}', language='json')

def motion(t):
    return {'dx': 2}

def render(s):
    from PIL import Image
    return Image.new('RGBA', (20,10), 'red')

ui.layer('captions', 'Captions', {
    0: ui.Text('one', first, render),
    1: ui.Text('two', 'second unique', render),
}, motion=motion)

def build():
    return ColorClip((100,100), color=(20,40,60), duration=2).with_fps(10)
"""


class LocationsTest(unittest.TestCase):
    def test_project_definitions_and_saved_values(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'main.py').write_text(DEMO)
            (root/'subtitles.py').write_text("\nfirst = 'first unique'\n")
            p = Project.open(root)
            refs = p.sources('captions', text='one')
            self.assertEqual(refs['内容'], {'path':'subtitles.py','line':2})
            self.assertEqual(refs['定义']['line'], 15)
            self.assertEqual(refs['动画']['line'], 8)
            self.assertEqual(p.sources('effect')['定义']['line'], 5)
            self.assertEqual(p.sources('effect')['源码 · effect.data']['line'], 6)
            copy = p.objects['captions'].duplicate()
            copy.texts.two = '改过的台词'
            p.objects['effect'].parameters.data = '{"value":2}'
            p.save()
            refs = p.sources(copy.id, text='two')
            self.assertEqual(refs['原文']['line'], 17)
            lines = (root/'scene.json').read_text().splitlines()
            self.assertIn('改过的台词', lines[refs['覆盖']['line']-1])
            self.assertIn('effect.data', lines[p.sources('effect')['覆盖 · effect.data']['line']-1])
            self.assertNotIn('覆盖', p.sources('captions', text='two'))
