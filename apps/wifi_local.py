"""On-device WPA2 Personal setup for the X08C. No credentials on the command line."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

RUNTIME = Path('/run/x08-radio')
CONFIG = RUNTIME / 'wpa.conf'
SAVED = Path('/x08/wlan/network.conf')
BASE = b'ctrl_interface=/run/wpa_supplicant\n'
LEASE_PID = RUNTIME / 'lease.pid'


def write_private(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def cli(*args):
    result = subprocess.run(['wpa_cli', '-i', 'wlan0', *args],
                            capture_output=True, check=True, timeout=3)
    return result.stdout.rstrip(b'\n')


def raw_name(text):
    # wpa_supplicant printf_encode uses backslash escapes for non-ASCII octets.
    escapes = {b'n': 10, b'r': 13, b't': 9, b'e': 27, b'"': 34, b'\\': 92}
    def decode(m):
        token = m[1]
        return bytes([int(token[1:], 16) if token.startswith(b'x') else escapes[token]])
    return re.sub(rb'\\(x[0-9a-fA-F]{2}|[nrte"\\])', decode, text)


def scan():
    if cli('ping') != b'PONG':
        raise RuntimeError('无线服务未启动')
    if cli('scan') not in (b'OK', b'FAIL-BUSY'):
        raise RuntimeError('无线扫描失败')
    time.sleep(3)
    found = {}
    for line in cli('scan_results').splitlines()[1:]:
        fields = line.split(b'\t', 4)
        if len(fields) != 5 or not fields[4]:
            continue
        try:
            frequency, level = int(fields[1]), int(fields[2])
        except ValueError:
            continue
        if not 2400 < frequency < 2500:
            continue
        name = raw_name(fields[4])
        if not 1 <= len(name) <= 32 or not name.strip(b'\0'):
            continue
        # Transition-mode APs may advertise SAE+PSK in either order.
        psk = any(b'PSK' in group.split(b'+') for group in
                  re.findall(rb'\[(?:WPA2|RSN)-([^-\]]+)', fields[3]))
        found[name] = max((psk, level), found.get(name, (False, -999)))
    return sorted([(k, level, ok) for k, (ok, level) in found.items()],
                  key=lambda item: (item[2], item[1]), reverse=True)


def state():
    return dict(row.split(b'=', 1) for row in cli('status').splitlines() if b'=' in row)


def status():
    info = state()
    if info.get(b'wpa_state') == b'COMPLETED':
        return raw_name(info.get(b'ssid', b''))
    return None


def profile(ssid, password):
    if not isinstance(ssid, bytes) or not 1 <= len(ssid) <= 32 or not ssid.strip(b'\0'):
        raise ValueError('网络名称无效，请重新扫描')
    if not isinstance(password, str) or not (8 <= len(password) <= 63 and
                                       password.isascii() and password.isprintable()):
        raise ValueError('密码需为 8 至 63 位可打印英文字符')
    key = hashlib.pbkdf2_hmac('sha1', password.encode('ascii'), ssid, 4096, 32)
    return BASE + (f'network={{\n ssid={ssid.hex()}\n key_mgmt=WPA-PSK\n'
                   f' proto=RSN\n psk={key.hex()}\n}}\n').encode('ascii')


def dhcp():
    if LEASE_PID.exists():
        pid = LEASE_PID.read_text().strip()
        path = Path('/proc') / pid / 'comm'
        if pid.isdigit() and path.exists() and path.read_text().strip() == 'udhcpc':
            import signal
            os.kill(int(pid), signal.SIGUSR1)
            return
    subprocess.Popen(['udhcpc', '-f', '-i', 'wlan0', '-p', str(LEASE_PID), '-T', '2', '-A', '8'],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def join(ssid, password):
    try:
        candidate = profile(ssid, password)
    except ValueError as e:
        return str(e)
    previous = CONFIG.read_bytes()
    saved = False
    try:
        write_private(CONFIG, candidate)
        if cli('reconfigure') != b'OK':
            return '无线服务未能加载配置'
        cli('reassociate')
        for _ in range(32):
            time.sleep(.5)
            if status() == ssid:
                break
        else:
            return '连接失败，请检查密码和信号'
        dhcp()
        for _ in range(16):
            time.sleep(.5)
            info = state()
            connected = (info.get(b'wpa_state') == b'COMPLETED' and
                         raw_name(info.get(b'ssid', b'')) == ssid)
            if connected and info.get(b'ip_address'):
                message = '已连接，已获取 IP 地址'
                break
        else:
            if not connected:
                return '连接失败，请检查密码和信号'
            if SAVED.exists():
                return '未获取 IP 地址，已恢复原配置'
            # First setup only: let udhcpc continue in the background.
            message = '已连接 Wi-Fi，正在等待 IP 地址'
        write_private(SAVED, candidate)
        saved = True
        return message
    finally:
        if not saved:
            write_private(CONFIG, previous)
            cli('reconfigure')


def start():
    write_private(CONFIG, SAVED.read_bytes() if SAVED.exists() else BASE)
    subprocess.run(['wpa_supplicant', '-B', '-Dnl80211', '-iwlan0', '-c', str(CONFIG),
                    '-P', str(RUNTIME / 'wpa.pid')], check=True, timeout=10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if SAVED.exists():
        dhcp()


if __name__ == '__main__' and sys.argv[1:] == ['--start']:
    start()
