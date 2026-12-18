"""Make a local starter preview from the verified Series X test build."""
import argparse
import hashlib
from pathlib import Path
import shutil
import zipfile

VERSION = '0.6.0.22'
APP = f'Beatles-Rock-Band-Launcher-{VERSION}-x64.appx'
RUNTIME = 'Microsoft.VCLibs.x64.14.00.appx'
SOURCE = 'corresponding-source.tar.gz'
EXPECTED = {
    APP: '0b1b452c502cbb102fa5f1ab4ed0ecf33bea11b3e984214b8b619ebcb155bef5',
    RUNTIME: '9c17b521f9d690a1f504da5108ed6eec5669eb3a8fd1331eef43e40d84e74283',
    SOURCE: 'd37ca7ed2dd5ce9e4febb3a6f38923c7cdcdcae4012d0dc5e10cf0895166df60',
    'LICENSE': '3971cafcea9da0d750840f1f952dba9229cbf133018414ac3dd74969527ff65c',
    'THIRD_PARTY_NOTICES.md': 'fbe0280ff7765b0328ea05b49fd543fcdef983d60c6d918e6ebd9a8d580380ad',
    'BUILD.txt': '414f18ede3fdfbb12368824c9a0794514f3778ca25975b5cf6746c1c5b76b985',
}


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4194304), b''):
            h.update(chunk)
    return h.hexdigest()


def build(incoming, output):
    for name, expected in EXPECTED.items():
        if digest(incoming / name) != expected:
            raise ValueError(f'Unexpected {name}. Use the audited version {VERSION} build.')
    wizard = Path(__file__).with_name('Start Here.html')
    output.mkdir(parents=True, exist_ok=False)
    bundle = output / f'Beatles-Rock-Band-Starter-{VERSION}.zip'
    # Keep the matching source alongside the starter for distribution.
    shutil.copyfile(incoming / SOURCE, output / SOURCE)
    with zipfile.ZipFile(bundle, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        z.write(wizard, wizard.name)
        for name in (APP, RUNTIME):
            z.write(incoming / name, 'Xbox/' + name)
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'BUILD.txt'):
            z.write(incoming / name, 'About/' + name)
        z.write(Path(__file__).resolve().parents[1] / 'LICENSE', 'About/Starter-LICENSE.txt')
        z.writestr('About/SOURCE.txt',
                   'This is a local test preview. Keep corresponding-source.tar.gz available '
                   'alongside the starter ZIP. The setup page is its own source.\n'
                   'Build https://github.com/bolander72/beatles-rock-band-series-x/actions/runs/50218075859\n'
                   'Source archive SHA-256 ' + EXPECTED[SOURCE] + '\n')
    with zipfile.ZipFile(bundle) as z:
        if z.testzip() is not None or z.read(wizard.name) != wizard.read_bytes():
            raise ValueError('Starter verification failed')
        for name in (APP, RUNTIME):
            if hashlib.sha256(z.read('Xbox/' + name)).hexdigest() != EXPECTED[name]:
                raise ValueError(f'Packaged {name} changed')
    if digest(output / SOURCE) != EXPECTED[SOURCE]:
        raise ValueError('Source copy verification failed')
    (output / 'SHA256SUMS.txt').write_text(
        f'{digest(bundle)}  {bundle.name}\n{EXPECTED[SOURCE]}  {SOURCE}\n')
    print(f'{bundle} verified, {bundle.stat().st_size:,} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('incoming', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.incoming, args.output)
