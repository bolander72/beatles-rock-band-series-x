#include "pipeline_schedule.h"
#include <array>
#include <cassert>
#include <cstdio>
#include <random>

struct Job { uint8_t priority = 0; };
struct Compare {
  bool operator()(const Job* a, const Job* b) const { return a->priority < b->priority; }
};
int main() {
  assert(beatles::StorageWorkerCount(false, 2, 15) == 2);
  assert(beatles::StorageWorkerCount(false, 0, 15) == 0);
  assert(beatles::StorageWorkerCount(true, 2, 15) == 15);
  using Queue = beatles::PipelineQueue<Job, Compare>;
  std::array<Job, 509> jobs{};
  Queue q;
  for (auto& job : jobs) { job.priority = 3; q.push(&job); }
  auto* busy = q.top();
  q.pop();
  assert(!q.Request(busy) && busy->priority == 3);
  auto* next = &jobs.back();
  assert(q.Request(next) && !q.Request(next));
  assert(q.top() == next && q.size() == jobs.size() - 1);
  std::mt19937 gen(91);
  for (int trial = 0; trial < 200; ++trial) {
    Queue test;
    std::array<bool, 509> remaining{};
    remaining.fill(true);
    for (auto& job : jobs) {
      job.priority = static_cast<uint8_t>(gen() % 4);
      test.push(&job);
    }
    for (size_t left = jobs.size(); left; --left) {
      const auto idx = gen() % jobs.size();
      const bool queued = remaining[idx] && jobs[idx].priority < 128;
      assert(test.Request(&jobs[idx]) == queued);
      assert(test.size() == left);
      auto* best = test.top();
      for (size_t i = 0; i < jobs.size(); ++i) {
        assert(!remaining[i] || best->priority >= jobs[i].priority);
      }
      const auto selected = static_cast<size_t>(best - jobs.data());
      assert(remaining[selected]);
      remaining[selected] = false;
      test.pop();
    }
    assert(test.empty());
  }
  std::puts("PASS: bounded background replay, 101800 randomized pipeline dequeues, requested work first, no lost or duplicate jobs");
}
