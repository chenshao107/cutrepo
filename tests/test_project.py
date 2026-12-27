"""Project round trips independent of the user's working scene and assets."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from moviepy import ColorClip
import numpy as np
from PIL import Image

from cutrepo import layers
from cutrepo import Project
from cutrepo import scene
from cutrepo import Timeline
from cutrepo import ui


class Beat(ui.Motion):
    strength = ui.Slider('位移', default=2, min=0, max=10)

    def __call__(self, t):
        return dict(dx=self.strength * t * 10)


class ProjectTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = scene.Store(self.root)
        self.edit = Timeline(10, 30)
        layer = layers.Layer('heart', 'Heart', Image.new('RGBA', (2, 2), 'red'),
                             position=(6, 6), start=1, end=2, motion=Beat())
        self.stack = layers.Stack([layer], self.edit, (40, 24), self.root)
        self.meta = dict(timeline=self.edit.data(), layers=self.stack.meta, canvas=[40, 24],
                         controls=[dict(id='fx.power', default=1, kind='slider', min=0, max=5,
                                        object=dict(id='fx', name='FX'))])

    def open(self):
        meta = self.meta.copy()
        track = self.store.read()[0]['timeline']
        if track:
            meta['timeline'] = Timeline.from_data(track).data()
        return Project(meta, store=self.store)

    def test_html_source_is_preserved_across_title_and_timed_layer_edits(self):
        gold = '<span style="color:#ffdf4a">确实</span>'
        cyan = gold.replace('#ffdf4a', '#00efff')

        def draw(markup, *, size, padding):
            return Image.new('RGBA', size, 'cyan' if markup == cyan else 'yellow' if markup else None)

        with patch.object(ui, 'layers', []), patch.object(ui, '_object_ids', set()), \
                patch('cutrepo.richtext.html_text', draw):
            title = ui.html('title', '花字', gold, size=(6, 4), start=1, end=1.5)
            track = ui.html('sub', '字幕', {0: None, .5: ('agree', gold), 1: None}, size=(8, 4))
            with self.assertRaises(ValueError):
                ui.html('empty', '空', {0: None}, size=(8, 4))
        stack = layers.Stack([title, track], self.edit, (40, 24), self.root)
        self.meta['layers'] = stack.meta
        self.assertTrue(stack.meta[0]['media']['still'])
        self.assertEqual(stack.meta[1]['media']['language'], 'html')
        self.assertEqual(list(stack.meta[1]['media']['fields']), ['1'])
        p = self.open()
        self.assertEqual(p.objects['title'].texts.html, gold)
        p.objects['title'].texts.html = cyan
        p.objects['title'].timing.start = 8
        p.objects['title'].timing.end = 20
        p.save()
        p = self.open()
        self.assertEqual(p.objects['title'].texts.html, cyan)
        self.assertEqual(p.objects['sub'].texts.agree, gold)
        source = ColorClip((40, 24), color=(0, 0, 0), duration=3).with_fps(10)
        clip = stack.apply(source, project=p)
        for t, pixel in ((.1, [0, 0, 0]), (.6, [255, 255, 0]), (1.9, [0, 255, 255])):
            np.testing.assert_array_equal(clip.get_frame(t)[12, 20], pixel)

    def test_text_tracks_are_sparse_and_local_to_each_instance(self):
        def draw(line):
            return Image.new('RGBA', (4, 4), 'red' if line == '*高亮*' else 'blue')

        cues = {0: ui.Text('intro', '原文', draw, hint='*高亮*'),
                1: draw(''), 2: ui.Text('end', '结尾', draw)}
        layer = layers.Layer('sub', '字幕', cues, position=(6, 6))
        stack = layers.Stack([layer], self.edit, (40, 24), self.root)
        self.meta['layers'] = stack.meta
        p = self.open()
        p.objects['sub'].texts.intro = '*高亮*'
        clone = p.objects['sub'].duplicate()
        self.assertEqual(clone.texts.intro, '*高亮*')
        clone.texts.intro = ''
        clone.transform.x = 20
        p.save()
        self.assertEqual(self.store.read()[0]['overrides']['sub'], {'texts': {'intro': '*高亮*'}})
        p = self.open()
        self.assertEqual(p.objects[clone.id].texts.as_dict(), {'intro': '', 'end': '结尾'})
        source = ColorClip((40, 24), color=(0, 0, 0), duration=3).with_fps(10)
        clip = stack.apply(source, project=p)
        np.testing.assert_array_equal(clip.get_frame(0)[6, 6], [255, 0, 0])
        np.testing.assert_array_equal(clip.get_frame(0)[6, 20], [0, 0, 255])
        np.testing.assert_array_equal(clip.get_frame(1)[6, 6], [0, 0, 255])
        for value in (None, '换\n行', 1, '长' * 4097):
            with self.assertRaises(ValueError):
                p.objects['sub'].texts.intro = value
        with self.assertRaises(ValueError):
            p.update('sub', texts={'unknown': '错误'})
        p.objects['sub'].texts.intro = '原文'
        p.save()
        self.assertNotIn('sub', self.store.read()[0]['overrides'])
        with self.assertRaises(ValueError):
            layers.ImageSequence({0: cues[0], 1: cues[0]}, 10, 30)

    def test_clone_export_and_delete_original(self):
        p = self.open()
        first = p.objects['heart']
        first.motion.strength = 3
        clone = first.duplicate()
        self.assertEqual(clone.motion.strength, 3)
        clone.transform.x = 20
        clone.motion.strength = 8
        p.save()
        p = self.open()
        self.assertEqual(p.objects['heart'].motion.strength, 3)
        self.assertEqual(p.objects[clone.id].motion.strength, 8)
        source = ColorClip((40, 24), color=(0, 0, 0), duration=3).with_fps(10)
        frame = self.stack.apply(source, project=p).get_frame(1.1)
        self.assertEqual(np.flatnonzero(frame[6, :, 0]).tolist(), [8, 9, 27, 28])
        p.delete('heart')
        p.save()
        p = self.open()
        self.assertNotIn('heart', p.objects)
        frame = self.stack.apply(source, project=p).get_frame(1.1)
        self.assertEqual(np.flatnonzero(frame[6, :, 0]).tolist(), [27, 28])
        self.assertEqual(p.restore('heart').motion.strength, 2)

    def test_image_reference(self):
        p = self.open()
        image = self.root / 'image.png'
        Image.new('RGB', (5, 5), 'white').save(image)
        obj = p.add_image(image.read_bytes(), 'Photo')
        clone = obj.duplicate()
        obj.delete()
        clone.timing.start = 2
        p.save()
        p = self.open()
        self.assertEqual(p.objects[clone.id].prototype, obj.id)
        self.assertEqual(p.objects[clone.id].timing.start, 2)
        p.delete(clone.id)
        p.save()
        self.assertEqual(self.store.read()[0]['images'], [])
        self.assertTrue((self.store.stickers / (obj.id+'.png')).exists())

    def test_legacy_conflict_and_validation(self):
        for filename, data in [('parameters.json', {'fx.power': 4}),
                               ('timeline.json', dict(fps=10, frames=30, segments=[[3, 10], [3, 10]])),
                               ('layers.json', {'heart': {'x': 2, 'scale': 2}})]:
            (self.root/filename).write_text(json.dumps(data))
        p, stale = self.open(), self.open()
        self.assertEqual(p.objects['fx'].parameters.power, 4)
        self.assertEqual(p.objects['heart'].transform.x, 8)
        self.assertEqual(p.objects['heart'].transform.scale, 2)
        self.assertEqual(p.objects['clip_1'].timing.start, 7)
        with self.assertRaises(ValueError):
            p.objects['heart'].motion.strength = 99
        with self.assertRaises(AttributeError):
            p.objects['heart'].motion.unknown = 2
        p.objects['fx'].parameters.power = 3
        p.save()
        with self.assertRaises(scene.Conflict):
            stale.save()
        self.assertEqual(self.open().objects['fx'].parameters.power, 3)
        self.assertEqual(json.loads((self.root/'parameters.json').read_text()), {'fx.power': 4})

    def test_clip_identity(self):
        p = self.open()
        right = p.edit('split', start=10)
        clone = right.duplicate()
        clone.timing.in_point = 15
        p.edit('move', id=clone.id, index=0)
        self.assertEqual(right.timing.in_point, 10)
        self.assertEqual(right.timing.start, 25)
        p.save()
        p = self.open()
        self.assertEqual(p.timeline.ids, [clone.id, 'clip_0', right.id])
        p.edit('remove', start=2, end=5)
        self.assertEqual(p.timeline.ids[0], clone.id)
        self.assertEqual(len(set(p.timeline.ids)), 4)
        p.edit('keep', start=14, end=18)
        self.assertEqual(p.timeline.ids, ['clip_0'])
        self.assertEqual(p.timeline.segments, [[2, 6]])
        with self.assertRaises(ValueError):
            p.delete('clip_0')


if __name__ == '__main__':
    unittest.main()
