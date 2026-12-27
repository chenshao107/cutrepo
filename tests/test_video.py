"""A real green MP4 through Python, the browser preview sheets and the compositor."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from moviepy import ColorClip, VideoClip
import numpy as np
from PIL import Image

from cutrepo import Project, Timeline
from cutrepo.layers import Layer, Stack
from cutrepo.scene import Store
from cutrepo.video import Video, green_screen


class VideoTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

        def frame(t):
            pixels = np.zeros((32, 64, 3), dtype=np.uint8)
            pixels[:] = [0, 255, 0]
            x = round(t*10)*2
            pixels[6:26, x:x+12] = [255, 40, 40]
            return pixels

        self.path = self.root/'green.mp4'
        VideoClip(frame, duration=2).with_fps(10).write_videofile(
            str(self.path), codec='libx264', audio=False, logger=None)
        self.base = ColorClip((64, 32), color=(15, 45, 142), duration=2).with_fps(20)

    def make(self, anchor='source', end=2):
        layer = Layer('bell', 'Bell', Video(self.path, .2, green_screen), start=.2, end=end,
                      anchor=anchor)
        edit = Timeline(20, 40, [[10, 20], [0, 10], [10, 20], [30, 40]])
        stack = Stack([layer], edit, self.base.size, self.root)
        self.addCleanup(stack.close)
        meta = dict(timeline=edit.data(), layers=stack.meta, controls=[], canvas=[64,32])
        return stack, Project(meta, store=Store(self.root))

    def test_frame_mapping_matte_and_preview(self):
        stack, p = self.make()
        stack.assets(self.root/'123.mp4')
        get = stack.apply(p.timeline.apply(self.base), project=p).get_frame
        # 10 fps footage on a 20 fps project. Frame 10 is repeated by the edit.
        for t in (0, 1):
            np.testing.assert_array_equal(get(t)[16, 60], [15, 45, 142])
            self.assertGreater(get(t)[16, 15, 0], 220)
        self.assertLess(get(.5)[16, 6, 0], 20)
        self.assertGreater(get(1.5)[16, 35, 0], 220)
        # Compare the preview's RGBA sheet to the exported frame at a cut.
        with Image.open(self.root/'123.0.1.webp') as sheet:
            tile = sheet.crop((128,64,192,96))  # project source 30 - first 4 = tile 26
            bg = Image.new('RGBA', tile.size, (15,45,142))
            bg.alpha_composite(tile)
            np.testing.assert_array_equal(np.asarray(bg)[:,:,:3], get(1.5))

    def test_trim_move_copy_and_reload(self):
        stack, p = self.make('output', end=1.8)
        copy = p.duplicate('bell')
        copy.timing.start = 8
        self.assertEqual(copy.timing.in_point, 8)
        p.update(copy.id, start=10, end=38)
        self.assertEqual(copy.timing.in_point, 8)
        with self.assertRaises(ValueError):
            copy.timing.end = 39
        self.assertEqual(p.objects['bell'].timing.in_point, 4)
        p.save()
        _, q = self.make('output', end=1.8)
        self.assertEqual(q.objects[copy.id].timing.as_dict(), dict(start=10,end=38,in_point=8))
        q.delete(copy.id)
        get = stack.apply(p.timeline.apply(self.base), project=q).get_frame
        np.testing.assert_array_equal(get(.1)[16,6],[15,45,142])
        self.assertGreater(get(.2)[16,8,0],220)
        np.testing.assert_array_equal(get(1.8)[16,35],[15,45,142])

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.make(end=2.1)
        with self.assertRaises(ValueError):
            green_screen(np.zeros((1,1,3)), softness=0)
        self.assertEqual(green_screen(np.array([[[0,255,0],[255,255,255]]],dtype=np.uint8))
                         [0,:,3].tolist(), [0,255])
