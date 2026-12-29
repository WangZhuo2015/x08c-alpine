"""Known module names only. Never resolve a user-supplied import or executable."""
import importlib
from pathlib import Path

# route, trusted sibling repository, opt-in file flag, additional WebView cases
APPS = {
    'muse': ('twilight-muse', 'history', ('xfyun',)),
    'music': ('twilight-apple-music', 'library', ()),
    'camera': ('twilight-xiaomi-camera', 'cameras', ()),
}


def installed():
    base = Path(__file__).resolve().parent
    return tuple(key for key in APPS if (base / f'local_{key}.py').is_file())


def adapter(route):
    if route not in installed():
        raise ValueError('没有安装此应用')
    module = importlib.import_module(f'local_{route}')
    if module.API_VERSION != 1:
        raise ValueError('应用接口版本不匹配')
    return module.open_local


def cases(routes):
    names = ['home', 'keyboard']
    for route in routes:
        names.extend((route, *APPS[route][2]))
    return names
