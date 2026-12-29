// Check the production NEON paths against the scalar YUV420 sampler on ARM64.
// Includes odd chroma alignment at the right edge, padding, rotation and bars.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
enum { W=1280,H=800 };
static uint32_t canvas[W*H],fb[W*H];
static int video_back;
static inline int pos(int x,int y){return (W-1-x)*H+y;}
typedef struct { uint8_t *data[3]; int linesize[3]; } AVFrame;
#include "color.h"
static unsigned clip(int x){return x<0?0:x>255?255:x;}
static void compare(int w,int h,int pad,int full,int hd,int reversed){
 AVFrame f;
 uint8_t *base[3];
 int mul=full?256:298,rv=full?(hd?403:359):(hd?459:409),gu=full?(hd?48:88):(hd?55:100);
 int gv=full?(hd?120:183):(hd?136:208),bu=full?(hd?475:454):(hd?541:516);
 for(int i=0;i<3;i++){
  f.linesize[i]=(i?w/2:w)+pad;
  int n=(i?h/2:h)*f.linesize[i];
  base[i]=f.data[i]=malloc(n);
  assert(f.data[i]);
  for(int j=0;j<n;j++)f.data[i][j]=(j*71+j/47+j/53+37*i)&255;
  if(reversed){
   f.data[i]+=n-f.linesize[i];
   f.linesize[i]=-f.linesize[i];
  }
 }
 for(int k=0;k<W*H;k++)canvas[k]=0xff000000u;
 memset(fb,0x56,sizeof fb);
 if(w==848)neon848(&f,full,mul,rv,gu,gv,bu);
 else neon720(&f,full,mul,rv,gu,gv,bu);
 int oh=h*W/w,top=(H-oh)/2;
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
  uint32_t expected=0xff000000u;
  if(y>=top&&y<top+oh){
   int r=(y-top)*h/oh,z=x*w/W;
   int u=f.data[1][r/2*f.linesize[1]+z/2]-128;
   int v=f.data[2][r/2*f.linesize[2]+z/2]-128;
   int l=(f.data[0][r*f.linesize[0]+z]-(full?0:16))*mul+128;
   expected=0xff000000|clip((l+rv*v)>>8)|(clip((l-gu*u-gv*v)>>8)<<8)|(clip((l+bu*u)>>8)<<16);
  }
  if(video_back){
   expected=(expected&0xff00ff00u)|((expected>>16)&255)|((expected&255)<<16);
   assert(expected==fb[pos(x,y)]);
  }
  else assert(expected==canvas[pos(x,y)]);
 }
 for(int i=0;i<3;i++)free(base[i]);
}
int main(void){
 for(video_back=0;video_back<=1;video_back++)for(int i=0;i<16;i++){
  compare(848,480,i&4?24:0,i&1,i&2,i&8);
  compare(1280,720,i&4?32:0,i&1,i&2,i&8);
 }
 puts("PASS NEON 64 frames, 65536000 pixels: both planes, 848x480 + 1280x720, 601/709, full/limited, packed/padded, +/- stride");
 return 0;
}
