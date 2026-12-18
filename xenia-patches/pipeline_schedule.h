// BSD-3-Clause. Shared queue for speculative and requested D3D12 pipelines.
#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <queue>
#include <utility>
#include <vector>

namespace beatles {
// The caller holds Xenia's existing creation_request_lock_ on every operation.
// The storage reader initially assigns priorities 0..3. A draw request lifts a
// pending job above every speculative one without adding a second queue entry.
template <typename Pipeline, typename Compare>
class PipelineQueue : public std::priority_queue<Pipeline*, std::vector<Pipeline*>, Compare> {
 public:
  bool Request(Pipeline* job) {
    constexpr uint8_t requested = 0x80;
    if (job->priority & requested) return false;
    auto it = std::find(this->c.begin(), this->c.end(), job);
    if (it == this->c.end()) return false;  // Already compiling or complete.
    job->priority |= requested;
    // Only this key increased. Restore the path to the root in place.
    auto child = static_cast<size_t>(it - this->c.begin());
    while (child != 0) {
      const auto parent = (child - 1) / 2;
      if (!this->comp(this->c[parent], this->c[child])) break;
      std::swap(this->c[parent], this->c[child]);
      child = parent;
    }
    return true;
  }
};

inline size_t StorageWorkerCount(bool blocking, size_t current, size_t expanded) {
  // Temporary threads are retired by the blocking path only. Let the existing
  // configured workers handle cache replay when the game is already running.
  return blocking ? expanded : current;
}
}  // namespace beatles
