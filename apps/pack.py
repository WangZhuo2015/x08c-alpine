"""Build the local X08C app archive from compiled assets and our existing Muse SDK."""
import sys,tarfile,zipfile,io,hashlib
from pathlib import Path
a=Path(__file__).resolve().parent
repo=a.parents[1]
compiled,release=map(Path,sys.argv[1:])
def put(name,data,mode=0o644):
    info=tarfile.TarInfo(name)
    info.size=len(data);info.mode=mode
    tar.addfile(info,io.BytesIO(data))
    print(hashlib.sha256(data).hexdigest(),name)
with tarfile.open(release/'X08C-ARM64-apps.tar.gz','w:gz') as tar:
    for src in ('clock.rgba','digits.raw','small.raw','labels.raw','pcm-route','x08'):
        put('x08/apps/'+('x08-native' if src=='x08' else src),(compiled/src).read_bytes(),0o755 if src in ('pcm-route','x08') else 0o644)
    put('x08/apps/x08',(a/'desktop-entry').read_bytes(),0o755)
    put('x08/apps/miot-control',(a/'miot-control').read_bytes(),0o755)
    for name in ('twilight_ui.py','volume_control.py','volume_hud.py','key_service.py','miot-bind.py',
                 'miot-launch.py','miot_service.py','miot_local.py'):
        put('x08/apps/'+name,(a/name).read_bytes())
    put('x08/apps/apple-scan.so',(compiled/'apple-scan.so').read_bytes())
    put('x08/apps/muse-blit.so',(compiled/'muse-blit.so').read_bytes())
    put('x08/apps/muse_gpu.py',(a/'muse_gpu.py').read_bytes())
    put('x08/apps/muse-pcm.so',(compiled/'muse-pcm.so').read_bytes())
    put('x08/apps/apple_runtime.py',(a/'apple_runtime.py').read_bytes())
    put('x08/apps/apple_player.py',(a/'apple_player.py').read_bytes())
    import apple_player
    background=io.BytesIO()
    apple_player.draw_background().save(background,'JPEG',quality=93,optimize=True)
    put('x08/apps/player-bg.jpg',background.getvalue())
    put('x08/apps/desktop.py',(a/'desktop.py').read_bytes())
    put('x08/apps/muse_live.py',(a/'muse_live.py').read_bytes())
    put('x08/apps/muse_text.py',(a/'muse_text.py').read_bytes())
    put('x08/apps/muse_wake.py',(a/'muse_wake.py').read_bytes())
    put('x08/apps/muse_avatar.py',(a/'muse_avatar.py').read_bytes())
    put('x08/apps/miloco_overlay.py',(a/'miloco_overlay.py').read_bytes())
    put('x08/apps/miloco_video.py',(a/'miloco_video.py').read_bytes())
    put('x08/apps/avatar-decode',(compiled/'avatar-decode').read_bytes(),0o755)
    for name in ('libmuse_wakeword.so','libvoicevad.so','webrtcvad.LICENSE','wake-notices.txt'):
        put('x08/apps/'+name,(compiled/name).read_bytes())
    put('x08/apps/dusk.jpg',(a.parent/'tauri-probe/dist/dusk.jpg').read_bytes())
    for src in ('saveclock','start'):put('x08/'+src,(a/src).read_bytes(),0o755)
    for name in ('apple-music','apple-install'):
        put('x08/apps/'+name,(a/name).read_bytes(),0o755)
    for name in ('wmt.py','firmware.sha256'):
        put('x08/wlan/'+name,(a.parent/'arm64/wireless'/name).read_bytes())
    put("x08/wlan/launch",(a.parent/"arm64/wireless/launch").read_bytes(),0o755)
    for event in ('post-bound', 'post-renew'):
        put('etc/udhcpc/'+event+'/x08-clock',(a/'x08-clock').read_bytes(),0o755)
    put('etc/inittab',(a/'inittab').read_bytes())
    for name in ('panel_layers.py','miloco_local.py','muse_input.py','muse_compose.py','muse_call.py','muse_audio.py','muse.py','muse_ui.py','muse_direct.py','screens.py','wifi_local.py','wifi_ui.py'):put('x08/apps/'+name,(a/name).read_bytes())
    for name in ('avatar_read.py','bridge.py','capture.py','test_chat.py'):
        put('x08/apps/'+name,(repo/'station'/name).read_bytes())
    with zipfile.ZipFile(repo/'Twilight-X08C.apk') as apk, zipfile.ZipFile(io.BytesIO(apk.read('assets/runtime.zip'))) as runtime:
        for name in sorted(runtime.namelist()):
            if name.startswith('musegadget/') and name.endswith(('.py','/LICENSE','/data/guide.md')) and '..' not in Path(name).parts:
                put('x08/apps/'+name,runtime.read(name))
