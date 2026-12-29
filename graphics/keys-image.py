"""Build the X08C top-key variant offline. No writes to the device or to inputs."""
import argparse
import hashlib
from pathlib import Path
import runpy
import struct
import tempfile
import zlib
from layers import L1,L2,checked,repack

clocks = runpy.run_path(str(Path(__file__).resolve().with_name("scanout-clocks.py")))
SOURCE = '584d04a6121129f4757042fe121a546ed3c59884f285a5bb777b9b85dc9973a8'
DISPLAY = 'b8e072a95608705046e16b5f342d75beb1daf6eaecf794587f43777a45db8df9'
PMIC = '/soc/pwrap@1000f000/pmic/keys'
KPD = '/soc/keypad@10002000'
PWM = '/soc/pwm@1100f000'
PINS = '/soc/pinctrl@10005000/keypad-pins'
HANDLE = 0x5500
KEYMAP = {'debounce-delay-ms':32, 'pinctrl-0':HANDLE, 'keypad,num-rows':1,
          'keypad,num-columns':1, 'linux,keymap':115, 'mediatek,keys-per-group':1}


def pins(dt):
    """Keep PMIC child order. This driver treats the first node as power."""
    def get(node, prop):
        return checked('fdtget', dt, node, prop).strip().decode()
    def put(node, prop, val):
        checked('fdtput', '-t', 's' if isinstance(val,str) else 'u', dt, node, prop, str(val))
        assert get(node,prop) == str(val)
    assert get(KPD,'compatible')=='mediatek,mt8516-keypad mediatek,mt6779-keypad'
    assert get(PMIC,'compatible')=='mediatek,mt6392-keys'
    assert get(PWM,'compatible')=='mediatek,mt8167-disp-pwm mediatek,mt8173-disp-pwm'
    assert get(KPD,'status') == get(PWM,'status') == 'disabled'
    assert checked('fdtget','-l',dt,PMIC).split()==[b'key-power',b'key-home']
    assert get(PMIC+'/key-home','linux,keycodes')=='102'
    assert get(PMIC+'/key-power','linux,keycodes')=='116'
    assert b'phandle = <0x5500>;' not in checked('dtc','-q','-I','dtb','-O','dts',dt)
    put(PMIC+'/key-home','linux,keycodes',114)
    # The vendor PMIC uses the single power button for a hardware long reset.
    put(PMIC,'mediatek,long-press-mode',1)
    checked('fdtput','-c',dt,PINS)
    put(PINS,'phandle',HANDLE)
    checked('fdtput','-c',dt,PINS+'/pins_cols')
    put(PINS+'/pins_cols','pinmux',0x2a01)
    checked('fdtput',dt,PINS+'/pins_cols','input-enable')
    put(PINS+'/pins_cols','bias-pull-up',101)
    for name,val in KEYMAP.items():put(KPD,name,val)
    put(KPD,'pinctrl-names','default')
    put(KPD,'status','okay')
    # No backlight consumer or GPIO toggle at probe. Only use the display
    # PWM if the driver reads back a valid enabled state from firmware.
    put(PWM,'status','okay')
    # get_state() temporarily enables and then disables both clocks. LK left
    # them physically enabled with zero Linux users. Keep them running across
    # that read, just as for SMI, without modifying the brightness at boot.
    assert get(PWM,'clocks')=='33 21 33 20'
    for panel in (L1,L2):
        assert get(panel,'clocks')=='33 0 33 1'
        checked('fdtput','-t','u',dt,panel,'clocks',*'33 0 33 1 33 21 33 20'.split())
        assert get(panel,'clocks')=='33 0 33 1 33 21 33 20'
    assert checked('fdtget','-l',dt,PMIC).split()==[b'key-power',b'key-home']


def unpins(dt):
    for panel in (L1,L2):
        checked('fdtput','-t','u',dt,panel,'clocks',*'33 0 33 1'.split())
    checked('fdtput','-t','u',dt,PMIC+'/key-home','linux,keycodes','102')
    checked('fdtput','-d',dt,PMIC,'mediatek,long-press-mode')
    checked('fdtput','-r',dt,PINS)
    for name in [*KEYMAP,'pinctrl-names']:
        checked('fdtput','-d',dt,KPD,name)
    for node in [KPD,PWM]:
        checked('fdtput','-t','s',dt,node,'status','disabled')


def embedded(raw):
    n, = struct.unpack_from('<I',raw,8)
    body=zlib.decompress(raw[2048:2048+n],31)
    length,=struct.unpack_from('>I',body,4100)
    return body[4096:4096+length]


def verify(raw, reference):
    assert __debug__ and hashlib.sha256(reference).hexdigest()==DISPLAY
    ref=clocks['inspect'](reference)
    new=clocks['inspect'](raw)
    assert all(ref[i]==new[i] for i in (0,1,2,3,5,6))
    with tempfile.TemporaryDirectory() as folder:
        dt=Path(folder)/'dtb'
        describe=lambda:checked('dtc','-q','-s','-I','dtb','-O','dts',dt)
        dt.write_bytes(embedded(reference))
        old=describe()
        pins(dt)
        expected=describe()
        dt.write_bytes(embedded(raw))
        assert expected==describe()
        unpins(dt)
        assert old==describe()
    print('PMIC power/volume-down, GPIO42 keypad volume-up, display PWM')
    print('same header, loader, outer DT, initrd and display addresses as verified B')
    print('both planes retain SMI + display PWM clocks, reversible inner DT')


def build(source,reference):
    def edit(dt):
        clocks['edit'](dt)
        pins(dt)
    def undo(dt):
        unpins(dt)
        clocks['undo'](dt)
    result=repack(source,SOURCE,edit,undo)
    assert clocks['inspect'](source)==clocks['inspect'](result)
    verify(result,reference)
    return result


if __name__=='__main__':
    if not __debug__:raise SystemExit('checks disabled')
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('source','reference','out'):parser.add_argument(name,type=Path)
    args=parser.parse_args()
    result=build(args.source.read_bytes(),args.reference.read_bytes())
    with args.out.open('xb') as f:f.write(result)
    print(hashlib.sha256(result).hexdigest(),len(result))
