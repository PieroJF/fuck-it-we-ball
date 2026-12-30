"""Private, atomic JSON records for the local FIWB journal."""

from contextlib import contextmanager
import errno
try:
    import fcntl
except ImportError:  # The dispatcher can still import other commands on non-POSIX hosts.
    fcntl = None
import json
import os
from pathlib import Path
import stat
import uuid


class JournalError(Exception):
    """A predictable error code safe to return to the caller."""


def state_path(override):
    if override is not None:
        if not isinstance(override, str) or not Path(override).is_absolute() or "\0" in override:
            raise JournalError("invalid_request")
        return Path(override)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local")) / "fuck-it-we-ball"
    xdg_state = os.environ.get("XDG_STATE_HOME")
    parent = Path(xdg_state) if xdg_state and Path(xdg_state).is_absolute() else Path.home() / ".local/state"
    return parent / "fuck-it-we-ball"


def check_private(fd, *, directory=False):
    info = os.fstat(fd)
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    maximum_mode = 0o700 if directory else 0o600
    if not expected_type(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & ~maximum_mode:
        raise JournalError("storage_error")
    if not directory and info.st_nlink != 1:
        raise JournalError("storage_error")


@contextmanager
def open_state(path, *, create=False):
    if os.name == "nt":
        from .journal_windows import open_directory

        with open_directory(path, create) as directory:
            yield directory
        return
    if fcntl is None:
        raise JournalError("unsupported_platform")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        if create:
            raise
        yield None
        return
    try:
        check_private(fd, directory=True)
        yield fd
    finally:
        os.close(fd)


def open_file(directory, name, flags):
    if os.name == "nt":
        return directory.open(name, flags)
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory)
    try:
        check_private(fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


@contextmanager
def locked(directory, name):
    fd = open_file(directory, name, os.O_CREAT | os.O_RDWR)
    try:
        if os.name == "nt":
            directory.lock(fd)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read_record(directory, name):
    try:
        fd = open_file(directory, name, os.O_RDONLY)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, encoding="utf-8") as stream:
        try:
            state = json.load(stream)
        except (ValueError, RecursionError) as error:
            raise JournalError("corrupt_state") from error
    if not isinstance(state, dict):
        raise JournalError("corrupt_state")
    return state


def write_record(directory, name, state):
    temporary = f".{uuid.uuid4().hex}.tmp"
    fd = open_file(directory, temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=True, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "nt":
            directory.replace(temporary, name)
        else:
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
    finally:
        try:
            if os.name == "nt":
                directory.remove(temporary)
            else:
                os.unlink(temporary, dir_fd=directory)
        except OSError as error:
            if error.errno != errno.ENOENT:
                raise


def list_records(directory):
    return directory.list() if os.name == "nt" else os.listdir(directory)
