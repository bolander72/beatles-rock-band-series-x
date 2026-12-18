# Install The Beatles Rock Band on Xbox Series X

This is an unofficial local preview of the 0.6.0.22 launcher installer. It requires Xbox Developer Mode and your own game files. The launcher and the setup program still need end-to-end testing on a physical Xbox. The computer apps are not publisher-signed or notarized. Your OS may block this preview. Keep security protections enabled and use the manual setup if needed.

1. Put your computer and console on the same trusted home network. Back up existing saves. Check available developer storage. Do not resize developer storage with data you need to keep.
2. In Xbox Dev Home, enable **Remote access → Device Portal** and fully quit the game. Leave Dev Home open.
3. Unzip the Mac or Windows kit and open **Install Beatles Rock Band**. It opens your browser. Keep it open until the transfer finishes.
4. Enter the private IPv4 address shown on Xbox, using the standard HTTPS port 11443. Verify the address matches your console. If authentication is enabled, use only your Device Portal login. Check the displayed certificate fingerprint against the console's portal certificate on shared networks.
5. Choose your Xbox 360 ISO or extracted folder. For an update with the game already in the standard location, check the existing game option. Click **Install on Xbox**.
6. After verification, check **View → Details → App type → Game** once on the tile. Connect your Xbox Riffmaster receiver and open the tile.

## What setup does

The installer listens only on this computer and authenticates its setup tab with a random per-launch key. It contacts only the selected private IP over HTTPS and pins the certificate for the transfer. It never saves portal credentials to a settings file. Click Finish to close it. The local process exits after 15 minutes without requests.

The installer streams selected files directly into DevelopmentFiles/Games/xbox360/Beatles-Rock-Band. Pick only the game folder. It checks the title ID and required data, skips files matching by name and size, and checks uploaded lengths. This does not prove every byte is identical or that the disc dump is complete. After a connection loss, reopen setup and select the same source. If a partial file has a different size, the installer stops. Back up the game folder and inspect it in Device Portal before retrying. Setup does not delete files, uninstall apps, change console-wide preferences or launch the game. The existing game option checks only the executable and the expected data layout.

If you need help, see the [manual installation guide](https://github.com/bolander72/beatles-rock-band-series-x/blob/main/docs/INSTALL.md). The third-party [portal filesystem reference](https://marcelofrau.github.io/xb-homebrew-vault/portal-filesystem-api) and [Microsoft deployment documentation](https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/device-portal-api-core) describe the network requests.

## Rebuild

On macOS with Go 1.26 or newer, Python 3 and Xcode command-line tools, run `python3 tools/package_network.py /path/to/verified-0.6.0.22-artifact /path/to/new-folder` from the source root. To test without a console or launcher binaries, run `go test ./...` inside tools/installer. Only synthetic examples are used.
