// BSD-3-Clause. Passive observation of the audio worker's guest dispatcher waits.
#pragma once
#include <atomic>
#include <cstdint>

namespace beatles {
// One audio worker. Other threads only report operations on its current objects.
// Never query or probe a wait handle (doing so can consume an auto-reset event).
inline thread_local bool trace_audio_worker = false;

class AudioWaitTrace {
 public:
  enum class Op { Signal, Reset, Pulse, OtherWake };
  static constexpr uint32_t kLimit = 8;
  struct Target {
    const void* object;
    uint32_t address;
    uint32_t type;
  };

  void Begin(uint32_t count, uint32_t mode, bool alertable, bool timed,
             uint64_t ticks, uint64_t lr, const Target* targets) {
    // The worker finishes a wait before publishing its next one. The sequence
    // is also the wait ID, so a reader can detect a loop of short waits.
    const uint32_t size = count < kLimit ? count : kLimit;
    for (uint32_t i = 0; i < size; ++i) {
      auto& slot = slots_[i];
      slot.id = (uint64_t{targets[i].type} << 32) | targets[i].address;
      slot.signals = slot.resets = slot.pulses = slot.wakes = 0;
      slot.sender = 0;
      slot.object = targets[i].object;
    }
    flags_ = count | (uint64_t{mode} << 32) |
             (uint64_t{alertable} << 40) | (uint64_t{timed} << 41);
    ticks_ = ticks;
    lr_ = lr;
    size_ = size;
    sequence_.fetch_add(1);
  }

  void End(uint32_t result) {
    sequence_.fetch_add(1);
    size_ = 0;
    previous_ = result;
  }

  template <typename ThreadId>
  void Observe(const void* object, Op op, ThreadId thread_id) {
    const uint32_t size = size_.load(std::memory_order_relaxed);
    for (uint32_t i = 0; i < size; ++i) {
      auto& slot = slots_[i];
      if (slot.object.load(std::memory_order_relaxed) != object) continue;
      // Counts are observations, not signal state. Racing operations at a wait
      // boundary may be attributed to either side of the transition.
      switch (op) {
        case Op::Signal: slot.sender = thread_id(); ++slot.signals; break;
        case Op::Pulse: slot.sender = thread_id(); ++slot.pulses; break;
        case Op::Reset: ++slot.resets; break;
        case Op::OtherWake: if (!trace_audio_worker) ++slot.wakes; break;
      }
      break;
    }
  }

  // Only heartbeat records reuse the empty address arrays. Never write a host
  // object pointer or dereference a worker-owned object on the observer thread.
  template <typename Record>
  bool Snapshot(Record& out) const {
    const uint64_t seq = sequence_.load();
    if (!(seq & 1)) return false;
    Record copy = out;
    copy.flags |= 0x80;
    copy.guest_lr = lr_.load();
    copy.pcs[0] = seq / 2 + 1;
    copy.pcs[1] = flags_.load();
    copy.pcs[2] = ticks_.load();
    copy.pcs[3] = previous_.load();
    const uint32_t size = size_.load();
    for (uint32_t i = 0; i < size; ++i) {
      const auto& slot = slots_[i];
      copy.pcs[4 + i] = slot.id.load();
      copy.rvas[3 * i] = (uint64_t{slot.resets.load()} << 32) | slot.signals.load();
      copy.rvas[3 * i + 1] = (uint64_t{slot.wakes.load()} << 32) | slot.pulses.load();
      copy.rvas[3 * i + 2] = slot.sender.load();
    }
    if (sequence_.load() != seq) return false;
    out = copy;
    return true;
  }

 private:
  struct Slot {
    std::atomic<const void*> object{nullptr};
    std::atomic<uint64_t> id{0};
    std::atomic<uint32_t> signals{0}, resets{0}, pulses{0}, wakes{0}, sender{0};
  } slots_[kLimit];
  std::atomic<uint32_t> size_{0}, previous_{UINT32_MAX};
  std::atomic<uint64_t> sequence_{0}, flags_{0}, ticks_{0}, lr_{0};
};
inline AudioWaitTrace audio_wait_trace;
}  // namespace beatles
