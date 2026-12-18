"""Summarize private frame interval counters without exporting addresses or logs."""
import argparse
import json
import struct

RECORD = struct.Struct('<4I80Q')
STAGES = ['vblank', 'swap', 'present']


def summarize(stream, start=0, end=float('inf')):
    samples = []
    pipelines = []
    attempts = []
    epoch = last = None
    while True:
        raw = stream.read(RECORD.size)
        if len(raw) < RECORD.size:
            break  # Live files can have an incomplete tail.
        row = RECORD.unpack(raw)
        if row[:2] != (0x57425242, 1) or row[3] != RECORD.size:
            raise ValueError('Unsupported heartbeat file')
        if row[2] != 1:
            continue
        now = row[4]
        if epoch is None:
            previous_attempts = row[8]
            epoch = last = now
            continue
        if now <= last:
            raise ValueError('Time reset. Use one launch per file.')
        time = (now - epoch) / 1000
        if time > end:
            break
        if (last - epoch) / 1000 >= start and row[32] == 0x46524D31:
            if row[8] < previous_attempts:
                raise ValueError('Audio counter reset. Use one launch per file.')
            attempts.append(row[8] - previous_attempts)
            samples.append((time, (now - last) / 1000, row[33:52]))
            if row[83] == 0x50534F31:
                pipelines.append(row[76:83])
        last = now
        previous_attempts = row[8]
    if not samples:
        raise ValueError('No complete frame intervals in range. Requires version 20 or newer with diagnostics enabled.')
    span = sum(s[1] for s in samples)
    result = dict(seconds=round(span, 3), intervals=len(samples),
                  skipped_draws=sum(s[2][-1] for s in samples))
    for index, name in enumerate(STAGES):
        i = index * 6
        fields = [s[2][i:i+6] for s in samples]
        columns = list(zip(*fields))
        result[name] = dict(calls_per_second=round(sum(columns[0])/span, 3),
                            max_gap_ms=max(columns[1])/1000,
                            max_cost_ms=max(columns[2])/1000,
                            gaps_over_25ms=sum(columns[3]),
                            gaps_over_42ms=sum(columns[4]),
                            gaps_over_80ms=sum(columns[5]),
                            empty_intervals=columns[0].count(0))
    # Compare counters from the same watchdog reads. A completely stuck
    # presenter reports its gap only when the next frame finally arrives.
    rates = [count / sample[1] for count, sample in zip(attempts, samples)]
    result['audio'] = dict(
        attempts_per_second=round(sum(attempts) / span, 2),
        minimum_attempts_per_second=round(min(rates), 2),
        empty_intervals=attempts.count(0),
        slow_or_empty_present_intervals=sum(
            r[16] > 0 or not r[12] for _, _, r in samples),
        slow_or_empty_present_intervals_below_90pct_audio=sum(
            (r[16] > 0 or not r[12]) and rate < 0.9 * 48000 / 256
            for (_, _, r), rate in zip(samples, rates)))
    if len(pipelines) == len(samples):
        result['pipelines'] = dict(
            guest_swaps_per_second=round(sum(x[0] for x in pipelines) / span, 3),
            guest_swap_peak_gap_ms=max(x[1] for x in pipelines) / 1000,
            builds_started=sum(x[2] for x in pipelines),
            builds_finished=sum(x[3] for x in pipelines),
            peak_concurrent=max(max(x[4:6]) for x in pipelines),
            peak_build_ms=max(x[6] for x in pipelines) / 1000,
            slow_intervals_with_builds=sum(
                sample[2][16] > 0 and any(build[2:]) for sample, build in zip(samples, pipelines)),
            slow_intervals_without_builds=sum(
                sample[2][16] > 0 and not any(build[2:]) for sample, build in zip(samples, pipelines)))
    result['worst_present_intervals'] = [
        dict(end_s=t, peak_gaps_ms=[r[i]/1000 for i in (1, 7, 13)],
             peak_cost_ms=[r[i]/1000 for i in (2, 8, 14)], skipped_draws=r[18],
             audio_attempts_per_second=round(rate, 2))
        for (t, _, r), rate in sorted(zip(samples, rates),
                                      key=lambda pair: pair[0][2][13], reverse=True)[:5]]
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=argparse.FileType('rb'))
    parser.add_argument('--start', type=float, default=0)
    parser.add_argument('--end', type=float, default=float('inf'))
    args = parser.parse_args()
    try:
        print(json.dumps(summarize(args.trace, args.start, args.end), indent=2))
    except ValueError as error:
        parser.error(str(error))
