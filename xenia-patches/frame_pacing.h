// BSD-3-Clause. WinRT 1x, 60 Hz guest interrupt scheduling and passive timing.
#pragma once
#include <atomic>
#include <chrono>
#include <cstdint>

namespace beatles {
inline int64_t FrameNowNs() {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
      std::chrono::steady_clock::now().time_since_epoch()).count();
}

class FrameClock {
 public:
  static constexpr int64_t kSpinNs = 1000000;
  void Reset() { armed_ = false; }

  // Positive means wait, zero means deliver exactly one interrupt now.
  // Rebase after a large stall so the title never receives a catch-up burst.
  int64_t Poll(int64_t now) {
    if (!armed_ || now < last_ || now - due_ >= 8333333) {
      armed_ = true;
      due_ = now;
      thirds_ = 0;
    }
    last_ = now;
    if (now < due_) return due_ - now;
    // 1/60 second is exactly 50,000,000 thirds of a nanosecond.
    thirds_ += 50000000;
    due_ += thirds_ / 3;
    thirds_ %= 3;
    return 0;
  }

 private:
  bool armed_ = false;
  int64_t last_ = 0, due_ = 0, thirds_ = 0;
};

// Each stage has one serialized producer. Only the independent watchdog drains
// the counters. Never log, allocate, or wait for the observer on a render thread.
class FrameStage {
 public:
  void Start(int64_t now) {
    const auto last = previous_.exchange(now, std::memory_order_relaxed);
    if (last && now > last) {
      const auto gap = now - last;
      RecordPeak(max_gap_us_, gap / 1000);
      if (gap > 25000000) ++over25_;
      if (gap > 42000000) ++over42_;
      if (gap > 80000000) ++over80_;
    }
    ++count_;
  }
  void Finish(int64_t elapsed_ns) {
    if (elapsed_ns > 0) RecordPeak(max_cost_us_, elapsed_ns / 1000);
  }
  void Drain(uint64_t* out) {
    out[0] = count_.exchange(0);
    out[1] = static_cast<uint64_t>(max_gap_us_.exchange(0));
    out[2] = static_cast<uint64_t>(max_cost_us_.exchange(0));
    out[3] = over25_.exchange(0);
    out[4] = over42_.exchange(0);
    out[5] = over80_.exchange(0);
  }
 private:
  static void RecordPeak(std::atomic<int64_t>& peak, int64_t value) {
    // A concurrent drain can place a sample on either side of a boundary.
    auto prev = peak.load(std::memory_order_relaxed);
    while (prev < value && !peak.compare_exchange_weak(
        prev, value, std::memory_order_relaxed)) {}
  }
  std::atomic<int64_t> previous_{0}, max_gap_us_{0}, max_cost_us_{0};
  std::atomic<uint64_t> count_{0}, over25_{0}, over42_{0}, over80_{0};
};

inline std::atomic<bool> trace_frames{false};
inline FrameStage vblank_stage, swap_stage, present_stage;
inline std::atomic<uint64_t> skipped_draws{0};

class FrameSample {
 public:
  explicit FrameSample(FrameStage& stage) : stage_(
      trace_frames.load(std::memory_order_relaxed) ? &stage : nullptr) {
    if (stage_) stage_->Start(begin_ = FrameNowNs());
  }
  void Finish() {
    if (stage_) {
      stage_->Finish(FrameNowNs() - begin_);
      stage_ = nullptr;
    }
  }
  ~FrameSample() { Finish(); }
  FrameSample(const FrameSample&) = delete;
  FrameSample& operator=(const FrameSample&) = delete;
 private:
  FrameStage* stage_;
  int64_t begin_ = 0;
};

// Guest VdSwap is upstream of the command processor's IssueSwap. Concurrent
// pipeline workers only publish counters, never D3D objects or shader data.
inline FrameStage guest_swap_stage;
inline std::atomic<uint64_t> builds_started{0}, builds_done{0}, builds_busy{0};
inline std::atomic<uint64_t> builds_high{0}, build_us{0};

class PipelineSample {
 public:
  PipelineSample() : enabled_(trace_frames.load(std::memory_order_relaxed)) {
    if (!enabled_) return;
    begin_ = FrameNowNs();
    ++builds_started;
    Peak(builds_high, ++builds_busy);
  }
  ~PipelineSample() {
    if (!enabled_) return;
    Peak(build_us, static_cast<uint64_t>(FrameNowNs() - begin_) / 1000);
    ++builds_done;
    --builds_busy;
  }
  PipelineSample(const PipelineSample&) = delete;
  PipelineSample& operator=(const PipelineSample&) = delete;
 private:
  static void Peak(std::atomic<uint64_t>& peak, uint64_t value) {
    auto prev = peak.load(std::memory_order_relaxed);
    while (prev < value && !peak.compare_exchange_weak(
        prev, value, std::memory_order_relaxed)) {}
  }
  bool enabled_;
  int64_t begin_ = 0;
};

// The first 24 words are reserved for up to eight audio wait targets.
inline void DrainPipelineTiming(uint64_t (&words)[32]) {
  if (!trace_frames.load(std::memory_order_relaxed)) return;
  uint64_t guest[6]{};
  guest_swap_stage.Drain(guest);
  words[24] = guest[0];
  words[25] = guest[1];
  words[26] = builds_started.exchange(0);
  words[27] = builds_done.exchange(0);
  words[28] = builds_busy.load();
  words[29] = builds_high.exchange(0);
  words[30] = build_us.exchange(0);
  words[31] = 0x50534F31;
}

inline void DrainFrameTiming(uint64_t (&words)[32]) {
  if (!trace_frames.load(std::memory_order_relaxed)) return;
  // Heartbeat words 0..11 are reserved for guest audio waits.
  words[12] = 0x46524D31;
  vblank_stage.Drain(words + 13);
  swap_stage.Drain(words + 19);
  present_stage.Drain(words + 25);
  words[31] = skipped_draws.exchange(0);
}
}  // namespace beatles
