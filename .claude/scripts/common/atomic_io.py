"""Atomic JSON I/O and exclusive process locks for local collector runs."""

import contextlib
import fcntl
import json
import os
import tempfile
from pathlib import Path


def read_json(path, default=None):
    target = Path(path)
    if not target.is_file():
        return default
    with target.open(encoding="utf-8") as file:
        return json.load(file)


def write_json_atomic(path, value, *, indent=2):
    """Write JSON via mkstemp + fsync + os.replace so crashes never truncate the target."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False, indent=indent)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


@contextlib.contextmanager
def acquire_lock(lock_path):
    """Ensure only one committed collector run executes at a time on this machine."""
    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(f"Another collector run holds {path}; wait for it to finish") from error
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(f"{os.getpid()}\n")
            handle.flush()
            yield path
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
