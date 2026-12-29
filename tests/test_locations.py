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


class EditorTest(unittest.TestCase):
    def test_rebind_with_explicit_folder_and_no_window_reuse(self):
        import os
        # Keep the default unit suite independent of socket permissions.
        from unittest.mock import patch
        from cutrepo import editor
        with TemporaryDirectory() as folder, patch.object(Path, "is_socket", lambda path: path.name == "cli.sock"):
            workspace = Path(folder)
            root = workspace/'工程 folder'
            root.mkdir()
            (root/'main.py').touch()
            with patch.dict(os.environ, XDG_DATA_HOME=folder, VSCODE_IPC_HOOK_CLI=folder+'/cli.sock'), \
                    patch('shutil.which', return_value='/opt/code'), patch('subprocess.run') as run:
                run.return_value.returncode = 0
                run.return_value.stderr = b''
                editor.bind(root, 8888, workspace)
                os.environ['VSCODE_IPC_HOOK_CLI'] = folder+'/other.sock'
                editor.open_source(root, 8888, dict(path='main.py', line=21))
                self.assertEqual(run.call_args.args[0], ['/opt/code', folder, '--goto', str(root/'main.py')+':21:1'])
                self.assertEqual(run.call_args.kwargs['env']['VSCODE_IPC_HOOK_CLI'], folder+'/cli.sock')
                (root/'cards.rgb').touch()
                editor.open_source(root, 8888, dict(path='cards.rgb', line=1))
                self.assertEqual(run.call_args.args[0][-1], str(root/'cards.rgb')+':1:1')
                (workspace/'other.py').touch()
                (root/'outside.py').symlink_to(workspace/'other.py')
                for name in ('../other.py', 'outside.py'):
                    with self.assertRaises(ValueError):
                        editor.open_source(root, 8888, dict(path=name, line=1))
                with self.assertRaises(ValueError):
                    editor.bind(root, 8888, root/'child')
                self.assertEqual(run.call_count, 2)
                with patch('cutrepo.history.History.ensure'):
                    editor.open_git(root, 8888)
                self.assertEqual(run.call_args.args[0], ['/opt/code', folder, '--goto',
                    str(root/'.review/open.cutrepo-scm')+':1:1'])
                self.assertEqual(run.call_args.kwargs['env']['VSCODE_IPC_HOOK_CLI'], folder+'/cli.sock')


class ForwardingTest(unittest.TestCase):
    def test_authority(self):
        from types import SimpleNamespace
        from cutrepo.server import Handler
        for host in ('localhost:4888', '127.0.0.1:55555', '[::1]:4444'):
            client = SimpleNamespace(headers={'Host':host,'Origin':'http://'+host})
            self.assertTrue(Handler.local(client))
            client.headers['Origin'] = 'http://localhost:8080'
            self.assertFalse(Handler.local(client))
        for host in ('localhost.example:5555', 'localhost:65536', 'example.com:8787', 'localhost:0'):
            self.assertFalse(Handler.local(SimpleNamespace(headers={'Host':host})))
