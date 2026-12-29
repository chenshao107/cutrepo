import unittest
from PIL import Image
from moviepy import ColorClip
from cutrepo import Project, Timeline, clip
from cutrepo.layers import Layer, Stack
from cutrepo.audio import Mixer, RATE
from pathlib import Path


class BindingTest(unittest.TestCase):
    def setUp(self):
        self.src = ColorClip((32, 20), color=(0, 0, 0), duration=2).with_fps(10)
        edit = Timeline(10, 20, [[0, 10], [10, 20]], ['intro', 'sales'])
        img = Image.new('RGB', (6, 6), 'red')
        layer = Layer('lens', 'Lens', img, start=.2, end=.8, anchor=clip('sales'),
                      motion=lambda t: dict(opacity=1-t))
        self.stack = Stack([layer], edit, self.src.size, Path.cwd())
        self.addCleanup(self.stack.close)
        sound = dict(id='sfx', kind='audio', name='sound', anchor='clip', clipId='sales',
                     path='sound.wav', media=dict(first=0, stop=6),
                     defaults=dict(start=2, end=8, in_point=0, volume=1, locked=False,
                                   muted=False, fade_in=0, fade_out=0))
        self.p = Project(dict(layers=self.stack.meta, timeline=edit.data(), audio=[sound], controls=[]),
                         (dict(images=[], overrides={}, removed=[], copies={}), 'test'))

    def color(self, frame):
        out = self.stack.apply(self.p.timeline.apply(self.src), project=self.p)
        return int(out.get_frame(frame / 10)[10, 16, 0])

    def test_split_trim_copy_remove(self):
        p = self.p
        before = self.color(16)
        copy = p.duplicate('sales')
        p.edit('move', id=copy.id, index=0)
        self.assertEqual(self.color(6), 0)
        self.assertEqual(self.color(26), before)
        p.edit('split', start=25)
        p.edit('trim', id='sales', start=13, end=15)
        self.assertEqual(self.color(23), before)
        spans = Mixer(p, None).spans
        self.assertEqual([s[:3] for s in spans], [(RATE*2, round(RATE*2.2), round(RATE*1.9)),
                                                   (round(RATE*2.2), round(RATE*2.5), round(RATE*1.9))])
        p.set_timeline(Timeline.from_data(p.timeline.document()))
        self.assertEqual(self.color(23), before)
        p.edit('keep', start=0, end=20)
        self.assertEqual(Mixer(p, None).spans, [])
        self.assertIn('lens', p.objects)

    def test_attached_copy_retains_animation_but_is_independent(self):
        before = self.color(16)
        right = self.p.edit('split', start=15)
        clone = right.duplicate(with_attached=True)
        self.assertEqual(self.color(21), before)
        self.p.update('lens', visible=False)
        self.assertEqual(self.color(16), 0)
        self.assertEqual(self.color(21), before)
        self.assertEqual(self.p.layers[1]['clipId'], clone.id)
        self.assertEqual(len(Mixer(self.p, None).spans), 3)
