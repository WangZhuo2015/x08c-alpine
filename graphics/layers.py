"""Add the second already-running MT8167 OVL scanout to the verified X08C image.
This only builds a boot image. It never talks to the device."""
from pathlib import Path
import gzip, hashlib, struct, subprocess, sys, tempfile, zlib

BASE='6f99b4dd4285b6fee4925a0d1770c74e513cd07e663063b4666bd23aa2fe7c2d'
L1='/framebuffer@7e9a8000'
L2='/chosen/framebuffer@7f5d8000'
def checked(*args):
    return subprocess.check_output(args)

def add_plane(dt):
    def get(node,name):
        return checked('fdtget','-t','x',dt,node,name).strip()
    assert get('/','#address-cells') == get('/','#size-cells') == b'2'
    assert get('/reserved-memory/display@7e5c0000','reg')==b'0 7e5c0000 0 1400000'
    assert get(L2,'reg')==b'0 7f5d8000 0 3e8000'
    assert checked('fdtget',dt,L2,'format').strip()==b'a8b8g8r8'
    assert 0x7e5c0000+0x3e8000==0x7e9a8000 and 0x7e9a8000+0x3e8000<0x7f5d8000
    # Leave the primary under /chosen for early console registration. This
    # additional platform device uses the firmware's opposite R/B order.
    checked('fdtput','-c',dt,L1)
    for name,value in [('reg','0 7e9a8000 0 3e8000'),('width','320'),('height','500'),('stride','c80')]:
        checked('fdtput','-t','x',dt,L1,name,*value.split())
        assert get(L1,name)==value.encode()
    for name,value in [('compatible','simple-framebuffer'),('format','a8r8g8b8'),('status','okay')]:
        checked('fdtput','-t','s',dt,L1,name,value)

def make(old):
    return repack(old, BASE, add_plane, lambda dt: checked('fdtput','-r',dt,L1))

def repack(old, expected, edit, undo):
    """Require a known input and a reversible edit to the embedded DT only."""
    if not __debug__ or hashlib.sha256(old).hexdigest()!=expected:
        raise ValueError('wrong source image or assertions disabled')
    assert len(old)==1<<24 and old.startswith(b'ANDROID!')
    n,r=struct.unpack_from('<I4xI',old,8)
    offset=2048+(n+2047)//2048*2048
    rd=old[offset:offset+r]
    g=zlib.decompressobj(31)
    data=g.decompress(old[2048:2048+n])
    tree=g.unused_data
    assert g.eof and tree.startswith(bytes.fromhex('d00dfeed'))
    assert data[0x60000:0x60000+r]==rd
    magic,length=struct.unpack_from('>II',data,4096)
    assert magic==0xd00dfeed and not any(data[4096+length:0x60000])
    with tempfile.TemporaryDirectory() as folder:
        dt=Path(folder)/'inner.dtb'
        dt.write_bytes(data[4096:4096+length])
        describe=lambda:checked('dtc','-q','-s','-I','dtb','-O','dts',dt)
        original=describe()
        edit(dt)
        updated=dt.read_bytes()
        undo(dt)
        assert original==describe()
    assert len(updated)<0x60000-4096
    payload=data[:4096]+updated.ljust(0x60000-4096,b'\0')+data[0x60000:]
    gz=gzip.compress(payload,mtime=0)
    assert gzip.decompress(gz)==payload
    part=gz+tree
    header=bytearray(old[:2048])
    struct.pack_into('<I',header,8,len(part))
    digest=hashlib.sha1()
    for section in (part,rd,b'',b''):
        digest.update(section)
        digest.update(struct.pack('<I',len(section)))
    header[576:608]=digest.digest().ljust(32,b'\0')
    image=bytes(header)+part+bytes(-len(part)%2048)+rd
    assert len(image)<len(old)
    return image.ljust(len(old),b'\0')

if __name__=='__main__':
    if not __debug__:sys.exit('Enable assertions')
    old=checked('zstd','-dc',sys.argv[1])
    out=make(old)
    with open(sys.argv[2],'xb') as f:f.write(out)
    print(hashlib.sha256(out).hexdigest(),len(out))
