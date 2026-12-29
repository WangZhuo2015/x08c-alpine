"""Validate the X08C diagnostic DT against the board's boot clock profile."""
import subprocess

# include/dt-bindings/clock/{mt8516,mt8167}-clk.h at lscorcia/linux 2fb2bc1.
# Keys are the DDK's lookup strings. Two refer to different sources on X08C.
GPU = {
    'mfg_mm_in_sel':212, 'mfg_axi_in_sel':218, 'mfg_slow_in_sel':219,
    'top_slow':206, 'top_axi':205, 'top_mm':193,
    'slow_clk26m':25,      # univpll_d12
    'bus_univpll_d24':26,
    'bus_mainpll_d11':29,  # mmpll380m
    'engine_csw_mux':208,
}
VIDEO = {'vdec_sel':215, 'normal':20}


def check(tree):
    def get(node, key, kind='u'):
        data = subprocess.check_output(['fdtget','-t',kind,tree,node,key],text=True)
        return data.split() if kind=='s' else list(map(int,data.split()))

    provider = '/soc/topckgen@10000000'
    if ('mediatek,mt8167-topckgen' not in get(provider,'compatible','s')
            or get(provider,'#clock-cells') != [1]):
        raise ValueError('unexpected MT8167 clock provider')
    handle, = get(provider,'phandle')
    if handle in (0,0xffffffff):
        raise ValueError('invalid topckgen handle')
    gpu = '/soc/clark@13000000'
    if get(gpu,'clock-frequency') != [400000000]:
        raise ValueError('unexpected Clark clock limit')
    for node, expected in ((gpu,GPU),('/soc/codec@16000000',VIDEO)):
        names = get(node,'clock-names','s')
        cells = get(node,'clocks')
        if len(names)!=len(expected) or set(names)!=set(expected) or len(cells)!=2*len(names):
            raise ValueError(f'{node}: incomplete or duplicate clock list')
        for i,name in enumerate(names):
            if cells[2*i:2*i+2] != [handle,expected[name]]:
                raise ValueError(f'{node}: unexpected source for {name}')
