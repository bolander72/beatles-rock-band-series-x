// BSD-3-Clause. Shared by the native adapter and the host mapping regression.
#pragma once
#include "riffmaster_full_mapping.h"
#include "riffmaster_sensitivity.h"

namespace xe::hid::riffmaster {
struct GuitarSample {
  FullState state{};
  uint64_t sampled_us = 0, sensor_us = 0;
  bool sampled = false, connected = false, have_sensor = false;

  bool Due(uint64_t now) const {
    return !sampled || now - sampled_us >= (connected ? 2000u : 16000u);
  }

  void Update(uint64_t now, bool standard, uint16_t buttons,
              const FullState* raw, unsigned gain) {
    sampled_us = now;
    sampled = true;
    connected = standard || raw;
    if (!connected) {
      state = {};
      have_sensor = false;
      return;
    }
    // A transient raw-report gap can hold axes briefly, never a pressed fret
    // or strum. A complete disconnect must clear even the analog values.
    if (raw) {
      state = *raw;
      state.tilt = ApplyTiltGain(raw->tilt, gain);
      sensor_us = now;
      have_sensor = true;
    } else if (!have_sensor || now - sensor_us > 250000) {
      state = {};
      have_sensor = false;
    }
    state.buttons = static_cast<uint16_t>((standard ? buttons : 0) |
                                          (raw ? raw->buttons : 0));
  }
};
}  // namespace xe::hid::riffmaster
