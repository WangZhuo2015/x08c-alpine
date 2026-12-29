#!/usr/bin/env python3
"""Compose an isolated source tree. Only the board build includes device adapters."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
APPS = ('twilight-muse', 'twilight-apple-music', 'twilight-xiaomi-camera')


def overlay(source, dest):
    # Never copy an ignored profile, generated output or an untracked local
    # export into Tauri's embedded frontend. Use working copies of tracked files.
    root = next(parent for parent in (source, *source.parents) if (parent/'.git').exists())
    files = subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().split('\0')
    allowed = {root / name for name in files if name}
    copy_tree(source, dest, allowed)


def copy_tree(source, dest, allowed):
    for item in sorted(source.iterdir()):
        if item.name in {'.git', '.gitignore', '.DS_Store', '__pycache__', 'target', 'gen', 'out', '.venv'}:
            continue
        if item not in allowed and not any(p.is_relative_to(item) for p in allowed):
            continue
        out = dest / item.name
        if item.is_symlink():
            if item != ROOT / 'twilight/web/dusk.jpg' or item.resolve() != ROOT/'tauri-probe/dist/dusk.jpg':
                raise ValueError(f'unexpected symlink: {item}')
            shutil.copyfile(item, out)
        elif item.is_dir():
            out.mkdir(exist_ok=True)
            copy_tree(item, out, allowed)
        elif out.exists():
            if item.name != 'package.json' or item.read_bytes() != out.read_bytes():
                raise ValueError(f'conflicting sources: {item} and {out}')
        else:
            shutil.copy(item, out)


def compose(dest, board):
    if board:
        overlay(ROOT, dest)
    else:
        twilight = dest / 'twilight'
        for part in ('web', 'src-tauri', 'tests', 'mac'):
            (twilight / part).mkdir(parents=True)
            overlay(ROOT / 'twilight' / part, twilight / part)
        (twilight / 'service').mkdir()
        (dest / 'apps').mkdir()
        shutil.copy(ROOT / 'apps/twilight_ui.py', dest / 'apps')
        shutil.copy(ROOT / 'twilight/service/home.py', twilight / 'service')
    for name in APPS:
        repo = ROOT.parent / name
        if not repo.is_dir():
            raise SystemExit(f'Missing sibling checkout: {repo}')
        for section in ('twilight', 'apps'):
            if (repo / section).is_dir():
                (dest / section).mkdir(exist_ok=True)
                overlay(repo / section, dest / section)
        if board:
            overlay(repo / 'adapters/x08c', dest)
            (dest/'licenses').mkdir(exist_ok=True)
            shutil.copyfile(repo/'LICENSE',dest/'licenses'/(name+'.txt'))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('command', choices=['mac', 'check', 'test', 'assemble'])
    cli.add_argument('--page', choices=['home', 'muse', 'music', 'camera','wifi'], default='home')
    cli.add_argument('--output', type=Path)
    cli.add_argument('--history', type=Path)
    cli.add_argument('--library', type=Path)
    cli.add_argument('--cameras', type=Path)
    args = cli.parse_args()
    if args.command != 'mac' and (args.history or args.cameras or args.library or args.page != 'home'):
        cli.error('only mac accepts input files or a start page')
    if args.command == 'assemble':
        if not args.output or any(args.output.resolve().is_relative_to(p) for p in [ROOT, *(ROOT.parent/a for a in APPS)]):
            cli.error('specify a new --output folder outside this checkout')
        args.output.mkdir()
        compose(args.output, True)
        return
    with tempfile.TemporaryDirectory(prefix='twilight-') as tmp:
        dest = Path(tmp)
        test = args.command == 'test'
        compose(dest, test)
        tw = dest / 'twilight'
        if test:
            subprocess.run(['node','--test',*sorted((tw/'tests').glob('*.test.mjs'))],check=True)
            for name in ('home_service','keyboard_service','muse_service','xfyun_test','camera_service',
                         'preview_service','music_service','catalog_service','runtime'):
                print(name,flush=True)
                subprocess.run([sys.executable,'-B',tw/'tests'/(name+'.py')],check=True,cwd=dest)
            for case in ('viewport_test','highres_test','output_test'):
                subprocess.run(['cc','-O2','-pthread',tw/'tests'/(case+'.c'),'-o',dest/case],check=True)
                subprocess.run([dest/case],check=True)
            lib = dest/'scan.dylib'
            subprocess.run(['cc','-O2','-dynamiclib',tw/'graphics/scan.c','-o',lib],check=True)
            subprocess.run([sys.executable,'-B',tw/'tests/panel_test.py',lib],check=True)
            return
        sys.path.insert(0, str(tw/'mac'))
        from desktop import launch
        target = Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'twilight/src-tauri/target')).resolve()
        launch(tw, target, args)


if __name__ == '__main__':
    main()
