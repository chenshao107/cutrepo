"""Startup diagnostics run before the demo opens any project or server."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class StartupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copy(ROOT / 'start.sh', self.root)
        (self.root / 'tools').mkdir()
        shutil.copy(ROOT / 'tools/check_startup.py', self.root / 'tools')

    def check(self, **env):
        return subprocess.run([self.root / 'start.sh', '--check'], cwd=self.root.parent,
                              env={**os.environ, **env}, capture_output=True, text=True, timeout=20)

    def use_python(self):
        folder = self.root / '.venv/bin'
        folder.mkdir(parents=True)
        # Use the test interpreter with its installed CutRepo dependencies.
        (folder / 'python').write_text('#!/bin/sh\nexec "$TEST_PYTHON" "$@"\n')
        (folder / 'python').chmod(0o755)

    def test_missing_environment(self):
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('python3 -m venv', result.stderr)
        self.assertIn('pip install', result.stderr)

    def test_selected_ffmpeg_and_optional_git(self):
        self.use_python()
        binary = self.root / 'custom ffmpeg'
        binary.write_text('#!/bin/sh\nprintf " V..... libx264 codec\\n A..... libmp3lame codec\\n A..... aac codec\\n"\n')
        binary.chmod(0o755)
        (self.root / 'bash').symlink_to(shutil.which('bash'))
        (self.root / 'dirname').symlink_to(shutil.which('dirname'))
        result = self.check(TEST_PYTHON=sys.executable, FFMPEG_BINARY=str(binary), PATH=str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(binary), result.stdout)
        self.assertIn('Git', result.stderr)
        binary.write_text('#!/bin/sh\necho " V..... libx264 codec"\n')
        result = self.check(TEST_PYTHON=sys.executable, FFMPEG_BINARY=str(binary))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('aac, libmp3lame', result.stderr)
        self.assertIn('apt install ffmpeg', result.stderr)

    def test_bad_override_is_actionable(self):
        self.use_python()
        result = self.check(TEST_PYTHON=sys.executable, FFMPEG_BINARY=str(self.root / 'missing'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('FFMPEG_BINARY', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
