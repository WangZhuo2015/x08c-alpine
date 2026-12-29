"""Offline regression tests. Run with python3 -B wifi-test.py and Pillow."""
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from PIL import ImageFont

import wifi_ui as ui
import wifi_local as wifi


@lru_cache(maxsize=24)
def face(size):
    for path in ('/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc',
                 '/System/Library/Fonts/STHeiti Light.ttc',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


class SimulatedRadio(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        # Never read device configuration or invoke live networking programs.
        radio = patch.multiple(wifi, CONFIG=root/'config', SAVED=root/'saved',
                               LEASE_PID=root/'lease', cli=Mock(return_value=b'OK'),
                               dhcp=Mock(), subprocess=Mock(), time=Mock())
        radio.start()
        self.addCleanup(radio.stop)
        wifi.CONFIG.write_bytes(b'previous')
        wifi.SAVED.write_bytes(b'previous')
        self.associated = {b'wpa_state': b'COMPLETED', b'ssid': b'example'}

    def test_scan(self):
        sample = br'''header
aa	2412	-51	[WPA2-PSK-CCMP]	cafe\x20A
bb	2437	-65	[RSN-PSK-CCMP]	cafe A
cc	2462	-42	[ESS]	cafe A
dd	2412	-41	[WPA2-SAE-CCMP]	new
ee	2412	-66	[RSN-SAE+PSK-CCMP]	mixed
ff	2412	-34	[WPA-PSK]	old
gg	5200	-30	[WPA2-PSK-CCMP]	5GHz
hh	2412	-51	[WPA2-PSK-CCMP]	\x00\x00
ii	2412	-51	[WPA2-PSK-CCMP]	123456789012345678901234567890123
xx	2412	?	[ESS]	malformed
'''
        wifi.cli.side_effect = [b'PONG', b'FAIL-BUSY', sample]
        self.assertEqual(wifi.scan(), [(b'cafe A', -51, True), (b'mixed', -66, True),
                                       (b'old', -34, False), (b'new', -41, False)])
        self.assertEqual(wifi.raw_name(br'\xe4\xb8\xad\\\t'), '中\\\t'.encode())

    def test_validation(self):
        for ssid in (b'', b'\0'*4, b'x'*33, 'wrong type'):
            with self.assertRaises(ValueError):
                wifi.profile(ssid, 'a'*8)
        for value in ('a'*7, 'a'*64, 'a'*10+'\n', '。'*9):
            with self.assertRaises(ValueError):
                wifi.profile(b'test', value)
        self.assertIn(b' ssid='+b'78'*32+b'\n', wifi.profile(b'x'*32, 'a'*63))

    def test_rollback(self):
        for state in ({}, self.associated, {b'ip_address': b'192.0.2.1'},
                      {**self.associated, b'ssid': b'other', b'ip_address': b'192.0.2.1'}):
            with patch.object(wifi, 'state', side_effect=[self.associated]+[state]*16):
                msg = wifi.join(b'example', 'a'*8)
            self.assertFalse(msg.startswith('已连接'))
            self.assertEqual(wifi.CONFIG.read_bytes(), b'previous')
            self.assertEqual(wifi.SAVED.read_bytes(), b'previous')
            wifi.cli.assert_called_with('reconfigure')

    def test_association_timeout(self):
        with patch.object(wifi, 'state', return_value={}):
            self.assertIn('失败', wifi.join(b'example', 'a'*8))
        self.assertEqual(wifi.CONFIG.read_bytes(), b'previous')
        self.assertEqual(wifi.SAVED.read_bytes(), b'previous')
        wifi.dhcp.assert_not_called()

    def test_first_connection(self):
        wifi.SAVED.unlink()
        with patch.object(wifi, 'state', return_value=self.associated):
            self.assertIn('正在等待', wifi.join(b'example', 'a'*8))
        self.assertEqual(wifi.CONFIG.read_bytes(), wifi.SAVED.read_bytes())

    def test_save_on_success(self):
        with patch.object(wifi, 'state', return_value={**self.associated, b'ip_address': b'192.0.2.1'}):
            self.assertIn('已获取', wifi.join(b'example', 'X'*8))
        self.assertEqual(wifi.CONFIG.read_bytes(), wifi.SAVED.read_bytes())
        self.assertNotIn(b'X'*8, wifi.SAVED.read_bytes())
        for path in (wifi.SAVED, wifi.CONFIG):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn('XXXXXXXX', str(wifi.cli.call_args_list))


class TouchUI(unittest.TestCase):
    def setUp(self):
        self.backend = Mock()
        self.backend.status.return_value = b'3'
        self.backend.scan.return_value = [(str(i).encode(), -60, i!=0) for i in range(7)]
        self.s = ui.Settings(lambda im: setattr(self, 'image', im), face, self.backend)
        self.s.work()
        self.s.busy = True
        self.s.handle(None)

    def press(self, key):
        rect, = [rect for rect, action in self.s.keys if action == key]
        x, y, w, h = rect
        self.s.not_before = 0
        return self.s.handle((x+w//2, y+h//2))

    def test_paging_and_back(self):
        self.assertEqual(self.image.size, (1280, 800))
        self.assertEqual(self.s.items[0][0], b'3')
        self.assertFalse(any(k in (b'3', b'0', 'prev') for r,k in self.s.keys))
        self.press('next')
        self.press(b'6')
        self.press('a')
        self.press('back')
        self.assertEqual(self.s.password, '')
        self.assertEqual(self.s.page, 1)
        self.press('prev')
        self.assertEqual(self.press('back'), 'exit')

    def test_keyboard(self):
        self.press(b'1')
        self.assertNotIn('join', dict(self.s.keys).values())
        for key in ('shift', 'A', 'symbols', '\\', '"', ' ', 'erase', 'symbols', 'Z'):
            self.press(key)
        self.assertEqual(self.s.password, 'A\\"Z')
        self.s.password = 'X'*63
        self.s.edit(False)
        before = self.image.tobytes()
        self.press('A')
        self.assertEqual(len(self.s.password), 63)
        self.s.password = 'B'*63
        self.s.edit(False)
        self.assertEqual(before, self.image.tobytes())
        self.assertIn('join', dict(self.s.keys).values())
        chars = ''.join(ui.LETTERS + ui.SYMBOLS)
        self.assertEqual(set(chars+chars.upper()+' '), set(map(chr, range(32,127))))

    def test_regions_and_privacy(self):
        # Only the masked field and (on an enabled-state change) join button
        # should reach the region presenter, including on the reverse transition.
        calls = []
        def show(im):
            self.image = im
            calls.append('full')
        def region(im,x,y):
            self.image.paste(im,(x,y))
            calls.append((x,y,im.width,im.height))
        show.region = region
        self.s.show = show
        self.press(b'1')
        cache = self.s.keyboard.tobytes()
        reference = ui.Settings(lambda im:setattr(self,'full',im),face,self.backend)
        reference.items,reference.ssid = self.s.items,self.s.ssid
        reference.edit()
        for key in ['a']*9+['erase']*9:
            calls.clear()
            previous = len(self.s.password)
            self.press(key)
            length = len(self.s.password)
            reference.password = 'B'*length
            reference.edit(False)
            self.assertEqual(self.full.tobytes(),self.image.tobytes())
            self.assertEqual(self.s.keys,reference.keys)
            self.assertEqual(cache,self.s.keyboard.tobytes())
            self.assertNotIn('full',calls)
            self.assertEqual(len(calls),1+int((previous>=8)!=(length>=8)))
            self.assertLess(sum(w*h for _,_,w,h in calls),1280*80)
        for key in ('shift','symbols','symbols'):
            calls.clear()
            self.press(key)
            self.assertEqual(calls,['full'])
            self.assertTrue(all(w>=64 and h>=64 and x>=0 and y>=0 and
                                x+w<=1280 and y+h<=800 for (x,y,w,h),_ in self.s.keys))

    def test_empty_busy_and_results(self):
        self.s.items = []
        self.s.active = None
        self.s.networks()
        empty = self.image.tobytes()
        self.s.networks(ui.SCAN_ERROR)
        self.assertNotEqual(empty,self.image.tobytes())
        self.assertEqual([k for _,k in self.s.keys],['back','refresh'])
        with patch.object(ui.threading,'Thread'):
            self.press('refresh')
            self.assertEqual(self.s.handle((82,72)),'exit')
            self.s.ssid = bytes(range(32))
            self.s.start(True)
            self.assertFalse(self.s.keys)
            self.assertIsNone(self.s.handle((82,72)))
        for hint in ui.RESULTS:
            self.s.busy = True
            self.s.result.put(([],None,hint))
            self.s.handle(None)
            self.assertFalse(self.s.busy)
            self.assertEqual(self.image.size,(1280,800))

    def test_ssid(self):
        self.assertTrue(ui.title(b'\xff\n').startswith('HEX'))
        text = ui.fit('W'*29+'312', face(28), 671)
        self.assertLessEqual(face(28).getlength(text), 671)
        self.assertTrue(text.endswith('312'))

    def test_error_privacy(self):
        self.backend.join.side_effect = ValueError('private detail')
        self.s.work(b'2', 'X'*8)
        items, active, hint = self.s.result.get_nowait()
        self.assertNotIn('private detail', hint)
        self.assertIn(hint, ui.RESULTS)

    def test_return_destinations(self):
        with patch.object(ui.Settings, 'start', lambda s: s.networks()), \
                patch.object(ui.Settings, 'display', lambda s, image: s.show(image)):
            frames = []
            ui.run([(82,72)], frames.append, face, self.backend)
            ui.run([(82,72)], frames.append, face, self.backend, return_to='桌面')
            self.assertEqual(len(frames), 2)
            self.assertNotEqual(frames[0].tobytes(), frames[1].tobytes())


if __name__ == '__main__':
    unittest.main()
