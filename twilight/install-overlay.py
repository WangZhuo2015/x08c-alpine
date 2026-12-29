"""Install only the verified app overlay on an R8 X08C. Never restart the desktop."""
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

BASE=Path('/x08')
R8={
    'x08':'c75da99b3e5356146b8fcc819daa4b821c860cbd8af2271cb8086741195708a7',
}
PINNED={
    'apple_runtime.py':'01610c5b64099563da0635e26b3e2dc5aa4c12b880461aa78eec97f3a837cbd4',
    'panel_layers.py':'c872dc2bbaeeb928990cd6e092e07332f1cbb7c1c82cf536ebcdb0bc33a2d460',
    'volume_control.py':'0a14667c610ab2b6ce520c83344646dcb747e8eaf5fbb7b6b1aef44ccd5d6850',
    'muse_compose.py':'5838ec1662c6abc28c5cb12559ae711826f3dcd8fd2fb890539cfdd7d362c1b6',
    'muse-blit.so':'3df5ab3870e32d40ddcaf2724ac696cc9dad9cda9ffb75a08f4b6a39bbdb2e5e',
    'apple-scan.so':'f0019902eadd2b387807f4c6f320fae77ca7bf4b581d8fb3df96bf412930c9cb',
    'desktop.py':'374594aa16f0413b9327d10876fb1ebc5302c6d598cc68906c18abf31ea05650',
    'key_service.py':'6bf228c58e1af1f848725ad125c3da9ecff5028a5c8d538b52e90b09316a1710',
    'x08-native':'77236dde879a2ed44d467edb8f8b45af9117bbed31829935b1839f955ef713b9',
    'miloco_local.py':'8266ddea1e07dce1ebe59cfff6437adee713fc8d6a0b1b8b66b9f7e0d1713f9f',
    'muse.py':'3d5c138b885be147e5c685a42a9cb0a6f74abc88e8c10600ae169517e3810b07',
    'muse_avatar.py':'220811cf0573ac17436d011ab3b0204489e18a3ef688e2eb88ce5edaaaa74e62',
}
EXEC={'x08','apple-music','twilight','gpu-policy','live-view'}
XF={'x08/twilight/service/xfyun.py'}
LIBRARY={'x08/twilight/bin/apple_catalog.py','x08/twilight/bin/apple_catalog.js'}
FILES=({f'x08/apps/{name}' for name in R8} |
       {f'x08/twilight/service/{n}.py' for n in ('camera conversation home keyboard music panel portrait '
        'preview requests_muse supervisor transcript voice window').split()} |
       {f'x08/twilight/bin/{n}' for n in ('gpu-policy libGLX_mesa.so.0 libXxf86vm.so.1 libxcb-glx.so.0 '
        'libxcb-randr.so.0 live-view scan.so twiglx.so twilight xgles.so apple-music apple_player.py').split()})


def require(ok,why):
    if not ok:
        raise RuntimeError(why)


def trust(path,directory=False):
    st=path.lstat()
    kind=stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(st.st_mode) and st.st_uid==0 and not st.st_mode&0o7022,'untrusted '+path.name)
    return st


def read(path,digest,mode=None):
    info=trust(path)
    if mode is not None:
        require(stat.S_IMODE(info.st_mode)==mode,'mode '+path.name)
    require(info.st_size<20*1024*1024,'size')
    raw=path.read_bytes()
    require(sha256(raw).hexdigest()==digest,'wrong version of '+path.name)
    return raw


def manifest(path,digest):
    raw=read(path,digest)
    table={}
    for line in raw.decode('ascii').splitlines():
        value,name=line.split('  ')
        require(name in FILES | LIBRARY | XF and name not in table and re.fullmatch('[a-f0-9]{64}',value),'entry')
        table[name]=value
    # Legacy releases may predate the catalog or the speech service.
    require(set(table)-XF in (FILES, FILES | LIBRARY),'incomplete update')
    return table


