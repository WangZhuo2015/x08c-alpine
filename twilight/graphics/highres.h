// Source-resolution viewing on the rotated X08C overlay. Include after color.h.
// The 16:9 source is 3 or 9/4 times the width of the landscape panel. A
// viewport coordinate is in the *uncropped* letterboxed 1280x800 picture.
// Work on small strips so neither a scaled frame nor a 4K RGB copy is needed.
enum { HR_W=128, HR_H=16, HR_TOP=(H-W*9/16)/2 };
_Static_assert(W==1280 && H==800 && W%HR_W==0 && HR_W%16==0 &&
               (H-2*HR_TOP)%HR_H==0 && H%HR_H==0,"X08C video strips");

// Exact rounded division over the possible sums [0,255*d]. The reciprocal
// for 81 keeps six fractional bits, so no 32-bit lanes are necessary.
static inline uint8x8_t hr_div9(uint16x8_t s){
 return vmovn_u16(vreinterpretq_u16_s16(vqrdmulhq_n_s16(vreinterpretq_s16_u16(s),3641)));
}
static inline uint8x8_t hr_div81(uint16x8_t s){
 int16x8_t t=vqdmulhq_n_s16(vreinterpretq_s16_u16(s),25891);
 return vrshrn_n_u16(vreinterpretq_u16_s16(t),6);
}
// 1x keeps the source's 4:2:0 layout. Reduce Y to 1280x720 and U/V to
// 640x360 in small contiguous stripes. All three planes use the same
// area filter. No skipped luma samples, no intermediate RGB framebuffer.
enum { HR_STRIP=320 };
_Static_assert(W%HR_STRIP==0 && HR_STRIP%32==0 && HR_H==16,"1x strips");
static inline uint16x8x2_t hr_three(const uint8_t *p){
 uint8x16x3_t t=vld3q_u8(p);
 uint16x8_t a=vaddl_u8(vget_low_u8(t.val[0]),vget_low_u8(t.val[1]));
 uint16x8_t b=vaddl_high_u8(t.val[0],t.val[1]);
 return (uint16x8x2_t){{vaddw_u8(a,vget_low_u8(t.val[2])),vaddw_high_u8(b,t.val[2])}};
}
static inline void hr_third(uint8_t *out,int w,int h,const uint8_t *src,int64_t stride){
 for(int y=0;y<h;y++,out+=w){
  const uint8_t *p=src+3*y*stride;
  for(int x=0;x<w;x+=16,p+=48){
   uint16x8x2_t a=hr_three(p),b=hr_three(p+stride),c=hr_three(p+2*stride);
   uint16x8_t lo=vaddq_u16(vaddq_u16(a.val[0],b.val[0]),c.val[0]);
   uint16x8_t hi=vaddq_u16(vaddq_u16(a.val[1],b.val[1]),c.val[1]);
   vst1q_u8(out+x,vcombine_u8(hr_div9(lo),hr_div9(hi)));
  }
 }
}
// Nine source samples span four pixels, with horizontal weights
// 4:4:1, 3:4:2, 2:4:3 and 1:4:4. Every load stays within its 18 bytes.
static inline uint16x8_t hr_nine(const uint8_t *p){
 const uint8x8_t idx={0,2,4,6,9,11,13,15};
 uint8x8_t a=vqtbl1_u8(vld1q_u8(p),idx);
 uint8x8_t b=vqtbl1_u8(vld1q_u8(p+1),idx);
 uint8x8_t c=vqtbl1_u8(vld1q_u8(p+2),idx);
 uint16x8_t s=vmull_u8(a,(uint8x8_t){4,3,2,1,4,3,2,1});
 s=vmlal_u8(s,b,vdup_n_u8(4));
 return vmlal_u8(s,c,(uint8x8_t){1,2,3,4,1,2,3,4});
}
static inline void hr_four_ninths(uint8_t *out,int w,int h,const uint8_t *src,int64_t stride){
 for(int y=0;y<h;y+=4,out+=4*w){
  const uint8_t *p=src+9*(y/4)*stride;
  for(int x=0;x<w;x+=8,p+=18){
   uint16x8_t a=hr_nine(p),b=hr_nine(p+stride),c=hr_nine(p+2*stride);
   uint16x8_t d=hr_nine(p+3*stride),e=hr_nine(p+4*stride),f=hr_nine(p+5*stride);
   uint16x8_t g=hr_nine(p+6*stride),h1=hr_nine(p+7*stride),i=hr_nine(p+8*stride);
   uint16x8_t twice=vshlq_n_u16(e,1);
   vst1_u8(out+x,hr_div81(vmlaq_n_u16(c,vaddq_u16(a,b),4)));
   vst1_u8(out+x+w,hr_div81(vmlaq_n_u16(vmlaq_n_u16(twice,d,4),c,3)));
   vst1_u8(out+x+2*w,hr_div81(vmlaq_n_u16(vmlaq_n_u16(twice,f,4),g,3)));
   vst1_u8(out+x+3*w,hr_div81(vmlaq_n_u16(g,vaddq_u16(h1,i),4)));
  }
 }
}
// mul is even in all four matrices. Taking one bit off the chroma sum
// before adding luma is therefore exact. Biasing by 128 output levels
// lets the final saturated 16-bit additions clip into signed bytes. Blue
// needs a separate 256*U term because (541*U)/2 can exceed int16_t.
static inline uint8x8_t hr_channel(int16x8_t y,int16x8_t offset){
 int8x8_t c=vqshrn_n_s16(vqaddq_s16(y,offset),7);
 return veor_u8(vreinterpret_u8_s8(c),vdup_n_u8(128));
}
static inline void hr_pair(uint32_t *dst,uint8x8_t first,uint8x8_t second,
                           int16x4_t u,int16x4_t v,int full,int mul,int rv,int gu,int gv,int bu){
 int16x4_t r=vshrn_n_s32(vmull_n_s16(v,rv),1);
 int16x4_t g=vshrn_n_s32(vmlsl_n_s16(vmull_n_s16(u,-gu),v,gv),1);
 int16x4_t b=vshr_n_s16(vmul_n_s16(u,bu-512),1),extra=vshl_n_s16(u,8);
 int16x8_t red=vzip1q_s16(vcombine_s16(r,r),vcombine_s16(r,r));
 int16x8_t green=vzip1q_s16(vcombine_s16(g,g),vcombine_s16(g,g));
 int16x8_t blue=vzip1q_s16(vcombine_s16(b,b),vcombine_s16(b,b));
 int16x8_t base=vzip1q_s16(vcombine_s16(extra,extra),vcombine_s16(extra,extra));
 int16x8_t bias=vdupq_n_s16(64-16384-(full?0:8*mul));
 for(int j=0;j<2;j++){
  int16x8_t l=vreinterpretq_s16_u16(vmovl_u8(j?second:first));
  int16x8_t y=vmlaq_n_s16(bias,l,mul/2);
  uint8x8x4_t bgra={{hr_channel(vaddq_s16(y,blue),base),hr_channel(y,green),
                    hr_channel(y,red),vdup_n_u8(255)}};
  vst4_u8((uint8_t *)(dst+j*H),bgra);
 }
}
static void hr_full(AVFrame *f,int full,int mul,int rv,int gu,int gv,int bu){
 uint32x4_t black=vdupq_n_u32(0xff000000u);
 for(int x=0;x<W;x++)for(int y=0;y<HR_TOP;y+=4){
  vst1q_u32(fb+pos(x,y),black);vst1q_u32(fb+pos(x,H-HR_TOP+y),black);
 }
 // 40 pixels of letterbox would split every 16-pixel write across two
 // cache lines. Short first and last strips align the rest to 64 bytes.
 for(int y=0;y<H-2*HR_TOP;){
  int height=(y==0 || y==H-2*HR_TOP-8)?8:HR_H;
  for(int x=0;x<W;x+=HR_STRIP){
   uint8_t luma[HR_H*HR_STRIP],u[HR_H*HR_STRIP/4],v[HR_H*HR_STRIP/4];
   for(int p=0;p<3;p++){
    int shift=p!=0,w=HR_STRIP>>shift,h=height>>shift;
    uint8_t *out=p==0?luma:p==1?u:v;
    int64_t stride=f->linesize[p];
    int sx=x>>shift,sy=y>>shift;
    if(f->width==3840)hr_third(out,w,h,f->data[p]+sy*3*stride+sx*3,stride);
    else hr_four_ninths(out,w,h,f->data[p]+sy/4*9*stride+sx/4*9,stride);
   }
   for(int col=HR_STRIP-8;col>=0;col-=8)for(int row=0;row<height;row+=8){
    uint8x8_t l[8];
    for(int j=0;j<8;j++)l[j]=vld1_u8(luma+(row+j)*HR_STRIP+col);
    transpose8(l);
    int start=(row/2)*(HR_STRIP/2)+col/2;
    uint8x16_t us=load_uv(u+start,HR_STRIP/2),vs=load_uv(v+start,HR_STRIP/2);
    for(int j=4;j>=0;j-=4){
     uint8x8_t idx=vadd_u8((uint8x8_t){1,5,9,13,0,4,8,12},vdup_n_u8(j/2));
     int16x8_t du=gather_uv(us,idx),dv=gather_uv(vs,idx);
     uint32_t *dst=fb+pos(x+col+j+3,y+HR_TOP+row);
     hr_pair(dst,l[j+3],l[j+2],vget_low_s16(du),vget_low_s16(dv),full,mul,rv,gu,gv,bu);
     hr_pair(dst+2*H,l[j+1],l[j],vget_high_s16(du),vget_high_s16(dv),full,mul,rv,gu,gv,bu);
    }
   }
  }
  y+=height;
 }
}

