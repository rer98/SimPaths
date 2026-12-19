# (C) Copyright 2026, by Ross Richardson
# Assemble the optional local SingleRun calculator from trusted development checkouts.
# @author ross richardson

import argparse
from pathlib import Path
from shutil import copyfile
from prepare import verify_calculator


def stage(web, build, destination):
    verify_calculator(build)
    destination.mkdir(mode=0o700)
    copyfile(Path(__file__).with_name('prepare.py'), destination / 'prepare.py')
    copyfile(Path(__file__).with_name('read.py'), destination / 'read.py')
    for name in ('build.json', 'calculation.cjs', 'runner.cjs'):
        copyfile(build / name, destination / name)
    # Only Python sources, without settings, databases, migrations or a service entry point.
    for package in ('jasmine_web', 'jasmine_web/batch'):
        (destination / package).mkdir()
        sources = (web / package).glob('*.py') if package.endswith('/batch') else [web / package / '__init__.py']
        for path in sources:
            copyfile(path, destination / package / path.name)
    verify_calculator(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('web', 'build', 'destination'):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    stage(args.web, args.build, args.destination)
