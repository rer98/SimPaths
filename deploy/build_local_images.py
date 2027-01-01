#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Build a local UK SingleRun user-data image with automatic context cleanup and
explicit opt-in Docker cache cleanup. Does not compile Java or run simulations.

@author ross richardson
"""
import argparse
import math
from pathlib import Path
import runpy
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
load_web_tool = runpy.run_path(str(ROOT / 'deploy/_tool_loader.py'))['load_web_tool']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path,
                        default=Path(__file__).resolve().parents[1])
    parser.add_argument('--profile', choices=('user-data',), default='user-data',
                        help='UK SingleRun with uploads and bundled defaults.')
    parser.add_argument('--work-root', type=Path, default=Path('/tmp/codex-rer'))
    parser.add_argument('--min-free-gib', type=float, default=8,
                        help='Minimum free space before each image (default: 8 GiB; not a quota)')
    parser.add_argument('--docker-storage-path', type=Path,
                        help='Existing local path on Docker storage filesystem; '
                             'otherwise use DockerRootDir reported by the daemon')
    parser.add_argument('--prune-build-cache', action='store_true',
                        help='Prune unused shared Docker build cache before and after builds; '
                             'never prune images, containers or volumes')
    parser.add_argument('--frontend', type=Path, help='JAS-mine-web checkout supplying shared tools; otherwise JASMINE_WEB_REPO or ~/git/JAS-mine/JAS-mine-web')
    parser.add_argument('--tag-suffix', default='', help='Optional unique candidate suffix; preserves existing interactive aliases')
    parser.add_argument('--visualiser-bundle', type=Path,
                        help='Matched SingleRun worker and dashboard for a tagged candidate')
    parser.add_argument('--paired-build', type=Path,
                        help='Use the tested SingleRun JAR identified by this paired build receipt')
    args = parser.parse_args(argv)
    extra = ()
    if args.visualiser_bundle:
        if not args.tag_suffix:
            parser.error('--visualiser-bundle requires a candidate --tag-suffix')
        extra = ('--visualiser-bundle', str(args.visualiser_bundle.expanduser().absolute()))
    import re
    if args.tag_suffix and not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,64}', args.tag_suffix):
        parser.error('Use a short lowercase candidate tag suffix')
    if not math.isfinite(args.min_free_gib) or args.min_free_gib <= 0:
        parser.error('--min-free-gib must be finite and positive')
    args.repo = args.repo.expanduser().resolve()
    args.work_root = args.work_root.expanduser().resolve()
    profile = args.profile
    packager = args.repo / f'deploy/web-{profile}/package_image.py'
    if not packager.is_file():
        parser.error(f'Missing packager for {profile} in {args.repo}')
    if args.paired_build:
        receipt = args.paired_build.expanduser().absolute()
        paired = runpy.run_path(str(args.repo / 'deploy/singlerun/paired_build.py'))
        paired['verify'](args.repo, receipt)
        extra += ('--paired-build', str(receipt))
    elif not (args.repo / 'singlerun.jar').is_file():
        parser.error('Build SimPaths with Maven first: singlerun.jar is missing')

    shared = load_web_tool('local_images.py', args.frontend)
    jobs = [shared.ImageBuild(
        name=profile, image=f'simpaths-interactive:uk-{profile}' + ('-'+args.tag_suffix if args.tag_suffix else ''),
        package_command=(sys.executable, str(packager), *extra),
    )]
    return shared.build_images(
        jobs, work_root=args.work_root, min_free_gib=args.min_free_gib,
        docker_storage_path=args.docker_storage_path, prune_build_cache=args.prune_build_cache)


def interrupted(signum, frame):
    raise KeyboardInterrupt


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, interrupted)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('Build interrupted; temporary context cleanup attempted.', file=sys.stderr)
        sys.exit(130)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f'Build stopped: {error}', file=sys.stderr)
        sys.exit(1)
