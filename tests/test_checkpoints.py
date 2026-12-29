import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from cutrepo import Conflict
from cutrepo.checkpoints import Checkpoints


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.main = self.root/'main.py'
        self.main.write_text("raise Exception('never import me')")
        self.cp = Checkpoints(self.root)

    def test_round_trip(self):
        for name in ['cards/a.html', 'a.svg', 'stickers/a.png', 'assets.lock', 'analysis/t.json',
                     'output/test.json', 'raw.mp4', 'unrelated.json', '.env', 'scene.json']:
            path = self.root/name
            path.parent.mkdir(exist_ok=True)
            path.write_text('{}')
        cache = self.root/'.review'
        cache.mkdir()
        (cache/'notes.json').write_text('[{"id":"note"}]')
        key = self.cp.run('create', label='before')['id']
        self.assertEqual(self.cp.run('list')[0]['notes'], ['note'])
        (self.root/'scene.json').write_text('{"overrides":{"title":{"x":3}}}')
        (self.root/'cards/a.html').unlink()
        (self.root/'new.py').write_text('new')
        (self.root/'raw.mp4').write_text('raw')
        (self.root/'unrelated.json').write_text('untouched')
        (self.root/'stickers/a.png').write_bytes(b'new')
        diff = self.cp.run('diff', id=key)
        self.assertEqual(set(diff['changes']), {'new.py','stickers/a.png','cards/a.html','scene.json'})
        self.assertEqual(diff['objects'], ['title'])
        self.main.write_text('human edit')
        with self.assertRaises(Conflict):
            self.cp.run('restore', id=key, against=diff['against'])
        backup = self.cp.run('restore', id=key, against=self.cp.run('diff', id=key)['against'])['backup']
        self.assertFalse(self.cp.run('diff', id=key)['changes'])
        self.assertEqual((self.root/'raw.mp4').read_text(), 'raw')
        self.assertFalse((self.root/'new.py').exists())
        self.assertEqual((self.root/'unrelated.json').read_text(), 'untouched')
        self.cp.run('restore', id=backup, against=self.cp.run('diff', id=backup)['against'])
        self.assertEqual(self.main.read_text(), 'human edit')
        self.assertTrue((self.root/'new.py').exists())

    def test_links_and_integrity(self):
        key = self.cp.run('create', label='snapshot')['id']
        self.main.unlink()
        self.main.symlink_to(self.root/'other')
        with self.assertRaises(ValueError):
            self.cp.run('diff', id=key)
        self.main.unlink()
        self.main.write_text('changed')
        diff = self.cp.run('diff', id=key)
        next(self.cp.blobs.iterdir()).write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.cp.run('restore', id=key, against=diff['against'])
        self.assertEqual(self.main.read_text(), 'changed')

    def test_cli(self):
        def run(*args):
            return json.loads(subprocess.check_output(
                [sys.executable, '-m', 'cutrepo', 'checkpoint', *args, '--project', self.root]))
        key = run('create', 'cut')['id']
        self.main.write_text('changed')
        diff = run('diff', key)
        run('restore', key, '--against', diff['against'])
        self.assertEqual(len(run('list')), 2)
