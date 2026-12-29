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
            p.edit('trim', id='sales', start=3, end=9)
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
