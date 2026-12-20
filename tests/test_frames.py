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

    def test_pipeline_counters(self):
        busy = list(RECORD.unpack(row(1000)))
        busy[76:] = [60, 18000, 5, 3, 2, 2, 45000, 0x50534F31]
        idle = list(RECORD.unpack(row(2000)))
        idle[76:] = [60, 18000, 0, 0, 0, 0, 0, 0x50534F31]
        data = row(0) + RECORD.pack(*busy) + RECORD.pack(*idle)
        info = summarize(io.BytesIO(data))['pipelines']
        self.assertEqual(info['guest_swaps_per_second'], 60)
        self.assertEqual(info['peak_build_ms'], 45)
        self.assertEqual(info['builds_started'], 5)
        self.assertEqual(info['peak_concurrent'], 2)
        self.assertEqual(info['slow_intervals_with_builds'], 1)
        self.assertEqual(info['slow_intervals_without_builds'], 1)
        self.assertNotIn('pipelines', summarize(io.BytesIO(row(0) + row(1000))))

    def test_audio_progress(self):
        def sample(t, attempts, count=60):
            data = list(RECORD.unpack(row(t, count=count)))
            data[8] = attempts
            if not count:
                data[45:51] = [0] * 6
            return RECORD.pack(*data)

        raw = sample(0, 1000) + sample(2000, 1375) + sample(3000, 1375, 0) + sample(4000, 1425)
        result = summarize(io.BytesIO(raw))
        self.assertEqual(result['audio']['attempts_per_second'], 106.25)
        self.assertEqual(result['audio']['empty_intervals'], 1)
        self.assertEqual(result['audio']['slow_or_empty_present_intervals_below_90pct_audio'], 2)
        self.assertEqual(result['worst_present_intervals'][0]['audio_attempts_per_second'], 187.5)
        self.assertEqual(summarize(io.BytesIO(raw), 3, 4)['audio']['attempts_per_second'], 50)
        with self.assertRaises(ValueError):
            summarize(io.BytesIO(sample(0, 10) + sample(1000, 1)))

    def test_incompatible(self):
        for trace in (row(1)+row(2, marker=0), row(2)+row(1), bytes(656)):
            with self.assertRaises(ValueError):
                summarize(io.BytesIO(trace))
