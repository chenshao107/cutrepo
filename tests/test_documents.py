"""Contract for project-defined static document renderers."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image
from cutrepo import Project, ui
from cutrepo.layers import ImageSequence


class DocumentTest(unittest.TestCase):
    def setUp(self):
        state = patch.multiple(ui, layers=[], _object_ids=set(), _controls={}, _values={},
                               _control_revision=0)
        state.start()
        self.addCleanup(state.stop)

    def sequence(self, source, render, **options):
        layer = ui.source_layer('test', 'Test', source, size=(8, 8), render=render, **options)
        return ImageSequence(layer.source, 10, 30)

    def test_cache_respects_drafts_keys_and_controls(self):
        calls = []
        tint = ui.color('tint', 'Tint', '#ff0000')

        def draw(doc):
            calls.append((doc.key, doc.text))
            return Image.new('RGB', doc.size, tint.value)

        seq = self.sequence({0: ('a', 'x'), 1: None, 2: ('b', 'x')}, draw, language='custom')
        self.assertEqual(seq.meta['gaps'], [1])
        self.assertIsNone(seq.image(1).getbbox())
        self.assertEqual(seq.image(0).getpixel((0, 0)), (255, 0, 0, 255))
        seq.image(0)
        seq.image(0, {'a': 'draft'})
        seq.image(2)
        ui.update({'tint': '#00ff00'})
        self.assertEqual(seq.image(0).getpixel((0, 0)), (0, 255, 0, 255))
        ui.update({'tint': '#00ff00'})
        seq.image(0)
        self.assertEqual(calls, [('a', 'x'), ('a', 'draft'), ('b', 'x'), ('a', 'x')])

    def test_no_cache_and_bad_output(self):
        calls = []

        def draw(doc):
            calls.append(doc.text)
            return Image.new('RGB', (1, 1) if doc.text == 'bad' else doc.size)

        seq = self.sequence('ok', draw, cache=False)
        seq.image(0)
        seq.image(0)
        self.assertEqual(calls, ['ok', 'ok'])
        with self.assertRaisesRegex(ValueError, 'Pillow'):
            seq.image(0, {'main': 'bad'})

    def test_duplicate_keys(self):
        with self.assertRaisesRegex(ValueError, '重复源码'):
            self.sequence({0: ('a', 'x'), 1: ('a', 'y')}, lambda doc: Image.new('RGB', doc.size))

    def test_file_override_clone_locations_and_export(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root/'paint.swatch'
            data.write_text('red')
            (root/'draw.py').write_text("""
from PIL import Image
def paint(doc):
    assert str(doc.path) == 'paint.swatch'
    return Image.new('RGBA', doc.size, doc.text)
""")
            (root/'main.py').write_text("""
from pathlib import Path
from moviepy import ColorClip
from cutrepo import ui
from draw import paint
ui.source_layer('color', 'Color', Path('paint.swatch'), size=(32,32),
                language='swatch', render=paint)
def build():
    return ColorClip((32,32), color=(0,0,0), duration=1).with_fps(10)
""")
            project = Project.open(root)
            refs = project.sources('color', cue='main')
            self.assertEqual(refs['内容']['path'], data.name)
            self.assertEqual(refs['渲染器']['path'], 'draw.py')
            clone = project.duplicate('color')
            clone.sources.main = 'blue'
            self.assertEqual(clone.texts.main, 'blue')
            project.save()
            saved = json.loads((root/'scene.json').read_text())
            self.assertEqual(saved['overrides'][clone.id], {'texts': {'main': 'blue'}})
            data.write_text('green')
            project = Project.open(root)
            self.assertEqual(project.objects['color'].sources.main, 'green')
            self.assertEqual(project.objects[clone.id].sources.main, 'blue')
            refs = project.sources(clone.id, cue='main')
            self.assertEqual(refs['覆盖']['path'], 'scene.json')
            self.assertEqual(refs['原文']['path'], data.name)
            subprocess.run([sys.executable, '-m', 'cutrepo.render', 'frame.png', '--frame', '0'],
                           check=True, cwd=root)
            with Image.open(root/'frame.png') as frame:
                self.assertEqual(frame.getpixel((16, 16))[:3], (0, 0, 255))
