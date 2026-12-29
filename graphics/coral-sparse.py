"""Read the verified Mendel Eagle ARM64 image in a private working directory."""
import hashlib
import os
import struct
import zipfile

if not __debug__:
    raise SystemExit('image checks require assertions')
os.umask(0o077)
hash = hashlib.sha256()
with open('eagle.zip', 'rb') as src:
    for chunk in iter(lambda: src.read(1 << 20), b''):
        hash.update(chunk)
if hash.hexdigest() != '1abbfe3256bb839b5d93fb04ed930ece928be6013696c51c3ddd6b21f5555daf':
    raise SystemExit('unexpected Eagle release')
with zipfile.ZipFile('eagle.zip') as z,z.open(next(n for n in z.namelist() if n.endswith('/rootfs_arm64.img'))) as f,open('fs','xb') as out:
 magic,v,_,h,t,b,count,n,_=struct.unpack('<I4H4I',f.read(28))
 assert (magic,v,h,t,b,count)==(0xed26ff3a,1,28,12,4096,819200)
 for i in range(n):
  typ,_,size,total=struct.unpack('<2H2I',f.read(t))
  size*=b
  assert out.tell()+size<=count*b
  if typ==0xcac1:
   assert total==t+size
   while size:
    buf=f.read(min(1048576,size))
    assert buf
    out.write(buf);size-=len(buf)
  elif typ==0xcac2:
   pattern=f.read(4);assert total==16
   if pattern==bytes(4):out.seek(size,1)
   else:
    for j in range(size//b):out.write(pattern*(b//4))
  else:
   assert typ==0xcac3 and total==t
   out.seek(size,1)
 assert not f.read(1) and out.tell()==count*b
 out.truncate()
