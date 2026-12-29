#!/usr/bin/python3 -IB
"""X08C only. Match MediaTek common_detect/wmt_detect.h and common_main/linux/wmt_dev.c."""
from pathlib import Path
import fcntl,hashlib,os,select,struct,sys
fw=Path('/lib/firmware')
def ioctl(fd,n,arg):
    if isinstance(arg,bytes):arg=bytearray(arg)
    value=fcntl.ioctl(fd,n,arg)
    if value:raise OSError('Unexpected return from '+hex(n)+': '+str(value))

def patches():
    infos={}
    for line in Path(__file__).with_name('firmware.sha256').read_text().splitlines():
        sha,name=line.split()
        data=(fw/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=sha:raise ValueError(name)
        if name.startswith('ROMv2_'):
            count,seq=divmod(data[24],16)
            if count!=2 or seq not in (1,2) or seq in infos:raise ValueError('patch sequence')
            infos[seq]=struct.pack('<I4s256s',seq,b'\0'+data[25:28],name.encode())
    return [infos[1],infos[2]]

def init():
    if Path('/dev/stpwmt').exists():
        if Path('/dev/wmtWifi').is_char_device():return
        raise RuntimeError('partial WMT initialization, reboot before retry')
    fd=os.open('/dev/wmtdetect',os.O_RDWR)
    try:
        chip=fcntl.ioctl(fd,0x80047703,0)
        if chip!=0x8167:raise RuntimeError('wrong WMT model')
        ioctl(fd,0x40047701,chip)
        # Release detection before registering the MediaTek runtime SDIO client.
        ioctl(fd,0x80047705,0)
        try:ioctl(fd,0x80047704,chip)
        except FileNotFoundError:
            # In this build both optional GPS and BT stubs return -1.
            # Only accept the aggregate -2 when both WLAN nodes and driver exist.
            if not Path('/sys/bus/platform/devices/180f0000.wifi/driver').is_symlink():raise
    finally:os.close(fd)
    if not all(Path('/dev',name).is_char_device() for name in ('stpwmt','wmtWifi')):
        raise RuntimeError('WMT devices missing')
    print('WMT initialized',flush=True)

def serve():
    info=patches()
    init()
    fd=os.open('/dev/stpwmt',os.O_RDWR)
    ioctl(fd,0xc008a015,b'WMT_SOC.cfg'.ljust(256,b'\0'))
    ioctl(fd,0x4004a005,0x23)
    print('BTIF ready',flush=True)
    while True:
        select.select([fd],[],[])
        cmd=os.read(fd,255)
        if not cmd:raise EOFError()
        print('WMT',cmd,flush=True)
        if cmd==b'srh_patch':
            ioctl(fd,0x4004a00e,len(info))
            for item in info:ioctl(fd,0x4008a00f,item)
            os.write(fd,b'ok')
        else:os.write(fd,b'fail')

if __name__=='__main__':
    if sys.argv[1:]==['--init']:init()
    elif sys.argv[1:]==['--serve']:serve()
    else:raise SystemExit('usage: wmt.py --init | --serve')
