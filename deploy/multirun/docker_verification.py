"""(C) Copyright 2026, by Ross Richardson

Local Docker commands and verification errors shared by MultiRun preparation and release tools.
@author ross richardson
"""
import subprocess

DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]


class UnconfirmedVerification(RuntimeError):
    """Container removal is unconfirmed. Keep its inputs and working files for recovery."""


def docker(*args):
    return subprocess.check_output([*DOCKER, *args], text=True, timeout=60).strip()
