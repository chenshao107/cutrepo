"""Set CUTREPO_TEST_HTML=1 to exercise the optional local Chromium renderer."""
import os
import unittest

from cutrepo.richtext import html_text


class RichTextTest(unittest.TestCase):
    def test_empty_cue_needs_no_browser(self):
        self.assertIsNone(html_text("", size=(240, 80)).getbbox())
        with self.assertRaises(ValueError):
            html_text("x", size=(20, 80), padding=12)

    @unittest.skipUnless(os.getenv("CUTREPO_TEST_HTML"), "optional Chromium test")
    def test_css_and_line_breaks_in_transparent_tile(self):
        options = dict(size=(320, 130), css=".caption{font:32px/1.2 sans-serif;color:red}")
        markup = 'ABC<br><span style="color:blue">ABC</span>'
        im = html_text(markup, **options)
        self.assertEqual(im.size, options["size"])
        self.assertEqual(im.mode, "RGBA")
        self.assertEqual(im.getpixel((0, 0))[3], 0)
        self.assertIn((255, 0, 0, 255), im.crop((0, 0, 320, 65)).getdata())
        self.assertIn((0, 0, 255, 255), im.crop((0, 65, 320, 130)).getdata())
        im.putpixel((0, 0), (255, 0, 0, 255))
        self.assertEqual(html_text(markup, **options).getpixel((0, 0))[3], 0)
        self.assertIsNone(html_text('<script>ignored</script>', **options).getbbox())
