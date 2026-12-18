"""Measure queue growth in a single local Beatles audio trace, without sharing it."""
import argparse
import json
import math
import re
from statistics import mean


def analyze(lines, warmup=30):
    rows = []
    for line in lines:
        if "Beatles audio timing:" not in line:
            continue
        fields = dict(re.findall(r"(\w+)=([^\s]+)", line))
        try:
            host = int(fields["host_us"]) / 1e6
            guest = int(fields["guest_ms"])
            played = int(fields["played_samples"])
            queue = int(fields["queue_pre"])
            zeros = int(fields["zero_queue_observations"])
            correction = float(fields.get("correction_ppm", "0"))
            standard = (int(fields["rate"]) == 48000 and
                        int(fields["samples_per_buffer"]) == 256 and
                        float(fields["guest_scalar"]) == 1)
        except (KeyError, ValueError, OverflowError):
            raise ValueError("Incomplete audio timing record") from None
        if not standard or not math.isfinite(correction) or not 0 <= queue <= 64:
            raise ValueError("Expected normal-speed 48 kHz, 256-sample playback")
        if rows and (host <= rows[-1][0] or guest < rows[-1][1] or played < rows[-1][2]):
            raise ValueError("Clock reset or overlapping sessions. Analyze one run at a time.")
        rows.append((host, guest, played, queue * 256 / 48, zeros, correction))
    if not rows:
        raise ValueError("No audio observations")
    start = rows[0][0] + warmup
    rows = [row for row in rows if row[0] >= start]
    if len(rows) < 2 or rows[-1][0] - rows[0][0] < 120:
        raise ValueError("Need at least two minutes after warmup")
    times, guest, played, delay, zeros, corrections = zip(*rows)
    span = times[-1] - times[0]
    gaps = [b-a for a, b in zip(times, times[1:])]
    # A starving voice can still advance a few samples during a long hitch.
    # Compare source progress with host elapsed time at normal playback speed.
    shortfalls = [gap * 1000 - (b - a) / 48
                  for gap, a, b in zip(gaps, played, played[1:])]
    center, baseline = mean(times), mean(delay)
    slope = (sum((t-center)*(d-baseline) for t, d in zip(times, delay)) /
             sum((t-center)**2 for t in times))
    early = mean(d for t, d in zip(times, delay) if t < times[0]+60)
    late = mean(d for t, d in zip(times, delay) if t > times[-1]-60)
    return dict(seconds=round(span, 2), observations=len(rows),
                early_queue_ms=round(early, 3), late_queue_ms=round(late, 3),
                queue_change_ms=round(late-early, 3), peak_sampled_queue_ms=round(max(delay), 3),
                trend_ms_per_hour=round(slope*3600, 3),
                guest_minus_host_ms=round(guest[-1]-guest[0]-span*1000, 3),
                longest_log_gap_s=round(max(gaps), 3),
                max_playback_shortfall_ms=round(max(0, max(shortfalls)), 3),
                playback_shortfalls_over_42ms=sum(d > 42 for d in shortfalls),
                nonprogress_intervals=sum(b == a for a, b in zip(played, played[1:])),
                zero_queue_observations=sum(zeros),
                max_abs_correction_ppm=max(map(abs, corrections)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=argparse.FileType("r", encoding="utf-8", errors="replace"))
    parser.add_argument("--warmup", type=int, default=30, help="initial seconds to exclude")
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(args.log, args.warmup), indent=2))
    except ValueError as error:
        parser.error(str(error))
