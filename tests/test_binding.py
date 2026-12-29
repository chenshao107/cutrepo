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

    def test_audio_bus_leaves_visual_and_member_levels_intact(self):
        import numpy as np
        p = self.p
        p.group('effect', 'Effect', ['sfx', 'lens'])
        p.objects['effect'].audio.volume = .25
        def sample():
            mix = Mixer(p, lambda *_: np.ones((RATE,2)))
            return mix.samples(np.array([int(1.3*RATE)]))[0,0]
        self.assertEqual(sample(), .25)
        self.assertEqual(p.values['sfx']['volume'], 1)
        p.mix_group('effect', muted=True)
        self.assertEqual(sample(), 0)
        self.assertFalse(p.layers[0]['groupHidden'])
        with self.assertRaises(ValueError):
            p.mix_group('effect', volume=5)
        clone = p.duplicate('effect')
        self.assertEqual(clone.audio.as_dict(), dict(volume=.25, muted=True))
        p.ungroup('effect')
        self.assertEqual(sample(), 1)

    def test_groups_and_locked_atomicity(self):
        p = self.p
        p.group('effect', 'Effect', ['sfx', 'lens'])
        self.assertEqual(p.objects['lens'].parent, 'effect')
        self.assertEqual(p.objects['lens'].clip_id, 'sales')
        self.assertEqual(p.objects['effect'].describe()['group']['members'], ['sfx', 'lens'])
        p.transform_group('effect', dx=4, dy=1, scale=2, frames=1, hidden=True)
        self.assertEqual(p.objects['lens'].transform.x, 20)
        self.assertEqual(p.objects['sfx'].timing.start, 3)
        self.assertEqual(self.color(15), 0)
        self.assertFalse(Mixer(p, None).spans)
        self.assertTrue(p.objects['lens'].appearance.visible)
        clone = p.duplicate('effect')
        p.transform_group(clone.id, hidden=False)
        self.assertGreater(self.color(15), 0)
        self.assertEqual(len(Mixer(p, None).spans), 1)
        p.update('lens', locked=True)
        with self.assertRaises(ValueError):
            p.transform_group('effect', frames=2)
        self.assertEqual(p.objects['sfx'].timing.start, 3)
        p.update('lens', locked=False)
        with self.assertRaises(ValueError):
            p.transform_group('effect', scale=100, frames=2)
        self.assertEqual(p.objects['sfx'].timing.start, 3)
        p.ungroup(clone.id)
        self.assertNotIn(clone.id, p.groups)

    def test_script_groups_persist_and_reject_mixed_time_move(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as root:
            Path(root, 'main.py').write_text("""
from moviepy import ColorClip
from cutrepo import ui, clip
from PIL import Image
with ui.group_object("badge", "Badge"):
    ui.layer("label", "Label", Image.new("RGB", (4, 4)), anchor=clip("clip_0"))
    ui.layer("bg", "BG", Image.new("RGB", (6, 6)), anchor="output")
def build():
    return ColorClip((32, 20), color=(0, 0, 0), duration=2).with_fps(10)
""")
            p = Project.open(root)
            self.assertEqual(p.groups['badge']['members'], ['label', 'bg'])
            with self.assertRaises(ValueError):
                p.transform_group('badge', frames=2)
            p.transform_group('badge', dx=4, hidden=True)
            dup = p.duplicate('badge')
            p.save()
            q = Project.open(root)
            self.assertTrue(q.groups[dup.id]['hidden'])
            self.assertEqual(q.objects['bg'].transform.x, 20)
            self.assertTrue(q.layers[0]['groupHidden'])
