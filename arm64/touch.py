"""Apply only the X08C FocalTech wiring to the ARM64 inner device tree."""
from subprocess import check_call, check_output

def configure(dt):
    def node(name):
        check_call(['fdtput','-c',dt,name])
    def prop(path,key,*values):
        typ='s' if isinstance(values[0],str) else 'x'
        check_call(['fdtput','-t',typ,dt,path,key,*[v if typ=='s' else format(v,'x') for v in values]])
    pio='/soc/pinctrl@10005000'
    gpio=int(check_output(['fdtget','-t','x',dt,pio,'phandle']),16)
    bus='/soc/i2c@1100a000'
    supply='/soc/pwrap@1000f000/pmic/regulators/vgp1'
    assert check_output(['fdtget',dt,bus,'status']).strip()==b'disabled'
    assert not check_output(['fdtget','-l',dt,bus]).strip()
    # Assign unused phandles, retaining any existing supply references.
    import re
    text=check_output(['dtc','-q','-I','dtb','-O','dts',dt])
    fresh=1+max(int(v,16) for v in re.findall(rb'phandle = <0x([0-9a-f]+)>',text))
    pins=pio+'/x08c-i2c1'
    node(pins)
    prop(pins,'phandle',fresh)
    node(pins+'/pins')
    prop(pins+'/pins','pinmux',0x3401,0x3501)
    check_call(['fdtput',dt,pins+'/pins','bias-disable'])
    prop(bus,'pinctrl-names','default')
    prop(bus,'pinctrl-0',fresh)
    prop(bus,'clock-frequency',400000)
    prop(bus,'status','okay')
    prop('/aliases','i2c1',bus)
    handle=int(check_output(['fdtget','-t','x','-d','0',dt,supply,'phandle']),16)
    if not handle:
        handle=fresh+1
        prop(supply,'phandle',handle)
    # Keep LK's VGP1 voltage. Only enable the rail as a consumer.
    touch=bus+'/touchscreen@38'
    node(touch)
    prop(touch,'compatible','focaltech,ft5822','focaltech,ft5452')
    prop(touch,'reg',0x38)
    prop(touch,'vcc-supply',handle)
    prop(touch,'interrupt-parent',gpio)
    prop(touch,'interrupts',18,2)
    prop(touch,'reset-gpios',gpio,19,1)
    # Physical points from the four corners are portrait. The application
    # maps to the landscape desktop exactly once, using the saved orientation.
    prop(touch,'touchscreen-size-x',800)
    prop(touch,'touchscreen-size-y',1280)
