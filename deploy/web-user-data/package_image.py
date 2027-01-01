#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Create a fresh Docker context for UK user-data SingleRun with inactive bundled examples.

@author ross richardson
"""
from pathlib import Path
import runpy

context = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'singlerun/image_context.py'))


def package(repo, output, visualiser_bundle=None, paired_build=None):
    context['package']('user-data', repo, output, visualiser_bundle, paired_build)


if __name__ == '__main__':
    context['main']('user-data', __doc__)
