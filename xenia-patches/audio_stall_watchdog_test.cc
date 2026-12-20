#include "audio_stall_watchdog.h"
#include <cassert>
#include <cstdio>
#include <stdexcept>
#include <thread>

struct Thread {
  bool can_suspend = true;
  unsigned suspend_count = 0, suspends = 0, resumes = 0;
  bool Suspend() {
    ++suspends;
    if (!can_suspend) return false;
    ++suspend_count;
    return true;
  }
  bool Resume() { ++resumes; assert(suspend_count); --suspend_count; return true; }
};
static void TestAudioWaitTrace() {
  using Trace = beatles::AudioWaitTrace;
  Trace trace;
  beatles::AudioWatchdogRecord record;
  assert(!trace.Snapshot(record));
  int objects[10]{};
  Trace::Target targets[8]{};
  for (uint32_t i = 0; i < 8; ++i) targets[i] = {&objects[i], 100 + i, 2};
  beatles::trace_audio_worker = true;
  trace.Begin(10, 1, true, false, 0, 123, targets);
  trace.Observe(&objects[0], Trace::Op::OtherWake, [] { return 9u; });
  std::thread sender([&] {
    assert(!beatles::trace_audio_worker);
    auto id = [] { return 42u; };
    trace.Observe(&objects[9], Trace::Op::Signal, id);
    trace.Observe(&objects[0], Trace::Op::Signal, id);
    trace.Observe(&objects[0], Trace::Op::Reset, id);
    trace.Observe(&objects[0], Trace::Op::OtherWake, id);
    trace.Observe(&objects[7], Trace::Op::Pulse, id);
  });
  sender.join();
  assert(trace.Snapshot(record) && record.flags == 128 && record.guest_lr == 123);
  assert(record.pcs[0] == 1 && record.pcs[1] == 0x1010000000aULL);
  assert(record.pcs[4] == 0x200000064ULL && record.pcs[11] == 0x20000006bULL);
  assert(record.rvas[0] == 0x100000001ULL && record.rvas[1] == 0x100000000ULL);
  assert(record.rvas[2] == 42 && record.rvas[22] == 1);
  trace.End(7);
  record = {};
  assert(!trace.Snapshot(record));
  trace.Begin(1, 0, false, true, 5000, 456, targets);
  assert(trace.Snapshot(record) && record.pcs[0] == 2 && record.pcs[3] == 7);
  assert(record.pcs[1] == 0x20000000001ULL && record.pcs[2] == 5000);
  assert(!record.rvas[0] && !record.rvas[1] && !record.rvas[22]);
  trace.End(0);
  beatles::trace_audio_worker = false;
}

int main() {
  TestAudioWaitTrace();
  beatles::AudioStallPolicy policy;
  assert(!policy.Tick(0, {}, false));
  assert(!policy.Tick(9000, {}, false));
  beatles::AudioProgress p{1, 0, 0};
  assert(!policy.Tick(10000, p, true));
  assert(!policy.Tick(14999, p, true));
  assert(policy.Tick(15000, p, true));
  assert(!policy.Tick(15001, p, true));
  ++p.returned;
  assert(!policy.Tick(17000, p, true));
  assert(!policy.Tick(21999, p, true));
  assert(policy.Tick(22000, p, true));
  assert(!policy.Tick(23000, p, false));
  assert(!policy.Tick(50000, p, true));
  assert(!policy.Tick(54999, p, true));
  assert(policy.Tick(55000, p, true));
  assert(!policy.Tick(60000, p, true));
  assert(!policy.Tick(90000, p, true));
  beatles::AudioStallPolicy normal;
  for (uint64_t ms = 0; ms < 100000; ms += 500)
    assert(!normal.Tick(ms, {ms + 1, ms, ms}, true));
  beatles::AudioStallPolicy backwards;
  assert(!backwards.Tick(9000, p, true));
  assert(!backwards.Tick(1000, p, true));
  assert(!backwards.Tick(5999, p, true));
  assert(backwards.Tick(6000, p, true));
  beatles::AudioStallPolicy startup(500);
  assert(!startup.Tick(1000, p, true));
  assert(!startup.Tick(1499, p, true));
  assert(startup.Tick(1500, p, true));
  assert(!startup.Tick(2000, p, true));
  assert(!startup.Tick(6499, p, true));
  assert(startup.Tick(6500, p, true));
  assert(!startup.Tick(11499, p, true));
  assert(startup.Tick(11500, p, true));
  assert(!startup.Tick(16500, p, true));
  Thread thread;
  bool called = false;
  auto result = beatles::CaptureSuspendedThread(thread, [&] {
    assert(thread.suspend_count == 1); called = true;
  });
  assert(called && result.suspended && result.callback_completed && result.resumed);
  assert(thread.suspend_count == 0 && thread.resumes == 1);
  thread.suspend_count = 1;  // Preserve a pre-existing debugger suspension.
  result = beatles::CaptureSuspendedThread(thread, [] { throw std::runtime_error("capture failed"); });
  assert(result.suspended && !result.callback_completed && result.resumed);
  assert(thread.suspend_count == 1 && thread.resumes == 2);
  thread.can_suspend = false;
  called = false;
  result = beatles::CaptureSuspendedThread(thread, [&] { called = true; });
  assert(!called && !result.suspended && !result.resumed && thread.resumes == 2);
  std::puts("PASS: stalled/progressing/idle/paused/backward-clock policy, three-capture bound, successful/failed capture always resumes exactly once, failed suspension and prior debugger state preserved");
}
