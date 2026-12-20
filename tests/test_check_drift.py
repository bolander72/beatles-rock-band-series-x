import unittest
from tools.check_drift import analyze


def trace(growing=False):
    for t in range(3601):
        queue = 2 + (t // 85 if growing else 0)
        yield (f"Beatles audio timing: host_us={t*1000000} guest_ms={t*1000} "
               f"played_samples={t*48000} rate=48000 samples_per_buffer=256 "
               f"queue_pre={queue} zero_queue_observations=0 guest_scalar=1 correction_ppm=-125.25")


class DriftTest(unittest.TestCase):
    def test_flat_and_growing(self):
        flat = analyze(trace())
        self.assertEqual(flat["queue_change_ms"], 0)
        self.assertEqual(flat["max_abs_correction_ppm"], 125.25)
        self.assertAlmostEqual(analyze(trace(True))["trend_ms_per_hour"], 226, delta=1)

    def test_partial_audio_stall(self):
        rows = list(trace())[:125]
        rows[-1] = rows[-1].replace(str(124 * 48000), str(123 * 48000 + 256))
        info = analyze(rows, warmup=0)
        self.assertEqual(info['nonprogress_intervals'], 0)
        self.assertEqual(info['playback_shortfalls_over_42ms'], 1)
        self.assertAlmostEqual(info['max_playback_shortfall_ms'], 994.667)

    def test_bad_sessions(self):
        with self.assertRaises(ValueError):
            analyze([])
        with self.assertRaises(ValueError):
            analyze(list(trace())[:40])
        with self.assertRaises(ValueError):
            analyze(list(trace()) * 2)
        with self.assertRaises(ValueError):
            analyze(["Beatles audio timing: host_us=0"])
