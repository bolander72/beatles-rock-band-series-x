# Beatles Rock Band Launcher for Xbox Series X

![The Beatles: Rock Band promotional artwork](artwork/banner.png)

Play your own Xbox 360 copy of **The Beatles: Rock Band** on Xbox Series X in **Developer Mode**. This community launcher uses a customized [Xenia UWP](https://github.com/danprice142/xenia-canary-uwp) build and maps one Xbox PDP Riffmaster automatically, including whammy and tilt.

Once you've set up the game and your local save profile, open **The Beatles: Rock Band** in Dev Home to go straight into the game. The launcher remembers your game folder and skips the emulator library. If a file is missing or more than one copy is found, a recovery screen lets you choose the right folder.

[Setup website](https://beatles.boland.co/) · [Download the desktop preview](https://github.com/bolander72/beatles-rock-band-series-x/releases/tag/setup-v0.2.1) · [Manual installation](docs/INSTALL.md) · [Instrument compatibility](docs/COMPATIBILITY.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)

## Current status

**Experimental.** There is no public stable release yet. You can [build the launcher](#build-and-source) or check [Releases](https://github.com/bolander72/beatles-rock-band-series-x/releases) for published packages.

The **Beatles Setup 0.2.1** wizard for macOS, Windows and [Ubuntu 24.04 x64](https://github.com/bolander72/beatles-rock-band-series-x/releases/download/setup-v0.2.1/beatles-setup_0.2.1_amd64.deb) installs **launcher 0.6.0.22**. The [packaged Windows build](https://github.com/bolander72/beatles-rock-band-series-x/actions/runs/50218075859) passed its automated tests.

`main` includes the 0.6.0.22 launcher changes for direct startup, guitar input, audio drift and frame pacing. Earlier Series X builds demonstrated direct startup, one Riffmaster and Story save recovery. The latest graphics scheduling changes still need gameplay verification on Series X.

Known issues include intermittent silent or stuttering intros, fretboard freezes and audio timing problems during longer sessions. See the [Series X audit](docs/SERIES-X-AUDIT.md), [audio diagnostics](docs/AUDIO-DIAGNOSTICS.md) and the [validation checklist](docs/VALIDATION.md).

## Game files and ISO

For the Xbox 360 game file or ISO, see [Vimm's Lair – Xbox 360 Vault](https://vimm.net/vault/78877). This is an external listing and availability may change. Use a copy you're authorized to obtain and play. The launcher does not download or include game files, music, charts, DLC, console keys or firmware.

**The launcher needs the complete extracted game folder.** The desktop setup preview reads an ISO directly. For manual installation, extract the ISO first with an Xbox 360 image tool such as [extract-xiso](https://github.com/XboxDev/extract-xiso). If you already have a folder containing `default.xex` and `gen/`, keep it intact. The transfer helper checks for the Xbox 360 title ID `454108B1` and the accompanying game data.

The default location on the Xbox is `D:/DevelopmentFiles/Games/xbox360/Beatles-Rock-Band/`. Keep all files from the extracted game, including these key files.

```text
Beatles-Rock-Band/
├── default.xex
└── gen/
    ├── main_xbox.hdr
    └── *.ark
```

## Install and play

**Desktop setup preview for Mac, Windows and Ubuntu 24.04 x64** · Follow the [Beatles Setup guide](tools/installer/README.md). Enable Device Portal in Dev Home and open the setup app on the same home network. It looks for your Xbox automatically. Confirm your console, choose your ISO or extracted folder and click **Install on Xbox**. If discovery is blocked, enter the address shown under **Remote access**. This preview has not yet been verified on a physical Xbox.

### Manual installation

1. **Open Device Portal.** In Xbox Developer Mode, go to **Dev Home → Remote access**. Enable Device Portal and open the address shown on the Xbox in a browser on a Mac or PC on the same network.
2. **Install the launcher.** In Device Portal, enable **Settings → Preference → Treat UWP apps as games by default**. Under **Home → Add**, install the x64 launcher APPX and include the Microsoft x64 VCLibs dependency if requested. For an existing installation, check **Dev Home → launcher → View → Details → App type → Game**. Back up local saves before updating.
3. **Transfer the game.** Copy the entire extracted folder to the default location above, or use the [browser transfer instructions](#transfer-from-a-mac-or-pc) below.
4. **Connect the guitar.** Plug in the Xbox Riffmaster's USB receiver and turn on the guitar. For the tested single-guitar setup, turn off the regular controller before launching.
5. **Open the tile.** Select your Xbox account if prompted. If the recovery screen appears, select the extracted folder and press green/A on **Play**. Use the game's calibration settings for your TV and sound system.

The launcher uses the console account to select a local save profile. Story progress stays on the console. Xbox Live sign-in and cloud saves are unavailable. See [account selection and save recovery](docs/NATIVE-ACCOUNT-TESTING.md).

### Transfer from a Mac or PC

Run the [transfer helper](tools/prepare_game.py) from the repository root with Python 3. Replace the example paths with your extracted game folder and a new output folder outside it.

```sh
python3 tools/prepare_game.py "/path/to/Beatles-Rock-Band" --output "/path/to/beatles-transfer"
```

In **Device Portal → File explorer → DevelopmentFiles**, upload the generated `beatles-game-part-XX.zip` files in order. Wait for each archive to finish extracting before uploading the next. The archives create the game folder automatically. Keep them private because they contain your game files.

## Instrument support

One Xbox Riffmaster has been tested with all five frets, strum, Menu/View, whammy and tilt. Independent second-guitar routing and microphone capture are unavailable. Drums, online play and DLC remain unverified. The launcher does not add Series X driver support for legacy Xbox 360 USB instruments.

## Help out

[Give your coding agent the contributor guide](https://beatles.boland.co/#contribute) or [read it in this repository](site/protocol.txt). You can also [report an issue](https://github.com/bolander72/beatles-rock-band-series-x/issues). Share the setup version, instrument and steps to reproduce. Keep personal information, game files and logs private.

The landing page is a static site in `site/`. Preview it with `python3 -m http.server 8000 --bind 127.0.0.1 --directory site`. Deploy only that directory. The downloads point at a pinned preview release. Update the three filenames, release notes link, version labels and agent guide together when publishing a new version.

## Build and source

All launcher/adapter changes and regression tests are in `xenia-patches/`. The build pins Xenia UWP to commit `2e03062001c27c1f20010bb397783c8d66c58041` and fetches the public Microsoft GameInput header at a pinned revision. GameInput itself is loaded from the Xbox operating system; its redistributable DLL is not bundled.

On Windows with Visual Studio 2022 C++ tools, Windows SDK, Git, CMake and Python:

```powershell
./xenia-patches/build-full.ps1
```

Alternatively, use **Actions → Build Xbox launcher → Run workflow** in your fork. After a successful run, download and unzip the `beatles-launcher-x64` artifact. GitHub Actions handles the Windows compilation, so you can install from a Mac using Device Portal.

The build runs the instrument mapping, player-slot, tilt, audio-race, input-release, and game-file selection regressions before compiling the full emulator. A green build is not a substitute for console gameplay verification. See [validation](docs/VALIDATION.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Credits

Built on the work of the [Xenia project](https://github.com/xenia-project/xenia), [Xenia Canary](https://github.com/xenia-canary/xenia-canary), and [DanP142's Xbox UWP port](https://github.com/danprice142/xenia-canary-uwp). Instrument research includes [RB4InstrumentMapper](https://github.com/TheNathannator/RB4InstrumentMapper) and [riffmaster-rgh360](https://github.com/Durg5/riffmaster-rgh360).

The original code in this repository is available under the [MIT License](LICENSE). Xenia and other dependencies retain their own licenses. See [third-party notices](THIRD_PARTY_NOTICES.md).

The [promotional artwork](artwork/README.md) is separate from the code license. This project is not affiliated with or endorsed by Microsoft, Xbox, Harmonix, EA, PDP, or the Beatles rights holders. Product names identify the software and hardware involved; no endorsement is implied.
