"""Boot only the instrumented VCU kernel on QEMU virt. No board access."""
from pathlib import Path
import re,runpy,subprocess,sys,tempfile
here=Path(__file__).resolve().parent
common=runpy.run_path(str(here.parent/'make-ram-image.py'))
kernel,alpine=map(Path,sys.argv[1:3])
if sys.argv[3:] not in ([], ['--decoder']):
    raise SystemExit('usage: vcu-qemu-test.py Image initrd [--decoder]')
decoder = bool(sys.argv[3:])
marker = 'X08_VDEC_TEST PASS 7 callbacks, H264 848x480, busy, empty queue, abort'
if decoder and marker.encode() not in kernel.read_bytes():
    raise ValueError('need disposable kernel with vdec-qemu-test.inc')
if b'X08_VCU_TEST PASS' not in kernel.read_bytes():
    raise ValueError('need disposable uncompressed Image with vcu-qemu-test.inc')
with tempfile.TemporaryDirectory(prefix='vcu-check-') as tmp:
    init=Path(tmp)/'init'
    init.write_text('#!/bin/sh\necho X08_VCU_GUEST\nexec /bin/busybox poweroff -f\n')
    rd=Path(tmp)/'rd.gz'
    rd.write_bytes(common['ramdisk'](alpine,'vcu-check',init))
    run=subprocess.run(['qemu-system-aarch64','-M','virt','-cpu','cortex-a35',
        '-smp','2','-m','512M','-nodefaults','-nic','none','-display','none',
        '-serial','stdio','-monitor','none','-no-reboot','-kernel',kernel,
        '-initrd',rd,'-append','console=ttyAMA0 rdinit=/init panic=1'],
        capture_output=True,stdin=subprocess.DEVNULL,timeout=55)
raw=(run.stdout+run.stderr).decode(errors='replace')
for line in raw.splitlines():
    if any(k in line for k in ['X08_VCU','X08_VDEC','VCU timeout','Linux version','WARNING:','BUG:']):
        print(line)
rows=re.findall(r'X08_VCU_TEST mode=(\d+) pass=(\d+) rc=(-?\d+) ms=(\d+) ack=(\d+) err=(\d+)',raw)
if (run.returncode or 'X08_VCU_TEST PASS 5 scenarios, late replies rejected' not in raw
    or (decoder and raw.count(marker) != 1)
    or 'X08_VCU_GUEST' not in raw or len(rows)!=9 or raw.count('VCU timeout id=')!=3
    or any(k in raw for k in ['WARNING:','BUG:','Kernel panic','Oops:','Call trace:'])):
    raise RuntimeError(raw[-2000:])
print('PASS virtual VCU workqueue, timeout, quarantine and PID 1')

