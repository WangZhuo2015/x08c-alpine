"""Exercise staging, forced failure and recovery only in a private scratch tree."""
import hashlib
import os
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch


def require(value):
    if not value:
        raise RuntimeError('overlay check')


def kiosk_update(api,scope,delivery,source,digest):
    marker=delivery/'enabled'
    target=delivery/'bin/apple-music'
    original=target.read_bytes()
    candidate=delivery.parent/'patch'
    script=candidate/'x08/twilight/bin/apple-music'
    script.parent.mkdir(parents=True)
    script.write_bytes(original+b'\n# test the next cold launch\n')
    script.chmod(0o755)
    listing=candidate/'files.sha256'
    old=(source/'files.sha256').read_bytes()
    hexdigest=lambda data:hashlib.sha256(data).hexdigest()
    new=old.replace(hexdigest(original).encode(),hexdigest(script.read_bytes()).encode())
    require(new!=old)
    changed=hexdigest(new)
    other=old.splitlines()[0][:64]
    require(other!=hexdigest(original).encode())
    bad=new.replace(other,b'0'*64)
    listing.write_bytes(bad)
    try:
        api['replace_music'](delivery,candidate,hexdigest(bad))
    except RuntimeError as exc:
        require('kiosk-only' in str(exc))
    else:
        raise RuntimeError('unrelated change accepted')
    listing.write_bytes(new)
    for operation in (target,delivery/'files.sha256',marker):
        fired=[]
        def interrupt(path,data,mode):
            api['publish'](path,data,mode)
            if not fired and path==operation:
                fired.append(True)
                raise OSError('write failed')
        with patch.dict(scope,publish=interrupt):
            try:
                api['replace_music'](delivery,candidate,changed)
            except OSError:
                require(fired)
            else:
                raise RuntimeError('missing simulated failure')
        require(marker.read_text().strip()==digest and target.read_bytes()==original)
        api['staged'](delivery,digest)
    with target.open('rb') as running:
        api['replace_music'](delivery,candidate,changed)
        require(running.read()==original)
        require(marker.read_text().strip()==changed and target.read_bytes()==script.read_bytes())
    api['replace_music'](delivery,candidate,changed)
    api['staged'](delivery,changed)
    api['replace_music'](delivery,source,digest)
    require(marker.read_text().strip()==digest and target.read_bytes()==original)
    api['staged'](delivery,digest)
    print('music-only activation, in-flight seat, failure recovery and reverse update OK')


