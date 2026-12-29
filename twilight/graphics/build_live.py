"""Build only the X08C ARM64 camera presenter, reusing the FFmpeg archives.

The optional HEVC object is compiled privately. R8, other clients of FFmpeg
and the source/cache directories keep their original decoder.
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

# FFmpeg 7.1.3. Both the slice header and filter conditions matter here.
DIGESTS = {
    'hevcdec.c': '277f2d830a0a83d4b314f7436134a525d726d00e258fd3b490933d3aee435c67',
    'filter.c':  '2f2c5df6a3484f086d58bdea0b9697a98784395a4c7a8d51e713b9496ef07d3d',
}
HOOK = '    ret = decode_slice_data(s, l, &s->pkt.nals[nal_idx], gb);'
UHD = """    /* X08C: ff_hevc_hls_filter already skips the entire inter picture
     * for NONINTRA. Skip only its unused boundary-strength preparation.
     * Header parsing, CABAC and thread progress remain unchanged. */
    {
        const uint8_t disabled = s->sh.disable_deblocking_filter_flag;
        if (!disabled && s->avctx->skip_loop_filter == AVDISCARD_NONINTRA &&
            s->sh.slice_type != HEVC_SLICE_I && !s->nuh_layer_id &&
            s->sh.first_slice_in_pic_flag && !s->avctx->hwaccel &&
            !(s->avctx->flags2 & AV_CODEC_FLAG2_CHUNKS) &&
            s->avctx->width == 3840 && s->avctx->height == 2160) {
            unsigned vcl = 0;
            for (int idx = 0; idx < s->pkt.nb_nals && vcl < 2; idx++)
                vcl += s->pkt.nals[idx].type < 32;
            if (vcl == 1)
                s->sh.disable_deblocking_filter_flag = 1;
        }
        ret = decode_slice_data(s, l, &s->pkt.nals[nal_idx], gb);
        s->sh.disable_deblocking_filter_flag = disabled;
    }"""
CC = ['zig', 'cc', '-target', 'aarch64-linux-musl', '-mcpu=cortex_a35', '-O3']


def uhd_source(ffmpeg):
    """Return a temporary translation unit only for the reviewed source pair."""
    src = ffmpeg / 'libavcodec/hevc'
    for name, digest in DIGESTS.items():
        path = src / name
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
            return None
    text = (src / 'hevcdec.c').read_text()
    if text.count(HOOK) != 1:
        raise RuntimeError('unexpected HEVC slice entry')
    return text.replace(HOOK, UHD)


def build(ffmpeg, output):
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory(prefix='live-') as work:
        obj = []
        body = uhd_source(ffmpeg)
        if body and (ffmpeg / 'config.h').is_file() and (ffmpeg / 'config_components.h').is_file():
            # Match apps/ffmpeg.sh. Link this single object ahead of the
            # archive so its stock hevcdec.o is not pulled into live-view.
            path = Path(work) / 'hevcdec-uhd.c'
            path.write_text(body)
            obj = [path.with_suffix('.o')]
            subprocess.run(CC + [
                '-fno-sanitize=all', '-I', ffmpeg, '-I', ffmpeg / 'compat/stdbit',
                '-I', ffmpeg / 'libavcodec', '-I', ffmpeg / 'libavcodec/hevc',
                '-D_ISOC11_SOURCE', '-D_FILE_OFFSET_BITS=64', '-D_LARGEFILE_SOURCE',
                '-D_POSIX_C_SOURCE=200112', '-D_XOPEN_SOURCE=600', '-DHAVE_AV_CONFIG_H',
                '-DBUILDING_avcodec', '-std=c17', '-fomit-frame-pointer', '-pthread',
                '-fno-math-errno', '-fno-signed-zeros', '-mstack-alignment=16', '-Wno-switch',
                '-Werror=implicit-function-declaration', '-Werror=missing-prototypes',
                '-Werror=return-type', '-c', path.name, '-o', obj[0],
            ], cwd=work, check=True)
        else:
            print('Using the supplied FFmpeg decoder without the 7.1.3 UHD optimization.')
        subprocess.run(CC + [
            '-DX08_TWILIGHT=1', '-s', '-static', '-Wall', '-I', ffmpeg, '../apps/x08.c',
            *obj, ffmpeg / 'libavcodec/libavcodec.a', ffmpeg / 'libavutil/libavutil.a',
            '-lpthread', '-lm', '-o', output,
        ], cwd=root, check=True)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: build_live.py FFMPEG OUTPUT')
    build(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
