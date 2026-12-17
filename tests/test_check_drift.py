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

    def test_bad_sessions(self):
        with self.assertRaises(ValueError):
            analyze([])
        with self.assertRaises(ValueError):
            analyze(list(trace())[:40])
        with self.assertRaises(ValueError):
            analyze(list(trace()) * 2)
        with self.assertRaises(ValueError):
            analyze(["Beatles audio timing: host_us=0"])