// 3:2 downsampling for 4K 2x luma. Three consecutive
// samples A,B,C contribute (2A+B)/3 and (B+2C)/3. Round just once in 2D.
static inline uint16x8x2_t hr_three_two(const uint8_t *p){
 uint8x8x3_t t=vld3_u8(p);
 uint16x8_t a=vaddw_u8(vaddl_u8(t.val[0],t.val[1]),t.val[0]);
 uint16x8_t b=vaddw_u8(vaddl_u8(t.val[2],t.val[1]),t.val[2]);
 return vzipq_u16(a,b);
}
static void hr_two_thirds(uint8_t *out,const uint8_t *src,int64_t stride){
 for(int y=0;y<HR_H;y+=2,out+=2*HR_W){
  const uint8_t *p=src+3*(y/2)*stride;
  for(int x=0;x<HR_W;x+=16,p+=24){
   uint16x8x2_t a=hr_three_two(p),b=hr_three_two(p+stride),c=hr_three_two(p+2*stride);
   for(int j=0;j<2;j++){
    uint16x8_t l=b.val[j];
    vst1_u8(out+x+8*j,hr_div9(vaddq_u16(l,vshlq_n_u16(a.val[j],1))));
    vst1_u8(out+x+8*j+HR_W,hr_div9(vaddq_u16(l,vshlq_n_u16(c.val[j],1))));
   }
  }
 }
}

