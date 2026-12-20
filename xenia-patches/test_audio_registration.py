"""Exercise the real guest registration export with a competing first callback."""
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
source = (args.source / 'src/xenia/kernel/xboxkrnl/xboxkrnl_audio.cc').read_text()
start = source.index('dword_result_t XAudioRegisterRenderDriverClient_entry(')
export = source[start:source.index('DECLARE_XBOXKRNL_EXPORT1(', start)]
prefix = r'''
#include <cassert>
#include <cstdint>
#include <mutex>
#include <thread>
using dword_result_t = uint32_t;
using lpdword_t = uint32_t*;
constexpr uint32_t X_E_INVALIDARG = 1, X_ERROR_SUCCESS = 0;
bool XFAILED(uint32_t value) { return value != 0; }
#define assert_true assert
std::recursive_mutex region;
namespace xe { struct global_critical_region {
  static auto AcquireDirect() { return std::unique_lock<std::recursive_mutex>(region); }
}; }
uint32_t driver = 0;
bool blocked = false, fail = false;
struct Kernel {
  Kernel* emulator() { return this; }
  Kernel* audio_system() { return this; }
  uint32_t RegisterClient(uint32_t callback, uint32_t arg, size_t* index) {
    assert(callback == 10 && arg == 20);
    {
      auto inner = xe::global_critical_region::AcquireDirect();
      if (fail) return 99;
      *index = 3;
    }
    // Force the worker to attempt its scan after RegisterClient releases its
    // own lock, before the caller has executed its first instruction back.
    std::thread worker([] {
      std::unique_lock<std::recursive_mutex> scan(region, std::try_to_lock);
      blocked = !scan;
      if (scan) assert(driver == 0);
    });
    worker.join();
    return 0;
  }
} kernel;
Kernel* kernel_state() { return &kernel; }
'''
main = r'''
int main() {
  uint32_t callback[] = {10, 20};
  fail = true;
  assert(XAudioRegisterRenderDriverClient_entry(callback, &driver) == 99 && !driver);
  fail = false;
  assert(XAudioRegisterRenderDriverClient_entry(callback, &driver) == 0);
  assert(driver == 0x41550003);
  assert(blocked == EXPECT_BLOCKED);
  std::thread worker([] {
    auto scan = xe::global_critical_region::AcquireDirect();
    assert(driver == 0x41550003);
  });
  worker.join();
}
'''
guard = '  auto publication = xe::global_critical_region::AcquireDirect();'
assert export.count(guard) == 1
for name, body, blocked in [('unguarded', export.replace(guard, ''), 'false'),
                            ('guarded', export, 'true')]:
    path = args.work / (name + '.cc')
    path.write_text(prefix + body + main.replace('EXPECT_BLOCKED', blocked))
    exe = path.with_suffix('.exe' if sys.platform == 'win32' else '')
    flags = (['/nologo', '/std:c++17', '/EHsc', str(path), '/Fe:' + str(exe),
              '/Fo:' + str(path.with_suffix('.obj'))] if sys.platform == 'win32'
             else ['-std=c++17', '-pthread', str(path), '-o', str(exe)])
    subprocess.run([args.compiler, *flags], check=True)
    subprocess.run([str(exe.resolve())], check=True, timeout=10)
print('PASS: reproduced early callback before publication, verified guard and failure return')
