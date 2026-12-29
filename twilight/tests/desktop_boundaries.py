"""Check lazy loading, failure isolation, retries and page-scoped access."""
from argparse import Namespace
from desktop import Desktop
from registry import APPS, installed


def denied(fn):
    try:
        fn()
    except ValueError as exc:
        assert 'private-input' not in str(exc)
        return
    raise AssertionError('unexpected success')


def validate(folder):
    args = Namespace(page='home', command='mac', **{flag: None for _, flag, _ in APPS.values()})
    host = Desktop(args, folder)
    bad = folder / 'private-input'
    bad.write_text('{')
    for name in APPS.keys() - set(installed()):
        denied(lambda: host.dispatch('shell.page', {'page': name}))
    for name in installed():
        host.inputs[name] = bad
        host.dispatch('shell.page', {'page': name})
        assert name not in host.services
        denied(lambda: host.dispatch(name+'.status', {}))
        assert name in host.errors
        host.dispatch('shell.page', {'page':'home'})
        assert host.dispatch('home.status', {})['local']
        host.inputs[name] = None
        denied(lambda: host.dispatch(name+'.status', {}))
        assert name not in host.services
        host.dispatch('shell.page', {'page':name})
        assert not host.service(name).loaded and not host.errors
        host.dispatch('shell.page', {'page':'home'})
