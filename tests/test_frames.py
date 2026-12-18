import io
import unittest
from tools.check_frames import RECORD, summarize


def row(t, kind=1, marker=0x46524D31, count=60):
    data = [0] * 84
    data[:5] = [0x57425242, 1, kind, 656, t]
    data[32] = marker
    data[33:52] = [count, 17000, 105, 0, 0, 0, count, 33500, 500, 1, 0, 0,
                   count, 43000, 26000, 1, 1, 0, 4]
    return RECORD.pack(*data)


class Frames(unittest.TestCase):
    def test_mixed(self):
        raw = row(500) + row(1000, 2) + row(1500) + row(2500, count=0) + b'partial'
        result = summarize(io.BytesIO(raw))
        self.assertEqual(result['vblank']['calls_per_second'], 30)
        self.assertEqual(result['swap']['max_gap_ms'], 33.5)
        self.assertEqual(result['present']['gaps_over_42ms'], 2)
        self.assertEqual(result['present']['empty_intervals'], 1)
        self.assertEqual(result['skipped_draws'], 8)
        self.assertEqual(summarize(io.BytesIO(raw), 0, 1)['present']['calls_per_second'], 60)
        self.assertEqual(summarize(io.BytesIO(raw), 1, 2)['present']['calls_per_second'], 0)

    def test_incompatible(self):
        for trace in (row(1)+row(2, marker=0), row(2)+row(1), bytes(656)):
            with self.assertRaises(ValueError):
                summarize(io.BytesIO(trace))
