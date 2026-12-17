// BSD-3-Clause. One controller per XAudio2 voice, used by SubmitFrame only.
#pragma once
#include <algorithm>
#include <cstdint>

namespace beatles {
class AudioDrift {
 public:
  float Adjust(float scalar, uint32_t rate, uint32_t samples, uint32_t queued) {
    // Never interfere with intentional slow motion or other audio formats.
    if (scalar != 1.0f || rate != 48000 || samples != 256) {
      Reset();
      return scalar;
    }
    // One instantaneous count includes a partly played buffer and oscillates
    // with the host mixer's processing cycle. Average 2 s of accepted frames.
    total_ += queued;
    if (++count_ == 375) {
      const float mean = static_cast<float>(total_) / 375.0f;
      // Aim just above two buffers before submit. The extra margin covers
      // a 10 ms mixer quantum. Stay at unity inside the target band.
      const float error = mean - std::clamp(mean, 2.1f, 2.4f);
      ppm_ = std::clamp(error * 500.0f, -750.0f, 750.0f);
      total_ = count_ = 0;
    }
    return 1.0f + ppm_ * 0.000001f;
  }
  void Reset() { total_ = count_ = 0; ppm_ = 0; }
  float ppm() const { return ppm_; }

 private:
  uint32_t total_ = 0, count_ = 0;
  float ppm_ = 0;
};
}  // namespace beatles
