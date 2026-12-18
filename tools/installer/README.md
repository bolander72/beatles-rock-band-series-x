# Beatles Setup

The Tauri 2 app installs the **0.6.0.22 preview** of the Xbox Series X launcher. Rust handles file selection, ISO reading and HTTPS transfers. The interface runs in the system webview. Setup starts no web server and opens no browser tab.

## Install

1. Enable Developer Mode and open **Dev Home → Remote access → Device Portal**. Fully quit the game. Use a trusted home network, check free developer storage and back up existing saves.
2. On Ubuntu 24.04 x64, open the downloaded .deb in App Center, install it and launch **Beatles Setup** from Applications. On Mac and Windows, unzip the kit. On Mac, open **Start Here.html** for first-launch help, then move **Beatles Setup** to Applications and open it. On Windows, keep the payload folder next to the executable and open **Beatles Setup**. Windows needs the WebView2 runtime. The preview has no publisher signature or notarization.
3. Allow local network access if prompted. Setup selects a single available Xbox automatically. If several appear, choose yours. Check the address against Dev Home and use **View certificate** to confirm the fingerprint before sending files or entering your **Portal login**. Use only the credentials you set in Dev Home.
4. Select your own Xbox 360 ISO or the folder containing default.xex and gen. For launcher updates the existing game option checks DevelopmentFiles/Games/xbox360/Beatles-Rock-Band. Click **Install on Xbox** and keep the computer awake.
5. Once registration is confirmed, check **View → Details → App type → Game** on the tile. Connect your Xbox Riffmaster receiver and open the game.

Only the chosen folder or image is read for game data. Choose a folder dedicated to the game. Setup checks the title ID and required files, then skips existing files matching by name and size. It checks uploaded lengths, which cannot prove byte-for-byte integrity. It sends the executable last. Stop requests take effect between files. To resume, select the same source again. If a partial Xbox file differs in size, back up the existing folder and inspect it in Device Portal. Setup will not replace it or remove saves.

## First launch on Mac

The Mac kit uses an ad hoc signature. The packager checks both architectures, the app signature and the Xbox packages after extracting the ZIP. These checks do not verify the publisher.

If macOS reports damage or malware, stop and check the download source. If the only issue is that macOS cannot verify the developer and you trust this copy, use the **Open Privacy & Security** button in **Start Here.html** or go to **System Settings → Privacy & Security**. Under **Security**, look for **Beatles Setup** and choose **Open Anyway** if offered. Confirm on your Mac. A new build can prompt again. See [Apple’s first-open instructions](https://support.apple.com/en-us/102445).

## If no console appears

Keep Dev Home open and make sure the computer and Xbox are on the same home network. Click the refresh icon beside **Your Xbox**. Guest Wi-Fi, VPNs and local network permissions can prevent discovery. You can also type the private IPv4 address from **Dev Home → Remote access** into the address field. Setup uses HTTPS port 11443.

On startup and refresh, Setup looks for [Xbox SmartGlass replies](https://openxbox.org/smartglass-documentation/simple_message/) and [Xbox Device Portal announcements](https://learn.microsoft.com/en-us/windows/advanced-settings/device-portal#dns-sd) on the local network. It makes a read-only HTTPS check without credentials for up to eight distinct local candidates. Discovery does not establish ownership of a device. Use a trusted network. Changing consoles or refreshing clears the login. Installation starts only when you choose **Install on Xbox** or **Update launcher**.

## Development

Use Rust 1.90 or newer and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/) for your platform. Run these inside tools/installer.

```sh
cargo test --locked
cargo run --locked
```

To check discovery on a home network, run `cargo test --locked local_discovery -- --ignored --nocapture`. The output contains counts only. The optional UI test uses Playwright with Chrome. Run `node tests/test_discovery.cjs` from the repository root with Playwright installed.

The test portal uses an ephemeral TLS certificate on loopback. No hardware, credentials or game files are required. The desktop app only accepts private IPv4 addresses. It pins the certificate returned by the initial anonymous handshake for all subsequent requests on that connection. Recheck the fingerprint on each setup. The app does not store portal passwords on disk.

For a complete kit run `python3 tools/package_network.py /path/to/verified-launcher-artifact /path/to/output` from the repository root. Use the x64 artifact from [the pinned Windows build](https://github.com/bolander72/beatles-rock-band-series-x/actions/runs/50218075859) or a retained exact copy. CI artifacts expire. The packager checks the hashes of the launcher, runtime, corresponding source and notices. On macOS install both Rust targets with `rustup target add aarch64-apple-darwin x86_64-apple-darwin`. For Windows use a native build or supply `--windows-exe` from the matching desktop check. Its standalone CI executable requires the payload before use. Keep both source archives available with any future distribution.

For Ubuntu 24.04 amd64, install the Tauri prerequisites and desktop-file-utils, then build with `cargo build --locked --release`. From the repository root run `python3 tools/package_linux.py /path/to/verified-launcher-artifact /path/to/output tools/installer/target/release/beatles-setup`. The packager checks the extracted kit with `--verify-kit` without contacting a console. Include the two source archives from the desktop packaging step with any distribution.

Hardware verification remains pending. See [manual installation](../../docs/INSTALL.md), [artwork terms](../../artwork/README.md), [Microsoft deployment documentation](https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/device-portal-api-core) and the [Device Portal filesystem reference](https://marcelofrau.github.io/xb-homebrew-vault/portal-filesystem-api).
