import csv
import io
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

from tools.scout.__main__ import main, passages
from tools.scout.keywords import keywords
from tools.scout.levels import levels, measure
from tools.scout.search import search


def run_cli(*args):
    stream = io.StringIO()
    with redirect_stdout(stream):
        main(args)
    return list(csv.DictReader(io.StringIO(stream.getvalue()), delimiter='\t'))


class ScoutTests(unittest.TestCase):
    def test_plain_text_and_arbitrary_keys(self):
        docs = {42: '开场，咖啡豆，咖啡豆', 99: '开场，剪辑 Render render'}
        tags = keywords(docs)
        self.assertEqual(list(tags), [42, 99])
        self.assertEqual(tags[42][0], '咖啡豆')
        self.assertIn('render', tags[99])
        self.assertEqual(keywords({'t': '好好好'}), {'t': []})

    def test_keywords_preserve_character_offsets_for_unicode_and_blank_sections(self):
        with patch('sys.stdin', io.StringIO('   🍵喝茶\n北京')):
            rows = run_cli('keywords', '--chars', '3', '-')
        self.assertEqual([(r['start_char'], r['end_char']) for r in rows],
                         [('3', '6'), ('6', '9')])
        self.assertIn('北京', rows[-1]['keywords'])

    def test_semantic_questions_share_passes_and_return_one_best_hit_per_key(self):
        batches = []

        def encode(texts):
            batches.append(len(texts))
            return [[1, 10] if '返场' in t else [20, 1] if '其他' in t else [1, 1] for t in texts]

        docs = {'opening': '铺' * 100 + '返场', **{i: '其他' for i in range(35)}}
        hits = search(docs, ['返场', '其他'], encode, limit=3)
        self.assertEqual(batches, [2, 32, 5])
        self.assertEqual(hits['返场'][0][0], 'opening')
        self.assertEqual(hits['返场'][0][2:], (60, '铺' * 40 + '返场'))
        self.assertEqual(len({row[0] for row in hits['返场']}), 3)
        self.assertAlmostEqual(hits['其他'][0][1], 1)
        self.assertEqual(hits['其他'][0][0], 0)

    def test_semantic_cli_offsets_are_not_normalized_text_lengths(self):
        text = '前' * 99 + '回\n  头' + '后' * 50

        def encode(texts):
            return [[1., 0.] if '回\n  头' in t else [0., 1.] for t in texts]

        with patch('sys.stdin', io.StringIO(text)), patch(
                'tools.scout.search.local_bge', return_value=(lambda questions: [[1., 0.]], encode)):
            row, = run_cli('search', '-', '--model', '.', '-q', '回', '-n', '1', '--chars', '100')
        quote = text[int(row['start_char']):int(row['end_char'])]
        self.assertEqual(row['excerpt'], ' '.join(quote.split()))
        self.assertEqual(row['start_char'], '60')
        self.assertIn('回\n  头', quote)

    def test_invalid_input_fails_before_output(self):
        with patch('sys.stdin', io.StringIO(' ')), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                run_cli('keywords', '-')
        with self.assertRaises(ValueError):
            passages([], -1)
        with self.assertRaises(ValueError):
            search({'k': 'hi'}, 'hi', lambda batch: [[0, 0]])
        with self.assertRaises(ValueError):
            list(measure(io.BytesIO(), .3))

    def test_silent_and_partial_windows(self):
        samples = np.zeros(16000 + 123, dtype='<i2')
        rows = list(measure(io.BytesIO(samples.tobytes()), 1, start=7))
        self.assertEqual(rows[0], (7, 8, -100, 0, 7))
        self.assertAlmostEqual(rows[1][1], 8 + 123/16000)
        self.assertEqual(rows[1][-1], 8)

    def test_audio_without_transcript_uses_original_seconds(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / '对白.wav'
            samples = np.zeros(48000, dtype='<i2')
            samples[24000:28000] = 16384
            with wave.open(str(path), 'wb') as wav:
                wav.setparams((1, 2, 16000, 0, 'NONE', ''))
                wav.writeframes(samples.tobytes())
            rows = run_cli('levels', str(path), '--start', '1', '--end', '2.3', '--window', '1')
            self.assertEqual(len(rows), 2)
            self.assertEqual(float(rows[0]['loudest_s']), 1.5)
            self.assertAlmostEqual(float(rows[1]['end_s']), 2.3, places=4)
            self.assertGreater(float(rows[0]['p95_minus_median_db']), 50)
            with self.assertRaises(ValueError):
                levels(path, start=5)
            with self.assertRaises(ValueError):
                levels(path, start=3, end=2)
