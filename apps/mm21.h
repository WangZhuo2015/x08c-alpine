// MT8167 MM21 to the X08C rear plane. Include after color.h.
// Each tile stores 16x32 Y bytes and 16x16 interleaved UV bytes.
// Fetch one 16-column strip at a time from uncached V4L2 DMA memory.
// Both 8-column conversion passes then read the same cacheable strip.
struct tiled_video {
 const uint8_t *y, *uv;
 size_t bytes[2];
 unsigned stride, rows, width, height;
 int full, hd;
};
static int tiled_layout(const struct tiled_video *v){
 if(!((v->width==1280 && v->height==720)||(v->width==848 && v->height==480)))return 0;
 if(v->stride<v->width || v->rows<v->height || v->stride>4096 || v->rows>2304 ||
    v->stride%16 || v->rows%32)return 0;
 size_t area=(size_t)v->stride*v->rows;
 return v->bytes[0]>=area && v->bytes[1]>=area/2;
}
static int paint_mm21(const struct tiled_video *v){
 if(!video_back || !tiled_layout(v) || !v->y || !v->uv)return -1;
 int w=v->width,h=v->height,full=v->full,hd=v->hd;
 int mul=full?256:298,rv=full?(hd?403:359):(hd?459:409),gu=full?(hd?48:88):(hd?55:100);
 int gv=full?(hd?120:183):(hd?136:208),bu=full?(hd?475:454):(hd?541:516);
 int oh=h*W/w,top=(H-oh)/2;
 uint32_t rows[8*H],out[H];
 uint16_t src[H];
 for(int j=0;j<8*H;j++)rows[j]=0xff000000u;
 if(w!=W){
  for(int j=0;j<H;j++)out[j]=0xff000000u;
  for(int y=0;y<oh;y++)src[y]=y*h/oh;
 }
 uint8_t strip[16*720+8*720] __attribute__((aligned(64)));
 for(int x=w-8;x>=0;x-=8){
  if(x&8){
   for(int y=0;y<h;y+=32){
    size_t tile=(size_t)(y/32)*v->stride/16+x/16;
    int height=h-y<32?h-y:32;
    memcpy(strip+16*y,v->y+tile*512,16*height);
    memcpy(strip+16*720+8*y,v->uv+tile*256,8*height);
   }
  }
  for(int y=0;y<h;y+=8){
   const uint8_t *yp=strip+16*y+(x%16);
   const uint8_t *cp=strip+16*720+8*y+(x%16);
   uint8x8_t l[8];
   for(int j=0;j<8;j++)l[j]=vld1_u8(yp+16*j);
   transpose8(l);
   uint8x16_t a=vcombine_u8(vld1_u8(cp),vld1_u8(cp+16));
   uint8x16_t b=vcombine_u8(vld1_u8(cp+32),vld1_u8(cp+48));
   uint8x16_t us=vuzp1q_u8(a,b),vs=vuzp2q_u8(a,b);
   for(int j=0;j<8;j+=2){
    uint8x8_t map=vadd_u8((uint8x8_t){0,0,4,4,8,8,12,12},vdup_n_u8(j/2));
    int16x8_t u=gather_uv(us,map),c=gather_uv(vs,map);
    uint32_t *p=rows+(7-j)*H+y+top;
    rgba8(p,l[j],u,c,full,mul,rv,gu,gv,bu);
    rgba8(p-H,l[j+1],u,c,full,mul,rv,gu,gv,bu);
   }
  }
  if(w==W)memcpy(fb+pos(x+7,0),rows,sizeof rows);
  else for(int j=7;j>=0;j--){
   uint32_t *row=rows+(7-j)*H+top;
   for(int y=0;y<oh;y++)out[top+y]=row[src[y]];
   int begin=((x+j)*W+w-1)/w,end=((x+j+1)*W+w-1)/w;
   for(int i=begin;i<end;i++)memcpy(fb+pos(i,0),out,sizeof out);
  }
 }
 return 0;
}
