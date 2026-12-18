"""Limit speculative pipeline creation and favor draws the guest requested."""
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
shutil.copy2(Path(__file__).with_name('pipeline_schedule.h'),
             root / 'xenia-canary-uwp/pipeline_schedule.h')


def edit(name, old, new):
    path = root / 'src/xenia' / name
    source = path.read_text()
    if source.count(old) != 1:
        raise RuntimeError(f'{name}: expected one match for {old[:100]}')
    path.write_text(source.replace(old, new))


header = 'gpu/d3d12/pipeline_cache.h'
cache = 'gpu/d3d12/pipeline_cache.cc'
swap = 'gpu/d3d12/d3d12_command_processor.cc'
video = 'kernel/xboxkrnl/xboxkrnl_video.cc'
edit(header, '#include "xenia/base/platform.h"', '''#include "xenia/base/platform.h"
#if XE_PLATFORM_WINRT
#include "xenia-canary-uwp/pipeline_schedule.h"
#endif''')
original = '''  std::priority_queue<Pipeline*, std::vector<Pipeline*>,
                      PipelineCreationPriorityCompare>
      creation_queue_;'''
edit(header, original, '''#if XE_PLATFORM_WINRT
  beatles::PipelineQueue<Pipeline, PipelineCreationPriorityCompare> creation_queue_;
#else
''' + original + '''
#endif''')
anchor = '  ID3D12PipelineState* AwaitD3D12PipelineByHandle(void* handle);'
edit(header, anchor, anchor + '''
#if XE_PLATFORM_WINRT
  void RequestVisiblePipeline(void* handle);
#endif''')
for name in (cache, video):
    edit(name, '#include "xenia/base/logging.h"', '''#include "xenia/base/logging.h"
#if XE_PLATFORM_WINRT
#include "xenia-canary-uwp/frame_pacing.h"
#endif''')
edit(cache, '    while (creation_threads_.size() < creation_thread_needed_count) {',
     '''#if XE_PLATFORM_WINRT
    creation_thread_needed_count = beatles::StorageWorkerCount(
        blocking, creation_thread_original_count, creation_thread_needed_count);
    XELOGI("Graphics cache workers={} blocking={}", creation_thread_needed_count, blocking);
#endif
    while (creation_threads_.size() < creation_thread_needed_count) {''')
edit(cache, '''      assert_not_null(creation_thread);
      creation_thread->set_name("D3D12 Pipelines");
      creation_threads_.push_back(std::move(creation_thread));
    }
  }
  return true;''', '''      assert_not_null(creation_thread);
      creation_thread->set_name("D3D12 Pipelines");
#if XE_PLATFORM_WINRT
      creation_thread->set_priority(xe::threading::ThreadPriority::kBelowNormal);
#endif
      creation_threads_.push_back(std::move(creation_thread));
    }
  }
  return true;''')
anchor = 'ID3D12PipelineState* PipelineCache::AwaitD3D12PipelineByHandle(void* handle) {'
edit(cache, anchor, '''#if XE_PLATFORM_WINRT
void PipelineCache::RequestVisiblePipeline(void* handle) {
  // Never wait for a compile or for the queue lock on a missing draw. If the
  // queue is busy, the next draw can still promote the job.
  std::unique_lock<xe_mutex> lock(creation_request_lock_, std::try_to_lock);
  if (lock.owns_lock() && !creation_queue_.empty()) {
    creation_queue_.Request(static_cast<Pipeline*>(handle));
  }
}
#endif

''' + anchor)
edit(swap, '      if (beatles::trace_frames.load(std::memory_order_relaxed)) ++beatles::skipped_draws;',
     '''      pipeline_cache_->RequestVisiblePipeline(pipeline_handle);
      if (beatles::trace_frames.load(std::memory_order_relaxed)) ++beatles::skipped_draws;''')
anchor = '''ID3D12PipelineState* PipelineCache::CreateD3D12Pipeline(
    const PipelineRuntimeDescription& runtime_description) {'''
edit(cache, anchor, anchor + '''
#if XE_PLATFORM_WINRT
  beatles::PipelineSample pipeline_sample;
#endif''')
anchor = '''  // All of these parameters are REQUIRED.
  assert(buffer_ptr);
  assert(fetch_ptr);'''
edit(video, anchor, '''#if XE_PLATFORM_WINRT
  beatles::FrameSample guest_swap_sample(beatles::guest_swap_stage);
#endif
''' + anchor)
