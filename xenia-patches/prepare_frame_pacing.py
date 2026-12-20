"""Pace the Series X guest at 60 Hz and separate interrupt, swap and present timing."""
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
shutil.copy2(Path(__file__).with_name('frame_pacing.h'),
             root / 'xenia-canary-uwp/frame_pacing.h')


def edit(name, old, new):
    path = root / 'src/xenia' / name
    source = path.read_text()
    if source.count(old) != 1:
        raise RuntimeError(f'{name}: expected one match for {old[:100]}')
    path.write_text(source.replace(old, new))


gpu = 'gpu/graphics_system.cc'
swap = 'gpu/d3d12/d3d12_command_processor.cc'
present = 'ui/d3d12/d3d12_presenter.cc'
for name in [gpu, swap, present]:
    extra = ('#include <immintrin.h>\n#include "xenia-canary-uwp/audio_diagnostics.h"\n'
             if name == gpu else '')
    edit(name, '#include "xenia/base/logging.h"', '''#include "xenia/base/logging.h"
#if XE_PLATFORM_WINRT
#include "xenia-canary-uwp/frame_pacing.h"
''' + extra + '#endif')
edit('apu/audio_system.cc', '  diagnostic_pump_enabled_ = diagnostic.enabled;',
     '''  diagnostic_pump_enabled_ = diagnostic.enabled;
  beatles::trace_frames.store(diagnostic.enabled, std::memory_order_relaxed);''')

edit(gpu, '  // Frame limiter thread.', '''  // Frame limiter thread.
#if XE_PLATFORM_WINRT
  const bool pace_60hz = cvars::vsync &&
      (cvars::framerate_limit == 0 || cvars::framerate_limit == 60) &&
      !beatles::ReadAudioDiagnosticConfig().legacy_video;
#else
  constexpr bool pace_60hz = false;
#endif''')
edit(gpu, '''          [this]() {
            uint64_t normalized_framerate_limit =''',
     '''          [this, pace_60hz]() {
#if XE_PLATFORM_WINRT
            beatles::FrameClock frame_clock;
#endif
            uint64_t normalized_framerate_limit =''')
edit(gpu, '''              if (!kernel_state_->is_title_open()) {
                xe::threading::Sleep''',
     '''              if (!kernel_state_->is_title_open()) {
#if XE_PLATFORM_WINRT
                frame_clock.Reset();
#endif
                xe::threading::Sleep''')
edit(gpu, '''              register_file()->values[XE_GPU_REG_D1MODE_V_COUNTER] +=
                  GetResolution().second;''', '''#if XE_PLATFORM_WINRT
              if (pace_60hz && cvars::vsync && Clock::guest_time_scalar() == 1.0) {
                // Poll only the monotonic clock in the fine wait. No shared
                // guest clock lock, resolution lookup or register writes here.
                while (frame_limiter_worker_running_) {
                  const int64_t left = frame_clock.Poll(beatles::FrameNowNs());
                  if (!left) break;
                  if (left > beatles::FrameClock::kSpinNs) {
                    threading::NanoSleep(left - beatles::FrameClock::kSpinNs);
                  } else {
                    _mm_pause();
                  }
                }
                if (!frame_limiter_worker_running_) break;
                if (!kernel_state_->is_title_open()) continue;
                register_file()->values[XE_GPU_REG_D1MODE_V_COUNTER] +=
                    GetResolution().second;
                last_frame_time = Clock::QueryGuestTickCount();
                MarkVblank();
                continue;
              }
              frame_clock.Reset();
#endif
              register_file()->values[XE_GPU_REG_D1MODE_V_COUNTER] +=
                  GetResolution().second;''')
edit(gpu, '''  frame_limiter_worker_thread_->thread()->set_priority(
      threading::ThreadPriority::kLowest);''', '''  frame_limiter_worker_thread_->thread()->set_priority(
      pace_60hz ? threading::ThreadPriority::kNormal
                : threading::ThreadPriority::kLowest);''')
edit(gpu, 'void GraphicsSystem::MarkVblank() {', '''void GraphicsSystem::MarkVblank() {
#if XE_PLATFORM_WINRT
  beatles::FrameSample frame_sample(beatles::vblank_stage);
#endif''')
edit(swap, '''                                      uint32_t frontbuffer_height) {
  SCOPE_profile_cpu_f("gpu");''', '''                                      uint32_t frontbuffer_height) {
#if XE_PLATFORM_WINRT
  beatles::FrameSample frame_sample(beatles::swap_stage);
#endif
  SCOPE_profile_cpu_f("gpu");''')
edit(swap, '    if (pipeline_cache_->GetD3D12PipelineByHandle(pipeline_handle) == nullptr) {',
     '''    if (pipeline_cache_->GetD3D12PipelineByHandle(pipeline_handle) == nullptr) {
#if XE_PLATFORM_WINRT
      if (beatles::trace_frames.load(std::memory_order_relaxed)) ++beatles::skipped_draws;
#endif''')
edit(present, '  HRESULT present_result = paint_context_.swap_chain->Present(',
     '''#if XE_PLATFORM_WINRT
  beatles::FrameSample frame_sample(beatles::present_stage);
#endif
  HRESULT present_result = paint_context_.swap_chain->Present(''')
edit(present, '  // Even if presentation has failed, work might have been enqueued anyway',
     '''#if XE_PLATFORM_WINRT
  frame_sample.Finish();
#endif
  // Even if presentation has failed, work might have been enqueued anyway''')
