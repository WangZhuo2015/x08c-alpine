"""Stage only link inputs and X11 client libraries from checksummed Debian packages."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
PINS = {
    'link': '815ff53523cca70739f72b7207692ee90b836b071046a15da5eba68ad50837d5',
    'x11': '775ed5edfedc7e32c63460cc6675656a0c1ee577d8f1966a7e541c9f6478ce14',
}
CLIENT = {
    'libGLX_mesa.so.0.0.0': 'libGLX_mesa.so.0',
    'libXxf86vm.so.1.0.0': 'libXxf86vm.so.1',
    'libxcb-glx.so.0.0.0': 'libxcb-glx.so.0',
    'libxcb-randr.so.0.1.0': 'libxcb-randr.so.0',
}
LINK = frozenset(('libc libdl libpthread libutil libm librt libgcc_s libcairo libcairo-gobject '
                  'libpango-1.0 libgdk_pixbuf-2.0 libglib-2.0 libgio-2.0 libgobject-2.0 libgdk-3 '
                  'libgtk-3 libjavascriptcoregtk-4.1 libwebkit2gtk-4.1 libsoup-3.0 libatk-1.0').split())


def manifest():
    items = {}
    for label, digest in PINS.items():
        raw = (HERE / (label + '-debian-arm64.json')).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('manifest ' + label)
        items.update(json.loads(raw))
    return items


def verify(path, spec):
    if not path.is_file() or path.stat().st_size != int(spec['Size']):
        return False
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(262144), b''):
            h.update(block)
    return h.hexdigest() == spec['SHA256']


def fetch(name, spec, base, root, cache):
    dest = root / (name + '.deb')
    if cache:
        for filename in (Path(spec['Filename']).name, dest.name):
            found = cache / filename
            if verify(found, spec):
                return found
    if not verify(dest, spec):
        subprocess.run(['curl', '-fsSL', '--retry', '2', '--max-time', '120',
                        '--proto', '=https', base + spec['Filename'], '-o', dest], check=True)
        if not verify(dest, spec):
            raise ValueError(name)
    return dest


def payload(stream):
    if stream.read(8) != b'!<arch>\n':
        raise ValueError('ar')
    while True:
        header = stream.read(60)
        if len(header) != 60:
            raise ValueError('data')
        size = int(header[48:58])
        if header.startswith(b'data.tar'):
            return tarfile.open(fileobj=stream, mode='r|*')
        stream.seek(size + size % 2, 1)


def target(p, root, out):
    if p.is_absolute() or '..' in p.parts:
        raise ValueError(p)
    if str(p).startswith('usr/lib/linux/uapi/arm64/asm/'):
        return root / 'debroot/usr/include/aarch64-linux-gnu/asm' / p.name
    if str(p).startswith('usr/include/'):
        if str(p).startswith('usr/include/aarch64-linux-gnu/asm/'):
            return None
        return root / 'debroot' / p
    if str(p.parent) not in ('usr/lib/aarch64-linux-gnu', 'lib/aarch64-linux-gnu'):
        return None
    if p.name in CLIENT:
        return out / CLIENT[p.name]
    if p.name in ('Scrt1.o', 'crti.o', 'crtn.o'):
        return root / 'debroot/usr/lib/aarch64-linux-gnu' / p.name
    if p.name == 'ld-linux-aarch64.so.1':
        return root / 'lib' / p.name
    lib = re.fullmatch(r'(lib[\w+.-]+?)\.so\.[\d.]+', p.name)
    if lib and lib[1] in LINK:
        return root / 'lib' / (lib[1] + '.so')
    return None


def prepare(root, out, cache=None):
    def install(item):
        name, (spec, base) = item
        file = fetch(name, spec, base, root, cache)
        with file.open('rb') as f, payload(f) as tar:
            for row in tar:
                if not row.isfile():
                    continue
                path = target(Path(row.name), root, out)
                if path is None:
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(row) as src, path.open('wb') as dst:
                    shutil.copyfileobj(src, dst, 262144)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(install, manifest().items()))
    for name in CLIENT.values():
        if not (out / name).is_file():
            raise FileNotFoundError(name)


if __name__ == '__main__':
    source = os.environ.get('X08C_INPUT_CACHE')
    prepare(Path(os.environ['Z']), Path(os.environ['OUT']), Path(source) if source else None)
