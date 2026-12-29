"""Offline tests for the X08C keyboard adapter. Run with python3 -B."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE / 'service'), str(BASE.parent / 'apps')]
from keyboard import Keyboard
import muse_compose
import wifi_local as wifi


class ServiceTest(unittest.TestCase):
    def setUp(self):
        # Use the original scan, association and rollback code but never
        # start a process, read a device profile or write configuration.
        self.responses = {'ping': b'PONG', 'scan': b'OK', 'status': b'',
                          'scan_results': br'''header
aa	2412	-45	[WPA2-PSK-CCMP]	\xe4\xb8\xad
bb	2437	-75	[RSN-SAE+PSK-CCMP]	\xff
cc	2462	-82	[WPA2-PSK-CCMP]	HEX  ff
dd	2462	-110	[ESS]	open
ee	2462	-51	[WPA2-SAE-CCMP]	sae
ff	5200	-30	[WPA2-PSK-CCMP]	5GHz
gg	2412	-39	[ESS]	\xff
hh	2412	-60	[WPA2-PSK-CCMP]	\x00
'''}
        self.cli = Mock(side_effect=lambda op: self.responses.get(op, b'OK'))
        self.writes = Mock()
        self.profile = Mock()
        self.profile.read_bytes.return_value = b'old configuration'
        radio = patch.multiple(wifi, CONFIG=self.profile, SAVED=Mock(), dhcp=Mock(),
                               write_private=self.writes, cli=self.cli, time=Mock(), subprocess=Mock())
        radio.start()
        self.addCleanup(radio.stop)
        self.opened = self.closed = 0
        self.ask = Mock(side_effect=self.dictionary)
        engine = patch.object(muse_compose, 'keyboard', self.worker)
        engine.start()
        self.addCleanup(engine.stop)
        self.service = Keyboard()
        self.call = self.service.call
        self.addCleanup(self.service.close)
        self.cli.assert_not_called()
        self.assertEqual(self.opened, 0)

    @contextmanager
    def worker(self):
        self.opened += 1
        try:
            yield self.ask
        finally:
            self.closed += 1

    @staticmethod
    def dictionary(value):
        if type(value) is int:
            return [6, 2][value]
        return {"ni'hao": ['你好', '你'], 'hao': ['好']}.get(value, [])

    def test_query_commit_and_close(self):
        self.call('ime.close', {})
        self.assertEqual(self.opened, 0)
        self.assertEqual(self.call('ime.query', {'raw': "ni'hao"}), ['你好', '你'])
        self.assertEqual(self.call('ime.query', {'raw': 'hao'}), ['好'])
        for index, length in enumerate([6, 2]):
            self.assertEqual(self.call('ime.commit', {'raw': "ni'hao", 'index': index}), length)
            self.assertEqual([c.args[0] for c in self.ask.call_args_list[-2:]], ["ni'hao", index])
        self.assertEqual(self.call('ime.query', {'raw': 'w' * 28}), [])
        self.call('ime.close', {})
        self.call('ime.close', {})
        self.assertEqual((self.opened, self.closed), (1, 1))
        self.call('ime.query', {'raw': 'hao'})
        self.service.close()
        self.assertEqual((self.opened, self.closed), (2, 2))
        with self.assertRaises(ValueError):
            self.call('ime.query', {'raw': 'hao'})

    def test_validation_worker_failure_and_restart(self):
        for raw in ('', None, "'ni", 'a' * 29, 'NI', "ni''hao", '你好', 'ni\n'):
            with self.assertRaises(ValueError):
                self.call('ime.query', {'raw': raw})
        for index in (-1, 150, True, '1', None):
            with self.assertRaises(ValueError):
                self.call('ime.commit', {'raw': 'hao', 'index': index})
        with self.assertRaises(ValueError):
            self.call('ime.query', {'raw': 'hao', 'password': 'private'})
        self.assertEqual(self.opened, 0)
        with self.assertRaises(ValueError):
            self.call('ime.commit', {'raw': 'hao', 'index': 1})
        self.ask.assert_called_once_with('hao')
        for answer in (TimeoutError('private'), 'private', [None], ['']):
            self.ask.side_effect = [answer]
            with self.assertRaises(ValueError) as error:
                self.call('ime.query', {'raw': 'hao'})
            self.assertNotIn('private', str(error.exception))
        for used in (0, 4, True, '1'):
            self.ask.side_effect = [['好'], used]
            with self.assertRaises(ValueError):
                self.call('ime.commit', {'raw': 'hao', 'index': 0})
        self.assertEqual(self.opened, self.closed)
        self.ask.side_effect = self.dictionary
        self.assertEqual(self.call('ime.query', {'raw': 'hao'}), ['好'])

    def test_close_during_query(self):
        started, resume = Event(), Event()

        def blocked(raw):
            started.set()
            resume.wait(3)
            return ['好']

        self.ask.side_effect = blocked
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(self.call, 'ime.query', {'raw': 'hao'})
            try:
                self.assertTrue(started.wait(1))
                pool.submit(self.call, 'ime.close', {}).result(1)
                self.assertFalse(future.done())
            finally:
                resume.set()
            with self.assertRaises(ValueError):
                future.result(1)
        self.assertEqual(self.closed, 1)
        self.ask.side_effect = self.dictionary
        self.assertEqual(self.call('ime.query', {'raw': 'hao'}), ['好'])
        self.assertEqual(self.opened, 2)

    def test_scan_and_connect(self):
        self.responses['status'] = br'wpa_state=COMPLETED' + b'\n' + br'ssid=\xe4\xb8\xad'
        data = self.call('wifi.list', {})
        self.assertEqual(data['connected'], '中')
        rows = {n['ssid']: n for n in data['networks']}
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows['中'], dict(ssid='中', signal=100, supported=True,
                                        connected=True, secure=True))
        self.assertEqual(rows['HEX  ff']['signal'], 50)
        self.assertTrue(rows['HEX  ff']['supported'])
        self.assertFalse(rows['open']['secure'])
        self.assertFalse(rows['open']['supported'])
        self.assertEqual(rows['open']['signal'], 0)
        self.assertTrue(rows['sae']['secure'])
        self.assertFalse(rows['sae']['supported'])
        self.assertIn('HEX  ' + b'HEX  ff'.hex(' '), rows)
        self.writes.assert_not_called()
        self.responses['status'] = b'wpa_state=COMPLETED\nssid=\\xff\nip_address=192.0.2.1'
        password = ' 8x&$!A '
        data = self.call('wifi.connect', {'ssid': 'HEX  ff', 'password': password})
        self.assertEqual(data['connected'], 'HEX  ff')
        self.assertEqual(data['hint'], '已连接，已获取 IP 地址')
        self.assertEqual([n['ssid'] for n in data['networks'] if n['connected']], ['HEX  ff'])
        self.assertEqual(self.writes.call_count, 2)
        for call in self.writes.call_args_list:
            self.assertIn(b' ssid=ff\n', call.args[1])
            self.assertNotIn(password.encode(), call.args[1])
        self.assertNotIn(password, str(self.cli.call_args_list))
        self.assertNotIn(password, json.dumps(data))
        self.assertEqual(self.opened, 0)

    def test_wifi_rejection_and_rollback(self):
        valid = {'ssid': '中', 'password': 'A' * 63}
        with self.assertRaises(ValueError):
            self.call('wifi.connect', valid)
        self.call('wifi.list', {})
        for name in ('other', 'open', 'sae', '5GHz', None, [], 'HEX  01'):
            with self.assertRaises(ValueError):
                self.call('wifi.connect', dict(valid, ssid=name))
        for password in (None, 'a' * 7, 'x' * 64, 'x' * 8 + '\n', '密' * 8):
            with self.assertRaises(ValueError):
                self.call('wifi.connect', dict(valid, password=password))
        self.writes.assert_not_called()
        data = self.call('wifi.connect', valid)
        self.assertEqual(data['connected'], '')
        self.assertIn('连接失败', data['hint'])
        self.writes.assert_called_with(self.profile, b'old configuration')
        self.assertEqual(self.opened, 0)

    def test_missing_optional_flags_and_binary_name(self):
        binary = bytes(range(32))
        with patch.object(wifi, 'scan', return_value=[(binary, -69, True), (b'other', -81, False)]), \
                patch.object(wifi, 'status', return_value=None), \
                patch.object(wifi, 'cli', side_effect=OSError('private')):
            data = self.call('wifi.list', {})
        name = 'HEX  ' + binary.hex(' ')
        self.assertEqual(data['networks'][0]['ssid'], name)
        self.assertFalse(data['networks'][1]['supported'])
        with patch.object(wifi, 'join', return_value='已连接 Wi-Fi，正在等待 IP 地址') as join, \
                patch.object(wifi, 'status', return_value=binary):
            result = self.call('wifi.connect', {'ssid': name, 'password': '12345678'})
        join.assert_called_once_with(binary, '12345678')
        self.assertEqual(result['connected'], name)
        self.assertIn('等待 IP', result['hint'])

    def test_private_errors_and_stale_scan(self):
        valid = {'ssid': '中', 'password': 'private!'}
        self.call('wifi.list', {})
        with patch.object(wifi, 'join', return_value='private!'):
            self.assertNotIn('private', json.dumps(self.call('wifi.connect', valid)))
        with patch.object(wifi, 'join', side_effect=ValueError('private!')):
            with self.assertRaises(ValueError) as err:
                self.call('wifi.connect', valid)
            self.assertNotIn('private', str(err.exception))
        self.cli.side_effect = RuntimeError('private!')
        with self.assertRaises(ValueError) as err:
            self.call('wifi.list', {})
        self.assertNotIn('private', str(err.exception))
        with patch.object(wifi, 'join') as join, self.assertRaises(ValueError):
            self.call('wifi.connect', valid)
        join.assert_not_called()


if __name__ == '__main__':
    unittest.main()
