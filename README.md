# Beatles Rock Band Launcher for Xbox Series X

![The Beatles: Rock Band promotional artwork](artwork/banner.png)

A community launcher for playing your own Xbox 360 copy of **The Beatles: Rock Band** in Xbox Developer Mode, powered by a customized [Xenia UWP](https://github.com/danprice142/xenia-canary-uwp) build.

**Open the tile. The game starts.** Normal startup goes directly to your configured game copy. A recovery screen is available when files need attention. The Xbox Riffmaster is mapped automatically, including whammy and tilt.

**Experimental source candidate 0.6.0.18.** The [Series X audit and verification guide](docs/SERIES-X-AUDIT.md) covers direct launch, the Xbox PDP Riffmaster and long-session audio timing. Earlier console runs reached the intro automatically, recovered Story progress and confirmed one guitar. Some launches lost sound, and version 16 accumulated roughly 82 ms of queue delay during a Story session.

The current source fixes deadline rounding, adjusts for small clock differences and skips the library scan on a remembered launch. Five simulated eight-hour sessions passed. Windows packaging, console listening, cold startup and separate-account checks are still pending for this version. The public preview remains on hold. Developer Mode is required.

No game executables/data, music, charts, DLC, console keys, or firmware are included. Supply your own game dump obtained and used as permitted where you live. This project does not download games. The supplied promotional images in `artwork/` are separate from the code license; see [artwork notices](artwork/README.md).

## Start here

1. Enable Xbox Developer Mode and open Xbox Device Portal from a browser on your Mac or PC.
2. For a one-time default, enable **Device Portal → Settings → Preference → Treat UWP apps as games by default**, leave it on, and restart if prompted. An existing App assignment may need one final correction in Dev Home → launcher → **View** → **Details** → **App type: Game**. App mode does not provide the memory and input access this game needs.
3. Once a release is available, download its **x64 install bundle** from this project's **Releases**. Install its APPX through Device Portal with the included Microsoft x64 VCLibs dependency if needed. The separate, larger **corresponding-source.tar.gz** is optional code for inspecting or rebuilding; players do not need it.
4. Copy the complete extracted game folder to `D:/DevelopmentFiles/Games/xbox360/Beatles-Rock-Band`, keeping `default.xex` and the other files together. Alternatively, choose your game folder in the launcher's setup screen.
5. Connect the Xbox Riffmaster's USB receiver, turn on the guitar, and open **The Beatles: Rock Band**. With one signed-in owner and a verified copy, startup should go straight to the game. Xbox may ask you to select an account when ownership is unclear. If recovery is shown, select the correct game copy and **Play** with green/A. See [validation](docs/VALIDATION.md) for the remaining checks.
6. Use the game's calibration settings once for your TV and sound system. Controller mapping does not measure audio/video delay for you.

See the [step-by-step installation guide](docs/INSTALL.md), [instrument compatibility](docs/COMPATIBILITY.md), and [troubleshooting](docs/TROUBLESHOOTING.md).

## What this changes

- Direct launch with a remembered game location and title-ID validation.
- A recovery screen for missing files or multiple copies.
- Xbox Riffmaster fret/strum/Menu/View input plus native whammy and tilt readings.
- Stable player assignment and 150% default positive tilt gain, adjustable in local settings.
- An audio callback lifetime fix for a reproduced deadlock.
- Fractional guest-clock ticks are retained between reads to prevent polling-dependent time loss.
- A guitar-specific input-release fix: a resting whammy bar no longer needs to look like a centered thumbstick after a host dialog closes.
- Offline play and two shader-compiler workers by default. Existing local settings are preserved on update.

This build supports **one Xbox Riffmaster**. Independent second-guitar routing and microphone capture are not implemented yet. Drums, online play and DLC have not been verified. Console account association selects local saves. Xbox Live sign-in and cloud saves are unavailable. The launcher does not make legacy Xbox 360 USB instruments compatible with Series X.

## Build and source

All launcher/adapter changes and regression tests are in `xenia-patches/`. The build pins Xenia UWP to commit `2e03062001c27c1f20010bb397783c8d66c58041` and fetches the public Microsoft GameInput header at a pinned revision. GameInput itself is loaded from the Xbox operating system; its redistributable DLL is not bundled.

On Windows with Visual Studio 2022 C++ tools, Windows SDK, Git, CMake and Python:

```powershell
./xenia-patches/build-full.ps1
```

Or use **Actions → Build Xbox launcher → Run workflow** in your fork. Mac users can install a finished release through a browser; compiling the UWP package requires Windows, which GitHub Actions provides.

The build runs the instrument mapping, player-slot, tilt, audio-race, input-release, and game-file selection regressions before compiling the full emulator. A green build is not a substitute for console gameplay verification. See [validation](docs/VALIDATION.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Credits

Built on the work of the [Xenia project](https://github.com/xenia-project/xenia), [Xenia Canary](https://github.com/xenia-canary/xenia-canary), and [DanP142's Xbox UWP port](https://github.com/danprice142/xenia-canary-uwp). Instrument research includes [RB4InstrumentMapper](https://github.com/TheNathannator/RB4InstrumentMapper) and [riffmaster-rgh360](https://github.com/Durg5/riffmaster-rgh360).

This project is not affiliated with or endorsed by Microsoft, Xbox, Harmonix, EA, PDP, or the Beatles rights holders. Product names identify the software and hardware involved; no endorsement is implied.