struct hr_sample { int start,a,b; };
// 9:8 pixel area for reduction, centre-aligned bilinear for enlargement. The
// origin is in zoomed panel units so odd crop positions retain chroma phase.
static inline struct hr_sample hr_weights(int i,int n,int d,int size){
 if(n>d){
  int k=i*n/d,a=d-i*n%d;
  return (struct hr_sample){k,a,n-a};
 }
 int t=2*i*n+n-d,den=2*d;
 if(t<=0)return (struct hr_sample){0,den,0};
 int k=t/den;
 if(k>=size-1)return (struct hr_sample){size-2,0,den};
 int b=t%den;
 return (struct hr_sample){k,den-b,b};
}

struct hr_block {
 uint8x16_t index,a,b;
 int base;
};
// Each group of 16 output samples spans at most 19 source samples. Slide
// the last lookup table left when necessary. No padding beyond the visible
// row is presumed, even for a tightly packed or bottom-up AVFrame.
static void hr_prepare(struct hr_block *blocks,int left,int n,int d,int width){
 if(n==3 && d<=2)return;
 int bytes=n>d?32:16;
 for(int x=0;x<W;x+=16,blocks++){
  uint8_t idx[16],a[16],b[16];
  int base=hr_weights(left+x,n,d,width).start;
  if(base>width-bytes)base=width-bytes;
  for(int i=0;i<16;i++){
   struct hr_sample s=hr_weights(left+x+i,n,d,width);
   idx[i]=(uint8_t)(s.start-base);
   a[i]=(uint8_t)s.a;b[i]=(uint8_t)s.b;
  }
  *blocks=(struct hr_block){vld1q_u8(idx),vld1q_u8(a),vld1q_u8(b),base};
 }
}
static inline void hr_horizontal(uint16_t *out,const uint8_t *src,
                                 const struct hr_block *map,int bytes){
 for(int x=0;x<HR_W;x+=16,map++){
  const uint8_t *p=src+map->base;
  uint8x16_t i=map->index,j=vaddq_u8(i,vdupq_n_u8(1)),a,b;
  if(bytes==32){
   uint8x16x2_t t={{vld1q_u8(p),vld1q_u8(p+16)}};
   a=vqtbl2q_u8(t,i);b=vqtbl2q_u8(t,j);
  }else{
   uint8x16_t t=vld1q_u8(p);
   a=vqtbl1q_u8(t,i);b=vqtbl1q_u8(t,j);
  }
  uint16x8_t lo=vmull_u8(vget_low_u8(a),vget_low_u8(map->a));
  uint16x8_t hi=vmull_high_u8(a,map->a);
  lo=vmlal_u8(lo,vget_low_u8(b),vget_low_u8(map->b));hi=vmlal_high_u8(hi,b,map->b);
  vst1q_u16(out+x,lo);vst1q_u16(out+x+8,hi);
 }
}
static inline uint8x8_t hr_wide(uint16x8_t a,uint16x8_t b,struct hr_sample s,int d){
 uint32x4_t lo=vmull_n_u16(vget_low_u16(a),s.a),hi=vmull_high_n_u16(a,s.a);
 lo=vmlal_n_u16(lo,vget_low_u16(b),s.b);hi=vmlal_high_n_u16(hi,b,s.b);
 if(d==16)return vmovn_u16(vcombine_u16(vrshrn_n_u32(lo,10),vrshrn_n_u32(hi,10)));
 return vmovn_u16(vcombine_u16(vrshrn_n_u32(lo,12),vrshrn_n_u32(hi,12)));
}
static void hr_plane(uint8_t *out,const uint8_t *src,int64_t stride,int height,
                     const struct hr_block *map,int left,int top,int n,int d){
 if(n==3 && d==2){hr_two_thirds(out,src+3*(top/2)*stride+3*(left/2),stride);return;}
 int bytes=n>d?32:16,latest=-1;
 uint16_t rows[2][HR_W];
 for(int y=0;y<HR_H;y++,out+=HR_W){
  struct hr_sample s=hr_weights(top+y,n,d,height);
  if(latest<s.start)latest=s.start-1;
  while(latest<s.start+1){
   latest++;
   hr_horizontal(rows[latest%2],src+latest*stride,map,bytes);
  }
  const uint16_t *p=rows[s.start%2],*q=rows[(s.start+1)%2];
  for(int x=0;x<HR_W;x+=8){
   uint16x8_t a=vld1q_u16(p+x),b=vld1q_u16(q+x);
   uint8x8_t v;
   if(d>=16)v=hr_wide(a,b,s,d);
   else{
    uint16x8_t t=vmlaq_n_u16(vmulq_n_u16(a,s.a),b,s.b);
    if(n==9)v=hr_div81(t);
    else v=d==4?vrshrn_n_u16(t,6):vrshrn_n_u16(t,8);
   }
   vst1_u8(out+x,v);
  }
 }
}

