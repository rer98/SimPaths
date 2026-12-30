#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Check every committed SimPaths production source against the selected release
and a file-by-file record of the web adaptations. Work offline and read-only.
@author ross richardson
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

REVIEW = 'deploy/model_sources.tsv'
SCOPE = ('pom.xml', 'src/main')
OID = re.compile('[0-9a-f]{40}')


def git(repo, *args):
    result = subprocess.run(
        ['git', '--no-replace-objects', '-c', 'protocol.allow=never',
         '-c', 'core.fsmonitor=false', '-C', str(repo), *args],
        capture_output=True, stdin=subprocess.DEVNULL, timeout=30,
        env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0', 'GIT_NO_LAZY_FETCH': '1'})
    if result.returncode:
        raise ValueError(f'Cannot run local git {args[0]}. Check the checkout, release history and {REVIEW}.')
    return result.stdout.decode('utf-8')


def tree(repo, commit):
    if not OID.fullmatch(commit) or git(repo, 'cat-file', '-t', commit).strip() != 'commit':
        raise ValueError('Expected a full local Git commit ID')
    files = {}
    for entry in git(repo, 'ls-tree', '-rz', commit, '--', *SCOPE).split('\0'):
        if not entry:
            continue
        meta, path = entry.split('\t', 1)
        mode, kind, oid = meta.split()
        if mode != '100644' or kind != 'blob' or not path.isprintable():
            raise ValueError(f'Unexpected file mode, type or name in model sources: {path!r}')
        files[path] = oid
    if 'pom.xml' not in files or not any(p.startswith('src/main/java/') and p.endswith('.java') for p in files):
        raise ValueError('Missing Maven project or Java sources')
    return files


def delta(repo, release, candidate):
    before, after = tree(repo, release), tree(repo, candidate)
    return {path: (before.get(path, '-'), after.get(path, '-'))
            for path in sorted(before.keys() | after.keys()) if before.get(path) != after.get(path)}


def read_review(text):
    lines = iter(line for line in text.splitlines() if line and not line.startswith('#'))
    label, _, release = next(lines, '').partition('\t')
    if label != 'release' or not OID.fullmatch(release):
        raise ValueError('Missing or invalid upstream commit in source review')
    reviewed = {}
    for line in lines:
        path, old, new, reason = line.split('\t')
        if (path in reviewed or not reason.strip() or old == new
                or any(x != '-' and not OID.fullmatch(x) for x in (old, new))):
            raise ValueError(f'Invalid or duplicate source review entry for {path}')
        reviewed[path] = old, new
    return release, reviewed


def check(repo, release=None, candidate=None):
    head = git(repo, 'rev-parse', 'HEAD').strip()
    if candidate is not None and candidate != head:
        raise ValueError('Model checkout changed during review')
    pinned, reviewed = read_review(git(repo, 'show', head + ':' + REVIEW))
    if release is not None and release != pinned:
        raise ValueError(f'Source review is for {pinned}, requested {release}')
    changes = delta(repo, pinned, head)
    drift = [p for p in sorted(changes.keys() | reviewed.keys()) if changes.get(p) != reviewed.get(p)]
    if drift:
        raise ValueError('Review changed or obsolete source entries:\n' + '\n'.join(drift))
    paths = (*SCOPE, REVIEW)
    tracked = git(repo, 'ls-files', '-v', '-z', '--', *paths)
    if any(not row.startswith('H ') for row in tracked.split('\0') if row):
        raise ValueError('Require a full checkout without hidden model changes')
    dirty = git(repo, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                '--ignore-submodules=none', '--', *paths)
    if dirty or git(repo, 'rev-parse', 'HEAD').strip() != head:
        raise ValueError('Uncommitted model sources or review, or changed HEAD:\n' + dirty)
    return {'upstream': pinned, 'candidate': head, 'reviewed_differences': len(changes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', required=True, help='Full upstream Git commit')
    parser.add_argument('--inventory', action='store_true', help='List committed differences only')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    if args.inventory:
        head = git(repo, 'rev-parse', 'HEAD').strip()
        print('Inventory only. Review the actual diff for', head, 'against', args.release)
        for path, pair in delta(repo, args.release, head).items():
            print(path, *pair, sep='\t')
    else:
        print('PASS model source review', check(repo, args.release))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f'STOPPED: {error}')
