"""Exercise archive verification offline against pinned driver inputs."""
import io
from pathlib import Path
import runpy
import sys
import tarfile
import tempfile

verify = runpy.run_path(str(Path(__file__).with_name('coral-source.py')))['verified']
src = Path(sys.argv[1])
for name in ('gpu.tgz', 'mtk-vcodec-mt8167.tgz', 'mtk-vpu.tgz'):
    verify(src / name)
files = verify(src / 'mtk-vpu.tgz')
with tempfile.TemporaryDirectory() as td:
    archive = Path(td) / 'mtk-vpu.tgz'
    for change in ('repack', 'content', 'rename', 'missing', 'symlink', 'duplicate', 'mode', 'escape'):
        with tarfile.open(archive, 'w:gz') as out:
            for i, (name, raw) in enumerate(reversed(list(files.items()))):
                info = tarfile.TarInfo(name)
                info.mtime = 100000 + i
                if not i:
                    if change == 'content':
                        raw = raw[:-1] + bytes([raw[-1] ^ 1])
                    if change == 'rename':
                        info.name += '.bak'
                    if change == 'missing':
                        continue
                    if change == 'symlink':
                        info.type = tarfile.SYMTYPE
                        info.linkname = '../outside'
                        raw = b''
                    if change == 'mode':
                        info.mode = 0o755
                    if change == 'escape':
                        info.name = '../outside'
                info.size = len(raw)
                out.addfile(info, io.BytesIO(raw))
                if change == 'duplicate' and not i:
                    out.addfile(info, io.BytesIO(raw))
        try:
            result = verify(archive)
        except ValueError:
            if change == 'repack':
                raise
        else:
            if change != 'repack' or result != files:
                raise RuntimeError(change)
print('PASS changed timestamps and order, refused 7 source or metadata changes')
