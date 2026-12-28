import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moviepy import ColorClip
from PIL import Image

from cutrepo import Assets, Conflict, documents


class AssetTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, CUTREPO_ASSET_ROOTS='')
        env.start()
        self.addCleanup(env.stop)
        self.base = Path(tmp.name).resolve()
        self.root = self.base/'project'
        self.folder = self.root/'assets'
        self.folder.mkdir(parents=True)
        (self.root/'main.py').touch()
        self.items = Assets(self.root)
        self.file = self.folder/'旧名.png'
        Image.new('RGB', (8, 8), 'red').save(self.file)
        self.raw = self.file.read_bytes()

    def test_nested_move_cache_and_dependency_tracking(self):
        entry = self.items.add('猫', 'assets/旧名.png')
        self.assertEqual(entry['sha256'], hashlib.sha256(self.raw).hexdigest())
        with patch('cutrepo.assets._hash', side_effect=AssertionError):
            self.assertEqual(self.items.resolve('猫'), self.file)
        folder = self.folder/'表情'
        folder.mkdir()
        new = self.file.rename(folder/'开车猫.png')
        (self.folder/'fake.png').write_bytes(b'X'*len(self.raw))
        with documents.track_inputs() as inputs:
            self.assertEqual(self.items.resolve('猫'), new)
        self.assertIn(str(new), inputs)
        self.assertIn(str(self.items.file), inputs)
        self.assertEqual(self.items.entries()['猫']['path'], 'assets/表情/开车猫.png')
        shutil.rmtree(self.items.cache)
        self.assertEqual(self.items.resolve('猫'), new)

    def test_changed_file_even_with_same_mtime(self):
        self.items.add('猫', self.file)
        old = self.file.stat()
        self.file.write_bytes(b'Z'*len(self.raw))
        os.utime(self.file, ns=(old.st_atime_ns, old.st_mtime_ns))
        with self.assertRaises(Conflict):
            self.items.resolve('猫')
        with self.assertRaises(Conflict):
            self.items.add('猫', self.file)
        self.items.add('猫', self.file, replace=True)
        self.assertEqual(self.items.resolve('猫'), self.file)

    def test_migration_does_not_write_machine_path_to_lock(self):
        self.items.add('猫', self.file)
        raw = self.items.file.read_bytes()
        other = self.base/'库'
        other.mkdir()
        new = self.file.rename(other/'新名.png')
        with self.assertRaises(FileNotFoundError):
            self.items.resolve('猫')
        with patch.dict(os.environ, CUTREPO_ASSET_ROOTS=str(other)):
            self.assertEqual(self.items.resolve('猫'), new)
        self.assertEqual(self.items.resolve('猫'), new)
        self.assertEqual(self.items.file.read_bytes(), raw)
        self.assertEqual(self.items.resolve('猫', search=[other]), new)
        self.assertEqual(self.items.entries()['猫']['path'], '../库/新名.png')

    def test_no_false_relink_or_reset(self):
        self.items.add('猫', self.file)
        old = self.items.file.read_bytes()
        self.file.unlink()
        (self.folder/'candidate').write_bytes(b'A'*len(self.raw))
        with self.assertRaises(FileNotFoundError):
            self.items.resolve('猫')
        self.assertEqual(self.items.file.read_bytes(), old)
        self.items.file.write_text('{"broken": {}}')
        with self.assertRaises(ValueError):
            self.items.add('other', self.folder/'candidate')
        self.assertEqual(self.items.file.read_text(), '{"broken": {}}')

    def test_prefer_project_and_repair_without_overwriting_other_names(self):
        external = self.base/'external'
        external.mkdir()
        original = self.file.rename(external/'猫.png')
        self.items.add('猫', original)
        self.items.add('副本', original)
        original.rename(external/'new.png')
        self.file.write_bytes(self.raw)
        self.assertEqual(self.items.resolve('猫'), self.file)
        self.assertEqual(self.items.entries()['副本']['path'], '../external/猫.png')

    def test_refuse_unstable_input_and_leave_manifest_unchanged(self):
        def mutate(stream):
            self.file.write_bytes(b'changed')
            return hashlib.sha256(stream.read()).hexdigest()
        with patch('cutrepo.assets._hash', side_effect=mutate), self.assertRaises(Conflict):
            self.items.add('猫', self.file)
        self.assertFalse(self.items.file.exists())

    def test_render_image_sound_and_video_after_rename(self):
        source = self.folder/'画面.mp4'
        ColorClip((64, 64), color=(0, 0, 220), duration=1).with_fps(10).write_videofile(
            str(source), codec='libx264', audio=False, logger=None)
        sound = self.base/'声音.wav'
        shutil.copy(Path(__file__).resolve().parents[1]/'examples/sound/assets/impact.wav', sound)
        self.items.add('蓝', source)
        self.items.add('红', self.file)
        self.items.add('声', sound)
        main = self.root/'main.py'
        main.write_text("""from cutrepo import asset, ui, preview_cache
ui.layer('red', '红', asset('红'), position=(32, 32), z=2)
ui.video('blue', '蓝', asset('蓝'), position=(32,32), z=1)
ui.audio('sound', '声', asset('声'))
@preview_cache(depends_on=asset('蓝'))
def build():
    return asset('蓝').clip(fps=10, audio=False)
""")
        def render(name):
            subprocess.run([sys.executable, '-m', 'cutrepo.render', name, '--frame', '0.1'],
                           cwd=self.root, check=True)
            return (self.root/name).read_bytes()
        before = render('first.png')
        with Image.open(self.root/'first.png') as im:
            self.assertEqual(im.getpixel((32,32))[:3], (255,0,0))
        for path in [source, self.file, sound]:
            path.rename(path.with_stem('移动 '+path.stem))
        self.assertEqual(before, render('second.png'))
        self.assertTrue(all('移动 ' in v['path'] for v in self.items.entries().values()))

    def test_cli_paths_and_partial_failure(self):
        def cli(*args, code=0):
            p = subprocess.run([sys.executable, '-m', 'cutrepo', 'assets', *args,
                                '--project', 'project'], cwd=self.base, capture_output=True, text=True)
            self.assertEqual(p.returncode, code, p.stderr)
            return json.loads(p.stdout)
        entry = cli('add', '猫', 'project/assets/旧名.png')
        self.assertEqual(cli('list'), {'猫': entry})
        self.file.rename(self.base/'new.png')
        result = cli('relink', '不存在', '猫', '--search', '.', code=1)
        self.assertIn('error', result['不存在'])
        self.assertEqual(result['猫'], str(self.base/'new.png'))
