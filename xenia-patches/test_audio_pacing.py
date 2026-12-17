"""Run the actual old/new scheduling statements against an aggregate sample clock."""
import argparse
from pathlib import Path
import re
import subprocess

p = argparse.ArgumentParser()
p.add_argument('--original', type=Path, required=True)
p.add_argument('--original-header', type=Path, required=True)
p.add_argument('--patched', type=Path, required=True)
p.add_argument('--compiler', default='clang++')
p.add_argument('--work', type=Path, required=True)
a = p.parse_args()
a.work.mkdir(parents=True, exist_ok=True)

prefix = r'''
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>
double time_scalar = 1;
namespace xe { struct Clock { static double guest_time_scalar() { return time_scalar; } }; }
'''
main = r'''
int main() {
  constexpr unsigned frames = 300000;  // About 27 minutes, without a real wait.
  for (double scalar : {0.5, 1.0, 1.25, 2.0}) {
    Scheduler scheduler;
    time_scalar = scalar;
    for (unsigned n = 0; n < frames; ++n) {
      const auto deadline = scheduler.clients_[0].next_pump_us;
      scheduler.Advance(0, deadline > 400 ? deadline - 400 : 0);
    }
    const long double expected = frames * 256000000.0L / 48000.0L / scalar;
    const long double error = expected - scheduler.clients_[0].next_pump_us;
    std::printf("scalar=%.2f duration_error_us=%.6f\n", scalar, static_cast<double>(error));
#ifdef ORIGINAL
    if (scalar == 1.0) assert(error >= 99999.0L);
#else
    assert(std::fabs(error) <= 1.01L);
    // A genuinely late callback rebases to now, without a burst of catch-up.
    const uint64_t late = scheduler.clients_[0].next_pump_us + 1000000;
    scheduler.Advance(0, late);
    const auto interval = scheduler.clients_[0].next_pump_us - late;
    assert(std::fabs(static_cast<long double>(interval) - 256000000.0L / 48000.0L / scalar) <= 1.01L);
#endif
  }
#ifndef ORIGINAL
  // Simulate eight hours of producer deadlines and a mixer consuming
  // 10 ms batches on an independent clock. No wall-clock waits or PCM.
  for (double skew : {-250.0, -62.5, 0.0, 62.5, 250.0}) {
    time_scalar = 1;
    Scheduler pump;
    beatles::AudioDrift drift;
    constexpr unsigned count = 5400000;
    double pending = 256.0, next_mix = 5000.0, ratio = 1.0;
    unsigned peak = 0, underruns = 0;
    double first = 0, last = 0;
    for (unsigned i = 0; i < count; ++i) {
      // A late call every 1000 frames must not shift all future deadlines.
      const uint64_t now = pump.clients_[0].next_pump_us + (i % 1000 == 999 ? 750 : 0);
      pump.Advance(0, now);
      while (next_mix <= static_cast<double>(now)) {
        pending -= 480.0 * ratio;
        if (pending < -0.001) ++underruns;
        pending = std::max(0.0, pending);
        next_mix += 10000.0 / (1.0 + skew / 1000000.0);
      }
      const unsigned queued = static_cast<unsigned>(std::ceil(pending / 256.0));
      peak = std::max(peak, queued);
      ratio = drift.Adjust(1.0f, 48000, 256, queued);
      assert(std::fabs(ratio-1.0) <= 0.000751);
      if (i >= 112500 && i < 123750) first += queued;
      if (i >= count - 11250) last += queued;
      pending += 256;
    }
    const double growth = (last-first) * 256.0 / (48.0 * 11250);
    std::printf("8h skew=%+.1f ppm, peak=%u, underruns=%u, queue_delta_ms=%.4f\n",
                skew, peak, underruns, growth);
    assert(peak <= 4 && underruns == 0 && std::fabs(growth) < 0.5);
    assert(pump.clients_[0].next_pump_us == 28800000000ULL);
    assert(pump.clients_[0].next_pump_thirds == 0);
  }
  beatles::AudioDrift check;
  for (int i=0; i<374; ++i) assert(check.Adjust(1,48000,256,63)==1);
  assert(check.Adjust(1,48000,256,63)>1 && check.ppm()==750);
  assert(check.Adjust(0.5f,48000,256,63)==0.5f && check.ppm()==0);
  for (int i=0; i<750; ++i) assert(check.Adjust(1,44100,256,63)==1);
  for (int i=0; i<750; ++i) assert(check.Adjust(1,48000,128,63)==1);
  for (int i=0; i<750; ++i) assert(check.Adjust(1,48000,256,i%5==0 ? 3u : 2u)==1);
  Scheduler independent;
  for (unsigned n = 0; n < frames; ++n) {
    for (unsigned i = 0; i < 2; ++i) {
      time_scalar = i ? 2.0 : 1.0;
      const auto deadline = independent.clients_[i].next_pump_us;
      independent.Advance(i, deadline > 400 ? deadline - 400 : 0);
    }
  }
  assert(std::fabs(static_cast<long double>(independent.clients_[0].next_pump_us) - frames * 256000000.0L / 48000.0L) <= 1.01L);
  assert(std::fabs(static_cast<long double>(independent.clients_[1].next_pump_us) - frames * 256000000.0L / 48000.0L / 2) <= 1.01L);
  for (double scalar : {0.0, -1.0, std::numeric_limits<double>::infinity(), std::numeric_limits<double>::quiet_NaN()}) {
    Scheduler scheduler; time_scalar = scalar; scheduler.Advance(0, 0);
    assert(scheduler.clients_[0].next_pump_us == 5333);
  }
#endif
}
'''

for label, source, header in (
    ('original', a.original, a.original_header),
    ('patched', a.patched, a.patched.with_suffix('.h')),
):
    text = source.read_text()
    start = text.index('        const double scalar = xe::Clock::guest_time_scalar();')
    end = text.index(' + min_us;', start) + len(' + min_us;')
    body = text[start:end]
    key = 'kAudioPumpInterval' if label == 'original' else 'kAudioPumpIntervalThirds'
    constant = re.search(key + r' = ([^;]+);', header.read_text())[1]
    cpp = prefix + '#include <initializer_list>\nstruct Scheduler {\n'
    cpp += 'static constexpr auto ' + key + ' = ' + constant + ';\n'
    cpp += 'struct Client {uint64_t next_pump_us = 0; double next_pump_thirds = 0;} clients_[2];\n'
    cpp += 'void Advance(unsigned client_index, uint64_t now) { const auto earliest_pump_us = clients_[client_index].next_pump_us;\n'
    cpp += body + '\n}\n};\n' + main
    path = a.work / (label + '.cc')
    header_text = Path(__file__).with_name('audio_drift.h').read_text().replace('#pragma once', '')
    path.write_text(header_text + cpp)
    exe = path.with_suffix('.exe' if a.compiler == 'cl' else '.test')
    defines = (['/DORIGINAL'] if a.compiler == 'cl' else ['-DORIGINAL']) if label == 'original' else []
    if a.compiler == 'cl':
        command = ['cl', '/nologo', '/std:c++17', '/EHsc', '/W4', '/WX', *defines, str(path), '/Fe:' + str(exe), '/Fo:' + str(path.with_suffix('.obj'))]
    else:
        command = [a.compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', *defines, str(path), '-o', str(exe)]
    subprocess.run(command, check=True)
    subprocess.run([str(exe.resolve())], check=True, timeout=15)
print('PASS: actual old cadence gains 100 ms in 300000 frames; fractional cadence stays within 1 us, including scaled clocks, independent clients, late callbacks and invalid scalar fallback')
