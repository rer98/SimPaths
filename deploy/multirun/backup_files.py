"""(C) Copyright 2026, by Ross Richardson

Private, bounded, hash-checked directory snapshots for offline service backups.
Rejects links and special files; publication never replaces an existing directory.
@author ross richardson
"""
import ctypes
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat

from .artifacts import ArtifactError
from .releases import existing_directory

MAX_METADATA = 64*1024**2
RESERVE = 64*1024**2
_reserve = ContextVar('backup_free_space_reserve',default=RESERVE)


@contextmanager
def reserve_space(amount):
    if type(amount) is not int or amount<RESERVE:
        raise ArtifactError('Invalid backup free-space reserve')
    token=_reserve.set(amount)
    try: yield
    finally: _reserve.reset(token)


def has_space(path, size=0):
    return shutil.disk_usage(path).free>=size+_reserve.get()


def name(value):
    if (not isinstance(value,str) or not value or len(value)>4096 or
            value.startswith('/') or any(p in ('','.','..') for p in value.split('/')) or
            any(ord(c)<32 for c in value)):
        raise ArtifactError('Invalid backup-relative path')
    return PurePosixPath(value)


def identity(info):
    return (info.st_dev,info.st_ino,info.st_mode,info.st_size,info.st_mtime_ns,info.st_ctime_ns)


