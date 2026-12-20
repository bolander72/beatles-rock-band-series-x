"""Build and verify the Ubuntu 24.04 amd64 desktop kit from pinned Xbox inputs."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from package_network import APP, RUNTIME, EXPECTED, NAME, SRC, TOOLS, digest


def build(incoming, out, exe):
    version = json.loads((SRC / 'tauri.conf.json').read_text())['version']
    out.mkdir(parents=True, exist_ok=True)
    target = out / f'beatles-setup_{version}_amd64.deb'
    if target.exists():
        raise ValueError('Choose a new output directory.')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'package'

        def copy(source, dest, mode=0o644):
            file = root / dest
            file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, file)
            file.chmod(mode)

        # Tauri resolves Linux resources relative to bin, using productName.
        payload = Path('usr/lib') / NAME / 'payload'
        docs = Path('usr/share/doc/beatles-setup')
        copy(exe, 'usr/bin/beatles-setup', 0o755)
        for name in (APP, RUNTIME, 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'BUILD.txt'):
            dest = payload if name in (APP, RUNTIME) else docs
            copy(incoming / name, dest / name)
            if digest(root / dest / name) != EXPECTED[name]:
                raise ValueError(f'Unexpected launcher input {name}')
        copy(TOOLS.parent / 'LICENSE', docs / 'copyright')
        copy(TOOLS.parent / 'artwork/README.md', docs / 'Artwork.md')
        copy(SRC / 'README.md', docs / 'Setup.md')
        copy(SRC / 'icons/icon.png', 'usr/share/icons/hicolor/512x512/apps/beatles-setup.png')
        desktop = root / 'usr/share/applications/beatles-setup.desktop'
        desktop.parent.mkdir(parents=True)
        desktop.write_text("""[Desktop Entry]
Type=Application
Name=Beatles Setup
Comment=Install the community launcher and your own game on Xbox Series X
Exec=beatles-setup
Icon=beatles-setup
Terminal=false
Categories=Game;
""")
        subprocess.run(['desktop-file-validate', desktop], check=True)
        (root / 'DEBIAN').mkdir()
        (root / 'DEBIAN/control').write_text(f"""Package: beatles-setup
Version: {version}
Section: games
Priority: optional
Architecture: amd64
Maintainer: Beatles Setup contributors <bolander72@users.noreply.github.com>
Homepage: https://beatles.boland.co/
Depends: libwebkit2gtk-4.1-0, libgtk-3-0t64, libayatana-appindicator3-1, librsvg2-2, libssl3t64, xdg-desktop-portal, libc6 (>= 2.39)
Description: Local setup wizard for the unofficial Xbox Series X launcher
 Includes the launcher and runtime. Requires your own Xbox 360 game files.
""")
        deb = Path(tmp) / target.name
        subprocess.run(['dpkg-deb', '--root-owner-group', '-Zxz', '-z2', '--build', root, deb], check=True)
        check = Path(tmp) / 'verify'
        subprocess.run(['dpkg-deb', '--extract', deb, check], check=True)
        subprocess.run([check / 'usr/bin/beatles-setup', '--verify-kit'], check=True, timeout=15)
        shutil.copyfile(deb, target)
    print(digest(target), target.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('incoming', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('exe', type=Path)
    args = parser.parse_args()
    build(args.incoming, args.output, args.exe)