static inline int16x8_t hr_signed(uint8x8_t v){
 return vreinterpretq_s16_u16(vsubl_u8(v,vdup_n_u8(128)));
}
static int paint_highres(AVFrame *f,int full,int mul,int rv,int gu,int gv,int bu){
 if(!video_back || !fb || !f ||
    !((f->width==3840 && f->height==2160)||(f->width==2880 && f->height==1620)) ||
    (f->format!=AV_PIX_FMT_YUV420P && f->format!=AV_PIX_FMT_YUVJ420P) ||
    (crop.scale!=1 && crop.scale!=2 && crop.scale!=4) ||
    (unsigned)crop.x>=W || (unsigned)crop.y>=H)return 0;
 for(int p=0;p<3;p++){
  int w=f->width>>(p!=0);
  if(!f->data[p] || (f->linesize[p]<w && f->linesize[p]>-w))return 0;
 }
 if(crop.scale==1){
  hr_full(f,full,mul,rv,gu,gv,bu);
  return 1;
 }
 int z=(int)crop.scale;
 int left=z*clip_origin(crop.x,W/z,W,0);
 int top=z*(clip_origin(crop.y,H/z,H,HR_TOP)-HR_TOP);
 int n=f->width==3840?3:9,d=(n==3?1:4)*z;
 struct hr_block maps[2][W/16];
 hr_prepare(maps[0],left,n,d,f->width);
 hr_prepare(maps[1],left,n,d*2,f->width/2);
 for(int y=0;y<H;y+=HR_H)for(int x=W-HR_W;x>=0;x-=HR_W){
  uint8_t planes[3][HR_W*HR_H];
  for(int p=0;p<3;p++){
   int shift=p!=0;
   hr_plane(planes[p],f->data[p],f->linesize[p],f->height>>shift,
            maps[shift]+x/16,left+x,top+y,n,d<<shift);
  }
  for(int col=HR_W-8;col>=0;col-=8)for(int row=0;row<HR_H;row+=8){
   uint8x8_t v[3][8];
   for(int p=0;p<3;p++){
    for(int j=0;j<8;j++)v[p][j]=vld1_u8(planes[p]+(row+j)*HR_W+col);
    transpose8(v[p]);
   }
   for(int j=7;j>=0;j--)
    rgba8(fb+pos(x+col+j,y+row),v[0][j],hr_signed(v[1][j]),hr_signed(v[2][j]),
          full,mul,rv,gu,gv,bu);
  }
 }
 return 1;
}
