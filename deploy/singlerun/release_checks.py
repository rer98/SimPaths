"""(C) Copyright 2026, by Ross Richardson

Bind SingleRun candidates to Git source files and inspect Docker archives.
@author ross richardson
"""
import hashlib
import io
import subprocess
import tarfile


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


def source_inventory(repo, *, include_inputs=False):
    """Bind candidate worktree builds to exact tracked/untracked source bytes."""
    names = subprocess.check_output(['git','-C',str(repo),'ls-files','-z','--cached','--others',
                                    '--exclude-standard'], text=True).split('\0')
    result = {}
    for name in sorted(set(names)):
        if not name or (not include_inputs and name.startswith('input/')):
            continue  # Retained prepared inputs have a separate complete image receipt.
        path = repo/name
        if path.is_symlink():
            raise ValueError('Source inventory cannot follow a symbolic link')
        if path.is_file():
            result[name] = digest(path)
    return dict(revision=git(repo,'rev-parse','HEAD'), worktree=git(repo,'status','--short'), files=result)


def archive_hash(container, path):
    """Hash file contents, excluding Docker tar ownership and mode metadata."""
    return hashlib.sha256(archive_file(container, path)).hexdigest()


def archive_file(container, path):
    chunks, _ = container.get_archive(path)
    with tarfile.open(fileobj=io.BytesIO(b''.join(chunks))) as archive:
        members = [m for m in archive.getmembers() if m.isfile()]
        if len(members) != 1:
            raise ValueError(f'Expected one file at {path}')
        return archive.extractfile(members[0]).read()


def archive_content_hashes(container, path):
    """Hash each regular file without buffering a database-sized tar in memory."""
    chunks, _ = container.get_archive(path)

    class ChunkReader(io.RawIOBase):
        def __init__(self):
            self.chunks = iter(chunks)
            self.pending = memoryview(b'')

        def readable(self):
            return True

        def readinto(self, target):
            while not self.pending:
                self.pending = memoryview(next(self.chunks, b''))
                if not self.pending:
                    return 0
            size = min(len(target), len(self.pending))
            target[:size] = self.pending[:size]
            self.pending = self.pending[size:]
            return size

    hashes = {}
    with io.BufferedReader(ChunkReader()) as stream:
        with tarfile.open(fileobj=stream, mode='r|') as archive:
            for member in archive:
                if member.isdir():
                    continue
                if not member.isfile() or member.name in hashes:
                    raise ValueError('Prepared archive contains a link, duplicate or unsupported entry')
                source = archive.extractfile(member)
                h = hashlib.sha256()
                while chunk := source.read(1024 * 1024):
                    h.update(chunk)
                hashes[member.name] = h.hexdigest()
    return hashes
