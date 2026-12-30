import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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

    def test_history_sorts_utc_and_offset_timestamps(self):
        rows = [{'time': '2026-12-30T12:42:47+08:00'}, {'time': '2026-12-30T04:42:48Z'}]
        with patch.object(self.cp.history, 'rows', return_value=rows):
            self.assertEqual(self.cp._list(), rows[::-1])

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
        blob = self.cp.history.git('rev-parse', key+':main.py').decode().strip()
        loose = self.root/'.git/objects'/blob[:2]/blob[2:]
        loose.chmod(0o600)
        loose.write_bytes(b'bad')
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

    def test_project_guide_respects_global_ignore(self):
        from cutrepo.library import create
        ignore = self.root / 'git/ignore'
        ignore.parent.mkdir()
        ignore.write_text('AGENTS.md\n')
        work = self.root / 'local'
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root), HOME=str(self.root)):
            create(work)
            self.assertTrue((work/'AGENTS.md').is_file())
            git = Checkpoints(work).history.git
            self.assertEqual(git('ls-files', 'AGENTS.md'), b'')
            self.assertEqual(git('status', '--porcelain'), b'')

    def test_project_guide_survives_restore(self):
        from cutrepo.library import create
        work = self.root / '新作品'
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root), HOME=str(self.root)):
            create(work)
        cp = Checkpoints(work)
        guide = work / 'AGENTS.md'
        self.assertIn('cutrepo checkpoint create', guide.read_text())
        self.assertEqual(cp.history.git('show', 'HEAD:AGENTS.md'), guide.read_bytes())
        initial, = cp.run('list')
        guide.write_text('保留我的工作习惯')
        (work / 'main.py').write_text('# edited')
        with self.assertRaises(ValueError):
            create(work)
        diff = cp.run('diff', id=initial['id'])
        self.assertEqual(diff['changes'], {'main.py': '修改'})
        cp.run('restore', id=initial['id'], against=diff['against'])
        self.assertEqual(guide.read_text(), '保留我的工作习惯')

    def test_git_isolation_and_commits(self):
        from cutrepo.library import create
        self.main.unlink()
        create(self.root)
        git = self.cp.history.git
        self.assertEqual(git('status', '--porcelain'), b'')
        original, = self.cp.run('list')
        self.assertEqual(original['kind'], 'commit')
        self.main.write_text('staged')
        git('add', 'main.py')
        self.main.write_text('draft')
        (self.root/'a b.py').write_text('untracked')
        (self.root/'movie.mp4').write_text('untracked')
        (self.root/'.gitignore').write_text('ignore.py\n')
        (self.root/'ignore.py').write_text('ignore')
        state = lambda: (git('rev-parse', 'HEAD'), git('status', '--porcelain'), git('ls-files', '-s'))
        before = state()
        version = self.cp.run('create', label='draft')['id']
        self.assertEqual(git('show', version+':main.py'), b'draft')
        self.assertEqual(git('show', ':main.py'), b'staged')
        self.assertEqual(set(self.cp._read(version)), {'main.py','a b.py'})
        self.assertEqual(before, state())
        self.assertFalse(self.cp.blobs.exists())
        self.cp.run('restore', id=original['id'], against=self.cp.run('diff', id=original['id'])['against'])
        self.assertEqual(git('show', ':main.py'), b'staged')
        self.assertTrue((self.root/'ignore.py').exists())
        self.assertFalse((self.root/'a b.py').exists())
        self.assertEqual(git('rev-parse','HEAD'), before[0])

    def test_ts_footage_is_shared_and_typescript_is_restored(self):
        from cutrepo.comparison import _media
        stream = self.root/'raw.ts'
        script = self.root/'effect.ts'
        packet = b'\x47' + bytes(187)
        stream.write_bytes(packet * 8)
        script.write_text("const scale = 2")
        key = self.cp.run('create', label='old')['id']
        self.assertEqual(list(_media(self.root)), [Path('raw.ts')])
        self.assertEqual(set(self.cp._read(key)), {'effect.ts', 'main.py'})
        stream.write_bytes(packet * 100)
        script.write_text("const scale = 3")
        diff = self.cp.run('diff', id=key)
        self.assertEqual(diff['changes'], {'effect.ts': '修改'})
        self.cp.run('restore', id=key, against=diff['against'])
        self.assertEqual(script.read_text(), "const scale = 2")
        self.assertEqual(stream.read_bytes(), packet * 100)

    def test_no_parent_writes(self):
        subprocess.run(['git', 'init', '-q', self.root], check=True)
        child = self.root/'nested'
        child.mkdir()
        (child/'main.py').write_text('child')
        (self.root/'.gitignore').write_text('nested/private.py\n')
        (child/'private.py').write_text('secret')
        cp = Checkpoints(child)
        key = cp.run('create', label='inner')['id']
        self.assertFalse((child/'.git').exists())
        self.assertEqual(cp._read(key), {'main.py': b'child'})
        self.assertEqual(self.cp.run('list'), [])
        (self.root/'.gitignore').write_text('ignored/\n')
        ignored = self.root/'ignored'
        ignored.mkdir()
        (ignored/'main.py').write_text('ok')
        Checkpoints(ignored).run('create', label='inside')
        self.assertTrue((ignored/'.git').is_dir())

    def test_legacy_migration(self):
        from cutrepo.scene import digest
        cp = self.cp
        cp.blobs.mkdir(parents=True)
        cp.index.mkdir()
        raw = self.main.read_bytes()
        (cp.blobs/digest(raw)).write_bytes(raw)
        manifest = json.dumps(dict(label='legacy', files={'main.py':digest(raw)},
                                   time='2026-12-20T10:00:00+00:00', notes=['note'])).encode()
        old = digest(manifest)[:24]
        (cp.index/old).write_bytes(manifest)
        self.assertEqual(cp.run('list')[0]['kind'], 'legacy')
        self.assertFalse(cp.run('diff', id=old)['changes'])
        new = cp.run('migrate')[old]
        self.assertEqual(cp.run('migrate'), {})
        self.assertEqual(cp.run('list')[0]['notes'], ['note'])
        self.assertEqual(cp._read(new), cp._read(old))
        self.assertTrue((cp.index/old).exists())
