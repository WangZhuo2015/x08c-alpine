"""X08C input and WPA2 RPCs. Device modules are imported only on first use."""
from contextlib import ExitStack
import re
from threading import Lock


# Only the known public results of wifi_local.join may reach the WebView.
_JOIN_RESULTS = (
    '无线服务未能加载配置', '连接失败，请检查密码和信号',
    '已连接，已获取 IP 地址', '已连接 Wi-Fi，正在等待 IP 地址',
    '未获取 IP 地址，已恢复原配置',
)
_SCAN_ERROR = '扫描失败，请稍后重新扫描'
_JOIN_ERROR = '未能确认连接结果，请重新扫描'
_IME_ERROR = '拼音暂不可用，请重试或保留原文'


def _name(raw):
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= 32 or not raw.strip(b'\0'):
        return ''
    # Reserve the display prefix too, so a printable SSID cannot impersonate
    # the hex display of another one. Never decode a client-supplied hex name.
    try:
        text = raw.decode('utf-8')
        if text.isprintable() and not text.startswith('HEX  '):
            return text
    except UnicodeDecodeError:
        pass
    return 'HEX  ' + raw.hex(' ')


def _other_security(radio):
    # scan() only reports WPA2-PSK eligibility. Inspect cached flags for the
    # lock icon on unsupported rows, without initiating another scan.
    secured = set()
    try:
        lines = radio.cli('scan_results').splitlines()
    except Exception:
        # Do not discard a good scan when ancillary flags are unavailable.
        # These rows remain disabled regardless of the lock icon.
        return secured
    for line in lines[1:]:
        fields = line.split(b'\t', 4)
        if len(fields) != 5 or not fields[1].isdigit() or not 2400 < int(fields[1]) < 2500:
            continue
        if re.search(rb'\[(?:WPA|RSN|WEP|OWE|SAE|DPP)', fields[3]):
            secured.add(radio.raw_name(fields[4]))
    return secured


class Keyboard:
    def __init__(self):
        self._radio = Lock()
        self._networks = {}
        self._ime = Lock()
        self._state = Lock()
        self._generation = 0
        self._idle = None
        self._closed = False

    def call(self, op, args):
        if not isinstance(args, dict) or self._closed:
            raise ValueError('输入与配网服务不可用')
        if op == 'ime.close' and not args:
            self._release()
            return None
        if op in ('ime.query', 'ime.commit'):
            raw = args.get('raw')
            if (not isinstance(raw, str) or not re.fullmatch("[a-z][a-z']{0,27}", raw)
                    or "''" in raw):
                raise ValueError('拼音格式无效')
            index = args.get('index')
            if op == 'ime.commit':
                if set(args) != {'raw', 'index'} or type(index) is not int or not 0 <= index < 150:
                    raise ValueError('请重新选择候选词')
            elif set(args) != {'raw'}:
                raise ValueError('拼音格式无效')
            try:
                return self._input(raw, index)
            except Exception:
                raise ValueError(_IME_ERROR) from None
        if op == 'wifi.list' and not args:
            with self._radio:
                self._networks.clear()
                try:
                    return self._scan()
                except Exception:
                    self._networks.clear()
                    raise ValueError(_SCAN_ERROR) from None
        if op == 'wifi.connect' and set(args) == {'ssid', 'password'}:
            with self._radio:
                name, password = args['ssid'], args['password']
                item = self._networks.get(name) if isinstance(name, str) else None
                if not item or not item[2] or self._closed:
                    raise ValueError('请重新扫描并选择支持的网络')
                if not isinstance(password, str) or not re.fullmatch('[ -~]{8,63}', password):
                    raise ValueError('密码需为 8 至 63 位可打印英文字符')
                try:
                    import wifi_local
                    # Only this call sees the password. The original backend
                    # owns the radio configuration, DHCP and rollback.
                    hint = wifi_local.join(item[0], password)
                    return self._snapshot(wifi_local, hint if hint in _JOIN_RESULTS else _JOIN_ERROR)
                except Exception:
                    raise ValueError(_JOIN_ERROR) from None
        raise ValueError('不支持的操作')

    def _scan(self):
        import wifi_local
        if self._closed:
            raise ValueError()
        rows = wifi_local.scan()
        others = _other_security(wifi_local) if any(not ok for _, _, ok in rows) else set()
        for raw, level, supported in rows:
            name = _name(raw)
            if name and type(level) is int:
                self._networks[name] = (raw, level, supported, supported or raw in others)
        return self._snapshot(wifi_local, '')

    def _snapshot(self, radio, hint):
        connected = _name(radio.status())
        networks = []
        for name, (_, level, supported, secure) in self._networks.items():
            # Scale the radio's RSSI from -100..-50 dBm to 0..100%.
            signal = max(0, min(100, 2 * (level + 100))) if level < 0 else 0
            networks.append(dict(ssid=name, signal=signal, supported=supported,
                                 secure=secure, connected=name == connected))
        return dict(connected=connected, networks=networks, hint=hint)

    def _input(self, raw, index):
        # Take the worker out of the idle slot while it is in use. ime.close
        # can then detach immediately, even during a native dictionary call.
        with self._state:
            generation = self._generation
        import muse_compose
        with self._ime:
            with self._state:
                if generation != self._generation or self._closed:
                    raise ValueError()
                idle, self._idle = self._idle, None
            stack, ask = idle or (ExitStack(), None)
            with stack:
                if ask is None:
                    ask = stack.enter_context(muse_compose.keyboard())
                # Rebind the raw spelling and choose atomically. Other requests
                # may have replaced the worker's candidate table since the query.
                words = ask(raw)
                if not isinstance(words, list) or not all(isinstance(w, str) and w for w in words):
                    raise ValueError()
                result = words
                if index is not None:
                    if index >= len(words) or generation != self._generation:
                        raise ValueError()
                    result = ask(index)
                    if type(result) is not int or not 0 < result <= len(raw):
                        raise ValueError()
                with self._state:
                    if generation != self._generation or self._closed:
                        raise ValueError()
                    self._idle = stack.pop_all(), ask
                return result

    def _release(self):
        with self._state:
            self._generation += 1
            idle, self._idle = self._idle, None
        if idle:
            try:
                idle[0].close()
            except Exception:
                raise ValueError(_IME_ERROR) from None

    def close(self):
        self._closed = True
        self._release()