def ui_update(api,scope,delivery,digest,feature):
    """Use the real release as a base, keeping all writes in the test tree."""
    candidate=delivery.parent/(feature+'-ui-patch')
    reverse=delivery.parent/(feature+'-ui-undo')
    files=api[feature.upper()+'_BUNDLE'] | (set() if feature in ('camera','interaction') else api['LIBRARY'])
    listing=candidate/'files.sha256'
    original=(delivery/'files.sha256').read_bytes()
    sha=lambda data:hashlib.sha256(data).hexdigest()
    changed=original
    for name in files:
        if name in api['LIBRARY'] and not (delivery/'bin'/Path(name).name).exists():
            continue
        src=delivery/Path(name).relative_to('x08/twilight')
        for stage in (candidate,reverse):
            (stage/name).parent.mkdir(parents=True,exist_ok=True)
            stage.chmod(0o700)
        os.link(src,reverse/name)
        data=src.read_bytes()
        newer=data+(b'\n// transaction check\n' if name.endswith('.js') else b'\n# transaction check\n')
        (candidate/name).write_bytes(newer)
        (candidate/name).chmod(src.stat().st_mode&0o777)
        changed=changed.replace(sha(data).encode(),sha(newer).encode())
    (reverse/'files.sha256').write_bytes(original)
    def update(root,source,value):
        api['ui_bundle'](root,source,value,feature)
    marker=delivery/'enabled'
    def intact():
        require(marker.read_text().strip()==digest)
        require(not (candidate/'previous').exists())
        api['staged'](delivery,digest)
    untouched=delivery/'service'/dict(camera='music.py',music='camera.py',media='voice.py',interaction='preview.py')[feature]
    checks=[untouched]
    if feature in ('camera','interaction'):
        checks.extend(delivery/'bin'/Path(name).name for name in api['LIBRARY'])
    for path in checks:
        if not path.exists():
            continue
        unrelated=sha(path.read_bytes()).encode()
        bad=changed.replace(unrelated,b'0'*64)
        require(bad!=changed)
        listing.write_bytes(bad)
        try:
            update(delivery,candidate,sha(bad))
        except RuntimeError as exc:
            require(f'not a {feature} bundle' in str(exc))
        else:
            raise RuntimeError('unrelated change accepted')
        intact()
    if feature in ('camera','media'):
        decoder=candidate/'x08/twilight/bin/live-view'
        data=decoder.read_bytes()
        decoder.write_bytes(b'invalid decoder')
        bad=changed.replace(sha(data).encode(),sha(decoder.read_bytes()).encode())
        listing.write_bytes(bad)
        try:
            update(delivery,candidate,sha(bad))
        except RuntimeError as exc:
            require('not ARM64' in str(exc))
        else:
            raise RuntimeError('non-executable decoder accepted')
        intact()
        decoder.write_bytes(data)
    listing.write_bytes(changed)
    new=sha(changed)
    def reject(where,version):
        if where==delivery and version==new:
            raise OSError('failed after swap')
        return api['staged'](where,version)
    def no_swap(a,b):
        raise OSError('failed before swap')
    for operation,fn in [('exchange',no_swap),('staged',reject)]:
        with patch.dict(scope,{operation:fn}):
            try:
                update(delivery,candidate,new)
            except OSError as exc:
                require('failed ' in str(exc))
            else:
                raise RuntimeError('missing failed swap')
        intact()
    binary=delivery/'bin/twilight'
    inode=untouched.stat().st_ino
    with binary.open('rb') as handle:
        update(delivery,candidate,new)
        require(marker.read_text().strip()==new)
        require(os.fstat(handle.fileno()).st_ino==(candidate/'previous/bin/twilight').stat().st_ino)
        require(os.fstat(handle.fileno()).st_ino!=binary.stat().st_ino)
    api['staged'](candidate/'previous',digest)
    api['staged'](delivery,new)
    update(delivery,candidate,new)
    update(delivery,reverse,digest)
    require(marker.read_text().strip()==digest and untouched.stat().st_ino==inode)
    api['staged'](delivery,digest)
    api['staged'](reverse/'previous',new)
    print(feature,'UI swap, interrupted update, live file handles and rollback OK')


def test(module,source,digest):
    api=runpy.run_path(str(module))
    scope=api['stage'].__globals__
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        apps=root/'apps'
        apps.mkdir(mode=0o700)
        orig={'x08':b'previous launcher'}
        (apps/'apple-music').write_bytes(b'original player')
        for name,raw in orig.items():
            (apps/name).write_bytes(raw)
            (apps/name).chmod(0o755)
        previous={k:hashlib.sha256(v).hexdigest() for k,v in orig.items()}
        with patch.dict(scope,BASE=root,R8=previous):
            def prior():
                require((apps/'apple-music').read_bytes()==b'original player')
                for name,raw in orig.items():
                    require((apps/name).read_bytes()==raw)
            try:
                api['stage'](source,'0'*64)
            except RuntimeError:
                pass
            else:
                raise RuntimeError('bad digest accepted')
            api['stage'](source,digest)
            prior()
            delivery=root/'twilight'
            marker=delivery/'enabled'
            fail=[True]
            def fail_marker(path,data,mode):
                if path==marker and fail[0]:
                    fail[0]=False
                    raise OSError('interrupted')
                api['publish'](path,data,mode)
            with patch.dict(scope,publish=fail_marker):
                try:
                    api['switch'](delivery,digest,True)
                except OSError:
                    pass
                else:
                    raise RuntimeError('failure injection')
            prior()
            require(not marker.exists())
            api['switch'](delivery,digest,True)
            require(marker.is_file())
            require((apps/'apple-music').read_bytes()==b'original player')
            require((delivery/'bin/apple_player.py').is_file())
            for name in orig:
                require((apps/name).read_bytes()==(source/'x08/apps'/name).read_bytes())
            kiosk_update(api,scope,delivery,source,digest)
            for feature in ('music','camera','media','interaction'):
                ui_update(api,scope,delivery,digest,feature)
            api['switch'](delivery,digest,False)
            prior()
            require(not marker.exists())
            release=delivery/'service/home.py'
            release.write_bytes(b'changed')
            try:
                api['switch'](delivery,digest,True)
            except RuntimeError:
                pass
            else:
                raise RuntimeError('damaged release accepted')
            prior()
            print('staging, rollback, failed activation and version gates OK')


if __name__=='__main__':
    test(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
