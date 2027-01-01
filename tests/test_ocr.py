import csv
from io import StringIO
from types import SimpleNamespace
from unittest import TestCase

import numpy as np

from tools.ocr import collect, samples


class Frame:
    width, height = 320, 180

    def to_ndarray(self, format):
        assert format == 'bgr24'
        return np.zeros((self.height, self.width, 3), dtype=np.uint8)


class OcrTests(TestCase):
    def test_sample_clock_with_nonzero_origin_and_frame_gap(self):
        frames = [SimpleNamespace(pts=t, time_base=.001)
                  for t in (None, 999, 1000, 1010, 1260, 1290, 1890, 1900, 2000, 2250)]
        selected = samples(frames, origin=1, start=.25, end=1.25, every=.25)
        self.assertEqual([f.pts for _, f in selected], [1260, 1890, 2000])

    def test_boxes_are_in_original_space_and_reappearing_text_is_retained(self):
        box = [[1.5, 2], [99, 2], [99, 20.3], [1.5, 20.3]]
        hits = iter([['比分', '比分'], ['比分', '胜'], [], ['比分']])

        def engine(pixels):
            self.assertEqual(pixels.shape, (60, 120, 3))
            return [(box, text, .98) for text in next(hits)] or None, None

        out = StringIO()
        result = collect(enumerate([Frame()] * 4), engine, out, (80, 60, 120, 60))
        self.assertEqual(result, (4, 3))
        rows = list(csv.reader(out.getvalue().splitlines(), delimiter='\t'))
        self.assertEqual(rows[1], ['0.000', '比分', '0.980', '81', '62', '98', '19'])
        self.assertEqual([r[:2] for r in rows[2:]], [['1.000', '胜'], ['3.000', '比分']])

    def test_full_log_and_empty_video(self):
        def engine(pixels):
            return [([[0, 0], [3, 4]], '字', .95)], None

        self.assertEqual(collect(enumerate([Frame()] * 3), engine, StringIO(), keep_all=True),
                         (3, 3))
        with self.assertRaisesRegex(ValueError, '没有可采样'):
            collect([], engine, StringIO())
        with self.assertRaisesRegex(ValueError, '超出当前画幅'):
            collect([(0, Frame())], engine, StringIO(), (319, 0, 2, 5))
