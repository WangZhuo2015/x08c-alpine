"""Offline X08C desktop bridge. Uses isolated state and the real volume file adapter."""
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

TWILIGHT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TWILIGHT / 'service'), str(TWILIGHT.parent / 'apps')]
import home


class HomeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name)
        self.prefs = root / 'desktop.json'
        self.pair = root / 'muse/state/pairing.json'
        self.gateway = root / 'camera/pair.json'
        for item in (self.pair, self.gateway):
            item.parent.mkdir(parents=True)
        locations = patch.multiple(home, ROOT=root, WATCH=root / 'watch', MIOT_SESSION=root / 'session',
                                   CARRIER=root / 'carrier', ROUTES=root / 'routes')
        levels = patch.multiple(home.volume, OWNER=os.geteuid(), LIVE=root / 'live', SAVED=root / 'saved')
        for change in (locations, levels):
            change.start()
            self.addCleanup(change.stop)
        self.music = Mock(return_value=None)
        self.service = home.Home(self.music)
        self.addCleanup(self.service.close)
        self.call = self.service.call

    def status(self):
        return self.call('home.status', {})

    def test_cold_start_and_close(self):
        self.music.assert_not_called()
        with patch.object(home.time, 'time_ns', return_value=1798287841123456789):
            self.assertEqual(self.status(), {
                'now': 1798287841123, 'timer': 0, 'desktop':'twilight', 'wifi': False, 'night': False, 'twelve': False,
                'camera': False, 'direct': False, 'paired': False, 'volume': 100, 'music': None,
            })
        self.service.close()
        with self.assertRaisesRegex(ValueError, '关闭'):
            self.call('home.volume', {'value': 55})
        self.assertFalse(home.volume.LIVE.exists())

    def test_shared_timer_pause_resume_and_clear(self):
        def change(value):
            return self.call('home.prefs',dict(timer=value))['timer']
        with patch.object(home.time,'time',return_value=100):
            self.assertEqual(change(7200),7300)
        with patch.object(home.time,'time',return_value=133):
            self.assertEqual(change('pause'),-7167)
        with patch.object(home.time,'time',return_value=200):
            self.assertEqual(change('resume'),7367)
        self.assertEqual(change('clear'),0)
        self.assertEqual((self.root/'timer').read_text(),'0\n')
        with self.assertRaises(ValueError):
            change(True)

    def test_wifi_needs_link_and_default_route_on_wlan(self):
        default = b'wlan0\t00000000\t0101A8C0\t0003\t0\t0\t0\t00000000\t0\t0\t0\n'
        home.ROUTES.write_bytes(default)
        home.CARRIER.write_bytes(b'0\n')
        self.assertFalse(self.status()['wifi'])
        home.CARRIER.write_bytes(b'1\n')
        self.assertTrue(self.status()['wifi'])
        for row in (b'', b'wlan0', default.replace(b'wlan0', b'eth0'),
                    default.replace(b'0003', b'0000'), default.replace(b'00000000', b'0001A8C0')):
            home.ROUTES.write_bytes(row)
            self.assertFalse(self.status()['wifi'])

    def test_presence_changes_without_reading_credentials(self):
        for file in (self.pair, self.gateway, home.MIOT_SESSION):
            file.write_bytes(b'private-content')
        with patch.object(Path, 'read_bytes', autospec=True, side_effect=FileNotFoundError) as read:
            snapshot = self.status()
            self.assertFalse({self.pair, self.gateway, home.MIOT_SESSION} &
                             {call.args[0] for call in read.call_args_list})
        for key in ('paired', 'camera', 'direct'):
            self.assertTrue(snapshot[key])
        self.assertNotIn('private-content', json.dumps(snapshot))
        self.pair.unlink()
        self.gateway.unlink()
        home.MIOT_SESSION.unlink()
        with home.WATCH.open('wb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(self.status()['camera'])
        state = self.status()
        self.assertFalse(state['paired'] or state['camera'] or state['direct'])

    def test_preferences_roundtrip_and_atomic_failure(self):
        for content in (b'', b'\xff', b'[]', b'{"night":1,"twelve":"true"}'):
            self.prefs.write_bytes(content)
            state = self.status()
            self.assertFalse(state['night'] or state['twelve'])
        self.prefs.write_text('{"night":false,"other":7}')
        changes = {'night': True, 'twelve': True}
        updated = self.call('home.prefs', changes)
        self.assertTrue(updated['night'] and updated['twelve'])
        self.assertEqual(json.loads(self.prefs.read_bytes()), dict(changes, other=7))
        before = self.prefs.read_bytes()
        with patch.object(Path, 'replace', side_effect=OSError('/private/path')):
            with self.assertRaisesRegex(ValueError, '^桌面设置未能保存，请重试$'):
                self.call('home.prefs', {'night': False, 'twelve': False})
        self.assertEqual(self.prefs.read_bytes(), before)
        self.assertFalse(list(self.root.glob('.desktop-*')))
        self.prefs.write_text('{"twelve":true}')
        self.assertFalse(self.status()['night'])
        self.assertTrue(self.status()['twelve'])

    def test_desktop_choice_is_durable_and_independent(self):
        self.prefs.write_text('{"night":true,"twelve":true,"desktop":"unknown","other":7}')
        self.assertEqual(self.status()['desktop'],'twilight')
        self.call('home.prefs',{'desktop':'muse'})
        self.assertEqual(home.Home(lambda:None).call('home.status',{})['desktop'],'muse')
        self.assertTrue(self.status()['night'] and self.status()['twelve'])
        with self.assertRaises(ValueError):
            self.call('home.prefs',{'desktop':'unknown'})
        self.assertEqual(self.call('home.prefs',{'night':False,'twelve':True})['desktop'],'muse')
        self.assertEqual(self.call('home.prefs',{'desktop':'twilight'})['desktop'],'twilight')
        self.assertEqual(json.loads(self.prefs.read_bytes())['other'],7)

    def test_bad_commands_do_not_write(self):
        bad = [('home.status', None), ('home.status', {'other': 1}), ('other', {}),
               ('home.prefs', {'night': True}), ('home.prefs', {'night': False, 'twelve': 1}),
               ('home.prefs', {'night': False, 'twelve': False, 'extra': 1}),
               ('home.volume', {'value': 15, 'extra': 1})]
        for value in (True, -1, 101, 1.0, '10', None, [], {}):
            bad.append(('home.volume', {'value': value}))
        for op, args in bad:
            with self.subTest(op=op, args=args), self.assertRaises(ValueError):
                self.call(op, args)
        self.music.assert_not_called()
        self.assertFalse(self.prefs.exists() or home.volume.LIVE.exists() or home.volume.SAVED.exists())

    def test_volume_uses_the_shared_live_and_saved_level(self):
        for value in (0, 37, 100):
            result = self.call('home.volume', {'value': value})
            self.assertEqual(result['volume'], value)
            self.assertEqual(int(home.volume.SAVED.read_text()), value)
        home.volume.decrease()
        self.assertEqual(self.status()['volume'], 95)
        self.assertEqual(int(home.volume.SAVED.read_text()), 100)

    def test_volume_failures_are_private_and_live_state_recovers(self):
        with patch.object(home.volume, 'status', side_effect=OSError('secret')):
            self.assertIsNone(self.status()['volume'])
        for fn, msg in [('set_level', '音量调节失败，请重试'), ('save', '音量已调节，重启后可能恢复原音量')]:
            with patch.object(home.volume, fn, side_effect=OSError('secret')):
                with self.assertRaisesRegex(ValueError, '^' + msg + '$'):
                    self.call('home.volume', {'value': 58})
        self.assertEqual(self.status()['volume'], 58)

    def test_music_only_exports_active_card_fields(self):
        song = dict(active=True, available=True, title='甲\n乙', artist='丙', status='Playing',
                    length=121.5, position=17, canPause=True, canPlay=False, canPrevious=False, canNext=True,
                    hint='private-content', volume=77, canSeek=True)
        self.music.return_value = song
        card = self.status()['music']
        self.assertEqual(card, dict(title='甲 乙', artist='丙', status='Playing', position=17, length=121.5,
                                    canPause=True, canPlay=False, canPrevious=False, canNext=True))
        self.music.return_value = dict(song, status='Paused', position=float('nan'), length=float('inf'))
        paused = self.status()
        self.assertIsNone(paused['music']['position'])
        self.assertIsNone(paused['music']['length'])
        json.dumps(paused, allow_nan=False)
        for data in (None, {}, dict(song, active=False), dict(song, available=False), dict(song, status='?')):
            self.music.return_value = data
            self.assertIsNone(self.status()['music'])
        self.music.side_effect = OSError('/private/path')
        self.assertIsNone(self.status()['music'])

    def test_music_callback_does_not_hold_the_desktop_lock(self):
        entered = threading.Event()
        release = threading.Event()

        def read():
            if not entered.is_set():
                entered.set()
                release.wait(3)
            return None

        self.music.side_effect = read
        with ThreadPoolExecutor(max_workers=2) as pool:
            poll = pool.submit(self.status)
            try:
                self.assertTrue(entered.wait(1))
                update = pool.submit(self.call, 'home.volume', {'value': 30})
                self.assertEqual(update.result(timeout=1)['volume'], 30)
            finally:
                release.set()
            self.assertEqual(poll.result()['volume'], 30)


if __name__ == '__main__':
    unittest.main()
