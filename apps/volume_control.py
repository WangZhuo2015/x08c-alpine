"""X08C master attenuation. No mixer writes or audio-server access by root."""
import contextlib
import fcntl
import os
from pathlib import Path
import stat
import tempfile

LIVE=Path('/run/x08-volume')
SAVED=Path('/x08/volume')
OWNER=0
STEP=5


def _read(path):
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:return None
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=OWNER or info.st_mode&0o022:
            raise PermissionError('unsafe volume setting')
        raw=os.read(fd,5).rstrip(b'\n')
        if info.st_size>4 or not raw.isdigit() or int(raw)>100:
            raise ValueError('invalid volume')
        return int(raw)
    finally:os.close(fd)


def status():
    """Read the most recent level, with unity only on an unconfigured system."""
    try:
        value=_read(LIVE)
        if value is None:value=_read(SAVED)
        return 100 if value is None else value
    except (OSError,ValueError):return 0


@contextlib.contextmanager
def _lock():
    if os.geteuid()!=OWNER:raise PermissionError('volume writer')
    fd=os.open(str(LIVE)+'.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=OWNER or info.st_mode&0o022:
            raise PermissionError('unsafe volume lock')
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:os.close(fd)


def _put(path,value,durable=False):
    fd,tmp=tempfile.mkstemp(prefix='.volume-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(f'{value}\n'.encode('ascii'))
            out.flush()
            os.fchmod(fd,0o644)
            if durable:os.fsync(fd)
        os.replace(tmp,path)
        if durable:
            folder=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
            try:os.fsync(folder)
            finally:os.close(folder)
    finally:
        with contextlib.suppress(FileNotFoundError):os.unlink(tmp)


def _adjust(delta,value=None):
    with _lock():
        old=status()
        value=max(0,min(100,old+delta if value is None else value))
        if value!=old:_put(LIVE,value)
        return value


def set_level(value):
    """Set an absolute level using the same serialization as physical keys."""
    if type(value) is not int:raise ValueError('integer volume required')
    return _adjust(0,value)


def increase():
    return _adjust(STEP)


def decrease():
    return _adjust(-STEP)


def save():
    """Persist the latest shared level after a quiet interval, never per repeat."""
    with _lock():
        try:value=_read(LIVE)
        except ValueError as exc:raise OSError('invalid live volume') from exc
        if value is None:return status()
        try:prior=_read(SAVED)
        except ValueError:prior=None
        if value!=prior:_put(SAVED,value,True)
        return value
