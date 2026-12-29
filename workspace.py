#!/usr/bin/env python3
"""Build from tracked sources only. The Mac frontend never includes board adapters."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from twilight.mac.registry import APPS


def selected(value):
    if value == 'none':
        return ()
    keys = tuple(APPS) if value in ('all', 'auto') else tuple(value.split(','))
    if len(set(keys)) != len(keys) or set(keys) - APPS.keys():
        raise ValueError('Choose comma-separated muse,music,camera or none')
    result = []
    for key in keys:
        repo = ROOT.parent / APPS[key][0]
        if value == 'auto' and not repo.exists():
            continue
        if repo.is_symlink() or not (repo / '.git').exists():
            raise ValueError('Missing checkout for ' + key)
        result.append(key)
    return tuple(result)


def tracked(repo):
    files = subprocess.check_output(['git', 'ls-files', '-z'], cwd=repo)
    return [Path(os.fsdecode(name)) for name in files.split(b'\0') if name]


def copy_source(repo, name, out):
    source = repo / name
    if source == ROOT/'twilight/web/dusk.jpg':
        if source.resolve() != ROOT/'tauri-probe/dist/dusk.jpg':
            raise ValueError('Unexpected wallpaper link')
    elif source.resolve() != source or not source.is_file():
        raise ValueError('Only regular tracked files can be packaged')
    if out.exists():
        raise ValueError('Conflicting module output: ' + out.name)
    out.parent.mkdir(exist_ok=True, parents=True)
    shutil.copy(source, out)


def compose(dest, board, routes=None):
    routes = selected('auto') if routes is None else routes
    for name in tracked(ROOT):
        if name.name in ('.gitignore', '.gitattributes'):
            continue
        if not board and not (name.parts[:2] in (('twilight','web'), ('twilight','src-tauri'),
                                                ('twilight','tests'), ('twilight','mac')) or
                              str(name) in ('twilight/service/home.py','apps/twilight_ui.py')):
            continue
        copy_source(ROOT, name, dest/name)
    for route in routes:
        repo = ROOT.parent / APPS[route][0]
        for name in tracked(repo):
            if name.parts[:2] == ('adapters','x08c'):
                if not board:
                    continue
                rel = name.relative_to('adapters/x08c')
                if rel.parts[0] not in ('apps','twilight') or rel.parts[1] in ('src-tauri','web','mac'):
                    raise ValueError('Unexpected device adapter layout')
            elif str(name) == 'LICENSE' and board:
                rel = Path('licenses') / (repo.name + '.txt')
            elif name.parts[0] == 'apps' or name.parts[:2] in (('twilight','tests'),('twilight','service')):
                rel = name
            elif name.parts[:3] == ('twilight','web',route) or str(name) == f'twilight/mac/local_{route}.py':
                rel = name
            else:
                continue
            copy_source(repo, name, dest/rel)
        for required in (f'web/{route}/index.js', f'web/{route}/style.css', f'mac/local_{route}.py'):
            if not (dest/'twilight'/required).is_file():
                raise ValueError('Incomplete module: '+route)
    web = dest/'twilight/web'
    # Only explicitly supported frontend formats enter the Tauri executable.
    for item in web.rglob('*'):
        if item.is_file() and item.suffix not in ('.js','.css','.svg') and item.relative_to(web).as_posix() not in (
                'index.html','package.json','dusk.jpg','music/icons-license.txt'):
            raise ValueError('Unexpected frontend resource')
    index = web/'index.html'
    index.write_text(''.join(line for line in index.read_text().splitlines(True)
                             if not any(f'href="{key}/' in line for key in APPS.keys()-set(routes))))


def test_sources(dest, routes):
    tw = dest/'twilight'
    tests = tw/'tests'
    subprocess.run([sys.executable,'-B',tests/'composition.py',*routes],check=True,cwd=dest)
    subprocess.run(['node', '--test', *sorted(tests.glob('*.test.mjs'))], check=True)
    suites = ['home_service','keyboard_service','runtime']
    if 'muse' in routes:
        suites += ['muse_service','xfyun_test']
    if 'camera' in routes:
        suites += ['camera_service','preview_service']
    if 'music' in routes:
        suites += ['music_service','catalog_service']
    for name in suites:
        print(name,flush=True)
        subprocess.run([sys.executable,'-B',tests/(name+'.py')],check=True,cwd=dest)
    if 'camera' in routes:
        for case in ('viewport_test','highres_test','output_test'):
            subprocess.run(['cc','-O2','-pthread',tests/(case+'.c'),'-o',dest/case],check=True)
            subprocess.run([dest/case], check=True)
    lib = dest/'scan.dylib'
    subprocess.run(['cc','-O2','-dynamiclib',tw/'graphics/scan.c','-o',lib],check=True)
    subprocess.run([sys.executable,'-B',tests/'panel_test.py',lib],check=True)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('command', choices=['mac','check','test','assemble'])
    cli.add_argument('--apps',default='auto',help='auto, all, none or a comma-separated module list')
    cli.add_argument('--page',choices=['home','wifi',*APPS],default='home')
    cli.add_argument('--output',type=Path)
    for _, flag, _ in APPS.values():
        cli.add_argument('--'+flag,type=Path)
    args = cli.parse_args()
    try:
        routes = selected(args.apps)
    except ValueError as error:
        cli.error(str(error))
    inputs = {route for route, (_,flag,_) in APPS.items() if getattr(args,flag)}
    if args.command != 'mac' and (inputs or args.page != 'home'):
        cli.error('Only mac accepts input files or a start page')
    if inputs-set(routes) or args.page not in ('home','wifi',*routes):
        cli.error('The requested app is not in this build')
    if args.command == 'assemble':
        repos = [ROOT, *(ROOT.parent/name for name,_,_ in APPS.values())]
        if not args.output or any(args.output.resolve().is_relative_to(p) for p in repos):
            cli.error('Specify a new --output folder outside the checkouts')
        args.output.mkdir()
        compose(args.output, True, routes)
        return
    with tempfile.TemporaryDirectory(prefix='twilight-') as tmp:
        dest = Path(tmp)
        compose(dest, args.command == 'test', routes)
        if args.command == 'test':
            return test_sources(dest, routes)
        tw = dest / 'twilight'
        sys.path.insert(0, str(tw/'mac'))
        from desktop import launch
        target = Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'twilight/src-tauri/target')).resolve()
        launch(tw, target, args)


if __name__ == '__main__':
    main()