def sync(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(path,data,mode):
    pending=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.release-',delete=False) as f:
            pending=Path(f.name)
            os.fchmod(f.fileno(),mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        pending.replace(path)
        sync(path.parent)
    finally:
        if pending:
            pending.unlink(missing_ok=True)


def staged(where,digest):
    for folder in ('','bin','service','new','rollback'):
        trust(where/folder,True)
    files=manifest(where/'files.sha256',digest)
    for name,value in files.items():
        p=Path(name)
        rel=Path('new')/p.name if p.parent.name=='apps' else p.relative_to('x08/twilight')
        read(where/rel,value,0o755 if p.name in EXEC else 0o644)
    for name,value in R8.items():
        read(where/'rollback'/name,value,0o755)
    return files


def stage(source,digest):
    dest=BASE/'twilight'
    if dest.exists():
        return staged(dest,digest)
    for sub in ('','x08','x08/apps','x08/twilight','x08/twilight/bin','x08/twilight/service'):
        trust(source/sub,True)
    files=manifest(source/'files.sha256',digest)
    with tempfile.TemporaryDirectory(prefix='.twistage-',dir=BASE) as folder:
        root=Path(folder)/'release'
        root.mkdir()
        root.chmod(0o755)
        for sub in ('bin','service','new','rollback'):
            (root/sub).mkdir()
            (root/sub).chmod(0o755 if sub=='bin' else 0o700)
        for name,value in files.items():
            p=Path(name)
            rel=Path('new')/p.name if p.parent.name=='apps' else p.relative_to('x08/twilight')
            mode=0o755 if p.name in EXEC else 0o644
            publish(root/rel,read(source/p,value,mode),mode)
        for name,value in R8.items():
            publish(root/'rollback'/name,read(BASE/'apps'/name,value,0o755),0o755)
        publish(root/'files.sha256',read(source/'files.sha256',digest),0o600)
        staged(root,digest)
        require(not os.path.lexists(dest),'already present')
        root.rename(dest)
        sync(BASE)
    return staged(dest,digest)


def switch(root,digest,enable):
    # The display lock and all current hashes are checked by the caller.
    files=staged(root,digest)
    apps=BASE/'apps'
    old={}
    new={}
    for name,base in R8.items():
        update=files['x08/apps/'+name]
        old[name]=read(apps/name,base if enable else update,0o755)
        path=root/('new' if enable else 'rollback')/name
        new[name]=read(path,update if enable else base,0o755)
    marker=root/'enabled'
    if enable:
        require(not os.path.lexists(marker) and not os.path.lexists(root/'disabled'),'existing marker')
    else:
        require(trust(marker) and marker.read_text().strip()==digest,'marker')
    try:
        if not enable:
            marker.unlink()
            sync(root)
        for name in R8:
            publish(apps/name,new[name],0o755)
            read(apps/name,sha256(new[name]).hexdigest(),0o755)
        if enable:
            publish(marker,(digest+'\n').encode(),0o600)
    except BaseException:
        if enable:
            marker.unlink(missing_ok=True)
        for name,data in old.items():
            publish(apps/name,data,0o755)
        if not enable:
            publish(marker,(digest+'\n').encode(),0o600)
        raise


def replace_music(root,source,digest):
    """Replace the next kiosk executable only. The running seat stays alive."""
    key='x08/twilight/bin/apple-music'
    listing=root/'files.sha256'
    installed=root/'bin/apple-music'
    marker=root/'enabled'
    for folder in (root,source,source/'x08',source/'x08/twilight',source/'x08/twilight/bin'):
        trust(folder,True)
    require(not os.path.lexists(root/'disabled'),'disabled')
    require(trust(marker).st_size==65,'enabled marker')
    previous=marker.read_bytes()
    require(re.fullmatch(b'[a-f0-9]{64}\n',previous),'invalid enabled marker')
    old=previous[:-1].decode('ascii')
    current=staged(root,old)
    desired=manifest(source/'files.sha256',digest)
    require(current.keys()==desired.keys() and all(current[name]==desired[name]
            for name in set(current)-{key}),'not a kiosk-only update')
    for name in R8:
        read(BASE/'apps'/name,current['x08/apps/'+name],0o755)
    if old==digest:return
    original=read(installed,current[key],0o755)
    before=read(listing,old,0o600)
    candidate=read(source/key,desired[key],0o755)
    updated=read(source/'files.sha256',digest)
    require(candidate.startswith(b'#!') and b'\0' not in candidate,'invalid script')
    compile(candidate,str(installed),'exec')
    # Publish by replacement, never truncate a script in use. The launcher
    # and all pinned R8 and Tauri dependencies remain byte-for-byte identical.
    try:
        publish(installed,candidate,0o755)
        publish(listing,updated,0o600)
        staged(root,digest)
        publish(marker,(digest+'\n').encode(),0o600)
        require(marker.read_bytes()==(digest+'\n').encode(),'commit')
    except BaseException:
        publish(installed,original,0o755)
        publish(listing,before,0o600)
        publish(marker,previous,0o600)
        staged(root,old)
        raise


CAMERA_BUNDLE={'x08/twilight/bin/twilight','x08/twilight/bin/live-view',
               'x08/twilight/service/camera.py','x08/twilight/service/preview.py'}
MUSIC_BUNDLE={'x08/twilight/bin/apple-music','x08/twilight/service/music.py','x08/twilight/bin/twilight'}
INTERACTION_BUNDLE={'x08/twilight/service/home.py','x08/twilight/service/supervisor.py',
                    'x08/twilight/bin/twilight','x08/twilight/service/voice.py',
                    'x08/twilight/service/conversation.py','x08/twilight/service/camera.py'}
MEDIA_BUNDLE=CAMERA_BUNDLE | MUSIC_BUNDLE | {'x08/twilight/service/supervisor.py'}


def exchange(a,b):
    """Exchange two complete releases on the same filesystem or fail closed."""
    import ctypes as ct
    libc=ct.CDLL(None,use_errno=True)
    if sys.platform=='darwin':  # same transaction in local installer tests
        rc=libc.renamex_np(os.fsencode(a),os.fsencode(b),2)  # RENAME_SWAP
    else:
        rc=libc.renameat2(-100,os.fsencode(a),-100,os.fsencode(b),2)  # RENAME_EXCHANGE
    if rc:
        err=ct.get_errno()
        raise OSError(err,os.strerror(err))


def music_bundle(root,source,digest):
    ui_bundle(root,source,digest,'music')


def ui_bundle(root,source,digest,feature):
    """Publish the WebView and its matching feature services in one rename.

    Leave the previous verified tree in the protected update directory.
    The caller must restart only an idle desktop before opening the feature.
    """
    bundle={'music':MUSIC_BUNDLE,'camera':CAMERA_BUNDLE,'media':MEDIA_BUNDLE,
            'interaction':INTERACTION_BUNDLE}[feature]
    for path in (root,source,source/'x08',source/'x08/twilight',
                 source/'x08/twilight/bin',source/'x08/twilight/service'):
        trust(path,True)
    require(root.parent==source.parent and root!=source,'use a sibling staging directory')
    require(not trust(source,True).st_mode&0o077,'private staging directory required')
    marker=root/'enabled'
    require(trust(marker).st_size==65,'enabled marker')
    previous=marker.read_bytes()
    require(re.fullmatch(b'[a-f0-9]{64}\n',previous),'invalid enabled marker')
    old=previous[:-1].decode('ascii')
    current=staged(root,old)
    desired=manifest(source/'files.sha256',digest)
    keep_library=feature in ('camera','interaction')
    speech_changes={key for key in XF if current.get(key)!=desired.get(key)}
    require(not speech_changes or feature=='interaction','speech service mismatch')
    bundle=bundle|speech_changes
    if keep_library:
        require(current.keys()-XF==desired.keys()-XF and all(current[n]==desired[n]
                for n in current.keys()-bundle),f'not a {feature} bundle')
    else:
        require(all(current[n]==desired[n] for n in FILES-bundle),f'not a {feature} bundle')
    for name in R8:
        read(BASE/'apps'/name,current['x08/apps/'+name],0o755)
    children={'bin','service','new','rollback'}
    require({p.name for p in root.iterdir()}==children|{'files.sha256','enabled'},'extra runtime files')
    for sub in children:
        names=set(R8) if sub in ('new','rollback') else {
            Path(key).name for key in current if key.startswith('x08/twilight/'+sub+'/')}
        require({p.name for p in (root/sub).iterdir()}==names,'unexpected '+sub+' contents')
    if old==digest:return
    backup=source/'previous'
    require(not os.path.lexists(backup),'previous release already retained')
    with tempfile.TemporaryDirectory(prefix='.bundle-',dir=source) as tmp:
        fresh=Path(tmp)/'release'
        fresh.mkdir()
        fresh.chmod(0o755)
        for sub in children:
            folder=fresh/sub
            folder.mkdir()
            folder.chmod(0o755 if sub=='bin' else 0o700)
            for item in (root/sub).iterdir():
                key='x08/twilight/'+sub+'/'+item.name
                if key in speech_changes:
                    continue
                if not keep_library and key in LIBRARY:
                    continue
                if key not in bundle:
                    os.link(item,folder/item.name)
                    continue
                mode=0o755 if item.name in EXEC else 0o644
                buf=read(source/key,desired[key],mode)
                if item.name in ('twilight','live-view'):
                    require(buf.startswith(b'\x7fELF\x02\x01') and buf[18:20]==b'\xb7\0','not ARM64')
                else:
                    compile(buf,item.name,'exec')
                publish(folder/item.name,buf,mode)
            if feature=='interaction' and sub=='service':
                for key in speech_changes & desired.keys():
                    body=read(source/key,desired[key],0o644)
                    compile(body,key,'exec')
                    publish(folder/Path(key).name,body,0o644)
            if not keep_library and sub=='bin':
                for key in sorted(LIBRARY & desired.keys()):
                    body=read(source/key,desired[key],0o644)
                    if key.endswith('.py'):
                        compile(body,key,'exec')
                    else:
                        require(b'\0' not in body and '(async function collection(' in body.decode(),
                                'invalid MusicKit module')
                    publish(folder/Path(key).name,body,0o644)
            sync(folder)
        publish(fresh/'files.sha256',read(source/'files.sha256',digest),0o600)
        publish(fresh/'enabled',(digest+'\n').encode(),0o600)
        staged(fresh,digest)
        fresh.rename(backup)
        sync(source)
        # Move the new tree out of automatic temp cleanup before swapping.
        # On an ambiguous failure never delete a possible last good release.
        try:
            require(marker.read_bytes()==previous,'active release changed')
            exchange(backup,root)
            try:
                sync(root.parent)
                sync(source)
                staged(root,digest)
                require(marker.read_bytes()==(digest+'\n').encode(),'selection')
                staged(backup,old)
            except BaseException:
                exchange(backup,root)
                sync(root.parent)
                sync(source)
                raise
        except BaseException:
            if marker.read_bytes()==previous and (backup/'enabled').read_bytes()==(digest+'\n').encode():
                staged(root,old)
                backup.rename(fresh)
            raise


def main(args):
    require(len(args)==3,'action, extracted directory and SHA256 of files.sha256')
    action,folder,digest=args
    require(action in ('stage','check','enable','restore','music','music-ui','camera-ui','media-ui','interaction-ui'),'action')
    require(os.geteuid()==0 and os.uname().machine=='aarch64','platform')
    require(Path('/proc/device-tree/model').read_bytes().rstrip(b'\0')==b'Redmi X08C','device')
    require(Path('/proc/sys/kernel/tainted').read_text().strip()=='0','kernel status')
    require(re.fullmatch('[a-f0-9]{64}',digest),'expected SHA256')
    os.umask(0o077)
    for path in (BASE,BASE/'apps',BASE/'twilight-runtime'):
        trust(path,True)
    with open('/run/x08-install.lock','a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for name,value in PINNED.items():
            read(BASE/'apps'/name,value)
        root=BASE/'twilight'
        if action=='stage':
            stage(Path(folder).resolve(),digest)
        elif action=='check':
            staged(root,digest)
        elif action=='music':
            replace_music(root,Path(folder).resolve(),digest)
        elif action in ('music-ui','camera-ui','media-ui','interaction-ui'):
            ui_bundle(root,Path(folder).resolve(),digest,action.removesuffix('-ui'))
        else:
            with open('/run/x08-display','rb') as display:
                fcntl.flock(display,fcntl.LOCK_EX|fcntl.LOCK_NB)
                switch(root,digest,action=='enable')
    print(action,'OK',digest[:12])


if __name__=='__main__':
    main(sys.argv[1:])
