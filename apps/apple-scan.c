// X08C Xvfb TrueColor bands -> rotated opaque 800x1280 RGBA framebuffer.
// Bound sparse updates by row. Never read from the write-combining LCD.
#include <arm_neon.h>
#include <stdint.h>
#include <stddef.h>
#ifndef X08_TOP_INSET
#define X08_TOP_INSET 64
#endif
enum { W=1280,H=800,BAR=X08_TOP_INSET,BAND=32,CHUNK=32 };
_Static_assert(W%CHUNK==0 && CHUNK%4==0, "invalid tile alignment");
// The musl byte-by-byte comparison can dominate the entire idle refresh.
// Check consecutive cache lines before the more expensive transposed walk.
static inline int equal_chunk(const uint32_t *a, const uint32_t *b){
 uint32x4_t delta=vdupq_n_u32(0);
 for(int i=0;i<CHUNK;i+=4){
   delta=vorrq_u32(delta,veorq_u32(vld1q_u32(a+i),vld1q_u32(b+i)));
 }
 return !vmaxvq_u32(delta);
}
// This only selects a strategy. Both paths compare the exact source data.
// Changes at both edges of successive lines usually indicate a full scroll,
// so avoid a separate extent walk through the entire 32-line band.
static inline int spans_width(const uint32_t *a,const uint32_t *b){
 return !equal_chunk(a,b)&&!equal_chunk(a+W-CHUNK,b+W-CHUNK);
}
static inline uint32x4_t unpack(uint32x4_t v,int bgr){
 if(bgr&1){
  const uint8x16_t indices={2,1,0,3,6,5,4,7,10,9,8,11,14,13,12,15};
  v=vreinterpretq_u32_u8(vqtbl1q_u8(vreinterpretq_u8_u32(v),indices));
 }
 v=vorrq_u32(v,vdupq_n_u32(0xff000000));
#ifdef X08_LIVE_KEY
 if(bgr&2)v=vbicq_u32(v,vceqq_u32(v,vdupq_n_u32(X08_LIVE_KEY)));
#endif
 return v;
}
// src and old always point to complete band allocations. The XWD reader
// fills only [first,last), so never inspect bytes outside that interval.
static inline __attribute__((always_inline))
int scan(uint32_t *out,size_t capacity,const uint32_t *src,const uint32_t *old,
         size_t bytes,int y,int bgr,int first,int last,uint32_t *save){
 if(!out||!src||capacity!=W*H*4||bytes!=W*BAND*4||
    first<0||last>BAND||first>=last||first%4||last%4||
    y<0||y>H-BAR-BAND||y%BAND)return -1;
#ifdef X08_LIVE_KEY
 if(bgr<0||bgr>3)return -1;
#else
 if(bgr!=0&&bgr!=1)return -1;
#endif
 int left=0,right=W;
 int writes=0;
 if(old && !(spans_width(src+first*W,old+first*W) &&
             spans_width(src+(first+1)*W,old+(first+1)*W))){
  // Keep exact byte comparisons here, including XWD padding. A mapped
  // snapshot tracks that byte even though it never changes an LCD pixel.
  int lefts[BAND],rights[BAND],coverage=0;
  left=W;right=0;
  for(int j=first;j<last;j++){
   const uint32_t *a=src+j*W,*b=old+j*W;
   int lo=0,hi=W;
   while(lo<hi && a[lo]==b[lo] && equal_chunk(a+lo,b+lo))lo+=CHUNK;
   while(hi>lo+CHUNK && a[hi-1]==b[hi-1] && equal_chunk(a+hi-CHUNK,b+hi-CHUNK))hi-=CHUNK;
   lefts[j]=lo;rights[j]=hi;
   if(lo==hi)continue;
   coverage+=hi-lo;
   if(lo<left)left=lo;
   if(hi>right)right=hi;
  }
  if(left==W)return 0;
  // Text rows and cursors often leave most scanlines untouched. For
  // these updates a row walk skips the interleaved reads and transpose.
  if(coverage*2<(last-first)*(right-left)){
   for(int j=first;j<last;j++)for(int x=lefts[j];x<rights[j];x+=4){
    int index=j*W+x;
    uint32x4_t v=vld1q_u32(src+index);
    uint32x4_t raw=veorq_u32(v,vld1q_u32(old+index));
    if(!vmaxvq_u32(raw))continue;
    if(save)vst1q_u32(save+index,v);
    uint32x4_t delta=vtstq_u32(raw,vdupq_n_u32(0xffffff));
    uint32_t *p=out+(W-1-x)*H+BAR+y+j;
    v=unpack(v,bgr);
    for(int k=0;k<4;k++)if(delta[k]){ p[-k*H]=v[k];writes+=4; }
   }
   return writes;
  }
 }
 // Walk four source rows together. The previous and new 32-line bands
 // would otherwise compete for the same cache sets on the Cortex-A35.
 for(int j=first;j<last;j+=4)for(int x=left;x<right;x+=4){
  uint32x4_t v[4],different[4];
  int whole=1;
  for(int i=0;i<4;i++)v[i]=vld1q_u32(src+(j+i)*W+x);
  if(old){
   // Most tiles inside a scrolling text row are still background. Defer
   // RGB masking and the all-changed test until this tile needs work.
   for(int i=0;i<4;i++)
    different[i]=veorq_u32(vld1q_u32(old+(j+i)*W+x),v[i]);
   uint32x4_t any=vorrq_u32(vorrq_u32(different[0],different[1]),
                            vorrq_u32(different[2],different[3]));
   if(!vmaxvq_u32(save?any:vandq_u32(any,vdupq_n_u32(0xffffff))))continue;
   for(int i=0;i<4;i++)different[i]=vandq_u32(different[i],vdupq_n_u32(0xffffff));
   uint32x4_t all=vminq_u32(vminq_u32(different[0],different[1]),
                            vminq_u32(different[2],different[3]));
   whole=vminvq_u32(all)!=0;
  }
  // Xvfb may be writing the live mapping while we draw. Capture exactly
  // the four vectors being displayed, never a second copy of the source.
  // An unchanged tile already has a matching snapshot.
  if(save)for(int i=0;i<4;i++)vst1q_u32(save+(j+i)*W+x,v[i]);
  uint32_t *p=out+(W-1-x)*H+BAR+y+j;
  for(int i=0;i<4;i++)v[i]=unpack(v[i],bgr);
  if(!whole){
   for(int i=0;i<4;i++)for(int k=0;k<4;k++)if(different[i][k]){
    p[i-k*H]=v[i][k];writes+=4;
   }
   continue;
  }
  uint32x4_t a=vtrn1q_u32(v[0],v[1]),b=vtrn2q_u32(v[0],v[1]);
  uint32x4_t c=vtrn1q_u32(v[2],v[3]),d=vtrn2q_u32(v[2],v[3]);
  vst1q_u32(p,vcombine_u32(vget_low_u32(a),vget_low_u32(c)));
  vst1q_u32(p-H,vcombine_u32(vget_low_u32(b),vget_low_u32(d)));
  vst1q_u32(p-2*H,vcombine_u32(vget_high_u32(a),vget_high_u32(c)));
  vst1q_u32(p-3*H,vcombine_u32(vget_high_u32(b),vget_high_u32(d)));
  writes+=64;
 }
 return writes;
}

int x08_rows(uint32_t *out,size_t capacity,const uint32_t *src,const uint32_t *old,
             size_t bytes,int y,int bgr,int first,int last){
 return scan(out,capacity,src,old,bytes,y,bgr,first,last,NULL);
}

// Input points to the first pixel of a live XWD surface. Snapshot storage
// is private and never aliases either the source or the display mapping.
int x08_mapped(uint32_t *out,size_t capacity,const uint32_t *src,size_t src_bytes,
               uint32_t *snapshot,size_t bytes,int y,int bgr,int first,int last,int fresh){
 if(!snapshot||!src||src_bytes!=W*(H-BAR)*4||y<0||y>H-BAR-BAND||
    (fresh&&(first!=0||last!=BAND)))return -1;
 return scan(out,capacity,src+y*W,fresh?NULL:snapshot,bytes,y,bgr,first,last,snapshot);
}

int x08_band(uint32_t *out,size_t capacity,const uint32_t *src,const uint32_t *old,
             size_t bytes,int y,int bgr){
 return x08_rows(out,capacity,src,old,bytes,y,bgr,0,BAND);
}
