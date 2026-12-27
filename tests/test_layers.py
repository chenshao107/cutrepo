import unittest
from pathlib import Path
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


if __name__ == '__main__':
    unittest.main()
