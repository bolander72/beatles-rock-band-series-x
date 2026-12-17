"""Retain sub-microsecond audio pump time instead of rounding every frame."""
from pathlib import Path
import sys
import shutil

root = Path(sys.argv[1]).resolve()


def edit(name, old, new):
    path = root / name
    text = path.read_text()
    assert text.count(old) == 1, (name, old[:80], text.count(old))
    path.write_text(text.replace(old, new))


header = 'src/xenia/apu/audio_system.h'
audio = 'src/xenia/apu/audio_system.cc'
edit(header, '  static constexpr uint32_t kAudioPumpInterval = 5333u;', '''  // A 256-sample frame at 48 kHz is 16000/3 microseconds. Keep the
  // fraction across callbacks rather than gaining 1/3 us every frame.
  static constexpr double kAudioPumpIntervalThirds = 16000.0;''')
edit(header, '    uint64_t next_pump_us = 0;', '''    uint64_t next_pump_us = 0;
    double next_pump_thirds = 0;''')
edit(audio, '#include <limits>', '#include <limits>\n#include <cmath>')
edit(audio, '''
      if (client_index != kMaximumClientCount) {
        client_callback = clients_[client_index].callback;
        client_callback_arg = clients_[client_index].wrapped_callback_arg;

        const double scalar = xe::Clock::guest_time_scalar();
        const uint64_t min_us =
            scalar > 0.0 ? static_cast<uint64_t>(kAudioPumpInterval / scalar)
                         : kAudioPumpInterval;
        clients_[client_index].next_pump_us =
            (earliest_pump_us > now ? earliest_pump_us : now) + min_us;
      }''', '')
# An interrupted wait must not consume a frame. Commit only after the wait,
# under the existing client and global locks. Rebase after a full frame of
# lateness, but don't accumulate ordinary sub-frame scheduling jitter.
edit(audio, '    if (worker_running_ && client_callback) {', '    if (worker_running_) {')
anchor = '        // Preserve back-pressure, but this is only an availability probe.'
edit(audio, anchor, '''        if (clients_[client_index].next_pump_us != earliest_pump_us) continue;
        const double scalar = xe::Clock::guest_time_scalar();
        // At 1x the arithmetic before division is integral. Exactly three
        // callbacks take 16000 us, including across an interrupted wait.
        const double thirds = clients_[client_index].next_pump_thirds +
            kAudioPumpIntervalThirds /
                (std::isfinite(scalar) && scalar > 0.0 ? scalar : 1.0);
        const uint64_t min_us = static_cast<uint64_t>(thirds / 3.0);
        clients_[client_index].next_pump_thirds =
            thirds - 3.0 * static_cast<double>(min_us);
        clients_[client_index].next_pump_us =
            (now > earliest_pump_us && now - earliest_pump_us >= min_us
                 ? now : earliest_pump_us) + min_us;
''' + anchor)
edit(audio, '  clients_[index].next_pump_us = 0;', '''  clients_[index].next_pump_us = 0;
  clients_[index].next_pump_thirds = 0;''')
edit(audio, '    client.wrapped_callback_arg = 0;\n    client.next_pump_us = 0;', '''    client.wrapped_callback_arg = 0;
    client.next_pump_us = 0;
    client.next_pump_thirds = 0;''')
edit(audio, '    client.next_pump_us = 0;\n    client.in_use = true;', '''    client.next_pump_us = 0;
    client.next_pump_thirds = 0;
    client.in_use = true;''')
print('Prepared sample-accurate fractional audio cadence; queue, clock and calibration unchanged')

# Bound residual drift between the guest clock and physical output clock.
shutil.copy2(Path(__file__).with_name('audio_drift.h'), root / 'xenia-canary-uwp')
driver = 'src/xenia/apu/xaudio2/xaudio2_audio_driver'
edit(driver + '.h', '#include <condition_variable>',
     '#include <condition_variable>\n#include "xenia-canary-uwp/audio_drift.h"')
edit(driver + '.h', '  bool diagnostic_enabled_ = false;',
     '  beatles::AudioDrift drift_;\n  bool diagnostic_enabled_ = false;')
edit(driver + '.cc', '  float frequency_ratio = static_cast<float>(xe::Clock::guest_time_scalar());',
     '''  const float frequency_ratio = drift_.Adjust(
      static_cast<float>(xe::Clock::guest_time_scalar()), frame_frequency_,
      channel_samples_, state.BuffersQueued);''')
edit(driver + '.cc', 'guest_scalar={}",', 'guest_scalar={} correction_ppm={}",')
edit(driver + '.cc', 'diagnostic_submissions_, xe::Clock::guest_time_scalar());',
     'diagnostic_submissions_, xe::Clock::guest_time_scalar(), drift_.ppm());')
print('Prepared bounded per-voice clock correction and interruption-safe scheduling')
