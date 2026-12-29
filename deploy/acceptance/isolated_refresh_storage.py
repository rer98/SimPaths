"""(C) Copyright 2026, by Ross Richardson

Write atomic SingleRun rehearsal checkpoints and reserve space for failure reports.
@author ross richardson
"""
import errno
import json
import os
from pathlib import Path
import tempfile

GIB=1024**3
RESERVE='.checkpoint-reserve'


def reserve_reports(root):
    path=Path(root)/RESERVE
    if path.exists():
        if path.is_symlink() or path.stat().st_uid!=os.getuid() or not path.is_file():
            raise ValueError('Invalid checkpoint reserve')
        return path
    descriptor=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:
        os.posix_fallocate(descriptor,0,4*1024**2)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return path


def _commit_json(path,payload):
    if path.is_symlink():
        raise ValueError('Checkpoint cannot be a symbolic link')
    descriptor,name=tempfile.mkstemp(prefix='.'+path.name+'-',dir=path.parent)
    try:
        with os.fdopen(descriptor,'wb') as stream:
            stream.write(payload);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
        descriptor=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(descriptor)
        finally:os.close(descriptor)
    finally:
        Path(name).unlink(missing_ok=True)


def checkpoint(path,value,*,reserve=None):
    """A failed write preserves the previous JSON; reserved blocks allow a retry."""
    path=Path(path)
    payload=(json.dumps(value,indent=2,allow_nan=False)+'\n').encode()
    try:
        _commit_json(path,payload)
    except OSError as error:
        if error.errno!=errno.ENOSPC or reserve is None or not Path(reserve).is_file():
            raise
        Path(reserve).unlink()
        _commit_json(path,payload)
