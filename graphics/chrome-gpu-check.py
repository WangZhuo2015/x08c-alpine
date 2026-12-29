"""Offline Chrome GPU acceptance. Separate X11 and empty profile, no network or speakers."""
import contextlib, json, os, pwd, runpy, signal, subprocess, sys, tempfile, time
from pathlib import Path
import select
here=Path(__file__).resolve().parent
apps=here if (here/'apple_runtime.py').is_file() else here.parent/'apps'
rt=runpy.run_path(str(apps/'apple_runtime.py'))
app=runpy.run_path(str(apps/'apple-music'))
page="""<!doctype html><meta charset=utf-8><style>body{background:#1983ce}canvas{width:128px;height:128px}</style><canvas width=128 height=128></canvas>
<section style="position:absolute;left:182px;top:130px;width:298px;font:24px sans-serif;color:white">
<article style="background:#47e085;height:93px">Content</article>
<article style="background:#d83c51;height:93px">List</article></section>
<img src="cover.png" style="position:absolute;left:552px;top:98px;width:384px;height:384px">
<img src="cover.png" style="position:absolute;left:180px;top:425px;width:310px;height:310px">
<script>
const canvas=document.querySelector('canvas');
const gl=canvas.getContext('webgl2')||canvas.getContext('webgl');
let info={webgl:!!gl}, frames=[];
if(gl){
 const ext=gl.getExtension('WEBGL_debug_renderer_info');
 info.renderer=ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER);
 gl.clearColor(1,0,0,1); gl.clear(gl.COLOR_BUFFER_BIT);
 let pixel=new Uint8Array(4);
 gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
 info.pixel=Array.from(pixel);
}
function tick(t){
 if(gl){ gl.clearColor(1,0,0,1); gl.clear(gl.COLOR_BUFFER_BIT); }
 canvas.style.transform='translate3d('+(frames.length%10)+'px,0,0)';
 frames.push(t);
 if(frames.length<36)requestAnimationFrame(tick);
 else {info.fps=Math.round(35000/(t-frames[0]));document.title='X08RESULT'+JSON.stringify(info);}
}
requestAnimationFrame(tick)
</script>"""
def main():
    from Xlib.display import Display
    from Xlib import X
    user=pwd.getpwnam('music')
    assert user.pw_uid and user.pw_gid and os.getuid()==0
    # This is normally the first X server after an empty-tmpfs boot.
    app['prepare_x11'](user)
    os.unshare(os.CLONE_NEWNET)
    subprocess.run(['ip','link','set','lo','up'],check=True)
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.umask(0o077)
    os.chdir('/tmp')
    os.environ.clear()
    os.environ.update(PATH='/usr/bin:/bin',USER='music',LOGNAME='music',LANG='C.UTF-8')
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='ge-offline-') as tmp:
        run=Path(tmp)
        os.environ.update(HOME=tmp,DISPLAY=':97',XAUTHORITY=tmp+'/auth',XDG_RUNTIME_DIR=tmp)
        for name in ['audio','auth']:(run/name).touch()
        subprocess.run(['xauth','-q','source','-'],check=True,text=True,input='add :97 . '+os.urandom(16).hex()+'\n')
        assert not Path('/tmp/.X11-unix/X97').exists()
        children=[]
        def launch(cmd,**kw):
            proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,start_new_session=True,**kw)
            children.append(proc)
            return proc
        try:
            launch(['Xvfb',':97','-nolisten','tcp','-noreset','-auth',tmp+'/auth','-screen','0','1280x736x24','-nocursor','-extension','MIT-SHM'])
            for _ in range(80):
                if Path('/tmp/.X11-unix/X97').exists():break
                time.sleep(.05)
            display=Display(':97')
            wm=launch(app['wm_command'](run),stderr=subprocess.DEVNULL)
            app['wait_for_wm'](display,wm)
            home=run/'home'
            home.mkdir()
            from PIL import Image
            art=Image.new('RGB',(384,384))
            for j in range(12):
                for i in range(12):
                    art.paste((20*i,20*j,128),(i*32,j*32,i*32+32,j*32+32))
            art.save(home/'cover.png')
            (home/'check.html').write_text(page)
            flags=app['browser_flags'](True)+['--disable-sync','--disable-component-update','--disable-background-networking','--remote-debugging-pipe','--enable-logging=stderr','--vmodule=gl_factory=1,gl_display=1,gl_implementation=1']
            command=rt['wrapped'](rt['ROOT'],home,run)
            use_device=rt['RENDER'].is_char_device()
            base=rt['GRAPHICS'] if use_device else here
            command[-2:-2]=rt['graphics_mounts'](base,use_device)
            command.extend([*flags,'--user-data-dir=/home/music/profile','file:///home/music/check.html'])
            # Give only this temporary process a local DevTools pipe. Keep Chrome sandboxed.
            rd,send=os.pipe()
            recv,wr=os.pipe()
            import fcntl
            r=fcntl.fcntl(rd,fcntl.F_DUPFD_CLOEXEC,20)
            w=fcntl.fcntl(wr,fcntl.F_DUPFD_CLOEXEC,20)
            def setup():
                os.dup2(r,3);os.dup2(w,4);os.close(r);os.close(w)
            with (run/'stderr').open('wb') as err:
                browser=launch(command,stderr=err,preexec_fn=setup,pass_fds=(3,4,r,w))
            for fd in (rd,wr,r,w):os.close(fd)
            os.write(send,b'{"id":1,"method":"SystemInfo.getInfo"}\0')
            start=time.monotonic()
            data=b''; report=None; gpu=None
            clients=display.intern_atom('_NET_CLIENT_LIST')
            title=display.intern_atom('_NET_WM_NAME')
            while time.monotonic()-start<30 and browser.poll() is None:
                if gpu is None and select.select([recv],[],[],.1)[0]:
                    b=os.read(recv,65536)
                    if not b:break
                    data+=b
                    if b'\0' in data:
                        gpu=json.loads(data.split(b'\0')[0])['result']['gpu']
                        print('renderer',gpu['auxAttributes'].get('glRenderer'),'sandbox',gpu['auxAttributes'].get('sandboxed'))
                        print('features',gpu['featureStatus'])
                items=display.screen().root.get_full_property(clients,X.AnyPropertyType)
                if items:
                    for wid in items.value:
                        try:prop=display.create_resource_object('window',int(wid)).get_full_property(title,X.AnyPropertyType)
                        except Exception:continue
                        if prop and b'X08RESULT' in prop.value:
                            report=json.JSONDecoder().raw_decode(prop.value.split(b'X08RESULT',1)[1].decode())[0]
                if report and gpu:break
                time.sleep(.15)
            print('WebGL',report,'exit',browser.poll(),flush=True)
            # Check the real X11 output too. A GPU can draw into an offscreen
            # buffer and still fail to present it to the Xvfb desktop.
            def rgb(x,y):
                pixel=display.screen().root.get_image(x,y,1,1,X.ZPixmap,0xffffff)
                return list(pixel.data[2::-1])
            visible=False
            if report and report.get('webgl'):
                time.sleep(.35)
                fg=rgb(68,68)
                bg=rgb(540,420)
                raw=display.screen().root.get_image(0,0,1280,736,X.ZPixmap,0xffffff)
                pic=Image.frombytes('RGB',(1280,736),raw.data,'raw','BGRX')
                patterns=[]
                for x,y,sz in [(552,98,384),(180,425,310)]:
                    good=0
                    for i in range(12):
                        for j in range(12):
                            colors=pic.getpixel((x+int(sz*(i+.5)/12),y+int(sz*(j+.5)/12)))
                            if max(abs(t-u) for t,u in zip(colors,(20*i,20*j,128)))<=2:good+=1
                    patterns.append(good)
                print('image samples',patterns)
                rows=[rgb(415,y) for y in (193,282)]
                label=display.screen().root.get_image(182,130,114,34,X.ZPixmap,0xffffff)
                text_pixels=sum(1 for i in range(0,len(label.data),4) if min(label.data[i:i+3])>220)
                print('DOM',rows,'text pixels',text_pixels)
                visible=(patterns==[144,144] and fg==[255,0,0] and bg==[25,131,206]
                         and rows==[[71,224,133],[216,60,81]] and text_pixels>30)
                print('X11',fg,bg,'present',visible)
            if browser.poll() is None:
                with contextlib.suppress(OSError):os.write(send,b'{"id":2,"method":"Browser.close"}\0')
                with contextlib.suppress(subprocess.TimeoutExpired):browser.wait(3)
            diagnostic=(run/'stderr').read_text(errors='replace')
            clean=all(k not in diagnostic for k in ('GPU process exited unexpectedly',
                'Context was lost','Unable to create shared image','GL error: HIGH','X08 swap fail'))
            dma='X08 EGL DMA present' in diagnostic
            print('DMA',dma,'clean',clean,'exit',browser.poll())
            return bool(clean and dma and browser.poll()==0 and visible and report.get('pixel')==[255,0,0,255] and gpu
                and 'GE8300' in str(report.get('renderer'))
                and 'GE8300' in str(gpu['auxAttributes'].get('glRenderer'))
                and gpu['featureStatus'].get('gpu_compositing')=='enabled'
                and gpu['featureStatus'].get('rasterization') in ('enabled','enabled_force')
                and gpu['auxAttributes'].get('sandboxed'))
        finally:
            for child in reversed(children):
                if child.poll() is None:
                    with contextlib.suppress(ProcessLookupError):os.killpg(child.pid,signal.SIGTERM)
                    try:child.wait(3)
                    except subprocess.TimeoutExpired:child.kill();child.wait()
            if (run/'stderr').exists():
                lines=(run/'stderr').read_text(errors='replace').splitlines()
                print('\n'.join([l[:290] for l in lines if any(k in l.lower() for k in ['gl_','glx','egl','gpu','angle','gbm','sandbox','pvr','bwrap','symbol','pipe','fatal','error while loading'])][:24]))
if __name__=='__main__':sys.exit(0 if main() else 1)
