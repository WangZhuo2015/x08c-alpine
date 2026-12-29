#!/usr/bin/env python3
"""Review reachable Git snapshots and optional index without printing matching secrets."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess

RULES = {
    'host-path': rb'/(?:Users|Volumes|private/var/folders|var/folders)/[\w.-]+/|[a-z]:\\Users\\[\w.-]+\\',
    'private-key': rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----',
    'access-key': rb'(?:gh[pousr]_|github_pat_|xox[baprs]-|sk-(?:proj-)?)[a-z0-9_-]{20,}|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b',
    'credential': rb'''(?:token|secret|password|api[_-]?key|passwd)["']?\s*[:=]\s*["'][a-z0-9_+/=.-]{16,}["']|://[^/"'\s:@]+:[^/"'\s@]+@''',
    'email': rb'\b[\w.+-]+@(?!(?:users\.)?noreply\.github\.com\b)[\w.-]+\.[a-z]{2,}\b',
    'network-id': rb'\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b|\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b',
    'lan': rb'(?<![\d.])(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2}(?![\d.])',
}
user = Path.home().name
if len(user) >= 5 and user not in ('runner', 'build', 'admin', 'ubuntu'):
    RULES['local-user'] = rb'(?<![\w])' + re.escape(os.fsencode(user)) + rb'(?![\w])'
RULES = {name: re.compile(pattern, re.I) for name, pattern in RULES.items()}
PRIVATE = re.compile(rb'(^|/)(?:\.env(?:\..*)?|\.DS_Store|\.ssh|\.aws|sdk_token|id_rsa|credentials|state|.*\.(?:pem|p8|key|p12|pfx|sqlite\d*|db|har|log|plist|pcap|xml|dylib|zip|img))($|/)', re.I)


def inspect(data, path=b''):
    issues = set()
    if path and PRIVATE.search(path):
        issues.add('private-file')
    if b'\0' in data:
        if path and not path.endswith((b'.jpg', b'.png')):
            issues.add('unexpected-binary')
        if b'Exif\0' in data or b'http://ns.adobe.com/xap' in data or (
                path.endswith(b'.png') and any(tag in data for tag in (b'eXIf', b'tEXt', b'iTXt', b'zTXt'))):
            issues.add('image-metadata')
    for name, rule in RULES.items():
        if rule.search(path) or rule.search(data):
            issues.add(name)
    # Only the reviewed image bytes (compressed data matching an email)
    # and the exact test for the LAN URL validator can skip these findings.
    if issues:
        digest = hashlib.sha256(data).hexdigest()
        if path == b'tauri-probe/dist/dusk.jpg' and digest == (
                'aab362383315cdbf94b860b2fd2cb952a0435b9321fc335987209e8e99fdbe4e'):
            issues.discard('email')
        if path == b'adapters/x08c/apps/miloco-local-test.py' and digest == (
                'd2e44a641019868b10e4c659978fafcc718ca332f868d3433fb67a729dba3c68'):
            issues.discard('lan')
    return issues


def audit(repo, staged):
    def git(*args, **kwargs):
        return subprocess.check_output(['git', *args], cwd=repo, **kwargs)
    if git('rev-parse', '--is-shallow-repository').strip() != b'false':
        raise SystemExit('Full history required')
    revisions = git('rev-list', '--all').splitlines()
    cache = {}
    failed = False
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=repo, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as cat:
        for rev in [*revisions, *([None] if staged else [])]:
            label = rev[:10].decode() if rev else 'index'
            issues = set()
            if rev:
                commit = git('cat-file', 'commit', rev)
                issues.update(inspect(commit))
                for field in (b'author', b'committer'):
                    if not re.search(rb'^'+field+rb' .+ <[^<> ]+@users\.noreply\.github\.com> \d+ [+-]\d{4}$', commit, re.M):
                        issues.add('check-identity')
                rows = git('ls-tree', '-rz', rev)
            else:
                rows = git('ls-files', '-sz')
            entries = rows.split(b'\0')[:-1]
            for row in entries:
                info, path = row.split(b'\t', 1)
                mode, kind, oid = info.split()
                if rev is None:
                    oid, stage = kind, oid
                    if stage != b'0':
                        issues.add('unmerged')
                if mode not in (b'100644', b'100755', b'120000'):
                    issues.add('unsupported-entry')
                    continue
                if (mode, oid, path) not in cache:
                    cat.stdin.write(oid+b'\n')
                    cat.stdin.flush()
                    actual, typ, length = cat.stdout.readline().split()
                    if actual != oid or typ != b'blob':
                        raise SystemExit('Missing blob')
                    data = cat.stdout.read(int(length))
                    if cat.stdout.read(1) != b'\n':
                        raise SystemExit('Invalid Git stream')
                    findings = inspect(data, path)
                    if mode == b'120000' and (path, data) != (b'twilight/web/dusk.jpg', b'../../tauri-probe/dist/dusk.jpg'):
                        findings.add('unexpected-link')
                    cache[mode, oid, path] = findings
                if cache[mode, oid, path]:
                    issues.update(f'{oid[:10].decode()}/{why}' for why in cache[mode, oid, path])
            print(label, len(entries), 'files', ', '.join(sorted(issues)) or 'PASS')
            failed |= bool(issues)
        cat.stdin.close()
    return failed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('repos', nargs='*', type=Path)
    cli.add_argument('--staged', action='store_true')
    cli.add_argument('--binary', type=Path)
    args = cli.parse_args()
    failed = False
    for i, repo in enumerate(args.repos or [Path.cwd()], 1):
        print('Repository', i)
        failed |= audit(repo, args.staged)
    if args.binary:
        data = args.binary.read_bytes()
        # Compiled dependencies contain example addresses and upstream emails.
        issues = [name for name in ('host-path', 'local-user', 'private-key', 'access-key')
                  if name in RULES and RULES[name].search(data)]
        print('Executable', ', '.join(issues) or 'PASS')
        failed |= bool(issues)
    raise SystemExit(int(failed))


if __name__ == '__main__':
    main()
