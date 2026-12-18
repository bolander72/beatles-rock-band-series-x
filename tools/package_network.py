"""Build the standalone Mac and Windows network previews on macOS with Go 1.26+."""
from pathlib import Path
import argparse
import os
import plistlib
import shutil
import subprocess
import tempfile
import zipfile

from package_starter import EXPECTED, APP, RUNTIME, SOURCE, VERSION, digest

TOOLS = Path(__file__).resolve().parent
NAME = 'Install Beatles Rock Band'
PREVIEW = f'Beatles-Setup-{VERSION}'


def render():
    wizard = (TOOLS / 'Start Here.html').read_text()
    reader = wizard[wizard.index('// Read only the selected disc'):wizard.index('// ZIP store mode.')]
    template = (TOOLS / 'installer/index.html').read_text()
    if template.count('/* GAME_READER */') != 1:
        raise ValueError('Setup template changed')
    return template.replace('/* GAME_READER */', reader)


def build(incoming, output):
    for name, expected in EXPECTED.items():
        if digest(incoming / name) != expected:
            raise ValueError(f'Unexpected {name} in build input.')
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'go'
        shutil.copytree(TOOLS / 'installer', src)
        (src / 'assets/index.html').write_text(render())

        def run(*args, **env):
            subprocess.run(args, cwd=src, check=True,
                           env={**os.environ, 'GOWORK': 'off', 'CGO_ENABLED': '0', **env})

        run('go', 'test', './...')
        run('go', 'vet', './...')
        for system, arch in [('darwin', 'arm64'), ('darwin', 'amd64'), ('windows', 'amd64')]:
            if system == 'windows':
                for name in (APP, RUNTIME):
                    shutil.copyfile(incoming / name, src / 'assets' / name)
            flags = '-s -w' + (' -H=windowsgui' if system == 'windows' else '')
            run('go', 'build', '-trimpath', '-buildvcs=false', '-ldflags='+flags,
                '-o', root / (system + arch), '.', GOOS=system, GOARCH=arch)
        mac = root / 'Mac'
        win = root / 'Windows'
        app = mac / (NAME + '.app')
        exe = app / 'Contents/MacOS/BeatlesSetup'
        exe.parent.mkdir(parents=True)
        run('lipo', '-create', root / 'darwinarm64', root / 'darwinamd64', '-output', exe)
        with (app / 'Contents/Info.plist').open('wb') as f:
            plistlib.dump(dict(CFBundleExecutable=exe.name, CFBundleName=NAME,
                               CFBundlePackageType='APPL', CFBundleVersion='22',
                               CFBundleShortVersionString='0.6.22',
                               CFBundleIdentifier='local.beatles.launcher-setup',
                               LSUIElement=True), f)
        resources = app / 'Contents/Resources'
        resources.mkdir()
        for name in (APP, RUNTIME):
            shutil.copyfile(incoming / name, resources / name)
        run('codesign', '--force', '--sign', '-', app)
        run('codesign', '--verify', '--strict', '--deep', app)
        win.mkdir()
        shutil.move(root / 'windowsamd64', win / (NAME + '.exe'))
        for system in [mac, win]:
            about = system / 'About'
            about.mkdir()
            for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'BUILD.txt'):
                shutil.copyfile(incoming / name, about / name)
            (about / 'SOURCE.txt').write_text(
                'Keep corresponding-source.tar.gz and network-setup-source.zip available alongside this preview.\n'
                'Launcher build https://github.com/bolander72/beatles-rock-band-series-x/actions/runs/50218075859\n'
                'Launcher source archive SHA-256 ' + EXPECTED[SOURCE] + '\n')
            shutil.copyfile(TOOLS / 'installer/README.md', about / 'Setup.md')
            target = output / f'{PREVIEW}-{system.name}.zip'
            with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED, compresslevel=2) as z:
                for file in sorted(system.rglob('*')):
                    if file.is_file():
                        z.write(file, file.relative_to(system))
            with zipfile.ZipFile(target) as z:
                if z.testzip() is not None:
                    raise ValueError('Package verification failed')
            print(target, target.stat().st_size, flush=True)
        with zipfile.ZipFile(output / 'network-setup-source.zip', 'x') as z:
            for file in [*sorted((TOOLS/'installer').glob('*')), TOOLS/'package_network.py',
                         TOOLS/'package_starter.py', TOOLS/'Start Here.html', TOOLS/'installer/assets/README.txt',
                         TOOLS.parent/'LICENSE']:
                if file.is_file():
                    z.write(file, file.relative_to(TOOLS.parent))
        shutil.copyfile(incoming / SOURCE, output / SOURCE)
        if digest(output / SOURCE) != EXPECTED[SOURCE]:
            raise ValueError('Source copy verification failed')
        (output / 'SHA256SUMS.txt').write_text(''.join(
            f'{digest(p)}  {p.name}\n' for p in sorted(output.iterdir())))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('incoming', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.incoming.resolve(), args.output.resolve())
