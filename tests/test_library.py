"""Multi-project behavior without binding a port or touching user state."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cutrepo import Project
from cutrepo.library import Library, create, project_path


class LibraryTest(unittest.TestCase):
    def test_independent_paths(self):
        with TemporaryDirectory() as temp:
            a, b = [Path(temp)/name for name in ('相同 模块 A', '相同 模块 B')]
            cwd = Path.cwd()
            for path, value in [(a, 12), (b, 67)]:
                path.mkdir()
                (path/'settings.py').write_text(f'value = {value}')
                (path/'main.py').write_text("""
from cutrepo import ui
import settings
from moviepy import ColorClip
with ui.object('obj', 'Example'):
    ui.slider('obj.amount', 'Amount', default=settings.value, min=0, max=100)
def build():
    return ColorClip((32,16),color=(0,0,0),duration=1).with_fps(10)
""")
            first, second = Project.open(a), Project.open(b)
            self.assertEqual(first.objects['obj'].parameters.amount, 12)
            self.assertEqual(second.objects['obj'].parameters.amount, 67)
            first.objects['obj'].parameters.amount = 40
            first.save()
            self.assertEqual(Project.open(a).objects['obj'].parameters.amount, 40)
            self.assertFalse((b/'scene.json').exists())
            self.assertEqual(Path.cwd(), cwd)

    def test_remember_without_execution(self):
        with TemporaryDirectory() as temp, patch.dict(os.environ, {'XDG_DATA_HOME':temp}):
            root = Path(temp)/'real'
            create(root)
            with self.assertRaises(ValueError):
                create(root)
            with self.assertRaises(ValueError):
                project_path('relative')
            link = Path(temp)/'link'
            link.symlink_to(root)
            library = Library()
            key = library.register(root)
            self.assertEqual(library.register(link), key)
            loaded = Library()
            self.assertEqual([item['id'] for item in loaded.listing()], [key])
            self.assertIsNone(loaded.lookup(key))
            self.assertFalse((root/'.review').exists())
            loaded.close(key, forget=True)
            self.assertEqual(Library().listing(), [])
            self.assertTrue((root/'main.py').is_file())
