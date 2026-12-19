# (C) Copyright 2026, by Ross Richardson
# Read one approved SingleRun aggregate section using the shared validation rules.
# @author ross richardson

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import resource
import sys


def read(root, receipt_digest, selection, sections):
    # The caller supplies a private, server-selected path and the digest kept
    # at publication. No browser field is ever interpreted as a filename.
    if root.resolve(strict=True) != root or root.name == '':
        raise ValueError('Unexpected results directory')
    with ExitStack() as stack:
        def keep(fd):
            stack.callback(os.close, fd)
            return fd
        directory = keep(os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
        fd = keep(os.open('receipt.json', os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory))
        raw = os.read(fd, 8193)
        if len(raw) > 8192 or hashlib.sha256(raw).hexdigest() != receipt_digest:
            raise ValueError('Changed receipt')
        receipt = json.loads(raw)
        if receipt['run_id'] != root.name:
            raise ValueError('Wrong run')
        folder = keep(os.open('sections', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory))
        index = keep(sections.private_file(folder, 'index.json'))
        request = dict(sources=[index, folder], sha256=receipt['sha256'],
                       index_sha256=receipt['index_sha256'], publication_limits=receipt['publication_limits'])
        if selection:
            if set(selection) != {'variable', 'stratifier', 'kind'}:
                raise ValueError('Invalid selection')
            return sections.execute(dict(request, operation='view',
                selection=dict(selection, configurations=[root.name])))
        return sections.execute(dict(request, operation='catalogue'))


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (384*1024**2,)*2)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from jasmine_web.batch import aggregate_sections
    sys.stdout.buffer.write(read(Path.cwd(), sys.argv[1], json.load(sys.stdin), aggregate_sections))
