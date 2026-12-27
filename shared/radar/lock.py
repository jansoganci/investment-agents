"""One run at a time, for the Radar jobs that must not overlap."""

from __future__ import annotations

import fcntl
from contextlib import contextmanager

from shared import config


@contextmanager
def single_run(name: str):
    """True for the one run that holds the lock file `name`, beside the database. The system drops it when the process ends,
    however it ends."""
    with open(config.db_path().with_name(name), "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            ours = True
        except OSError:          # held by another run, or the disk cannot lock: either way the work is not done
            ours = False
        yield ours
