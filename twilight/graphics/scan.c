// Full Twilight output, unlike the shorter content area of the Chrome seat.
#define X08_TOP_INSET 0
// The Tauri live area paints #012049. Only expose that exact color when
// the current foreground decoder has acknowledged its first complete frame.
#define X08_LIVE_KEY 0xff492001u
#include "../../apps/apple-scan.c"

enum { SIDE=288, BYTES=1280*800*4 };
_Static_assert(BAR==0 && H%BAND==0, "Twilight requires the entire panel");

// See src-tauri/src/scanout.rs. Return the last stable slot, or trade it
// for a newly published one. Never trust an index supplied by a client.
int twilight_acquire(unsigned int *mailbox, int held) {
    if (!mailbox || held<0 || held>=3) return -1;
    if (!(__atomic_load_n(mailbox,__ATOMIC_ACQUIRE)&4)) return held;
    unsigned int index=__atomic_exchange_n(mailbox,(unsigned)held,__ATOMIC_ACQ_REL);
    if (index<4 || index>6 || (int)(index&3)==held) return -1;
    return index&3;
}

static inline void rotate_tile(uint32_t *dst,const uint32x4_t v[4]) {
    uint32x4_t a=vtrn1q_u32(v[0],v[1]),b=vtrn2q_u32(v[0],v[1]);
    uint32x4_t c=vtrn1q_u32(v[2],v[3]),d=vtrn2q_u32(v[2],v[3]);
    vst1q_u32(dst,vcombine_u32(vget_low_u32(a),vget_low_u32(c)));
    vst1q_u32(dst-H,vcombine_u32(vget_low_u32(b),vget_low_u32(d)));
    vst1q_u32(dst-2*H,vcombine_u32(vget_high_u32(a),vget_high_u32(c)));
    vst1q_u32(dst-3*H,vcombine_u32(vget_high_u32(b),vget_high_u32(d)));
}

// Complete 128 contiguous bytes per LCD row before moving on. A 3200-byte
// stride between small stores flushes the write-combining buffers on X08C.
static int dense(uint32_t *out,const uint32_t *src,uint32_t *saved,int y,int bgr) {
    for (int x=0;x<W;x+=4) {
        uint32_t *dst=out+(W-1-x)*H+y;
        for (int j=0;j<BAND;j+=4) {
            uint32x4_t v[4];
            for (int k=0;k<4;k++) {
                int i=(j+k)*W+x;
                uint32x4_t raw=vld1q_u32(src+i);
                vst1q_u32(saved+i,raw);
                v[k]=unpack(raw,bgr);
            }
            rotate_tile(dst+j,v);
        }
    }
    return W*BAND*4;
}

// Scrolling rows usually change the artwork, two text runs and the
// duration, with a wide unmodified gap between them. Compare two tiles
// at a time and carry the four source rows into the transpose.
// Never use sampled pixels to decide that a tile can be skipped.
static int sparse(uint32_t *out,const uint32_t *src,uint32_t *saved,int y,int bgr) {
    int written=0;
    for (int j=0;j<BAND;j+=4) {
        for (int x=0;x<W;x+=8) {
            int pos=j*W+x;
            uint32x4x2_t rows[4];
            uint32x4_t delta[2]={0};
            for (int r=0;r<4;r++) {
                int i=pos+r*W;
                rows[r]=vld1q_u32_x2(src+i);
                uint32x4x2_t prior=vld1q_u32_x2(saved+i);
                for (int k=0;k<2;k++)
                    delta[k]=vorrq_u32(delta[k],veorq_u32(rows[r].val[k],prior.val[k]));
            }
            uint32x4_t any=vorrq_u32(delta[0],delta[1]);
            if (!vmaxvq_u32(any)) continue;
            for (int k=0;k<2;k++) {
                if (!vmaxvq_u32(vandq_u32(delta[k],vdupq_n_u32(0xffffff)))) continue;
                uint32x4_t v[4];
                for (int r=0;r<4;r++) {
                    uint32x4_t raw=rows[r].val[k];
                    vst1q_u32(saved+pos+r*W+4*k,raw);
                    v[r]=unpack(raw,bgr);
                }
                uint32_t *dst=out+(W-1-x-4*k)*H+y+j;
                rotate_tile(dst,v);
                written+=64;
            }
        }
    }
    return written;
}

// Close only the portrait aperture, without consuming another WebKit frame.
int twilight_cover(uint32_t *out,size_t capacity,const uint32_t *saved,size_t bytes,
                   int bgr,int left,int top) {
    if (!out || !saved || capacity!=BYTES || bytes!=BYTES || bgr<0 || bgr>1 ||
        left<0 || left>W-SIDE || top<0 || top>H-SIDE) return -1;
    for (int x=0;x<SIDE;x++) {
        uint32_t *dst=out+(W-1-left-x)*H+top;
        for (int y=0;y<SIDE;y++) {
            uint32_t v=saved[(top+y)*W+left+x]&0xffffff;
            if (bgr) v=((v&255)<<16)|(v&0xff00)|(v>>16);
            dst[y]=v|0xff000000;
        }
    }
    return 0;
}

// src is shared with Xvfb. The snapshot is the last content actually
// presented. Opaque app texture + alpha window -> fb0. Avatar -> fb1.
// A full update is required when the aperture moves or disappears.
int twilight_scan(uint32_t *out, size_t capacity, const uint32_t *src, size_t bytes,
                  uint32_t *saved, size_t previous, unsigned int bands, int bgr,
                  int force, const uint8_t *mask, size_t alpha, int left, int top) {
    if (!out || !src || !saved || bytes != BYTES || previous != BYTES || capacity != BYTES ||
        bgr<0 || bgr>3 || (bgr>=2 && mask) || (mask && (alpha != SIDE*SIDE || left<0 || top<0 ||
        left>W-SIDE || top>H-SIDE)) || (!mask && alpha)) return -1;
    int written = 0, restore = 0;
    for (int y=0; y<H; y+=BAND) {
        if (!force && !(bands & (1u << (y/BAND)))) continue;
        uint32_t *snapshot=saved+W*y;
        const uint32_t *row=src+W*y;
        // Sampling only chooses a path. Each pixel is compared or replaced.
        int wide=force;
        if (!wide) {
            int count=0;
            for (int i=0;i<16;i++) {
                int k=(i*2)*W+i*(W/16);
                count+=((row[k]^snapshot[k])&0xffffff)!=0;
            }
            wide=count>=12;
        }
        int changed=wide ? dense(out,row,snapshot,y,bgr) :
            sparse(out,row,snapshot,y,bgr);
        if (changed<0) return -1;
        if (changed && mask && y+ BAND>top && y<top+SIDE) restore = 1;
        written+=changed;
    }
    // Don't touch the mapped panel during idle animations on the rear plane.
    if (!restore) return written;
    for (int x=0;x<SIDE;x++) {
        uint32_t *dst=out+(W-1-left-x)*H+top;
        for (int y=0;y<SIDE;y++) {
            uint32_t a=mask[y*SIDE+x];
            if (a==255) { dst[y]=0;continue; }
            if (!a) continue;
            uint32_t v=saved[(top+y)*W+left+x]&0xffffff;
            if(bgr) v=((v&255)<<16)|(v&0xff00)|(v>>16);
            dst[y]=v|((255-a)<<24);
        }
    }
    return written;
}
