"""Check installed Muse output against Pillow using the avatar-gles.c sample sequence."""
import ctypes as c,time,statistics,os
if not __debug__:raise SystemExit('checks require assertions')
os.unshare(os.CLONE_NEWNET)
os.setgroups([])
os.setgid(65534)
os.setuid(65534)
N=288
fn=c.CDLL('/x08/apps/muse-blit.so').muse_avatar
fn.argtypes=(c.c_void_p,c.c_size_t,c.c_char_p,c.c_size_t,c.c_int,c.c_int)
panel=bytearray(4096000)
addr=c.addressof(c.c_char.from_buffer(panel))
ms=[]
from PIL import Image
for seed in range(26):
 src=bytes(v&255 for y in range(N) for x in range(N)
           for v in (x+11*y+seed,y+3*seed,(x^y)+7*seed))
 im=Image.frombytes('RGB',(N,N),src)
 expected=im.transpose(Image.Transpose.ROTATE_90).convert("RGBA").tobytes("raw","BGRA")
 start=time.monotonic_ns()
 assert fn(addr,len(panel),src,len(src),792,164)==0
 stop=time.monotonic_ns()
 if seed>=2:ms.append((stop-start)/1e6)
 for x in range(N):
  base=((1280-792-N+x)*800+164)*4
  assert panel[base:base+4*N]==expected[4*N*x:4*N*(x+1)]
print('NEON active library, same RGB pattern, in-memory 3200-byte stride, pixels',26*N*N,'median',round(statistics.median(ms),3),'p95',round(sorted(ms)[22],3))
