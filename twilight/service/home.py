"""Local X08C desktop state. No UI, account access, network requests or mixer I/O."""
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time

try:
    import volume_control as volume
except ModuleNotFoundError as exc:
    if exc.name != 'volume_control':
        raise
    volume = None


ROOT = Path('/x08')
CARRIER = Path('/sys/class/net/wlan0/carrier')
ROUTES = Path('/proc/net/route')
WATCH = Path('/run/x08-watch')
MIOT_SESSION = Path('/var/lib/x08-miot/session.json')


def _wifi():
    # Association alone is not enough while DHCP is still obtaining an address.
    try:
        if CARRIER.read_bytes().strip() != b'1':
            return False
        with ROUTES.open('rb') as routes:
            for row in routes:
                fields = row.split()
                if fields[:2] != [b'wlan0', b'00000000'] or len(fields) < 8:
                    continue
                if fields[7] == b'00000000' and int(fields[3], 16) & 1:
                    return True
    except (OSError, ValueError):
        pass
    return False


def _watching():
    # Legacy camera watcher holds an exclusive lock. An old file alone is stale.
    try:
        with WATCH.open('rb') as stream:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def _present(path):
    try:
        return path.is_file()
    except OSError:
        return False


def _preferences():
    try:
        prefs = json.loads((ROOT / 'desktop.json').read_bytes())
        if isinstance(prefs, dict):
            return prefs
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def _save_preferences(prefs):
    pending = None
    try:
        with tempfile.NamedTemporaryFile(dir=ROOT, prefix='.desktop-', delete=False) as stream:
            pending = Path(stream.name)
            stream.write(json.dumps(prefs, allow_nan=False).encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(ROOT / 'desktop.json')
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _level():
    try:
        value = volume.status()
        if type(value) is int and 0 <= value <= 100:
            return value
    except (OSError, ValueError):
        pass
    return None


def _set_level(value):
    try:
        volume.set_level(value)
    except (OSError, ValueError):
        raise ValueError('音量调节失败，请重试') from None
    # The WebView sends committed values, never individual slider moves.
    # Save the shared live level, including any intervening physical key press.
    try:
        volume.save()
    except (OSError, ValueError):
        raise ValueError('音量已调节，重启后可能恢复原音量') from None


def _music_card(source):
    if not isinstance(source, dict) or source.get('active') is not True or source.get('available') is not True:
        return None
    status = source.get('status')
    if status not in ('Playing', 'Paused', 'Stopped'):
        return None
    card = {'status': status}
    for key in ('title', 'artist'):
        text = source.get(key)
        card[key] = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]', ' ',
                           text[:960]).strip() if isinstance(text, str) else ''
    for key in ('canPlay', 'canPause', 'canNext', 'canPrevious'):
        card[key] = source.get(key) is True
    for key in ('position', 'length'):
        seconds = source.get(key)
        card[key] = seconds if type(seconds) in (int, float) and 0 <= seconds <= 604800 else None
    return card


def timer_value():
    # Shared with the original Linux desktop. Positive is an absolute
    # deadline, negative stores paused seconds, zero clears the timer.
    try:
        return int((ROOT/'timer').read_text())
    except (ValueError,OSError):
        return 0


def set_timer(action):
    prior=timer_value()
    now=int(time.time())
    if action=='clear':
        value=0
    elif action=='pause' and prior>now:
        value=now-prior
    elif action=='resume' and prior<0:
        value=now-prior
    elif type(action) is int and 0<action<2**53-now:
        value=now+action
    else:
        raise ValueError('计时器状态已变化')
    with tempfile.NamedTemporaryFile(dir=ROOT,prefix='.timer-',mode='w',delete=False) as stream:
        temp=Path(stream.name)
        try:
            stream.write(str(value)+'\n')
            stream.flush()
            os.fsync(stream.fileno())
            temp.replace(ROOT/'timer')
        finally:
            temp.unlink(missing_ok=True)


class Home:
    def __init__(self, music_status, platform=None, enabled=('muse','music','camera')):
        self.enabled = frozenset(enabled)
        if platform is None and volume is None:
            raise RuntimeError("A desktop adapter is required")
        self._platform = platform
        self._music_status = music_status
        self._lock = threading.Lock()
        self._closed = False

    def call(self, op, args):
        if not isinstance(args, dict):
            raise ValueError('桌面参数无效')
        with self._lock:
            if self._closed:
                raise ValueError('桌面服务已关闭')
            if op == 'home.prefs' and args.keys()=={'timer'}:
                try:
                    set_timer(args['timer'])
                except OSError:
                    raise ValueError('计时器未能保存，请重试') from None
            elif op == 'home.prefs':
                style = args.keys()=={'desktop'} and args['desktop'] in ('twilight','muse')
                if not style and (args.keys() != {'night', 'twelve'} or any(type(v) is not bool for v in args.values())):
                    raise ValueError('桌面设置无效')
                prefs = _preferences()
                prefs.update(args)
                try:
                    _save_preferences(prefs)
                except (OSError, ValueError, RecursionError):
                    raise ValueError('桌面设置未能保存，请重试') from None
            elif op == 'home.volume':
                value = args.get('value')
                if args.keys() != {'value'} or type(value) is not int or not 0 <= value <= 100:
                    raise ValueError('音量应为 0 到 100 的整数')
                if self._platform:
                    self._platform.set_level(value)
                else:
                    _set_level(value)
            elif op != 'home.status' or args:
                raise ValueError('不支持此桌面操作')

        # A slow player must not block writes or cause a late poll to publish
        # the volume or preferences from before a concurrent change.
        try:
            music = _music_card(self._music_status())
        except Exception:
            music = None
        with self._lock:
            if self._closed:
                raise ValueError('桌面服务已关闭')
            prefs = _preferences()
            return {
                'timer': timer_value(),
                'desktop': 'muse' if 'muse' in self.enabled and prefs.get('desktop')=='muse' else 'twilight',
                'night': prefs.get('night') is True,
                'twelve': prefs.get('twelve') is True,
                **(self._platform.status() if self._platform else {
                    'wifi': _wifi(),
                    'paired': 'muse' in self.enabled and _present(ROOT / 'muse/state/pairing.json'),
                    'camera': 'camera' in self.enabled and (_present(ROOT / 'camera/pair.json') or _watching()),
                    'direct': 'camera' in self.enabled and _present(MIOT_SESSION),
                    'volume': _level(),
                }),
                'music': music,
                'now': time.time_ns() // 1_000_000,
            }

    def close(self):
        with self._lock:
            self._closed = True
