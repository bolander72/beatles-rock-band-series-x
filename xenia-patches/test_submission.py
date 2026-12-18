"""Run the prepared D3D12 primary submission path with a fake pipeline cache."""
import argparse
from pathlib import Path
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True)
parser.add_argument('--work', type=Path, required=True)
parser.add_argument('--compiler', default='clang++')
args = parser.parse_args()
args.work.mkdir(parents=True, exist_ok=True)
gpu = args.source / 'src/xenia/gpu/d3d12'
source = (gpu / 'd3d12_command_processor.cc').read_text()
header = (gpu / 'd3d12_command_processor.h').read_text()
cache = (gpu / 'pipeline_cache.cc').read_text()


def section(text, start, end):
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


def method(signature):
    return section(source, signature, '\n}') + '\n}\n'


members = section(header, '  bool submission_open_ = false;', '#endif') + '#endif\n'
begin = section(source, '    submission_open_ = true;', '    // Start a new deferred')
bind = section(source, '  if (current_guest_pipeline_ != pipeline_handle) {',
               '    current_guest_pipeline_ = pipeline_handle;')
primary = method('void D3D12CommandProcessor::OnPrimaryBufferEnd()')
can_end = method('bool D3D12CommandProcessor::CanEndSubmissionImmediately() const')
# Async callers must re-fetch the signature after the acquire load.
assert source.index('if (pipeline_cache_->GetD3D12PipelineByHandle(pipeline_handle) == nullptr)') < (
    source.index('root_signature = pipeline_cache_->GetRootSignatureByHandle(pipeline_handle);')
) < source.index(bind)
assert cache.count('use_async ? nullptr : ') == 2

program = r'''
#include <cassert>
namespace cvars { bool d3d12_submit_on_primary_buffer_end = true; }
struct Pipeline { bool ready; };
struct Cache {
  int pending = 0;
  int checks = 0;
  bool IsCreatingPipelines() { ++checks; return pending > 0; }
  void* GetD3D12PipelineByHandle(Pipeline* p) { return p->ready ? p : nullptr; }
};
struct List {
  void SetPipelineStateHandle(void* p) { assert(p); }
};
struct D3D12CommandProcessor {
  Cache cache;
  Cache* pipeline_cache_ = &cache;
  Pipeline* current_guest_pipeline_ = nullptr;
  List deferred_command_list_;
  int submitted = 0, pumped = 0, retired = 0;
  void PumpQueryResolves() { ++pumped; }
  void PumpPendingRetire() { ++retired; }
  bool EndSubmission(bool swap) {
    assert(submission_open_ && !swap);
    ++submitted;
    submission_open_ = false;
    return true;
  }
  bool CanEndSubmissionImmediately() const;
  void OnPrimaryBufferEnd();
''' + members + '''
  void Begin() {
    assert(!submission_open_);
    current_guest_pipeline_ = nullptr;
''' + begin + '''
  }
  void Bind(Pipeline* pipeline_handle) {
''' + bind + '''
      current_guest_pipeline_ = pipeline_handle;
    }
  }
};
''' + primary + can_end + r'''
int main() {
  Pipeline ready{true}, pending{false};
  D3D12CommandProcessor cp;
  cp.cache.pending = 509;
  cp.OnPrimaryBufferEnd();
  assert(!cp.submitted && cp.pumped == 1 && cp.retired == 1);
  cp.Begin();
  cp.Bind(&ready);
  cvars::d3d12_submit_on_primary_buffer_end = false;
  cp.OnPrimaryBufferEnd();
  assert(!cp.submitted && !cp.cache.checks);
  cvars::d3d12_submit_on_primary_buffer_end = true;
  cp.OnPrimaryBufferEnd();
  assert(cp.submitted == XE_PLATFORM_WINRT);
  assert(cp.cache.checks == 1 - XE_PLATFORM_WINRT);
  if (cp.submission_open_) cp.EndSubmission(false);
  cp.Begin();
  cp.Bind(&pending);
  cp.Bind(&ready);
  cp.OnPrimaryBufferEnd();
  assert(cp.submitted == 1 && cp.submission_open_);
  assert(!cp.CanEndSubmissionImmediately());
  pending.ready = true;
  cp.cache.pending = 0;
  cp.OnPrimaryBufferEnd();
  assert(cp.submitted == 2);
  cp.cache.pending = 509;
  cp.Begin();
  cp.Bind(&ready);
  // Strict queries retain the upstream global guard.
  assert(!cp.CanEndSubmissionImmediately());
  cp.OnPrimaryBufferEnd();
  assert(cp.submitted == 2 + XE_PLATFORM_WINRT);
  assert(cp.pumped == 6 && cp.retired == 6);
  if (cp.submission_open_) cp.EndSubmission(false);
  cp.Begin();
  cp.cache.pending = 0;
  cp.OnPrimaryBufferEnd();
  assert(cp.submitted == 4);
}
'''
for mode in (0, 1):
    path = args.work / f'primary_{mode}.cc'
    path.write_text(f'#define XE_PLATFORM_WINRT {mode}\n' + program)
    exe = path.with_suffix('.exe' if sys.platform == 'win32' else '')
    flags = (['/nologo', '/std:c++17', '/EHsc', str(path), '/Fe:' + str(exe),
              '/Fo:' + str(path.with_suffix('.obj'))] if sys.platform == 'win32'
             else ['-std=c++17', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                   str(path), '-o', str(exe)])
    subprocess.run([args.compiler, *flags], check=True)
    subprocess.run([str(exe.resolve())], check=True, timeout=10)
print('PASS: reproduced global deferral, released ready batches and preserved pending binds')
