"""Decode original footage without a preparation step or persistent side files."""
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from moviepy.config import FFMPEG_BINARY
import numpy as np
from PIL import Image

from cutrepo import MediaSource, Project, Timeline, audio, documents
from cutrepo.layers import Layer, Stack
from cutrepo.scene import Store
from cutrepo.video import Video


class MediaTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root/'original.mp4'
        subprocess.run([FFMPEG_BINARY, '-loglevel', 'error',
                        '-f', 'lavfi', '-i', 'testsrc2=size=96x64:rate=10:duration=2',
                        '-f', 'lavfi', '-i', 'sine=duration=2:frequency=200',
                        '-af', "volume=enable='lt(t,1)':volume=0",
                        '-c:v', 'libx264', '-c:a', 'aac', str(self.path)], check=True)
        self.source = MediaSource(self.path)

    def test_sequence_trace_and_render(self):
        from cutrepo import Sequence, shot
        from cutrepo.sequence import provenance
        story = Sequence([shot("cold", self.source, .1, .6, audio=False),
                          shot("sales", self.source, 1, 1.5)])
        with story.compose(fps=10) as video, self.source.clip(fps=10) as ref:
            for f in (0, 4, 5, 9, 3):
                np.testing.assert_array_equal(video.get_frame(f/10),
                                              ref.get_frame((f+(1 if f < 5 else 5))/10))
            sound = video.audio.get_frame(np.arange(0, 1, .001))
            self.assertEqual(abs(sound[:500]).max(), 0)
            self.assertGreater(abs(sound[510:]).max(), .03)
            self.assertEqual(provenance(video.time_transform(lambda t: t)), [])
        (self.root/'main.py').write_text("""
from cutrepo import Sequence, shot
def build():
    return Sequence([shot('cold', 'original.mp4', .1, .6),
                     shot('sales', 'original.mp4', 1, 1.5)]).compose(fps=10)
""")
        p = Project.open(self.root)
        self.assertEqual(p.timeline.ids, ['cold', 'sales'])
        with self.assertRaises(ValueError):
            p.edit('trim', id='sales', start=-6, end=9)
        self.assertIsNone(p.timeline.document())
        copy = p.duplicate('sales')
        p.edit('move', id=copy.id, index=0)
        p.save()
        q = Project.open(self.root)
        self.assertEqual(q.timeline.origin(2), dict(clip=copy.id, shot='sales',
                         frame=12, path='original.mp4', time=1.2))
        self.assertEqual(list(q.timeline.occurrences('original.mp4', 12)), [2, 12])
        q.edit('reset')
        self.assertEqual(q.timeline.ids, ['cold', 'sales'])

    def test_ripple_restores_recording_past_both_cuts(self):
        from cutrepo import Sequence, shot
        story = Sequence([shot("a", self.source, .2, .6, audio=False),
                          shot("b", self.source, 1.2, 1.6)])
        with story.compose(fps=10) as video, self.source.clip(fps=10) as ref:
            edit = Timeline.for_clip(video, state={'timeline': None})
            edit, _ = edit.edit('trim', id='a', start=-2, end=7)
            edit, _ = edit.edit('trim', id='b', start=2, end=11)
            self.assertEqual(edit.offsets, [0, 9])
            self.assertEqual(edit.origin(8)['frame'], 8)
            self.assertEqual(edit.origin(9)['frame'], 10)
            self.assertIsNone(edit.source_time(.8))
            self.assertEqual(list(edit.occurrences(edit.shots[1]['path'], 10)), [9])
            np.testing.assert_allclose(list(edit.project(.4, .6)), [(1.1, 1.3, .7)])
            self.assertEqual(list(edit.project(0, .2, dict(anchor='clip', clipId='b')))[0][0], 1.1)
            cut = edit.apply(video)
            marker = Layer('marker', 'Marker', Image.new('RGB', (8, 8), 'red'),
                           start=.4, end=.6, anchor='source')
            stack = Stack([marker], edit, video.size, self.root)
            self.addCleanup(stack.close)
            project = Project(dict(layers=stack.meta, timeline=edit.data(), audio=[], controls=[]),
                              (dict(images=[], overrides={}, removed=[], copies={}), 'test'))
            composed = stack.apply(cut, project=project)
            np.testing.assert_array_equal(composed.get_frame(.6), ref.get_frame(.6))
            self.assertEqual(list(composed.get_frame(1.1)[32, 48]), [255, 0, 0])
            for f in [0, 1, 7, 8, 9, 17]:
                np.testing.assert_array_equal(cut.get_frame(f/10), ref.get_frame((f+(f>=9))/10))
            times = np.arange(0, 1.8, .001)
            audio = cut.audio.get_frame(times)
            self.assertEqual(abs(audio[:900]).max(), 0)
            np.testing.assert_allclose(audio[900:], ref.audio.get_frame(times[900:] + .1))
            # The web player's range stream includes the last sample on the left
            # and the first on the right, even for arbitrary byte-range seeks.
            from cutrepo.playback import Playback
            from cutrepo.audio import decoder as audio_decoder
            meta = dict(timeline=edit.data(), playback=dict(sound=True))
            stream = Playback(edit, meta, '1', Store(Path.cwd()), audio_decoder())
            raw = stream.chunk(44, 1001) + stream.chunk(1001, stream.size)
            pcm = np.frombuffer(raw, dtype='<i2').reshape(-1, 2)
            expected = cut.audio.get_frame(np.arange(len(pcm)) / 44100)
            np.testing.assert_allclose(pcm / 32767, expected, atol=1/32767)
            split, key = edit.edit('split', start=1)
            copy, key = split.edit('duplicate', id=key)
            self.assertEqual(copy.origin(9)['frame'], 1)
            self.assertEqual(copy.owners, ['a', 'a', 'a', 'b'])
            self.assertEqual(Timeline.from_data(copy.document(), edit.shots).data(), copy.data())
            with self.assertRaises(ValueError):
                edit.edit('trim', id='b', start=2, end=13)

    def test_direct_media_extension_with_canvas(self):
        (self.root/'main.py').write_text("""
from cutrepo import Canvas, MediaSource
canvas = Canvas(128, 128, 10)
def build():
    return MediaSource('original.mp4').clip(.3, .8, fps=10, crop=(0, 0, 48, 64))
""")
        p = Project.open(self.root)
        p.objects['clip_0'].timing.in_point = -3
        p.objects['clip_0'].timing.out_point = 12
        p.save()
        q = Project.open(self.root)
        self.assertEqual(q.timeline.origin(14)['frame'], 14)
        export = self.root/'extended.mp4'
        subprocess.run([sys.executable, '-m', 'cutrepo', 'render', export],
                       cwd=self.root, check=True, capture_output=True)
        with MediaSource(export).clip(fps=10) as result:
            self.assertEqual(result.size, (128, 128))
            self.assertEqual(result.duration, 1.5)
            self.assertGreater(abs(result.audio.get_frame(np.arange(1.1, 1.4, .001))).max(), .03)
        with self.source.clip(.3, .8, fps=10) as base:
            opaque = Timeline.for_clip(base.without_audio(), state={'timeline': None})
            with self.assertRaises(ValueError):
                opaque.edit('trim', id='clip_0', start=-1, end=5)

    def test_export_bound_group_only_on_original_occurrence(self):
        # Blue intro from a second file. The hook and the original both show
        # the recording, but only the original gets the red square and the tone.
        run = [FFMPEG_BINARY, '-v', 'error']
        subprocess.run([*run, '-f', 'lavfi', '-i', 'color=blue:size=96x64:rate=10:duration=1',
                        '-c:v', 'libx264', str(self.root/'blue.mp4')], check=True)
        (self.root/'main.py').write_text("""
from PIL import Image
from cutrepo import Sequence, shot, clip, ui

with ui.group_object('sales_fx', 'Lens'):
    ui.layer('marker', 'Marker', Image.new('RGB', (24, 24), 'red'),
             anchor=clip('sales'), start=.1, end=.9)
    ui.audio('tone', 'Tone', 'original.mp4', in_point=1.1,
             anchor=clip('sales'), start=.1, end=.9)

def build():
    return Sequence([shot('intro', 'blue.mp4', 0, 1),
                     shot('sales', 'original.mp4', 0, 1, audio=False)]).compose(fps=10)
""")
        p = Project.open(self.root)
        hook = p.duplicate('sales')
        p.edit('move', id=hook.id, index=0)
        p.edit('split', start=25)
        p.save()
        export = self.root/'delivery.mp4'
        subprocess.run([sys.executable, '-m', 'cutrepo', 'render', export],
                       cwd=self.root, check=True, capture_output=True)
        raw = subprocess.check_output([*run, '-i', export, '-pix_fmt', 'rgb24',
                                       '-f', 'rawvideo', '-'])
        frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 64, 96, 3)
        self.assertEqual(len(frames), 30)
        self.assertGreater(frames[15,32,48,2], 200)
        self.assertLess(frames[5,32,48,0], 200)
        self.assertGreater(frames[24:27,32,48,0].min(), 225)
        raw = subprocess.check_output([*run, '-i', export, '-ac', '1', '-ar', '16000',
                                       '-f', 'f32le', '-'])
        sound = np.abs(np.frombuffer(raw, dtype='<f4'))
        self.assertLess(sound[:32000].max(), .001)
        self.assertGreater(sound[36000:38000].max(), .03)
        self.assertGreater(sound[42000:44000].max(), .03)

    def test_repeated_seek_and_audio(self):
        raw = self.path.read_bytes()
        with documents.track_inputs() as inputs:
            base = self.source.clip(fps=20)
        self.addCleanup(base.close)
        self.assertEqual(inputs[str(self.path)], documents.stamp(self.path))
        self.assertEqual(base.size, (96, 64))
        self.assertEqual(base.audio.nchannels, 2)
        reference = [base.get_frame(i/20) for i in range(40)]
        for frame in [3, 25, 26, 27, 28, 29, 33, 7, 38, 2]:
            np.testing.assert_array_equal(base.get_frame(frame/20), reference[frame])
        edit = Timeline(20, 40, [[24,32], [2,10], [24,32]])
        output = edit.apply(base)
        np.testing.assert_array_equal(output.get_frame(.8), reference[24])
        sound = output.audio.get_frame(np.arange(0, 1.2, 1/1000))
        self.assertGreater(abs(sound[:400]).max(), .03)
        self.assertLess(abs(sound[400:800]).max(), .001)
        np.testing.assert_array_equal(sound[:400], sound[800:])
        with self.source.clip(1.2, 1.6, fps=20, crop=(2, 4, 18, 16)) as second:
            self.assertEqual(second.duration, .4)
            self.assertEqual(second.audio.get_frame(0).shape, (2,))
            np.testing.assert_array_equal(second.get_frame(0), reference[24][4:20,2:20])
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_crop_handles_preview_and_independent_instances(self):
        def process(frame):
            self.assertEqual(frame.shape, (12, 16, 3))
            frame[:, :, 0] = 0
            return frame

        def project():
            spec = Video(self.source, .5, process, (0, 4, 32, 24), (16, 12), (.3, 4))
            layer = Layer('zoom', 'Zoom', spec, start=.5, end=1)
            edit = Timeline(20, 40)
            stack = Stack([layer], edit, (96,64), self.root)
            self.addCleanup(stack.close)
            meta = dict(timeline=edit.data(), layers=stack.meta, controls=[], canvas=[96,64])
            return stack, Project(meta, store=Store(self.root))

        stack, p = project()
        self.assertEqual(p.objects['zoom'].timing.in_point, 10)
        self.assertEqual(p.objects['zoom'].timing.end, 20)
        self.assertEqual(stack.meta[0]['media']['first'], 4)
        self.assertEqual(stack.meta[0]['media']['stop'], 40)
        copy = p.duplicate('zoom')
        copy.timing.start = 4
        copy.timing.end = 25
        with self.assertRaises(ValueError):
            copy.timing.start = 3
        p.save()
        stack, q = project()
        self.assertEqual(q.objects[copy.id].timing.in_point, 4)
        self.assertEqual(q.objects['zoom'].timing.in_point, 10)
        stack.assets(self.root/'preview.mp4')
        with Image.open(self.root/'preview.0.0.webp') as sheet:
            tile = np.asarray(sheet.crop((0,0,16,12)).convert('RGB'))
        with self.source.clip(fps=20, audio=False) as base:
            self.assertIsNone(base.audio)
            rgb = stack.apply(base, project=q).get_frame(.2)
            np.testing.assert_array_equal(rgb[26:38,40:56], tile)

    def test_render_from_shared_original_without_cache(self):
        project = self.root/'project'
        project.mkdir()
        (project/'main.py').write_text(
            'from cutrepo import MediaSource, ui\n'
            'live = MediaSource("../original.mp4")\n'
            'ui.video("detail", "Detail", live, start=.1, end=.3, in_point=1.1, '
            'crop=(8, 6, 24, 24), size=(16, 16), handles=(.1, .1))\n'
            'ui.audio("voice", "Voice", live, start=0, end=.5, in_point=1, handles=(.2,.2))\n'
            'def build(): return live.clip(1, 1.5, fps=20, audio=False)\n')
        state = Project.open(project)
        state.objects['detail'].timing.end = 7
        state.objects['voice'].timing.in_point = 23
        state.save()
        data = (project/'scene.json').read_bytes()
        clean = self.root/'clean'
        clean.mkdir()
        for name in ('main.py', 'scene.json'):
            (clean/name).write_bytes((project/name).read_bytes())
        subprocess.run([sys.executable, '-B', '-m', 'cutrepo.render', 'test.mp4',
                        '--interactive', '--preview'], cwd=clean, check=True)
        inputs = json.loads((clean/'test.inputs.json').read_bytes())
        self.assertIn(self.path, [(clean/name).resolve() for name in inputs])
        self.assertEqual((clean/'scene.json').read_bytes(), data)
        self.assertEqual(Project.open(clean).objects['voice'].timing.in_point, 23)
        self.assertEqual(Project.open(clean).objects['detail'].timing.end, 7)

    def test_audio_handles_and_bounds(self):
        sound = audio.Sound('a','voice', self.source, 'source', 0, .5, .8,
                            dict(volume=1, muted=False, locked=False, fade_in=0, fade_out=0),
                            None, (.1, .5))
        meta = sound.prepare(Timeline(20,40))
        self.assertEqual(meta['media'], dict(first=14, stop=36))
        self.assertEqual(meta['defaults']['in_point'], 16)
        for opts in [dict(start=-.001), dict(start=1,end=1), dict(end=2.2), dict(crop=(1,0,96,64)),
                     dict(size=(3,-2)), dict(fps=0), dict(crop=(True,0,3,4))]:
            with self.assertRaises(ValueError):
                self.source.clip(**dict({'fps':20}, **opts))
        with self.assertRaises(ValueError):
            self.source.clip(fps=20, crop=(0,0,3.2,4))
