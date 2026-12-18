"""Package the Tauri setup application with the two verified Xbox packages."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from package_starter import EXPECTED, APP, RUNTIME, SOURCE, VERSION, digest

TOOLS = Path(__file__).resolve().parent
SRC = TOOLS / 'installer'
NAME = 'Beatles Setup'


def run(*args):
    subprocess.run(args, cwd=SRC, check=True,
                   env={**os.environ, 'CARGO_TARGET_DIR': str(SRC / 'target')})


def build_macos(root):
    app = root / (NAME + '.app') / 'Contents'
    exe = app / 'MacOS' / 'beatles-setup'
    exe.parent.mkdir(parents=True)
    resources = app / 'Resources'
    resources.mkdir()
    shutil.copyfile(SRC / 'icons/icon.icns', resources / 'icon.icns')
    binaries = []
    for target in ('aarch64-apple-darwin', 'x86_64-apple-darwin'):
        run('cargo', 'build', '--locked', '--release', '--target', target)
        binaries.append(SRC / 'target' / target / 'release/beatles-setup')
    run('lipo', '-create', *binaries, '-output', exe)
    with (app / 'Info.plist').open('wb') as stream:
        plistlib.dump(dict(CFBundleExecutable=exe.name, CFBundleName=NAME,
                           CFBundlePackageType='APPL', CFBundleVersion='3',
                           CFBundleShortVersionString='0.2.1',
                           CFBundleIconFile='icon.icns',
                           CFBundleIdentifier='com.bolander72.beatles-setup',
                           LSMinimumSystemVersion='11.0',
                           NSHighResolutionCapable=True,
                           NSBonjourServices=['_wdp._tcp'],
                           NSLocalNetworkUsageDescription='Find your Xbox and transfer your game and launcher on your home network.'), stream)
    return resources


def verify_macos_zip(archive):
    # Verify the files a user gets after Finder-style extraction, including
    # executable permissions and the two sealed Xbox packages.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        run('ditto', '-x', '-k', archive.resolve(), root)
        app = root / (NAME + '.app')
        exe = app / 'Contents/MacOS/beatles-setup'
        if not exe.is_file() or not os.access(exe, os.X_OK):
            raise ValueError('Missing or non-executable Mac application')
        archs = subprocess.check_output(['lipo', '-archs', exe], text=True).split()
        if not {'x86_64', 'arm64'}.issubset(archs):
            raise ValueError('The Mac application must support Intel and Apple silicon')
        run('codesign', '--verify', '--strict', '--deep', '--all-architectures', app)
        for name in (APP, RUNTIME):
            if digest(app / 'Contents/Resources/payload' / name) != EXPECTED[name]:
                raise ValueError('Extracted Xbox package verification failed')
        if digest(root / 'Start Here.html') != digest(SRC / 'mac-first-open.html'):
            raise ValueError('Mac first-open guide verification failed')


def build(incoming, out, windows_exe=None):
    for name, expected in EXPECTED.items():
        if digest(incoming / name) != expected:
            raise ValueError(f'Unexpected {name} in build input.')
    system = 'Windows' if windows_exe or sys.platform == 'win32' else 'Mac'
    out.mkdir(parents=True, exist_ok=True)
    target = out / f'Beatles-Setup-Tauri-{VERSION}-{system}.zip'
    if target.exists():
        raise ValueError('Choose a new output directory.')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'contents'
        root.mkdir()
        if system == 'Mac':
            resources = build_macos(root)
        else:
            if not windows_exe:
                run('cargo', 'build', '--locked', '--release')
                windows_exe = SRC / 'target/release/beatles-setup.exe'
            shutil.copyfile(windows_exe, root / (NAME + '.exe'))
            resources = root
        payload = resources / 'payload'
        payload.mkdir()
        for name in (APP, RUNTIME):
            shutil.copyfile(incoming / name, payload / name)
            if digest(payload / name) != EXPECTED[name]:
                raise ValueError('Xbox package copy failed')
        if system == 'Mac':
            app = resources.parent.parent
            run('codesign', '--force', '--sign', '-', app)
            run('codesign', '--verify', '--strict', '--deep', app)
        about = root / 'About'
        about.mkdir()
        if system == 'Mac':
            shutil.copyfile(SRC / 'mac-first-open.html', root / 'Start Here.html')
            shutil.copyfile(SRC / 'icons/record.svg', about / 'record.svg')
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'BUILD.txt'):
            shutil.copyfile(incoming / name, about / name)
        shutil.copyfile(TOOLS.parent / 'LICENSE', about / 'Setup-LICENSE.txt')
        shutil.copyfile(TOOLS.parent / 'artwork/README.md', about / 'Artwork.md')
        shutil.copyfile(SRC / 'README.md', about / 'Setup.md')
        (about / 'SOURCE.txt').write_text(
            'Keep corresponding-source.tar.gz and network-setup-source.zip available alongside this preview.\n'
            'Launcher build https://github.com/bolander72/beatles-rock-band-series-x/actions/runs/50218075859\n'
            'Source SHA-256 ' + EXPECTED[SOURCE] + '\n')
        # Publish the ZIP only once all checks on the archive pass.
        staged = Path(tmp) / 'kit.zip'
        with zipfile.ZipFile(staged, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for file in sorted(root.rglob('*')):
                if file.is_file():
                    z.write(file, file.relative_to(root))
        with zipfile.ZipFile(staged) as z:
            if z.testzip() is not None:
                raise ValueError('Package verification failed')
        if system == 'Mac':
            verify_macos_zip(staged)
        with staged.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst)

    source = out / 'network-setup-source.zip'
    files = [SRC / n for n in ['Cargo.toml', 'Cargo.lock', 'tauri.conf.json', 'build.rs', 'README.md',
                              'mac-first-open.html']]
    for folder in ('src', 'icons', 'ui'):
        files.extend(p for p in sorted((SRC / folder).rglob('*')) if p.is_file()
                     and p.suffix in {'.rs', '.png', '.ico', '.icns', '.svg', '.css', '.html', '.js'})
    files.extend([TOOLS / 'package_network.py', TOOLS / 'package_starter.py', TOOLS / 'package_linux.py',
                  TOOLS.parent / 'LICENSE', TOOLS.parent / 'THIRD_PARTY_NOTICES.md',
                  TOOLS.parent / 'artwork/README.md'])
    with zipfile.ZipFile(source, 'w', zipfile.ZIP_DEFLATED) as z:
        for file in files:
            z.write(file, file.relative_to(TOOLS.parent))
    if not (out / SOURCE).exists():
        shutil.copyfile(incoming / SOURCE, out / SOURCE)
    if digest(out / SOURCE) != EXPECTED[SOURCE]:
        raise ValueError('Source copy verification failed')
    artifacts = [*sorted(out.glob('Beatles-Setup-Tauri-*.zip')),
                 *sorted(out.glob('beatles-setup_*_amd64.deb')), source, out / SOURCE]
    (out / 'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in artifacts))
    print(f'Verified {target} ({target.stat().st_size:,} bytes)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('incoming', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--windows-exe', type=Path, help='Windows executable built from this exact checkout')
    args = parser.parse_args()
    build(args.incoming.resolve(), args.output.resolve(), args.windows_exe)
