"""Report Mesa's default renderer on X08C without opening a physical display."""
import ctypes as c
import os
from pathlib import Path
import pwd
import subprocess
import tempfile
import time


def probe(x11):
    egl=c.CDLL('libEGL.so.1')
    gl=c.CDLL('libGLESv2.so.2')
    P,I=c.c_void_p,c.c_int

    def call(fn,ret,*args):
        f=getattr(egl,fn)
        f.restype=ret
        result=f(*args)
        if not result:
            raise RuntimeError(f'{fn} failed, EGL error {egl.eglGetError():#x}')
        return result

    # EGL_PLATFORM_SURFACELESS_MESA and EGL_DEFAULT_DISPLAY with DISPLAY set.
    display=P(call('eglGetDisplay',P,None) if x11 else
              call('eglGetPlatformDisplay',P,0x31DD,None,None))
    call('eglInitialize',I,display,None,None)
    try:
        cfg=P()
        n=I()
        # Pbuffer support, OpenGL ES 2
        call('eglChooseConfig',I,display,(I*5)(0x3033,1,0x3040,4,0x3038),c.byref(cfg),1,c.byref(n))
        if not n.value:raise RuntimeError('No ES2 pbuffer config')
        ctx=P(call('eglCreateContext',P,display,cfg,None,(I*3)(0x3098,2,0x3038)))
        surface=P(call('eglCreatePbufferSurface',P,display,cfg,(I*5)(0x3057,16,0x3056,16,0x3038)))
        call('eglMakeCurrent',I,display,surface,surface,ctx)
        try:
            gl.glGetString.restype=c.c_char_p
            print('Xvfb' if x11 else 'surfaceless',call('eglQueryString',c.c_char_p,display,0x3053).decode(),
                  *(gl.glGetString(0x1f00+i).decode() for i in range(3)),sep=' | ')
        finally:
            egl.eglMakeCurrent(display,None,None,None)
            egl.eglDestroySurface(display,surface)
            egl.eglDestroyContext(display,ctx)
    finally:
        egl.eglTerminate(display)


def main():
    u=pwd.getpwnam('music')
    if not u.pw_uid or not u.pw_gid:raise PermissionError()
    os.setgroups([])
    os.setgid(u.pw_gid)
    os.setuid(u.pw_uid)
    os.chdir('/tmp')
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/bin:/bin',MESA_SHADER_CACHE_DISABLE='true')
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='x08-egl-') as tmp:
        os.environ['HOME']=tmp
        probe(False)
        sock=Path('/tmp/.X11-unix/X96')
        if sock.exists():raise RuntimeError('display busy')
        auth=Path(tmp)/'auth'
        auth.touch()
        os.environ.update(DISPLAY=':96',XAUTHORITY=str(auth))
        subprocess.run(['xauth','-q','source','-'],check=True,text=True,
                       input='add :96 . '+os.urandom(16).hex()+'\n')
        p=subprocess.Popen(['Xvfb',':96','-nolisten','tcp','-noreset','-auth',str(auth),
                            '-screen','0','1280x800x24','-nocursor'])
        try:
            for _ in range(120):
                if p.poll() is not None:raise RuntimeError('Xvfb failed')
                if sock.exists():break
                time.sleep(.025)
            else:raise TimeoutError('Xvfb')
            probe(True)
        finally:
            p.terminate()
            try:p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__=='__main__':
    main()
