"""Exercise the X08C probe's clock reports and UDC wait in an isolated QEMU guest."""
import runpy
import subprocess as sp
import sys
import tempfile
from pathlib import Path

here=Path(__file__).resolve().parent
common=runpy.run_path(str(here.parent/'make-ram-image.py'))


def guest():
    init=(here/'probe-init').read_text()
    setup=init[:init.index('tag=$(cat')]
    state=init[init.index('clock_state()'):init.index('fail()')]
    usb=init[init.index('usb() ('):init.index('usb || fail')]
    fake=(state+usb).replace('/sys/', '/fixture/')
    return setup+fake+"""
set -eu
# Files instead of configfs and debugfs. No physical controller or GPU.
mount() { :; }
log() { echo "$*"; }
tag=x08_test
root=/fixture/kernel/debug/clk
udc=/fixture/class/udc
config=/fixture/kernel/config/usb_gadget
mkdir -p "$root" "$udc" "$config"
snapshot | grep -q 'slow_mfg_sel unavailable'
for pair in slow_mfg_sel/univpll_d12 axi_mfg_in_sel/mmpll380m mfg_mm_sel/csw_mux_mfg_sel csw_mux_mfg_sel/mmpll380m vdec_mm_sel/univpll_d4; do
 d="$root/${pair%/*}"
 mkdir "$d"
 echo "${pair#*/}" >"$d/clk_parent"
 echo 1 >"$d/clk_enable_count"
 echo 100 >"$d/clk_rate"
done
test "$(snapshot | grep -c ' matches$')" -eq 5
echo different >"$root/axi_mfg_in_sel/clk_parent"
snapshot | grep -q 'axi_mfg_in_sel parent=different .* unexpected$'
echo PASS-clock-state
sleep() {
 echo tick >>/ticks
 if [ "$(wc -l </ticks)" -eq 3 ] && [ "$late" = 1 ]; then
  mkdir "$udc/late-controller"
 fi
}
late=1
usb
test "$(cat "$config/x08c/UDC")" = late-controller
test "$(wc -l </ticks)" -eq 3
echo PASS-delayed-controller
mv "$config/x08c" /previous
rmdir "$udc/late-controller"
: >/ticks
late=0
if usb; then exit 1; fi
test "$(wc -l </ticks)" -eq 10
test ! -e "$config/x08c/UDC"
echo PASS-bounded-timeout
poweroff -f
"""


def main(kernel,alpine):
    with tempfile.TemporaryDirectory() as folder:
        init=Path(folder)/'init'
        init.write_text(guest())
        ram=init.with_name('test.cpio.gz')
        ram.write_bytes(common['ramdisk'](alpine,'x08_test',init))
        cmd=['qemu-system-aarch64','-M','virt','-cpu','cortex-a35','-m','512M','-display','none',
             '-nodefaults','-serial','stdio','-no-reboot','-kernel',kernel,'-initrd',ram,
             '-append','console=ttyAMA0 rdinit=/init panic=1']
        result=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=16,check=True).stdout.decode(errors='replace')
        for marker in ('PASS-clock-state','PASS-delayed-controller','PASS-bounded-timeout','reboot: Power down'):
            if marker not in result or 'Kernel panic' in result:raise RuntimeError(result[-1600:])
            print(marker)


if __name__=='__main__':main(*sys.argv[1:])
