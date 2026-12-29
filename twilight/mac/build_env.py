"""Use stable compiler paths, including in panic strings from dependencies."""
import os
from pathlib import Path
import shlex


def build_env(target):
    env = dict(os.environ, CARGO_TARGET_DIR=str(target))
    flags = env.pop('CARGO_ENCODED_RUSTFLAGS', None)
    flags = flags.split('\x1f') if flags else shlex.split(env.pop('RUSTFLAGS', ''))
    home = Path.home()
    mappings = [(home, '/home/build'), (Path(env.get('CARGO_HOME',home/'.cargo')), '/cargo'),
                (Path(env.get('RUSTUP_HOME',home/'.rustup')), '/rustup'),
                (Path('/private/var/folders'), '/tmp/build'), (Path('/var/folders'), '/tmp/build')]
    for source, label in mappings:
        for prefix in dict.fromkeys([source, source.resolve()]):
            flags.append(f'--remap-path-prefix={prefix}={label}')
    env['CARGO_ENCODED_RUSTFLAGS'] = '\x1f'.join(flags)
    return env
