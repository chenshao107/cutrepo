import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from moviepy import AudioClip, VideoClip

from cutrepo import Timeline


class TimelineTest(unittest.TestCase):
    def test_slip_and_roll(self):
        t = Timeline(10, 60, [[3, 15], [24, 35]], ['a', 'b'])
        slip, key = t.edit('slip', id='a', delta=-2)
        roll, _ = slip.edit('roll', id=key, delta=3)
        self.assertEqual(slip.segments, [[1, 13], [24, 35]])
        self.assertEqual(roll.segments, [[1, 16], [27, 35]])
        self.assertEqual(roll.bindings, t.bindings)
        self.assertEqual(roll.length, t.length)
        self.assertEqual(Timeline.from_data(roll.document()).data(), roll.data())
        for op, key, n in [('roll', 'b', 1), ('slip', 'a', -4), ('roll', 'a', 11)]:
            with self.assertRaises(ValueError):
                t.edit(op, id=key, delta=n)
        self.assertEqual(t.segments, [[3, 15], [24, 35]])
        t = Timeline(10, 60, t.segments, t.ids, shots=[
            dict(id='left', offset=0, end=15), dict(id='right', offset=15, end=60)])
        with self.assertRaises(ValueError):
            t.edit('roll', id='a', delta=1)

    def test_frame_and_audio(self):
        sound = AudioClip(lambda t: t, duration=0.8, fps=48000)
        source = VideoClip(lambda t: np.full((2,2,3),round(t*30),dtype=np.uint8),
                           duration=1).with_fps(30).with_audio(sound)
        edit = Timeline(30,30,[[21,30],[2,6],[2,6]])
        video = edit.apply(source)
        frames = [int(f[0,0,0]) for f in video.iter_frames()]
        self.assertEqual(frames, list(range(21,30))+[2,3,4,5]*2)
        sound_times = np.array([0, .2, .3, .31, 13/30])
        np.testing.assert_allclose(video.audio.get_frame(sound_times),
                                   [.7,0,2/30,2/30+.01,2/30])
        self.assertAlmostEqual(source.duration,1)

    def test_still_does_not_probe_soundtrack(self):
        track = AudioClip(duration=1, fps=44100)
        track.nchannels = 2
        track.frame_function = lambda t: self.fail("unexpected audio decode")
        source = VideoClip(lambda t: np.zeros((2,2,3)), duration=1).with_fps(30).with_audio(track)
        clipped = Timeline(30, 30, [[5, 20]]).apply(source)
        self.assertEqual(clipped.audio.nchannels, 2)
        self.assertEqual(clipped.get_frame(.1).shape, (2,2,3))

    def test_metadata(self):
        edit = Timeline(10,50,[[30,40],[0,20],[30,40]])
        spec = dict(object=dict(start=3,end=4,at=3.5),at=None)
        other = spec.copy()
        data = edit.metadata([spec, other], [(0,'A'),(3,'B')])
        self.assertEqual(data['chapters'], [(0,'B'),(1,'A'),(3,'B')])
        self.assertEqual(spec['object']['spans'], [[0,1],[3,4]])
        self.assertEqual(spec['object'], other['object'])
        self.assertEqual(spec['object']['at'], .5)
        self.assertEqual(list(edit.project(2,3)), [])

    def test_validation(self):
        for cuts in [[], [[0,11]], [[-1,2]], [[5,5]], [[1.1,3]], [[True,2]]]:
            with self.assertRaises(ValueError):
                Timeline(24,10,cuts)
        with TemporaryDirectory() as folder:
            path = Path(folder)/'timeline.json'
            path.write_text(json.dumps(Timeline(24,10).data()))
            with self.assertRaises(ValueError):
                Timeline.for_clip(VideoClip(duration=2).with_fps(24),path)


if __name__ == '__main__':
    unittest.main()
