#include "frame_pacing.h"
#include <cassert>
#include <cstdio>

int main() {
  using beatles::FrameClock;
  FrameClock clock;
  int64_t now = 0, old = 0;
  constexpr int64_t frames = 8 * 3600 * 60;
  for (int64_t i = 0; i < frames; ++i) {
    // Vary guest interrupt work and host wake-up jitter. Previously the
    // 15 ms sleep started after the callback and lateness shifted every tick.
    const int64_t cost = i % 10 == 0 ? 3000000 : 120000;
    const int64_t oversleep = i % 13 == 0 ? 1300000 : 200000;
    const int64_t due = i * 50000000 / 3;
    assert(now >= due && now <= due + 300000);
    assert(clock.Poll(now) == 0);
    const auto remaining = clock.Poll(now + cost);
    assert(remaining > FrameClock::kSpinNs);
    now += cost + remaining - FrameClock::kSpinNs + oversleep;
    if (oversleep < FrameClock::kSpinNs) {
      const auto fine_wait = clock.Poll(now);
      assert(fine_wait > 0 && fine_wait <= FrameClock::kSpinNs);
      now += fine_wait;
    }
    const auto relative = cost + 15000000 + oversleep;
    old += relative > 16666667 ? relative : 16666667;
  }
  assert(now >= 28800000000000LL && now <= 28800000300000LL);
  assert(old - now > 1000000000);
  assert(clock.Poll(now) == 0);
  assert(clock.Poll(now + 1000000000) == 0);
  assert(clock.Poll(now + 1000000000) == 16666666);
  assert(clock.Poll(10) == 0 && clock.Poll(11) == 16666665);
  clock.Reset();
  assert(clock.Poll(12) == 0);
  assert(clock.Poll(25000011) == 0 && clock.Poll(25000011) == 16666666);
  uint64_t record[32]{};
  record[11] = 99;
  beatles::DrainFrameTiming(record);
  assert(!record[12]);
  beatles::trace_frames = true;
  beatles::swap_stage.Start(1000);
  beatles::swap_stage.Start(33001000);
  beatles::swap_stage.Start(83001000);
  beatles::swap_stage.Finish(17000);
  beatles::skipped_draws = 2;
  beatles::DrainFrameTiming(record);
  assert(record[11] == 99 && record[12] == 0x46524D31);
  assert(record[19] == 3 && record[20] == 50000 && record[21] == 17);
  assert(record[22] == 2 && record[23] == 1 && !record[24] && record[31] == 2);
  beatles::swap_stage.Start(183001000);
  beatles::DrainFrameTiming(record);
  assert(record[19] == 1 && record[20] == 100000 && record[24] == 1 && !record[31]);
  record[23] = 31;
  beatles::guest_swap_stage.Start(1000);
  beatles::guest_swap_stage.Start(43001000);
  {
    beatles::PipelineSample a;
    {
      beatles::PipelineSample b;
    }
    beatles::DrainPipelineTiming(record);
    assert(record[23] == 31 && record[24] == 2 && record[25] == 43000);
    assert(record[26] == 2 && record[27] == 1 && record[28] == 1);
    assert(record[29] == 2 && record[31] == 0x50534F31);
  }
  beatles::DrainPipelineTiming(record);
  assert(record[24] == 0 && record[26] == 0 && record[27] == 1 && record[28] == 0);
  std::puts("PASS: 8h exact 60 Hz grid under variable work and oversleep, no burst on resume, independent frame timing counters");
}
