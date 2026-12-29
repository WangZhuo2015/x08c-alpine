// BT.601/709 4:2:0 to rotated X08C RGBA, eight samples at once.
#include <arm_neon.h>
static inline uint8x8_t channel(int32x4_t lo,int32x4_t hi){
 return vqmovn_u16(vcombine_u16(vqshrun_n_s32(lo,8),vqshrun_n_s32(hi,8)));
}
static inline void rgba8(uint32_t *out,uint8x8_t luma,int16x8_t u,int16x8_t v,int full,int mul,int rv,int gu,int gv,int bu){
 int16x8_t y=vsubq_s16(vreinterpretq_s16_u16(vmovl_u8(luma)),vdupq_n_s16(full?0:16));
 int32x4_t a=vmlal_n_s16(vdupq_n_s32(128),vget_low_s16(y),mul);
 int32x4_t b=vmlal_high_n_s16(vdupq_n_s32(128),y,mul);
 uint8x8x4_t rgba;
 rgba.val[0]=channel(vmlal_n_s16(a,vget_low_s16(v),rv),vmlal_high_n_s16(b,v,rv));
 rgba.val[1]=channel(vmlsl_n_s16(vmlsl_n_s16(a,vget_low_s16(u),gu),vget_low_s16(v),gv),
                       vmlsl_high_n_s16(vmlsl_high_n_s16(b,u,gu),v,gv));
 rgba.val[2]=channel(vmlal_n_s16(a,vget_low_s16(u),bu),vmlal_high_n_s16(b,u,bu));
 rgba.val[3]=vdup_n_u8(255);
 if(video_back){
  uint8x8_t r=rgba.val[0];rgba.val[0]=rgba.val[2];rgba.val[2]=r;
 }
 vst4_u8((uint8_t*)out,rgba);
}
// Transpose before expanding to four bytes per pixel. Each pair of output
// rows shares a chroma vector. An 8x8 tile writes 32 contiguous bytes per row.
static inline void transpose8(uint8x8_t *l){
 for(int i=0;i<8;i+=2){
  uint8x8x2_t a=vtrn_u8(l[i],l[i+1]);
  l[i]=a.val[0];l[i+1]=a.val[1];
 }
 for(int k=0;k<8;k+=4)for(int i=k;i<k+2;i++){
  uint16x4x2_t a=vtrn_u16(vreinterpret_u16_u8(l[i]),vreinterpret_u16_u8(l[i+2]));
  l[i]=vreinterpret_u8_u16(a.val[0]);l[i+2]=vreinterpret_u8_u16(a.val[1]);
 }
 for(int i=0;i<4;i++){
  uint32x2x2_t a=vtrn_u32(vreinterpret_u32_u8(l[i]),vreinterpret_u32_u8(l[i+4]));
  l[i]=vreinterpret_u8_u32(a.val[0]);l[i+4]=vreinterpret_u8_u32(a.val[1]);
 }
}
static inline uint8x16_t load_uv(const uint8_t *p,int pitch){
 uint32_t row[4];
 for(int i=0;i<4;i++)memcpy(row+i,p+i*pitch,4);
 return vreinterpretq_u8_u32(vld1q_u32(row));
}
static inline int16x8_t gather_uv(uint8x16_t uv,uint8x8_t indices){
 uint8x8_t c=vqtbl1_u8(uv,indices);
 return vsubq_s16(vreinterpretq_s16_u16(vmovl_u8(c)),vdupq_n_s16(128));
}
static inline void convert8(AVFrame *f,int x,int height,uint32_t *dst,int pitch,
                            int full,int mul,int rv,int gu,int gv,int bu){
  for(int y=0;y<height;y+=8){
   uint8x8_t l[8];
   for(int i=0;i<8;i++)l[i]=vld1_u8(f->data[0]+(y+i)*f->linesize[0]+x);
   transpose8(l);
   uint8x16_t us=load_uv(f->data[1]+y/2*f->linesize[1]+x/2,f->linesize[1]);
   uint8x16_t vs=load_uv(f->data[2]+y/2*f->linesize[2]+x/2,f->linesize[2]);
   for(int j=0;j<8;j+=2){
    uint8x8_t map=vadd_u8((uint8x8_t){0,0,4,4,8,8,12,12},vdup_n_u8(j/2));
    int16x8_t u=gather_uv(us,map),v=gather_uv(vs,map);
    rgba8(dst-j*pitch+y,l[j],u,v,full,mul,rv,gu,gv,bu);
    rgba8(dst-(j+1)*pitch+y,l[j+1],u,v,full,mul,rv,gu,gv,bu);
   }
  }
}

static void neon720(AVFrame *f,int full,int mul,int rv,int gu,int gv,int bu){
 // OVL1 needs only a reusable strip. Keep the full canvas for the single
 // plane path, where pause_notice restores pixels behind the text.
 uint32_t rows[8*H];
 if(video_back)for(int j=0;j<8*H;j++)rows[j]=0xff000000u;
 for(int x=W-8;x>=0;x-=8){
  convert8(f,x,720,video_back?rows+7*H+40:canvas+pos(x,40),H,full,mul,rv,gu,gv,bu);
  if(video_back)memcpy(fb+pos(x+7,0),rows,sizeof rows);
 }
}

// Convert each source pixel once. Nearest-neighbour expansion commutes with
// YUV conversion if chroma is indexed by the original, unscaled coordinates.
static void neon848(AVFrame *f,int full,int mul,int rv,int gu,int gv,int bu){
 enum { SW=848,SH=480,OH=SH*W/SW,TOP=(H-OH)/2 };
 _Static_assert(SW%8==0 && SH%8==0 && SW<=W && W<=2*SW && OH<=H,"8x8 upscaler");
 uint32_t strip[8*SH],row[H];
 if(video_back)for(int j=0;j<H;j++)row[j]=0xff000000u;
 uint16_t source[OH];
 for(int y=0;y<OH;y++)source[y]=y*SH/OH;
 for(int x=SW-8;x>=0;x-=8){
  convert8(f,x,SH,strip+7*SH,SH,full,mul,rv,gu,gv,bu);
  int end=((x+8)*W+SW-1)/SW;
  for(int j=7;j>=0;j--){
   int begin=((x+j)*W+SW-1)/SW;
   uint32_t *out=video_back?row+TOP:canvas+pos(end-1,TOP);
   const uint32_t *in=strip+(7-j)*SH;
   for(int y=0;y<OH;y++)out[y]=in[source[y]];
   if(video_back){
    memcpy(fb+pos(end-1,0),row,sizeof row);
    if(end-begin==2)memcpy(fb+pos(begin,0),row,sizeof row);
   }else if(end-begin==2)memcpy(out+H,out,OH*4);
   end=begin;
  }
 }
}
