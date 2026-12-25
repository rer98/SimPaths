"""(C) Copyright 2026, by Ross Richardson
Keep public reader files available for the lifetime of their rollback transaction.
@author ross richardson
"""
import os
from pathlib import Path
import re
import shutil
import tempfile

from .. import update_package as package

NAMES = ('visualiser.js', 'visualiser.css')
MAX_BYTES = 8 * 1024**2


def store(live):
    return live.with_name(live.name + '.browser-assets')


def preserve(live, manifest, transaction, *, recovering=False):
    if manifest.get('asset_urls') != 'sha256-v1':
        return
    from .stage_bundle import sync_directory
    root = store(live)
    directory = root / transaction
    for folder in (root, directory):
        folder.mkdir(mode=0o755, exist_ok=True)
        package.trusted(folder, directory=True).chmod(0o755)  # The installer runs with umask 0077.
        sync_directory(folder.parent)
    for name in NAMES:
        digest = manifest['files'][name]
        target = directory / (digest + '.' + name)
        if target.exists() and package.digest(package.trusted(target).read_bytes()) == digest:
            continue
        try:
            body = package.trusted(live / name).read_bytes()
        except (FileNotFoundError, ValueError):
            if recovering:
                continue
            raise
        if package.digest(body) != digest:
            if recovering:
                continue
            raise ValueError('Previous browser asset differs from the installed manifest')
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(body)
                stream.flush()
                os.fchmod(stream.fileno(), 0o644)
                os.fsync(stream.fileno())
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
    sync_directory(directory)


def retained_index(live):
    # Only filenames are indexed. An expired copy disappears on the next read,
    # even if the service has continued running across rollback cleanup.
    found = {}
    for file in store(live).glob('*/*'):
        if re.fullmatch(r'[a-f0-9-]{36}', file.parent.name) and re.fullmatch(
                r'[a-f0-9]{64}\.visualiser\.(?:js|css)', file.name):
            found.setdefault(file.name, []).append(file)
    return found


def discard(live, transaction):
    from .stage_bundle import sync_directory
    directory = store(live) / transaction
    if directory.exists() or directory.is_symlink():
        package.trusted(directory, directory=True)
        shutil.rmtree(directory)
        sync_directory(directory.parent)
