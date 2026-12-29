"""Exercise the real project watcher, renderer and file dependencies."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from PIL import Image

from cutrepo import Conflict
from cutrepo.session import Session

SCRIPT = """
from moviepy import ColorClip
from cutrepo import ui, watch
from effects.helper import label
TITLE = label + watch('analysis/title.txt').read_text()
ui.layer('icon', '标志', 'assets/icon.png')
def build():
    with open('builds.txt', 'a') as log:
        print(TITLE, file=log)
    return ColorClip((96, 64), color=(10, 80, 140), duration=1).with_fps(10)
"""


class PreviewTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        for folder in ('analysis', 'effects', 'assets'):
            (root/folder).mkdir()
        (root/'analysis/title.txt').write_text('1')
        (root/'effects/helper.py').write_text('label="v"')
        Image.new('RGB', (10, 10)).save(root/'assets/icon.png')
        self.main = root/'main.py'
        self.main.write_text(SCRIPT)
        self.builds = root/'builds.txt'
        self.session = Session(root)
        self.addCleanup(self.session.close)
        self.wait(lambda s: s.get('version') and not s['busy'])
        self.first = self.session.status['version']

    def wait(self, condition):
        deadline = time.monotonic()+18
        while time.monotonic() < deadline:
            with self.session.lock:
                s = self.session.status
                if condition(s):
                    return
            time.sleep(.05)
        self.fail(str(s.get('error') or self.session.preview()))

    def test_pause_timeout_and_stale_guard(self):
        job = self.session
        data = dict(version=self.first, revision=job.view[1])
        with self.assertRaises(ValueError):
            job.configure_preview('pause', 0)
        job.configure_preview('pause', 30)
        for n in range(2, 5):
            (self.root/'analysis/title.txt').write_text(str(n))
            time.sleep(.5)
        self.assertEqual(self.builds.read_text().splitlines(), ['v1'])
        self.assertTrue(job.preview()['stale'])
        with self.assertRaises(Conflict):
            job.edit_project('/export', data)
        job.configure_preview('pause', 1)
        self.wait(lambda s: s['version'] != self.first)
        self.assertFalse(job.preview()['paused'])
        self.assertEqual(self.builds.read_text().splitlines(), ['v1', 'v4'])
        with self.assertRaises(Conflict):
            job.current_project(data)

    def test_manual_refresh_and_resume_are_independent(self):
        job = self.session
        job.configure_preview('manual')
        job.configure_preview('pause')
        (self.root/'effects/helper.py').write_text('label="rev"')
        self.wait(lambda s: s.get('stale'))
        job.configure_preview('refresh')
        self.wait(lambda s: s['version'] != self.first)
        self.assertEqual(job.status['meta']['title'], 'rev1')
        self.assertTrue(job.preview()['paused'])
        job.configure_preview('resume')
        self.assertEqual(job.preview()['mode'], 'manual')
        self.assertTrue((self.root/'.review/manual-preview').exists())
        self.main.write_text(SCRIPT+'\nTITLE="new"')
        with self.assertRaises(Conflict):  # even before the next watcher tick
            job.current_project(dict(version=job.status['version'], revision=job.view[1]))
        self.wait(lambda s: s.get('stale') and not s['busy'])
        job.configure_preview('auto')
        self.wait(lambda s: s['meta']['title'] == 'new')
        self.assertFalse(job.preview()['stale'])

    def test_only_referenced_files_trigger_builds(self):
        (self.root/'analysis/log.tsv').write_text('ignored')
        (self.root/'assets/unused').touch()
        (self.root/'scratch.py').write_text('unused = 1')
        time.sleep(1)
        self.assertFalse(self.session.status['busy'])
        self.assertEqual(self.builds.read_text().splitlines(), ['v1'])
        Image.new('RGB', (12, 12)).save(self.root/'assets/icon.png')
        self.wait(lambda s: s['version'] != self.first)
        self.assertEqual(len(self.builds.read_text().splitlines()), 2)

    def test_cancel_active_build_and_preserve_snapshot(self):
        job = self.session
        self.main.write_text(SCRIPT+'\nimport time\ntime.sleep(60)')
        self.wait(lambda s: job.job is not None)
        job.configure_preview('pause')
        self.wait(lambda s: not s['busy'])
        self.assertEqual(job.status['version'], self.first)
        self.assertIsNone(job.status['error'])
        self.assertTrue((job.store.cache/(self.first+'.mp4')).is_file())
        (self.root/'timeline.json').write_text('{"fps":10,"frames":10,"segments":[[3,9]]}')
        self.main.write_text(SCRIPT)
        self.assertEqual(job.display_project().timeline.length, 10)
        job.configure_preview('resume')
        self.wait(lambda s: s['version'] != self.first)
        self.assertEqual(job.display_project().timeline.length, 6)