def walk(root, *, exclude=()):
    """Yield verified source identities and propagate traversal errors."""
    root = existing_directory(root)

    def visit(parent, prefix):
        with os.scandir(parent) as children:
            for entry in children:
                key = prefix + entry.name
                name(key)
                if key in exclude:
                    continue
                info = entry.stat(follow_symlinks=False)
                directory = stat.S_ISDIR(info.st_mode)
                if (info.st_uid!=os.getuid() or
                        not (directory or stat.S_ISREG(info.st_mode) and info.st_nlink==1)):
                    raise ArtifactError('Backups require service-owned ordinary files and directories without links')
                yield key, identity(info)
                if directory:
                    fd = os.open(entry.name, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW, dir_fd=parent)
                    try:
                        if identity(os.fstat(fd))!=identity(info):
                            raise ArtifactError('Source directory changed during backup')
                        yield from visit(fd, key+'/')
                    finally:
                        os.close(fd)

    fd = os.open(root, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        yield from visit(fd, '')
    finally:
        os.close(fd)


def scan(root, *, exclude=()):
    from .backup_inventory import DiskMap
    result = DiskMap()
    for key, info in walk(root, exclude=exclude):
        result[key] = info
    return result


def open_file(root, key):
    parts = name(key).parts
    fd = os.open(existing_directory(root),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child = os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd); fd=child
        target = os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        info = os.fstat(target)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.getuid():
            os.close(target)
            raise ArtifactError('Invalid ordinary backup file')
        return os.fdopen(target,'rb')
    finally:
        os.close(fd)


def file_hash(root, key, *, destination=None, expected_identity=None):
    with open_file(root,key) as source:
        before = os.fstat(source.fileno())
        if expected_identity is not None and identity(before)!=tuple(expected_identity):
            raise ArtifactError('Source files changed during backup')
        digest = hashlib.sha256()
        output = None
        try:
            if destination is not None:
                fd = os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                output = os.fdopen(fd,'wb')
            while block := source.read(1024**2):
                digest.update(block)
                if output:
                    if not has_space(destination.parent,len(block)):
                        raise ArtifactError('Insufficient free space for the backup or restore')
                    output.write(block)
            if identity(os.fstat(source.fileno()))!=identity(before):
                raise ArtifactError('Source files changed during backup')
            if output:
                output.flush(); os.fsync(output.fileno())
                os.fchmod(output.fileno(),before.st_mode&0o700)
        finally:
            if output: output.close()
        return dict(bytes=before.st_size,sha256=digest.hexdigest(),mode=before.st_mode&0o700)


def copy_tree(source, destination, *, exclude=(), indexed=False):
    from .backup_inventory import DiskMap, FileTree
    before = scan(source,exclude=exclude)
    destination.mkdir(mode=0o700)
    directories, files = DiskMap(), DiskMap()
    for key,info in before.items():
        if stat.S_ISDIR(info[2]):
            (destination/key).mkdir(mode=0o700)
            directories.add(key)
        else:
            files[key]=file_hash(source,key,destination=destination/key,expected_identity=info)
    if scan(source,exclude=exclude)!=before:
        raise ArtifactError('Source files changed during backup')
    sync_tree(destination)
    tree = FileTree(directories,files) if indexed else dict(directories=list(directories),files=dict(files.items()))
    return tree, before


def selected_batches(source,keys,through,*,directories=None):
    """Index every source identity before copying. Finalise one SQL group at a time.

    DiskMap orders canonical UUIDs by their bytes, matching PostgreSQL uuid
    comparisons. Workspace keys never change in the archive. Non-workspace
    files and ordinary callers retain one final all-files check.
    """
    from .backup_inventory import DiskMap
    experiments=getattr(keys,'experiments',None) if through is not None else None
    groups=()
    if experiments is not None:
        grouped=DiskMap()
        groups=DiskMap()
    other=DiskMap()
    previous=batch=None
    for key in keys:
        parts=name(key).parts
        if directories is not None:
            for i in range(1,len(parts)):
                directories.add('/'.join(parts[:i]))
        target=other
        if experiments is not None and len(parts)>1 and parts[0]=='execution':
            if parts[1]!=previous:
                previous=parts[1]
                experiment=experiments.get(previous)
                if experiment is None and previous.startswith('batch-'):
                    raise ArtifactError('Unregistered workspace in online backup')
                batch=None
                if experiment is not None:
                    groups.add(experiment)
                    batch=grouped.below(experiment)
            if batch is not None:
                target=batch
        with open_file(source,key) as stream:
            target[key]=identity(os.fstat(stream.fileno()))

    def copy(write):
        def verified(batch):
            for key,info in batch.items():
                write(key,info)
            for key,info in batch.items():
                with open_file(source,key) as stream:
                    if identity(os.fstat(stream.fileno()))!=tuple(info):
                        raise ArtifactError('Selected source files changed during backup')
        for group in groups:
            verified(grouped.below(group))
            through(group)
        verified(other)
    return copy


def copy_selected(source, destination, keys, *, existing=False, through=None):
    """Retain selected immutable files, checking their identities again after copying."""
    from .backup_inventory import DiskMap, FileTree
    source = existing_directory(source)
    directories, files = DiskMap(), DiskMap()
    copy=selected_batches(source,keys,through,directories=directories)
    # A private staging tree may already contain independently copied
    # publications. Subdirectories and files are still created exclusively.
    if existing:existing_directory(destination)
    else:destination.mkdir(mode=0o700)
    for key in directories:
        (destination/key).mkdir(mode=0o700)
    def write(key,info):
        files[key]=file_hash(source,key,destination=destination/key,expected_identity=info)
    copy(write)
    sync_tree(destination)
    return FileTree(directories, files)


def check_tree(root, expected, *, exclude=(), overrides=None):
    from .backup_inventory import FileTree, valid_receipt
    if isinstance(expected,FileTree):
        dirs = expected['directories']
    else:
        if (type(expected) is not dict or set(expected)!={'directories','files'} or
                type(expected['directories']) is not list or type(expected['files']) is not dict):
            raise ArtifactError('Invalid backup file inventory')
        dirs = set(expected['directories'])
        if len(dirs)!=len(expected['directories']):
            raise ArtifactError('Duplicate backup directory')
    files = expected['files']
    ndirs = nfiles = 0
    for key,info in walk(root,exclude=exclude):
        if stat.S_ISDIR(info[2]):
            if key not in dirs:
                raise ArtifactError('Backup or restored file inventory differs')
            ndirs += 1
        else:
            receipt = (overrides or {}).get(key) or files.get(key)
            if not valid_receipt(receipt) or file_hash(root,key,expected_identity=info)!=receipt:
                raise ArtifactError('Backup or restored file checksums differ')
            nfiles += 1
    if ndirs!=len(dirs) or nfiles!=len(files):
        raise ArtifactError('Backup or restored file inventory differs')


def read_metadata(path):
    path = Path(path)
    with open_file(path.parent,path.name) as stream:
        info = os.fstat(stream.fileno())
        if info.st_mode&0o077 or info.st_size>MAX_METADATA:
            raise ArtifactError('Backup metadata must be private and bounded')
        data = stream.read(MAX_METADATA+1)
    def pairs(items):
        value={}
        for key,item in items:
            if key in value: raise ArtifactError('Duplicate backup metadata key')
            value[key]=item
        return value
    return json.loads(data,object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ArtifactError('Nonfinite backup metadata')))


def sync_tree(root):
    """Sync directories bottom-up without materialising wide lists of files."""
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    def sync(fd):
        with os.scandir(fd) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    child=os.open(entry.name,flags,dir_fd=fd)
                    try: sync(child)
                    finally: os.close(child)
        os.fsync(fd)
    fd=os.open(root,flags)
    try: sync(fd)
    finally: os.close(fd)


def publish(source, destination):
    """Linux rename with RENAME_NOREPLACE, including races with another writer."""
    libc=ctypes.CDLL(None,use_errno=True)
    rename=libc.renameat2
    rename.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    if rename(-100,os.fsencode(source),-100,os.fsencode(destination),1):
        raise OSError(ctypes.get_errno(),'Backup destination could not be published')
    fd=os.open(destination.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)
