import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from moviepy import AudioClip, VideoClip

from cutrepo.overview import Overview
from cutrepo.timeline import Timeline


class OverviewTest(unittest.TestCase):
    def test_collects_only_requested_frames_and_preserves_audio(self):
        frames, samples = [], []

        def picture(t):
            frames.append(t)
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def sound(t):
            samples.append(t)
            return np.array([t, -t]).T

        clip = VideoClip(picture, duration=1).with_fps(100).with_audio(AudioClip(sound, duration=1, fps=100))
        frames.clear()
        samples.clear()
        overview = Overview(Timeline(100, 100, [[0, 17], [17, 100]]))
        observed = overview.observe(clip)
        for t in [0, .17, .19]:
            observed.get_frame(t)
        np.testing.assert_equal(observed.audio.get_frame(np.array([0, .5])), [[0, 0], [.5, -.5]])
        self.assertEqual(frames, [0, .17, .19])
        self.assertEqual(len(samples), 1)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'strip.json'
            overview.save(path)
            data = json.loads(path.read_text())
        self.assertEqual([i for i, _ in data['tiles']], [0, 17])
        self.assertEqual(data['peaks'][400], 255)
        self.assertEqual(sum(data['peaks']), 255)
