"""Build and boot-test a private GE8300 RAM probe. No flashing or device I/O."""
from pathlib import Path
import gzip,hashlib,os,runpy,secrets,stat,struct,subprocess as sp,sys,tempfile,zlib

G=Path(__file__).resolve().parent
TAG=secrets.token_hex(8)
LOAD=0x40080000
INIT=0x41000000
RAM='f6dbcf20f5637f36fc39bbcb0156269dab4053077cd59f85f7858f96cc73ea43'
STACK='a3e05ffcc826e56997de07da7ff8095effa9521dd3bcd425d29ff0fdfd83eb08'
FW='rgx.fw.22.40.54.30'

def sha(data):return hashlib.sha256(data).hexdigest()

def stack(folder):
    files={}
    for f in sorted(folder.iterdir()):
        if f.is_symlink() or not f.is_file():raise ValueError(f)
        files[f.name]=f.read_bytes()
    index=''.join(f'{sha(data)}  {name}\n' for name,data in files.items())
    if sha(index.encode())!=STACK:raise ValueError('unexpected Eagle GPU files')
    return files

def arm64(f):
    elf=f.read_bytes()
    if elf[:6]!=b'\x7fELF\x02\x01' or elf[18:20]!=b'\xb7\0':raise ValueError(f)
    return elf

def local_bundle(folder,launcher,renderer,dest):
    """Private tmpfs payload for --accel-linux. Never a boot partition image."""
    import io,tarfile
    files=stack(folder)
    entries={'bin/gpu-launch':arm64(launcher),'pvr/render':arm64(renderer),
             'gpu-local.py':(G/'gpu-local.py').read_bytes()}
    for name,data in files.items():
        entries[('lib/firmware/' if name==FW else 'pvr/')+name]=data
    with tarfile.open(dest,'x:gz',compresslevel=2) as tar:
        for name in ('bin','dev','sys','proc','tmp','pvr','lib','lib/firmware'):
            info=tarfile.TarInfo(name)
            info.type=tarfile.DIRTYPE
            info.mode=0o755
            tar.addfile(info)
        for name,data in entries.items():
            info=tarfile.TarInfo(name)
            info.mode=0o755 if name in ('bin/gpu-launch','pvr/render','pvr/ld-linux-aarch64.so.1') else 0o644
            info.size=len(data)
            tar.addfile(info,io.BytesIO(data))

def initramfs(old,files,launcher,renderer):
    data=bytearray()
    def add(name,mode,contents=b'',dev=(0,0)):
        nums=(1+len(data),mode,0,0,1,0,len(contents),0,0,*dev,len(name)+1,0)
        data.extend(b'070701'+b''.join(b'%08x'%v for v in nums)+name.encode()+b'\0')
        data.extend(bytes(-len(data)%4))
        data.extend(contents)
        data.extend(bytes(-len(data)%4))
    def regular(name,buf,executable=False):
        add(name,stat.S_IFREG|(0o755 if executable else 0o444),buf)
    for name in ['bin','dev','etc','lib','lib/firmware','proc','sys','pvr']:
        add(name,stat.S_IFDIR|0o755)
    add('tmp',stat.S_IFDIR|0o1777)
    add('dev/console',stat.S_IFCHR|0o600,dev=(5,1))
    add('bin/sh',stat.S_IFLNK|0o777,b'busybox')
    for name in ['bin/busybox','lib/ld-musl-aarch64.so.1','etc/alpine-release']:
        regular(name,sp.check_output(['bsdtar','-xOf','-',name],input=old),name!='etc/alpine-release')
    regular('etc/x08-probe-id',(TAG+'\n').encode())
    for name,buf in files.items():
        regular(('lib/firmware/' if name==FW else 'pvr/')+name,buf,name=='ld-linux-aarch64.so.1')
    for name,f in [('bin/gpu-launch',launcher),('pvr/render',renderer)]:
        regular(name,arm64(f),True)
    text=(G/'probe-init').read_text()
    def insert(needle,body):
        nonlocal text
        assert text.count(needle)==1
        text=text.replace(needle,body)
    # The same private userspace must link in virt and reject its missing GPU.
    insert('linux,dummy-virt) echo "X08C64 $tag arch=$(uname -m)"; poweroff -f ;;',
           '''linux,dummy-virt)
  /bin/gpu-launch check || poweroff -f
  /bin/gpu-launch draw
  [ "$?" -eq 77 ] && echo "X08C64 $tag no-device OK"
  poweroff -f ;;''')
    insert('(sleep 40; reboot -f) &','(sleep 58; reboot -f) &')
    insert(" echo 'BEGIN MT8167 STATUS'", " echo 'BEGIN MT8167 STATUS'\n"+(G/'gpu-report.sh').read_text())
    regular('init',text.encode(),True)
    add('TRAILER!!!',0)
    return gzip.compress(bytes(data),mtime=0)

