import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
import numpy as np
from moviepy import ColorClip

from cutrepo.layers import Layer, Stack, resolve, overrides
from cutrepo import Timeline
from cutrepo import Project


class LayerTest(unittest.TestCase):
    def setUp(self):
        self.source = ColorClip((32, 20), color=(0, 0, 0), duration=2).with_fps(10)
        self.edit = Timeline(10, 20, [[10, 20], [0, 10], [10, 20]])
        self.red = Layer('r', 'red', Image.new('RGBA', (10, 6), 'red'), start=1, end=1.5)
        self.blue = Layer('b', 'blue', Image.new('RGBA', (4, 4), 'blue'),
                          start=.2, end=.6, anchor='output', z=3)
        self.stack = Stack([self.red, self.blue], self.edit, self.source.size, Path.cwd())

    def frame(self, changes=None):
        meta = dict(layers=self.stack.meta, controls=[], timeline=self.edit.data())
        data = dict(images=[], overrides=changes or {}, removed=[], copies={})
        project = Project(meta, (data, 'test'))
        return self.stack.apply(self.edit.apply(self.source), project=project).get_frame

    def test_anchor_order_and_half_open(self):
        get = self.frame()
        for t, color in [(0, 'red'), (.2, 'blue'), (.5, 'blue'), (.6, 'black'),
                         (1.2, 'black'), (2.2, 'red'), (2.5, 'black')]:
            np.testing.assert_array_equal(get(t)[10,16], Image.new('RGB',(1,1),color).getpixel((0,0)))
        self.assertEqual(self.frame({'r':{'z':5}})(.2)[10,16,0], 255)
        self.assertEqual(self.frame({'b':{'visible':False}})(.2)[10,16,0], 255)

    def test_offsets_scale_rotation_and_opacity(self):
        base = self.stack.meta[0]['defaults']
        values = dict(base, x=9, scale=2, rotation=90, opacity=.5)
        patch = overrides(base, values)
        self.assertEqual(resolve(base, patch), values)
        moved = resolve(dict(base, x=20, scale=.25), patch)
        self.assertEqual((moved['x'], moved['scale']), (13, .5))
        get = self.frame({'r':patch})
        self.assertAlmostEqual(int(get(0)[1,9,0]),128,delta=1)
        self.assertEqual(get(0)[10,16,0],0)

    def test_python_motion_follows_cut_and_manual_transform(self):
        self.red.motion = lambda t: dict(dx=t*20, opacity=.5)
        self.stack = Stack([self.red], self.edit, self.source.size, Path.cwd())
        get = self.frame({'r':{'x':-5}})
        for t in (.4, 2.4):
            self.assertEqual(get(t)[10,10,0],0)
            self.assertAlmostEqual(int(get(t)[10,22,0]),128,delta=1)
        self.assertEqual(get(.0)[10,22,0],0)
        self.assertAlmostEqual(int(get(.0)[10,10,0]),128,delta=1)

    def test_bounds(self):
        values = self.stack.meta[0]['defaults']
        for patch in [dict(scale=0),dict(end=0),dict(start=-1),dict(opacity=1.1),
                      dict(visible=1),dict(x=float('nan')),dict(z=1.2),dict(source='foo')]:
            with self.assertRaises(ValueError):
                resolve(values,patch)

    def test_panel_cues_follow_cuts_without_baking_into_plate(self):
        red = Image.new('RGBA', (8, 6), 'red')
        blue = Image.new('RGBA', (8, 6), 'blue')
        panel = Layer('panel', 'Panel', {0: red, 1: blue}, position=(4, 3))
        self.stack = Stack([panel], self.edit, self.source.size, Path.cwd())
        self.assertEqual(self.stack.meta[0]['media']['cues'], [0, 10])
        with TemporaryDirectory() as directory:
            self.stack.assets(Path(directory)/'42.mp4')
            self.assertEqual(len(list(Path(directory).glob('*.webp'))), 2)
            with Image.open(Path(directory)/'42.0.1.webp') as frame:
                self.assertEqual(frame.getpixel((2, 2))[:3], (0, 0, 255))
        get = self.frame()
        for t, color in [(0, 'blue'), (1, 'red'), (1.9, 'red'), (2, 'blue')]:
            np.testing.assert_array_equal(get(t)[2, 2], Image.new('RGB',(1,1),color).getpixel((0,0)))
        np.testing.assert_array_equal(self.frame({'panel': dict(visible=False)})(0),
                                      self.source.get_frame(1))
        moved = self.frame({'panel': dict(x=10)})(0)
        np.testing.assert_array_equal(moved[2, 2], [0,0,0])
        np.testing.assert_array_equal(moved[2, 12], [0,0,255])

    def test_animation_sheets_keep_source_cues_and_partial_last_page(self):
        # The first output span crosses a sheet boundary before jumping backwards.
        cues = [i for i in range(20) if i not in (2, 12)]
        def tile(i):
            return Image.new('RGBA', (8, 6), (i, 31, 52, 220))
        anim = Layer('lens', 'Lens', {i/10: lambda i=i: tile(i) for i in cues})
        self.stack = Stack([anim], self.edit, self.source.size, Path.cwd())
        media = self.stack.meta[0]['media']
        self.assertEqual(media['cues'], cues)
        self.assertEqual(media['grid'], 4)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.stack.assets(root/'42.mp4')
            self.assertEqual(len(list(root.glob('*.webp'))), 2)
            for i, cue in enumerate(cues):
                with Image.open(root/f'42.0.{i//16}.webp') as sheet:
                    self.assertEqual(sheet.size, (32, 24))
                    self.assertEqual(sheet.getpixel((i%4*8, i%16//4*6)), tile(cue).getpixel((0,0)))
        get = self.frame()
        for out, cue in [(2, 11), (8, 18), (9, 19), (10, 0), (12, 1)]:
            self.assertEqual(get(out/10)[10, 16, 0], round(cue*220/255))

    def test_live_cue_and_invalid_sequences(self):
        image = Image.new('RGBA', (10, 6), 'red')
        layer = Layer('card', 'Card', {0: lambda: image})
        self.stack = Stack([layer], self.edit, self.source.size, Path.cwd())
        get = self.frame()
        np.testing.assert_array_equal(get(0)[10,16], [255,0,0])
        image = Image.new('RGBA', (10, 6), 'blue')
        np.testing.assert_array_equal(get(0)[10,16], [0,0,255])
        for source in ({}, {.1:image}, {0:image, .01:image}, {0:image, 2:image},
                       {0:image, 1:image.resize((5, 3))}):
            with self.subTest(source=source), self.assertRaises(ValueError):
                Layer('card','Card',source).prepare(self.edit,self.source.size,0,Path.cwd())


if __name__ == '__main__':
    unittest.main()
