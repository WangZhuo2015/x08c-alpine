// Use a row-major YUV oracle independent of the VDEC tile reader.
#undef NDEBUG
#define main linear_oracle
#include "color-test.c"
#undef main
#include "mm21.h"
#include <time.h>
static double monotime(void){
 struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec*1e-9;
}
static unsigned sample(unsigned x,unsigned y,unsigned p){
 return (x*41+y*17+x*y*7+p*71+y/19+x/3+p*y)&255;
}
static void verify(unsigned w,unsigned h,int hd,int full,unsigned pad){
 unsigned pitch=w+pad,rows=(h+31)/32*32+pad;
 size_t area=(size_t)pitch*rows;
 uint8_t *l=malloc(area),*c=malloc(area/2);
 assert(l && c);
 memset(l,91,area);memset(c,213,area/2);
 unsigned offset=0;
 for(unsigned by=0;by<rows;by+=32)for(unsigned bx=0;bx<pitch;bx+=16){
  for(unsigned y=by;y<by+32;y++)for(unsigned x=bx;x<bx+16;x++){
   if(x<w&&y<h){
    l[offset]=sample(x,y,0);
    if(!(y%2))c[(offset/512)*256+(y-by)/2*16+x-bx]=sample(x/2,y/2,1+x%2);
   }
   offset++;
  }
 }
 struct tiled_video v={l,c,{area,area/2},pitch,rows,w,h,full,hd};
 memset(fb,0x76,sizeof fb);
 assert(!paint_mm21(&v));
 unsigned out=h*W/w,top=(H-out)/2;
 int mul=full?256:298,rv=full?(hd?403:359):(hd?459:409),gu=full?(hd?48:88):(hd?55:100);
 int gv=full?(hd?120:183):(hd?136:208),bu=full?(hd?475:454):(hd?541:516);
 for(unsigned x=0;x<W;x++)for(unsigned y=0;y<H;y++){
  uint32_t expected=0xff000000;
  if(y>=top&&y<top+out){
   int i=x*w/W,j=(y-top)*h/out;
   int a=((int)sample(i,j,0)-(full?0:16))*mul+128;
   int u=(int)sample(i/2,j/2,1)-128,b=(int)sample(i/2,j/2,2)-128;
   expected|=clip((a+rv*b)>>8)<<16|clip((a-gu*u-gv*b)>>8)<<8|clip((a+bu*u)>>8);
  }
  assert(fb[(1279-x)*800+y]==expected);
 }
 struct tiled_video bad=v;
 bad.bytes[0]--;assert(paint_mm21(&bad)<0);
 bad=v;bad.bytes[1]--;assert(paint_mm21(&bad)<0);
 bad=v;bad.stride--;assert(paint_mm21(&bad)<0);
 bad=v;bad.rows--;assert(paint_mm21(&bad)<0);
 bad=v;bad.height++;assert(paint_mm21(&bad)<0);
 bad=v;bad.uv=NULL;assert(paint_mm21(&bad)<0);
 if(!pad&&!hd&&!full){
  double t=monotime();
  for(int i=0;i<20;i++)assert(!paint_mm21(&v));
  printf("MM21 %ux%u 20 runs mean_ms=%.3f\n",w,h,(monotime()-t)*50);
 }
 free(l);free(c);
}
int main(void){
 assert(!linear_oracle());
 video_back=1;
 for(int i=0;i<8;i++){
  verify(1280,720,i&1,i&2,i&4?32:0);
  verify(848,480,i&1,i&2,i&4?32:0);
 }
 puts("PASS 16 MM21 surfaces, 16384000 pixels, 96 invalid layouts");
 return 0;
}