def boot_payload(board,tree,rd):
    # Keep the verified boot entry and kernel at their original offsets. The
    # new archive goes above the full kernel including BSS, below reserved RAM.
    size=struct.unpack_from('<Q',board,0x180010)[0]
    assert LOAD+0x180000+size<=INIT and len(board)<=INIT-LOAD
    for key,addr in [('start',INIT),('end',INIT+len(rd))]:
        sp.run(['fdtput','-t','x',tree,'/chosen','linux,initrd-'+key,'0',format(addr,'x')],check=True)
    dt=tree.read_bytes()
    assert len(dt)<0x60000-4096 and INIT+len(rd)<0x41c00000
    buf=bytearray(board)
    buf[4096:0x180000]=dt.ljust(0x180000-4096,b'\0')
    buf.extend(bytes(INIT-LOAD-len(buf)))
    buf.extend(rd)
    struct.pack_into('<Q',buf,16,(len(buf)+0xffff)&~0xffff)
    assert buf[0x180000:len(board)]==board[0x180000:]
    return bytes(buf)

def build(source,folder,launcher,renderer,dest):
    assert __debug__
    raw=sp.check_output(['zstd','-dc',source])
    if sha(raw)!=RAM:raise ValueError('expected verified X08C RAM probe 0003')
    plen,load,rsize=struct.unpack_from('<III',raw,8)
    assert load==LOAD and raw[:8]==b'ANDROID!'
    offset=2048+((plen+2047)//2048)*2048
    legacy=raw[offset:offset+rsize]
    dec=zlib.decompressobj(31)
    board=dec.decompress(raw[2048:2048+plen])
    assert dec.eof and legacy==board[0x60000:0x60000+rsize]
    rd=initramfs(gzip.decompress(legacy),stack(folder),launcher,renderer)
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp)
        tree=t/'board.dtb'
        tree.write_bytes(board[4096:4096+struct.unpack_from('>I',board,4100)[0]])
        payload=boot_payload(board,tree,rd)
        runpy.run_path(str(G/'accel_clocks.py'))['check'](tree)
        assert sp.check_output(['fdtget',tree,'/soc/mmc@11120000','status']).strip()==b'disabled'
        cmd=['qemu-system-aarch64','-cpu','cortex-a35','-m','512M','-nodefaults','-display','none']
        virt=t/'virt.dtb'
        sp.run(cmd+['-M','virt,dumpdtb='+str(virt)],check=True)
        sp.run(['fdtput','-t','s',virt,'/chosen','bootargs','console=ttyAMA0 rdinit=/init panic=1'],check=True)
        image=t/'virt.Image'
        image.write_bytes(boot_payload(board,virt,rd))
        output=sp.run(cmd+['-M','virt','-serial','stdio','-no-reboot','-kernel',image],
                      timeout=25,stdout=sp.PIPE,stderr=sp.STDOUT,check=True).stdout.decode(errors='replace')
        for mark in ['Eagle firmware metadata BVNC 22.40.54.30 OK','Eagle linkage OK uid=65534 gid=65534',
                     'SKIP renderD128 absent','X08C64 '+TAG+' no-device OK','reboot: Power down']:
            if mark not in output or 'Kernel panic' in output:raise RuntimeError(output[-1800:])
            print(mark)
    part=gzip.compress(payload,mtime=0)+dec.unused_data
    header=bytearray(raw[:2048])
    struct.pack_into('<I',header,8,len(part))
    digest=hashlib.sha1()
    for section in (part,legacy,b'',b''):
        digest.update(section)
        digest.update(struct.pack('<I',len(section)))
    header[576:608]=digest.digest().ljust(32,b'\0')
    result=(bytes(header)+part+bytes(-len(part)%2048)+legacy).ljust(len(raw),b'\0')
    assert len(result)==len(raw) and zlib.decompress(result[2048:],31)==payload
    with dest.open('xb') as out:out.write(result)
    print('RAM ONLY','payload',len(part),'initramfs',len(rd),'sha256',sha(result))

if __name__=='__main__':
    if not __debug__:raise SystemExit('image checks require assertions')
    os.umask(0o077)
    if sys.argv[1:2]==['--local']:
        local_bundle(*map(Path,sys.argv[2:]))
    else:
        build(*map(Path,sys.argv[1:]))
