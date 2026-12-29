// Benchmark the actual overlay converter with generated YUV frames and a RAM sink.
#define main check_all
#include "color-test.c"
#undef main
#include <time.h>
static double ticks(void){
 struct timespec tv;
 clock_gettime(CLOCK_MONOTONIC,&tv);
 return tv.tv_sec*1e3+tv.tv_nsec*1e-6;
}
static int cmpms(const void *a,const void *b){
 double x=*(const double*)a,y=*(const double*)b;
 return (x>y)-(x<y);
}
static void runsize(int width,int height){
 AVFrame f;
 for(int p=0;p<3;p++){
  int pitch=(((p?width/2:width)+63)/64)*64;
  f.linesize[p]=pitch;
  int n=(p?height/2:height)*pitch;
  f.data[p]=malloc(n);
  assert(f.data[p]);
  for(int i=0;i<n;i++)f.data[p][i]=(i*71+i/47+i/53+37*p)&255;
 }
 enum { N=60 };
 double elapsed[N];
 video_back=1;
 unsigned check=0;
 for(int i=-4;i<N;i++){
  f.data[0][0]=(unsigned char)i;
  double start=ticks();
  if(width==1280)neon720(&f,0,298,459,55,136,541);
  else neon848(&f,0,298,459,55,136,541);
  __asm__ volatile("":::"memory");
  if(i>=0)elapsed[i]=ticks()-start;
  check+=fb[pos(0,40)];
 }
 qsort(elapsed,N,sizeof(double),cmpms);
 printf("%dx%d n=%d p50=%.3f p95=%.3f check=%u\n",width,height,N,elapsed[N/2],elapsed[95*N/100],check);
 for(int p=0;p<3;p++)free(f.data[p]);
}
int main(void){
 runsize(1280,720);
 runsize(848,480);
 return 0;
}
