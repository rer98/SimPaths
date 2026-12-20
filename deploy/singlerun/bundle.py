#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson
Build and check a matched SingleRun worker and private dashboard for Linux x86-64.
@author ross richardson
"""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

from prepare import REVISION, verify_calculator
from stage import stage

# Official Linux x64 Node 22.23.1 executable used for the capped trials.
NODE_SHA256 = '93956de2e59480474a7b46571da1651180b1a050cdf32641ebec4ce6e478e068'
NOTICES = ('calculation.cjs.LICENSE.txt', 'dependencies.LICENSE.txt', 'visualiser.LICENSE.txt', 'COPYRIGHT.md')
VIEWER = {'index.html', 'index.css', 'viewer.js', 'viewer.js.LICENSE.txt', 'LICENSE', 'revision',
          'SimPaths-logo-transparent.png', 'pmh_logo.png', 'UKRILogo.png', 'citation.html',
          'funders.html', 'interpreting-results.html'}


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def checksums(root):
    lines = []
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f'Unexpected file type in bundle: {path}')
        if path.is_file() and path != root/'SHA256SUMS':
            lines.append(f'{digest(path)}  {path.relative_to(root).as_posix()}\n')
    return ''.join(lines)


def verify(root):
    # Detect accidental mixing or modification. Distribute the manifest digest
    # through the trusted release record alongside the image ID.
    if root.is_symlink() or checksums(root) != (root/'SHA256SUMS').read_text():
        raise ValueError('SingleRun bundle contents differ from SHA256SUMS')
    worker = root/'worker'
    verify_calculator(worker)
    if digest(worker/'node') != NODE_SHA256:
        raise ValueError('Expected the reviewed Linux x64 Node 22.23.1 binary')
    for name in ('prepare.py', 'read.py', 'node.LICENSE', 'web.LICENCE', *NOTICES,
                 'jasmine_web/batch/aggregate_sections.py', 'jasmine_web/batch/visualiser.py'):
        if not (worker/name).is_file():
            raise ValueError(f'Missing worker file {name}')
    viewer = root/'viewer'
    if ({p.name for p in viewer.iterdir() if p.is_file()} != VIEWER
            or (viewer/'revision').read_text().strip() != REVISION):
        raise ValueError('Incomplete dashboard or mismatched Visualiser revision')
    return digest(root/'SHA256SUMS')


def build(web, calculator, visualiser, dependencies, output):
    node = Path(shutil.which('node') or '/missing-node').resolve()
    if not node.is_file() or digest(node) != NODE_SHA256:
        raise ValueError('Use the reviewed Linux x64 Node 22.23.1 distribution on PATH')
    if output.exists() or output.is_symlink():
        raise ValueError('Choose a new bundle directory')
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        root = Path(temporary)/'bundle'
        root.mkdir()
        worker = root/'worker'
        stage(web, calculator, worker)
        for name in NOTICES:
            shutil.copyfile(calculator/name, worker/name)
        shutil.copyfile(web/'LICENCE', worker/'web.LICENCE')
        shutil.copyfile(node.parent.parent/'LICENSE', worker/'node.LICENSE')
        shutil.copyfile(node, worker/'node')
        (worker/'node').chmod(0o755)
        subprocess.run(['bash', web/'deploy/simpaths/visualiser/build.sh', visualiser,
                        dependencies, root/'viewer'], check=True)
        shutil.copyfile(Path(__file__).with_name('COPYRIGHT.md'), root/'COPYRIGHT.md')
        (root/'SHA256SUMS').write_text(checksums(root))
        verify(root)
        root.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    assemble = commands.add_parser('build')
    for key in ('web', 'calculator', 'visualiser', 'dependencies', 'output'):
        assemble.add_argument('--'+key, type=Path, required=True)
    commands.add_parser('verify').add_argument('output', type=Path)
    args = parser.parse_args()
    if args.command == 'build':
        build(args.web.resolve(), args.calculator.resolve(), args.visualiser.resolve(),
              args.dependencies.resolve(), args.output.absolute())
    print('Visualiser', REVISION, 'SHA256SUMS digest', verify(args.output))
