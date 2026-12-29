"""Package a verified Eagle VPUD closure for private device use only."""
from pathlib import Path
import sys,tarfile,io,hashlib,os
def package(runtime,out):
    files=['vpud','libvpud_vcodec.so','libvcodec_oal.so','libm.so.6','libpthread.so.0','libc.so.6','libdl.so.2','ld-linux-aarch64.so.1']
    p={}
    for n in files:
        name='usr/bin/vpud' if n=='vpud' else ('lib64/' if n.startswith('ld-') else 'lib/')+n
        p[name]=(runtime/n).read_bytes()
    manifest=''.join(f'{hashlib.sha256(v).hexdigest()}  {n}\n' for n,v in sorted(p.items()))
    sig=hashlib.sha256(manifest.encode()).hexdigest()
    if sig!='96a8700c2f36a9812bad2643b1e863040c07e8634eb812082d2f3edac6acc5c2':
        raise ValueError('incorrect VPUD runtime')
    with tarfile.open(out,'x:gz') as t:
        for name in ['lib64','lib','usr','usr/bin','proc','dev','tmp','sys']:
            a=tarfile.TarInfo(name)
            a.type=tarfile.DIRTYPE
            a.mode=0o755
            t.addfile(a)
        for name,v in sorted(p.items()):
            a=tarfile.TarInfo(name)
            a.size=len(v)
            a.mode=0o555 if name in ['usr/bin/vpud','lib64/ld-linux-aarch64.so.1'] else 0o444
            t.addfile(a,io.BytesIO(v))
    print('verified 8 VPUD runtime files',sig)
if __name__=='__main__':
    os.umask(0o077)
    package(Path(sys.argv[1]),Path(sys.argv[2]))

