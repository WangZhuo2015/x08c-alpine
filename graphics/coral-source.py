"""Verify Coral d51d089 sources by Git tree and stable SHA-256 before staging.

Gitiles timestamps each tar entry, so independent downloads of the same
directory have different gzip checksums. No tar metadata is installed.
"""
import argparse
from hashlib import sha1, sha256
from pathlib import Path
import re
import tarfile

# Commit d51d089ea374565aa06342dd4eba8ba77011b27f, directories
# drivers/media/platform/{mtk-vcodec-mt8167,mtk-vpu}, and
# drivers/misc/mediatek/gpu/gpu_rgx/m1.11_5516664.
ARCHIVES = {
    'mtk-vcodec-mt8167.tgz': ('7aff9c56bb8e269431729d6e0116a8293156c2fe',
                             '6711d7d5db8fd7ff7d4a4ab5528a733df07df7068f572197937d36bef3eeaf57', 30),
    'mtk-vpu.tgz': ('49b49880bf5d6a5f846fc503a54e8142bc7ea75a',
                    'c8723c3e4883bda5410c54cba237180e7854e9b67da8a9861b169fed5fcb2809', 6),
    'gpu.tgz': ('89aa701f2e1796d6b2cb88d716620d51fd117ed2',
                'cf622e4772405cf87aef3a9ed945ccd76d068cf6da0de311a025826ff35c7f02', 437),
}
HEADER = 'mtk_vcu_controls.h'
HEADER_SHA256 = '88d82ca2c08d2d233b64f7462540343c4f6a0368b2e92b14992b1de24452de54'


def git_id(kind, raw):
    return sha1(kind + b' ' + str(len(raw)).encode() + b'\0' + raw).digest()


def tree_id(entries):
    def visit(directory):
        parts = []
        for name, node in directory.items():
            folder = isinstance(node, dict)
            kind = b'40000 ' if folder else b'100644 '
            oid = visit(node) if folder else git_id(b'blob', node)
            parts.append((name + (b'/' if folder else b''), kind + name + b'\0' + oid))
        return git_id(b'tree', b''.join(value for _, value in sorted(parts)))

    root = {}
    for path, data in entries.items():
        directory = root
        *parents, name = path.encode('ascii').split(b'/')
        for part in parents:
            directory = directory.setdefault(part, {})
            if not isinstance(directory, dict):
                raise ValueError('file used as directory')
        if name in directory:
            raise ValueError('conflicting paths')
        directory[name] = data
    return visit(root).hex()


def content_hash(entries):
    h = sha256()
    for name, data in sorted(entries.items()):
        h.update(name.encode('ascii') + b'\0' + sha256(data).digest())
    return h.hexdigest()


def verified(path):
    tree, checksum, count = ARCHIVES[path.name]
    files, seen, folders = {}, set(), set()
    total = 0
    with tarfile.open(path, 'r:gz') as archive:
        for item in archive:
            name = item.name
            if (len(seen) >= 512 or name in seen or len(name) > 256 or
                    not re.fullmatch(r'[A-Za-z0-9_@+./-]+', name) or
                    any(part in ('', '.', '..') for part in name.split('/'))):
                raise ValueError('invalid archive path or count')
            seen.add(name)
            if item.isdir() and not item.size:
                folders.add(name)
                continue
            total += item.size
            if (item.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or
                    item.mode & 0o7777 != 0o644 or item.issparse() or
                    not 0 <= item.size <= 1 << 20 or total > 10 << 20):
                raise ValueError('unexpected entry ' + name)
            files[name] = archive.extractfile(item).read()
    parents = {p.as_posix() for name in files for p in Path(name).parents}
    if len(files) != count or not folders <= parents or tree_id(files) != tree:
        raise ValueError('unexpected source tree for ' + path.name)
    if content_hash(files) != checksum:
        raise ValueError('unexpected source checksum for ' + path.name)
    print(path.name, len(files), 'files, verified', tree)
    return files


def stage(dest, entries):
    dest.mkdir()
    for name, data in entries.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as out:
            out.write(data)
        target.chmod(0o644)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive_dir', type=Path)
    parser.add_argument('--stage', choices=['video', 'gpu'],
                        help='install checked sources under the current kernel tree')
    args = parser.parse_args()
    if args.stage != 'gpu':
        header = (args.archive_dir / HEADER).read_bytes()
        if sha256(header).hexdigest() != HEADER_SHA256:
            raise ValueError('unexpected VCU header')
        sources = {name: verified(args.archive_dir / (name + '.tgz'))
                   for name in ('mtk-vcodec-mt8167', 'mtk-vpu')}
        if args.stage:
            with (Path('include/uapi/linux') / HEADER).open('xb') as f:
                f.write(header)
            for name, files in sources.items():
                stage(Path('drivers/media/platform') / name, files)
    if args.stage != 'video':
        files = verified(args.archive_dir / 'gpu.tgz')
        if args.stage:
            stage(Path('drivers/gpu/x08'), files)


if __name__ == '__main__':
    main()
