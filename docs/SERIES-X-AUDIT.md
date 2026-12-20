# Series X launcher audit · 0.6.0.18

This report records the 0.6.0.18 audit. See the [current status](../README.md#current-status) for the latest preview.

**Hold for hardware testing.** The code eliminates the known scheduling error in host tests. The strongest remaining risks are silent starts, long callbacks during the opening movie, and real console audio timing. This is a source candidate for Developer Mode.

The audit used local launcher commit `5970e1d`, the pinned Xenia source at `2e030620`, ImGui at `4806a192`, the sibling Riffmaster diagnostics and saved Xbox traces. The local version 17 APPX matched its SHA-256, 1,877 block hashes and 222 runtime imports. The prior rollout record says installation was pending. No console state was changed during this audit.

## Why a good calibration stopped working

A version 16 Story session produced 1,398 observations. After a 30-second warmup, the first and last minutes averaged **9.78 and 91.73 ms** of queued audio. Across 1,375.57 seconds the guest clock advanced within 0.021 ms of the host interval, within timestamp precision. The fitted queue trend was **224.8 ms per hour**. Queue depth is an estimate of buffering, not measured speaker delay.

A 48 kHz stream needs a 256-sample buffer every 5,333⅓ microseconds. Truncating every interval to 5,333 produces roughly 225 extra milliseconds of audio per hour until the queue fills. A fixed calibration cannot compensate for that slope.

Version 17 carried the fractional interval. Version 18 counts thirds of a microsecond so each group of three frames at normal speed takes exactly 16,000 microseconds. It advances the deadline after a successful wait. Previously, 100 simulated wakeups consumed 100 extra deadlines before one callback. A sub-frame delay no longer shifts every later deadline. After a full frame of lateness the schedule rebases to avoid a burst of callbacks.

The new `audio_drift.h` also corrects a small residual mismatch between the output device and producer. Each voice averages its pre-submit queue over 375 accepted buffers. At normal speed with 48 kHz and 256 samples, a mean between 2.1 and 2.4 buffers leaves playback unchanged. Outside that band XAudio2 adjusts playback rate by up to 0.075% in either direction. This can slightly change pitch and introduce a few milliseconds of fixed buffering. It leaves game speed, calibration, saves and queue capacity alone. A stalled producer or sustained mismatch beyond that limit needs separate investigation.

### Long-session regression

The host test executes the generated scheduler arithmetic and the production rate controller. Each case runs 5.4 million frames, with a modeled 10 ms mixer, one initial buffer, a 5 ms first mix and a 750 microsecond late call every 1,000 frames. Change compares mean pre-submit queue delay at minutes 10–11 and the final minute.

| Mixer difference | Eight-hour queue change | Peak buffers before submit | Modeled underruns |
| ---: | ---: | ---: | ---: |
| −250 ppm | +0.0081 ms | 4 | 0 |
| −62.5 ppm | 0 ms | 3 | 0 |
| 0 ppm | 0 ms | 3 | 0 |
| +62.5 ppm | −0.0161 ms | 3 | 0 |
| +250 ppm | −0.0161 ms | 3 | 0 |

All producer deadlines ended exactly at 28,800,000,000 microseconds. An earlier lower target caused underruns with a fast mixer despite a flat average. The final tests require both stable delay and continuous playback. The model excludes console scheduling, decoder lockups, real XAudio2 resampling, display lag and speaker latency.

## Findings by subsystem

| Area | Evidence and change | Remaining check |
| --- | --- | --- |
| Tile and accounts | Earlier versions already auto-booted. A remembered target now skips library scanning and redundant path persistence. A legacy skip-frontend preference no longer forces a file picker during automatic launch. The title and account gates remain. | Cold launch from Dev Home with one signed-in owner. Check separate accounts and cancellation. Ambiguous ownership may require the Xbox picker. |
| Recovery | The launcher scans on first discovery and when recovery opens. A missing saved copy cannot silently select another. Host UI tests covered 1080p and 4K, green/A, yellow/Y, missing files and App mode. | Disconnect and reconnect an external drive. Confirm one selection is remembered. |
| Guitar | The adapter formerly required GameInput even for standard buttons. Windows.Gaming.Input can now supply buttons alone. Raw reads prefer the identified receiver. The adapter shares a single state with slot assignment, uses a 2 ms active cache, limits disconnected scans and reduces the driver's 1,100 ms failed-read holdoff to 100 ms. | One Xbox PDP Riffmaster only. Time physical strums, chords, Menu/View, solo frets, tilt and whammy with another pad joining. A 2 ms cache is not a latency measurement. |
| Input evidence | Offline replay passed for 1,144 matching Windows button readings and 153 Xbox sensor reports. Synthetic tests cover all mapped labels, 1,024 slot transitions, sensor loss, reconnect and held buttons across menus. | Check fast alternation for missed or doubled strums. Polling cannot preserve an edge entirely between samples. Legacy guitars that never enumerate remain unsupported. |
| Silence and stutter | Earlier silent sessions stopped progressing inside the callback path. Version 16 observed slow callbacks during opening logos. The clock changes cannot unblock a hung callback. Keep the independent observer and matching symbols. | If sound fails, retain the failed session and symbolize its watchdog frames before changing decoding or thread priorities. |
| Graphics and startup | Two shader workers and existing caches remain in place. No GPU measurements here justify changing them. | Record time to first intro frame, first playable menu and song start across cold and repeat runs. Compare frame times on the same song. |
| Build and distribution | The Windows build targets 0.6.0.18. The public draft workflow and package hashes deliberately remain pinned to 0.6.0.13. | Build and audit new artifacts before changing any release pins. Never distribute local captures or game data. |

## Verification on Series X

1. In a clean Windows checkout run `./xenia-patches/build-full.ps1` from the repository root, or run **Build Xbox launcher** on this revision. Keep the matching PDBs and map. Verify the candidate before installation.

   ```powershell
   python xenia-patches/verify_full.py xenia-artifacts/Beatles-Rock-Band-Launcher-0.6.0.18-x64.appx --version 0.6.0.18 --runtime xenia-artifacts/Microsoft.VCLibs.x64.14.00.appx --output build/verification.json
   ```

2. Back up LocalState, account bindings and calibration. Update the existing package in place while the game is closed. Keep App type Game. Preserve the previous build and backup. Avoid uninstalling or resizing developer storage to recover.
3. Perform five full quits and physical tile starts. Expect the game directly with one valid copy and signed-in owner, no emulator profile prompt or Play screen. Test Story save/reload and the [account matrix](NATIVE-ACCOUNT-TESTING.md). Confirm sound by listening. Avoid Portal activation during gameplay.
4. With unchanged TV, sound and calibration, enable [local diagnostics](AUDIO-DIAGNOSTICS.md) at 64 buffers. Play at least an hour, repeating a familiar song near the beginning and end. Include a separate pause/resume and guitar reconnect test. Save the log locally before restarting.

   ```sh
   python3 tools/check_drift.py /path/to/session.log
   ```

5. Suggested acceptance criteria for uninterrupted playback are less than one buffer (5.33 ms) of first-to-last minute change and under 5 ms/hour of absolute trend. Investigate log gaps, playback stalls, persistent corrections at the limit, growing peaks or repeated zero-queue readings. A zero count alone cannot prove an audible dropout. Logs stop with the last submission, so verify the duration against the actual play session. Require consistent audible note timing, no pitch artifacts, no freezes and no silent starts. Repeat with diagnostics disabled. Keep release on hold if any check fails.

Local checks passed for source preparation, five Python tests, native mapping, launcher, profile migration, calibration, watchdog, clock, callback lifetime, capacity, submission, XMA and UI regressions. Windows compilation, installation, real input latency, listening and frame-time tests remain open.
