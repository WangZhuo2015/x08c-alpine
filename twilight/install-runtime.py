"""Install the pinned Debian user-space libraries, never the application's data.

Run as the X08C installer, not from a WebView. No chroot package scripts. A
temporary tree is atomically promoted only after loading all mandatory ELFs.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
COMMON = HERE if (HERE / 'apple-debian-arm64.json').is_file() else HERE.parent / 'apps'
BASE = Path('/x08/apple-runtime')
OUT = Path('/x08/twilight-runtime')
MANIFEST = '8fbbf7f50f44f85b3b2f785611e922288d31a2e4be5305fa630852965d90b0cc'
BASE_LOCK = '767a0fcb931423199cd15270afdec10306df23038b4754df41b8b832ca7c5534'
DEBIAN = ('https://deb.debian.org/debian/', 'https://deb.debian.org/debian-security/')
LIB = Path('usr/lib/aarch64-linux-gnu')
UID = 60938


def check(ok, name):
    if not ok:
        raise ValueError(name)


def trusted(item):
    st = item.lstat()
    check(st.st_uid == 0 and (stat.S_ISLNK(st.st_mode) or not st.st_mode & 0o022), item)
    return st


def data(path, sha):
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == sha, path.name)
    return json.loads(raw)


def copy_system(source, target):
    # Only immutable package data. The independent hardlinks also survive
    # replacement or removal of the music runtime. Never modify these in place.
    for parent in ('usr/lib', 'usr/share'):
        sub = source / parent
        check(stat.S_ISDIR(trusted(sub).st_mode), parent)
        for item in sub.rglob('*'):
            rel = item.relative_to(source)
            dst = target / rel
            mode = trusted(item).st_mode
            if stat.S_ISLNK(mode):
                link = os.readlink(item)
                check(not link.startswith('/') and (item.parent / link).resolve().is_relative_to(source), rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.symlink_to(link)
            elif stat.S_ISDIR(mode):
                dst.mkdir(parents=True, exist_ok=True)
            else:
                check(stat.S_ISREG(mode), rel)
                if item.name == 'gschemas.compiled':
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.link(item, dst)


def extract(deb, root, ar_data):
    with deb.open('rb') as f:
        ar_data(f)
        with tarfile.open(fileobj=f, mode='r|*', bufsize=262144) as archive:
            for row in archive:
                name = row.name.removeprefix('./')
                if not name or row.isdir():
                    continue
                if name.startswith('lib/'):
                    name = 'usr/' + name
                if not name.startswith(('usr/lib/', 'usr/libexec/', 'usr/share/')) and name not in (
                        'usr/bin/bwrap', 'usr/bin/xdg-dbus-proxy'):
                    continue
                if name.startswith(('usr/share/doc/', 'usr/share/locale/', 'usr/share/man/',
                                    'usr/share/bug/', 'usr/share/lintian/', 'usr/share/iso-codes/')):
                    continue
                rel = Path(name)
                check('..' not in rel.parts, rel)
                file = root / rel
                check(file.parent.resolve().is_relative_to(root), rel)
                file.parent.mkdir(parents=True, exist_ok=True)
                if row.issym():
                    dest = row.linkname
                    if dest.startswith('/'):
                        dest = os.path.relpath(root / dest[1:], file.parent)
                    check((file.parent / dest).resolve().is_relative_to(root), rel)
                    if file.is_symlink() and os.readlink(file) == dest:
                        continue
                    file.symlink_to(dest)
                elif row.isfile():
                    with archive.extractfile(row) as src, file.open('xb') as out:
                        shutil.copyfileobj(src, out, 262144)
                    file.chmod(0o755 if row.mode & 0o111 else 0o644)
                elif row.islnk():
                    orig = (root / row.linkname.removeprefix('./')).resolve()
                    check(orig.is_relative_to(root) and orig.is_file(), rel)
                    os.link(orig, file)
                else:
                    raise ValueError(rel)


def configure(root, uid):
    for folder in ('dev','etc/fonts','proc','tmp','sys','run','home/twilight',
                   'var/cache','usr/share/fonts','usr/lib/x08','var/tmp','var/run'):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for file, link in [('lib','usr/lib'), ('bin','usr/bin'),
                       ('usr/lib/ld-linux-aarch64.so.1','aarch64-linux-gnu/ld-linux-aarch64.so.1')]:
        path = root / file
        if not path.is_symlink():
            path.symlink_to(link)
        check(path.resolve().is_relative_to(root), file)
    etc = root / 'etc'
    (etc / 'passwd').write_text('root:x:0:0:root:/root:/bin/false\n'
        f'twilight:x:{uid}:{uid}:Twilight:/home/twilight:/bin/false\n')
    (etc / 'group').write_text(f'root:x:0:\ntwilight:x:{uid}:twilight\n')
    (etc / 'nsswitch.conf').write_text('passwd: files\ngroup: files\nhosts: files\n')
    (etc / 'hosts').write_text('127.0.0.1 localhost\n::1 localhost\n')
    (etc / 'machine-id').write_text(os.urandom(16).hex()+'\n')
    (etc / 'os-release').write_text('ID=debian\nVERSION_ID=13\n')
    (etc / 'fonts/fonts.conf').write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">'
        '<fontconfig><dir>/usr/share/fonts</dir><cachedir prefix="xdg">fontconfig</cachedir>'
        '<config><rescan><int>0</int></rescan></config></fontconfig>\n')
    schemas = root / 'usr/share/glib-2.0/schemas'
    subprocess.run(['/usr/bin/glib-compile-schemas', schemas], check=True)
    (root / 'twilight.lock').write_text(MANIFEST+'\n')


def validate(root):
    check((root / 'twilight.lock').read_text().strip() == MANIFEST, 'version')
    for name in ('usr/bin/bwrap', 'usr/bin/xdg-dbus-proxy',
                 LIB / 'webkit2gtk-4.1/WebKitWebProcess', LIB / 'webkit2gtk-4.1/WebKitNetworkProcess',
                 LIB / 'libwebkit2gtk-4.1.so.0', LIB / 'libjavascriptcoregtk-4.1.so.0'):
        target = (root / name).resolve()
        check(target.is_relative_to(root) and target.is_file(), name)
        # Explicit loader mode only inspects DT_NEEDED. Do not invoke the
        # program entry point or start the WebKit processes during this check.
        if stat.S_ISREG(trusted(target).st_mode):
            p = subprocess.run(['chroot', str(root), '/lib/ld-linux-aarch64.so.1', '--list', '/'+str(name)],
                               env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin'}, capture_output=True, timeout=18)
            check(not p.returncode and b'not found' not in p.stdout, p.stderr[:280])
    print('WebKitGTK 4.1 dependencies verified')


def install():
    check(sys.flags.optimize == 0 and os.uname().machine == 'aarch64' and not os.getuid(), 'installer only')
    if os.path.lexists(OUT):
        check(stat.S_ISDIR(trusted(OUT).st_mode), OUT)
        validate(OUT)
        return
    try:
        pwd.getpwuid(UID)
    except KeyError:
        pass
    else:
        raise RuntimeError('application UID unavailable')
    check(shutil.disk_usage(OUT.parent).free > 550 << 20, 'insufficient space')
    os.umask(0o022)
    packages = data(HERE / 'webkit-debian-arm64.json', MANIFEST)
    base = data(COMMON / 'apple-debian-arm64.json', BASE_LOCK)
    check(stat.S_ISDIR(trusted(BASE).st_mode), BASE)
    installed = json.loads((BASE/'packages.json').read_text())
    print('Debian package index',type(installed).__name__,len(installed),type(installed.get('libc6')).__name__ if isinstance(installed,dict) else '')
    check(isinstance(installed,dict) and set(installed)==set(base)
          and all(installed[k][0]['SHA256'] == v[0]['SHA256'] for k,v in base.items()), 'system lock mismatch')
    helper = runpy.run_path(str(COMMON / 'build-apple-runtime.py'))
    with tempfile.TemporaryDirectory(dir=OUT.parent, prefix='.twilight-build-') as tmp:
        root = Path(tmp)/'runtime'
        root.mkdir()
        copy_system(BASE, root)
        print('Linked verified common system libraries', flush=True)
        def obtain(name):
            meta, url = packages[name]
            check(url in DEBIAN and re.fullmatch('pool/[a-zA-Z0-9+_./~-]+', meta['Filename'])
                  and '..' not in meta['Filename'] and re.fullmatch('[a-z0-9.+-]+',name), 'bad metadata')
            cache = HERE/(name+'.deb')
            if cache.is_file():
                check(helper['digest'](cache) == meta['SHA256'], name)
                return cache
            return helper['fetch'](url+meta['Filename'], cache, meta['SHA256'], int(meta['Size']))
        with concurrent.futures.ThreadPoolExecutor(3) as jobs:
            files = list(jobs.map(obtain, packages))
        for path in files:
            extract(path, root, helper['ar_data'])
        configure(root, UID)
        validate(root)
        root.rename(OUT)
        print('Installed', len(packages), 'packages without maintainer scripts')


if __name__ == '__main__':
    install()
