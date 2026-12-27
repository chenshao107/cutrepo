from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.materials import make_index


class MaterialsTests(TestCase):
    def test_offline_index(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'cats'
            folder.mkdir()
            (folder / 'a #1.MP4').touch()
            (folder / 'README.md').write_text(
                '# POP <猫>\n接话 <script>test</script>\nhttps://example.org/watch?a=1&b=2\n',
                encoding='utf-8',
            )
            (root / '叮.wav').touch()
            (root / '.cache').mkdir()
            (root / '.cache' / 'private.png').touch()
            (root / 'link.jpg').symlink_to(root / '.cache' / 'private.png')
            (root / 'alias').symlink_to(root / '.cache', target_is_directory=True)
            index = make_index(root)
            html = index.read_text(encoding='utf-8')
            self.assertEqual(html.count('<article '), 2)
            self.assertNotIn(str(root), html)
            self.assertIn('src="cats/a%20%231.MP4"', html)
            self.assertIn('POP &lt;猫&gt;', html)
            self.assertIn('接话 &lt;script&gt;', html)
            self.assertIn('href="https://example.org/watch?a=1&amp;b=2"', html)
            self.assertIn('叮.wav', html)
            self.assertIn('<audio ', html)
            (root / 'new.png').touch()
            self.assertEqual(make_index(root).read_text(encoding='utf-8').count('<article '), 3)

    def test_preserve_unrelated_file_and_symlink(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / 'cutrepo-materials.html'
            index.write_text('个人文件', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                make_index(root)
            self.assertEqual(index.read_text(encoding='utf-8'), '个人文件')
            index.rename(root / 'user.html')
            index.symlink_to(root / 'user.html')
            with self.assertRaises(FileExistsError):
                make_index(root)
