"""Boot the supervisor over a socket pair, without a display, SDK or network."""
import socket
import sys
from pathlib import Path
from unittest.mock import patch

tw = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(tw/'service'), str(tw.parent/'apps')]
import supervisor
import home

expected = set(sys.argv[1:])
left, right = socket.socketpair()
with left, right, patch.object(home,'ROOT',tw.parent), patch.object(home,'_wifi',return_value=False), \
        patch.object(home,'_level',return_value=None), patch.object(home,'_watching',return_value=False), \
        patch.object(home,'_present',return_value=False):
    backend = supervisor.Backend(left)
    try:
        assert set(backend.dispatch('shell.ready',{})['apps']) == expected
        backend.dispatch('shell.page', {'page':'home'})
        assert backend.dispatch('home.status',{})['desktop'] == 'twilight'
        for name in supervisor.MODULES.keys()-expected:
            try:
                backend.dispatch('shell.page', {'page':name})
            except ValueError:
                assert backend.page == 'home'
            else:
                raise AssertionError('missing route opened')
        assert bool(backend.music) == ('music' in expected)
        assert bool(backend.portrait) == ('muse' in expected)
    finally:
        backend.close()
print('PASS supervisor composition', sorted(expected))
