"""No installation or network. Validate the lock and isolation of common libs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import runpy

base = Path(__file__).resolve().parents[1]
installer = runpy.run_path(str(base/'install-runtime.py'))
packages = installer['data'](base/'webkit-debian-arm64.json', installer['MANIFEST'])
system = installer['data'](base.parent/'apps/apple-debian-arm64.json', installer['BASE_LOCK'])
assert not (packages.keys() & system.keys())
assert packages['libwebkit2gtk-4.1-0'][0]['Version'] == packages['libjavascriptcoregtk-4.1-0'][0]['Version']
for spec, prefix in packages.values():
    assert prefix in installer['DEBIAN']
    assert spec['Filename'].startswith('pool/') and '..' not in spec['Filename']
    assert spec['Filename'].endswith(('_all.deb', '_arm64.deb'))

with TemporaryDirectory() as d:
    root = Path(d).resolve()
    source, runtime = root/'source', root/'runtime'
    for name in ['usr/lib/plain.so', 'usr/share/info', 'usr/share/glib-2.0/schemas/gschemas.compiled',
                 'home/music/private', 'opt/browser', 'etc/passwd']:
        item = source/name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(b'local')
    (source/'usr/lib/lib.so').symlink_to('plain.so')
    def test_stat(file):
        return file.lstat()
    with patch.dict(installer['copy_system'].__globals__,trusted=test_stat):
        installer['copy_system'](source, runtime)
        assert set(str(p.relative_to(runtime)) for p in runtime.rglob('*') if p.is_file()) == {
            'usr/lib/plain.so','usr/lib/lib.so','usr/share/info'}
        assert (runtime/'usr/lib/lib.so').samefile(source/'usr/lib/plain.so')
        (source/'usr/lib/escape').symlink_to('../../../etc/passwd')
        try:
            installer['copy_system'](source, root/'other')
        except ValueError:
            pass
        else:
            raise AssertionError('accepted symlink traversal')
print('PASS Debian locks, shared libraries, profile exclusion and symlink boundary')
