#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Create a fresh Docker context for configurable UK training SingleRun.

@author ross richardson
"""
from pathlib import Path
import runpy

context = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'singlerun/image_context.py'))


def package(repo, output, visualiser_bundle=None):
    context['package']('training', repo, output, visualiser_bundle)


if __name__ == '__main__':
    context['main']('training', __doc__)
