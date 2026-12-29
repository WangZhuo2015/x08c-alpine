// Redmi X08C Linux framebuffer applications. All coordinates are landscape.
#define _GNU_SOURCE
#include <fcntl.h>
#include <errno.h>
#include <linux/fb.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <signal.h>
#include <pthread.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <libavcodec/avcodec.h>
#include <libavutil/base64.h>

enum { W=1280,H=800,PIX=W*H, BYTES=PIX*4 };
static uint32_t *fb, canvas[PIX],wall[PIX];
static int video_back,notify_fd=-1,offscreen;
static uint8_t digits[12][166][116],small[12][52][38];
static double now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec*1e-9;}
static void die(const char *s){perror(s);exit(1);}
static void load(const char *name,void *dst,size_t size){
 FILE *f=fopen(name,"rb");if(!f||fread(dst,1,size,f)!=size)die(name);fclose(f);
}
static void screen(void){
 int fd=open(video_back?"/dev/fb1":"/dev/fb0",O_RDWR);
 struct fb_fix_screeninfo fix; struct fb_var_screeninfo v;
 if(fd<0||ioctl(fd,FBIOGET_FSCREENINFO,&fix)||ioctl(fd,FBIOGET_VSCREENINFO,&v))die("fb0");
 if(v.xres!=H||v.yres!=W||v.bits_per_pixel!=32||v.xoffset||v.yoffset||fix.line_length!=3200||fix.smem_len<BYTES||v.red.offset!=(video_back?16:0)||v.green.offset!=8||v.blue.offset!=(video_back?0:16)){fprintf(stderr,"unexpected panel layout\n");exit(2);}
 if(video_back && (fix.smem_start!=0x7e9a8000 || v.transp.offset!=24 || v.transp.length!=8))exit(2);
 fb=mmap(0,BYTES,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);if(fb==MAP_FAILED)die("mmap");close(fd);
}
static inline int pos(int x,int y){return (W-1-x)*H+y;}
#ifdef X08_TWILIGHT
#include "../twilight/graphics/viewport.h"
#endif
static void show(void){memcpy(fb,canvas,BYTES);}
static void number(const char *s,int x,int y,int big){
 int w=big?116:38,h=big?166:52;
 for(;*s;s++){
  int n=*s==':'?10:*s=='-'?11:*s-'0'; if(n<0||n>11)continue;
  const unsigned char *a=big?&digits[n][0][0]:&small[n][0][0];
  for(int j=0;j<h;j++)for(int i=0;i<w;i++){
   int k=a[j*w+i];if(!k)continue;
   unsigned char *p=(unsigned char*)&canvas[pos(x+i,y+j)];
   for(int c=0;c<3;c++)p[c]+=((255-p[c])*k+127)/255;
  }
  x+=(n==10?w/2:w);
 }
}
static long deadline(void){
 FILE *f=fopen("/x08/timer","r");long d=0;
 if(f){if(fscanf(f,"%ld",&d)!=1)d=0;fclose(f);}return d;
}
static int lockui(void){int fd=open("/run/x08-display",O_CREAT|O_RDWR,0600);if(fd<0||flock(fd,LOCK_EX|LOCK_NB)){if(fd>=0)close(fd);return -1;}return fd;}
static void drawclock(time_t ts){
 memcpy(canvas,wall,BYTES);char str[32];struct tm tm;localtime_r(&ts,&tm);
 if(tm.tm_year<125){number("--:--",72,198,1);}
 else {
  strftime(str,sizeof str,"%H:%M",&tm);number(str,72,198,1);
  strftime(str,sizeof str,"%Y-%m-%d",&tm);number(str,80,400,0);
 }
 long d=deadline();
 if(d>0){int rem=d>ts?(d-ts>5400?5400:d-ts):0;
  snprintf(str,sizeof str,"%02d:%02d",rem/60,rem%60);number(str,993,646,0);
  if(rem==0 && (ts&1))for(int x=985;x<1170;x++)for(int y=707;y<712;y++)canvas[pos(x,y)]=0xff7da3ff;
 }
}
static void clockinit(void){load("clock.rgba",wall,BYTES);load("digits.raw",digits,sizeof digits);load("small.raw",small,sizeof small);}
#include "touch.h"
static int usb=0;
static int readn(void *v,size_t n){
 if(!usb)return fread(v,1,n,stdin)==n;
 static unsigned char chunk[3072];static size_t off=0,avail=0;
 while(n){
  if(off==avail){
   char line[3900];ack();
   if(!fgets(line,sizeof line,stdin))return 0;
   line[strcspn(line,"\r\n")]=0;
   int z=av_base64_decode(chunk,line,sizeof chunk);
   if(z<1)return 0;
   avail=z;off=0;
  }
  size_t take=(n<avail-off?n:avail-off);
  memcpy(v,chunk+off,take);v=(unsigned char*)v+take;
  off+=take;n-=take;
 }
 return 1;
}
static uint32_t le32(void){uint8_t b[4];if(!readn(b,4))return 0;return b[0]|(b[1]<<8)|(b[2]<<16)|((uint32_t)b[3]<<24);}
static int page(void){
 // Bound every run to a complete RGBA screen before touching the LCD.
 uint32_t count=le32(),idx=0;
 if(count==UINT32_MAX)return 2;
 if(!count||count>PIX)return 0;
 for(uint32_t i=0;i<count;i++){
  uint32_t run=le32(),color=le32();
  if(feof(stdin)||!run||run>PIX-idx)return 0;
  for(uint32_t j=0;j<run;j++)canvas[idx++]=color|0xff000000;
 }
 if(idx!=PIX)return 0;
 show();return 1;
}
static inline int clip(int x){return x<0?0:x>255?255:x;}
#include "color.h"
#ifdef X08_TWILIGHT
#include "../twilight/graphics/highres.h"
#endif
static _Atomic int shown,errors;
static double first,started,work[20000];
static void paint(AVFrame *f){
 int w=f->width,h=f->height;
 if(w<2||h<2||w>4096||h>2304||(f->format!=AV_PIX_FMT_YUV420P && f->format!=AV_PIX_FMT_YUVJ420P)){errors++;return;}
 int ow=W,oh=h*W/w;
 if(oh>H){oh=H;ow=w*H/h;}
 if(!ow||!oh)return;
 int x0=(W-ow)/2,y0=(H-oh)/2;
 int hd=f->colorspace==AVCOL_SPC_BT709;
 int full=f->color_range==AVCOL_RANGE_JPEG||f->format==AV_PIX_FMT_YUVJ420P;
 int mul=full?256:298,rv=full?(hd?403:359):(hd?459:409),gu=full?(hd?48:88):(hd?55:100);
 int gv=full?(hd?120:183):(hd?136:208),bu=full?(hd?475:454):(hd?541:516);
#ifdef X08_TWILIGHT
 // Crop from the decoded source before downscaling to the panel.
 if(w>W){
  viewport_read(notify_fd);
  if(paint_highres(f,full,mul,rv,gu,gv,bu)){
   if(!shown)first=now()-started;
   shown++;
   return;
  }
 }
 uint32_t *output=view_begin();
#endif
 int direct=video_back&&((w==1280&&h==720)||(w==848&&h==480));
 // The top plane blends with firmware planes. Letterbox pixels must be opaque.
 static int oldw=-1,oldh=-1;
 if(!direct&&(oldw!=ow||oldh!=oh)){
  for(int i=0;i<PIX;i++)canvas[i]=0xff000000u;
  oldw=ow;oldh=oh;
 }
 int sy[H];for(int y=0;y<oh;y++)sy[y]=y*h/oh;
 if(w==1280&&h==720)neon720(f,full,mul,rv,gu,gv,bu);
 else if(w==848&&h==480)neon848(f,full,mul,rv,gu,gv,bu);
 else for(int b=0;b<ow;b+=32)for(int y=0;y<oh;y++){
  int r=sy[y];const uint8_t *Y=f->data[0]+r*f->linesize[0],*U=f->data[1]+(r/2)*f->linesize[1],*V=f->data[2]+(r/2)*f->linesize[2];
  for(int x=b;x<ow&&x<b+32;x++){
   int z=ow==w?x:x*w/ow,u=U[z/2]-128,v=V[z/2]-128,l=(Y[z]-(full?0:16))*mul+128;
   unsigned red=clip((l+rv*v)>>8),blue=clip((l+bu*u)>>8);
   canvas[pos(x+x0,y+y0)]=0xff000000|(video_back?blue:red)|(clip((l-gu*u-gv*v)>>8)<<8)|((video_back?red:blue)<<16);
  }
 }
 if(!direct)show();
#ifdef X08_TWILIGHT
 view_end(output,w,h);
#endif
 if(!shown)first=now()-started;
 shown++;
}
static int cmp(const void*a,const void*b){double x=*(double*)a,y=*(double*)b;return (x>y)-(x<y);}
static void result(const char *name,int n,int samples){
 double t=now()-started;
 struct rusage ru;getrusage(RUSAGE_SELF,&ru);
 double cpu=ru.ru_utime.tv_sec+ru.ru_stime.tv_sec+(ru.ru_utime.tv_usec+ru.ru_stime.tv_usec)/1e6;
 qsort(work,samples,sizeof(double),cmp);
 printf("%s frames=%d errors=%d elapsed_s=%.3f fps=%.2f cpu_s=%.3f cpu_pct=%.1f first_ms=%.1f p50_ms=%.2f p95_ms=%.2f peak_rss_kib=%ld\n",name,n,errors,t,n/t,cpu,100*cpu/t,first*1000,work[samples/2],work[samples*95/100],ru.ru_maxrss);
}
// The live pipe carries a little-endian length and receive timestamp (us).
// Length flags request a discontinuity flush or a reference-only decode.
// The old USB/diagnostic length-only pipe remains compatible.
enum { RESET_REFS=0x40000000u, REFERENCE_ONLY=0x80000000u };
static double last_picture,latency[20000];
static int stalled,stalls,measured;
static _Atomic int skipped;
static pthread_mutex_t presentation=PTHREAD_MUTEX_INITIALIZER;
static void notify_panel(char code){
 if(notify_fd<0)return;
 ssize_t n;
 do n=write(notify_fd,&code,1);while(n<0&&errno==EINTR);
 if(n!=1)exit(5);
}
static void pause_notice(void){
 if(video_back){notify_panel('S');stalled=1;stalls++;return;}
 // Save the underlying pixels, including any letterbox area. The LCD still
 // shows the warning until the next complete frame replaces it.
 for(int x=428;x<852;x++)memcpy(wall+pos(x,62),canvas+pos(x,62),72*sizeof(uint32_t));
 box(428,62,424,72,0xff302016);
 box(428,62,6,72,0xff80b6ff);
 message(20,640,98);
 show();
 for(int x=428;x<852;x++)memcpy(canvas+pos(x,62),wall+pos(x,62),72*sizeof(uint32_t));
 stalled=1;stalls++;
}
// The HD renderer may refresh the watchdog while the input thread reads
// another picture. Never hold this lock over poll(), decoding or scaling.
static int input_timeout(void){
 pthread_mutex_lock(&presentation);
 double age=now()-last_picture;
 if(shown&&!stalled&&age>=1.25&&age<6.)pause_notice();
 double until=shown?(stalled?6.:1.25):15.;
 pthread_mutex_unlock(&presentation);
 return age>=until?0:(int)((until-age)*1000)+1;
}
static int live_read(void *dest,size_t length){
 uint8_t *p=dest;
 while(length){
  int timeout=input_timeout();
  if(!timeout)return 0;
#ifdef X08_TWILIGHT
  // The first parallel presentation can finish during the input wait.
  if(source_pixels>1280*720&&timeout>250)timeout=250;
#endif
  struct pollfd fd={.fd=STDIN_FILENO,.events=POLLIN};
  int ok=poll(&fd,1,timeout);
  if(!ok||(ok<0&&errno==EINTR))continue;
  if(ok<0)return 0;
  ssize_t n=read(STDIN_FILENO,p,length);
  if(n<0&&errno==EINTR)continue;
  if(n<=0)return 0;
  p+=n;length-=n;
 }
 return 1;
}
// Keep only relative presentation times. Never log camera timestamps or pixels.
enum { DRIFT_WINDOW=100 };
struct rendered_clock {
 double early[DRIFT_WINDOW], recent[DRIFT_WINDOW], start;
 uint64_t base, previous;
 unsigned frames, resets;
};
static struct rendered_clock completed;
static void record_completion(double finish,uint64_t pts){
#ifdef X08_FIXTURE_HASH
 // Offscreen test build only. Hash all rotated pixels, including the bars.
 uint64_t digest=14695981039346656037ULL;
 for(size_t i=0;i<PIX;i++){
  digest^=fb[i];
  digest*=1099511628211ULL;
 }
 printf("fixture=%llu hash=%016llx\n",(unsigned long long)pts,(unsigned long long)digest);
#endif
 struct rendered_clock *c=&completed;
 if(c->frames && (pts<c->previous || pts-c->previous>6000)){
  c->frames=0;c->resets++;
 }
 if(!c->frames){c->start=finish;c->base=pts;}
 c->previous=pts;
 double delta=(finish-c->start)*1000-(double)(pts-c->base);
 if(c->frames<DRIFT_WINDOW)c->early[c->frames]=delta;
 c->recent[c->frames++%DRIFT_WINDOW]=delta;
}
static double median100(double *t){
 qsort(t,DRIFT_WINDOW,sizeof(double),cmp);
 return (t[49]+t[50])*.5;
}
static void report_completion(void){
 struct rendered_clock *c=&completed;
 printf("offscreen=1 pts_frames=%u pts_resets=%u ",c->frames,c->resets);
 // The two observation windows must not overlap.
 if(c->frames>=2*DRIFT_WINDOW && c->previous>c->base)
  printf("render_drift_ms=%.2f ",median100(c->recent)-median100(c->early));
}
#include "vdec.h"
static void present_video(AVFrame *f,int live){
 double arrival=live&&f->pts>=0?(double)(f->pts/2)/1e6:now();
 if(live&&((f->pts&1)||now()-arrival>.45)){skipped++;return;}
 int before=shown;
 paint(f);
 if(!live||shown==before)return;
 pthread_mutex_lock(&presentation);
 if(video_back&&(shown==1||stalled))notify_panel('F');
 last_picture=now();stalled=0;
 pthread_mutex_unlock(&presentation);
#ifdef X08_TWILIGHT
 // Periodic presentation count, including gaps. It is advisory and must
 // never delay the next picture or carry image data across the UI socket.
 if(source_pixels>1280*720 && notify_fd>=3){
  static unsigned previous;
  static double report;
  if(!report){report=last_picture;previous=shown;}
  else if(last_picture-report>=1.){
   uint32_t progress[2]={0x58303850u,shown-previous};
   if(send(notify_fd,progress,sizeof progress,MSG_DONTWAIT|MSG_NOSIGNAL)==sizeof progress){
    report=last_picture;previous=shown;
   }
  }
 }
#endif
 if(offscreen){
  uint64_t pts;
  if(!f->opaque_ref || f->opaque_ref->size!=sizeof pts)errors++;
  else{
   memcpy(&pts,f->opaque_ref->data,sizeof pts);
   record_completion(last_picture,pts);
  }
 }
 latency[measured++%20000]=(last_picture-arrival)*1000;
}
#ifdef X08_TWILIGHT
#include "../twilight/graphics/live_output.h"
#endif
static int camera(int live,int hevc){
 av_log_set_level(AV_LOG_ERROR);
 const AVCodec *codec=avcodec_find_decoder(hevc?AV_CODEC_ID_HEVC:AV_CODEC_ID_H264);
 if(!codec)return 3;
 AVCodecContext *ctx=avcodec_alloc_context3(codec);
 if(!ctx)return 2;
 // Keep H.264 live single-threaded and USB in throughput mode. HEVC WPP
 // can split one picture across two cores without queuing the next frame.
 ctx->thread_count=live?(hevc?2:1):3;
 ctx->thread_type=live&&hevc?FF_THREAD_SLICE:FF_THREAD_FRAME;
#ifdef X08_TWILIGHT
 if(live&&hevc)viewport_read(notify_fd);
 int parallel=live&&hevc&&source_pixels>1280*720;
 uint32_t received=0;
 if(parallel){
  ctx->thread_count=3;
  ctx->thread_type=FF_THREAD_FRAME;
  // On this Cortex-A35, filtering every UHD inter picture can saturate
  // decoding before even the first fresh picture reaches the panel. Keep
  // the full intra filters and resolution, including for local zoom.
  if(source_pixels>=3840*2160)ctx->skip_loop_filter=AVDISCARD_NONINTRA;
 }
#endif
 ctx->max_pixels=4096*2304;
 if(offscreen)ctx->flags|=AV_CODEC_FLAG_COPY_OPAQUE;
 if(avcodec_open2(ctx,codec,NULL)<0)return 3;
 AVPacket *p=av_packet_alloc();AVFrame *f=av_frame_alloc();int samples=0;
 if(!p||!f)return 3;
 last_picture=now();
#ifdef X08_TWILIGHT
 if(parallel)parallel=output_start();
#endif
 for(;;){
  unsigned n,flags=0;
  uint64_t stamp=0,pts=0;
  if(live){
   uint32_t header[3];
   if(!live_read(header,sizeof header))break;
   flags=header[0]&(RESET_REFS|REFERENCE_ONLY);
   n=header[0]&~flags;
   stamp=header[1]|((uint64_t)header[2]<<32);
   if(!n||stamp>INT64_MAX/2){errors++;break;}
   if(offscreen&&!live_read(&pts,sizeof pts)){errors++;break;}
   if(flags&RESET_REFS)avcodec_flush_buffers(ctx);
  }else n=le32();
  if(n>(8u<<20)){errors++;break;}
  if(n&&av_new_packet(p,n)<0){errors++;break;}
  // Cancellation closes the live pipe immediately, even during a large IDR.
  if(n&&!(live?live_read(p->data,n):readn(p->data,n))){if(!live)errors++;break;}
#ifdef X08_TWILIGHT
  // Do not let the pipe conceal a queue of small UHD inter pictures.
  // This receipt only acknowledges input. It is never a paint notification.
  if(parallel && source_pixels>=3840*2160 && notify_fd>=3){
   uint32_t receipt[2]={0x58303841u,++received};
   send(notify_fd,receipt,sizeof receipt,MSG_DONTWAIT|MSG_NOSIGNAL);
  }
#endif
  double st=now();int prev=shown,parallel_frame=0;
  if(n&&p->size>0)p->pts=live?(int64_t)(stamp*2+!!(flags&REFERENCE_ONLY)):shown;
  if(offscreen){
   p->opaque_ref=av_buffer_alloc(sizeof pts);
   if(!p->opaque_ref){errors++;break;}
   memcpy(p->opaque_ref->data,&pts,sizeof pts);
  }
  if(avcodec_send_packet(ctx,n?p:NULL)<0)errors++;
  int r;
  while((r=avcodec_receive_frame(ctx,f))==0){
#ifdef X08_TWILIGHT
   if(parallel){output_latest(f);parallel_frame=1;}
   else
#endif
   present_video(f,live);
   av_frame_unref(f);
  }
  if(r!=AVERROR(EAGAIN)&&r!=AVERROR_EOF)errors++;
  // In parallel mode measure the decoder's own work. Presentation may
  // finish while poll() is sleeping. local_p* still ends at actual paint.
  if((parallel_frame||shown>prev)&&samples<20000)work[samples++]=(now()-st)*1000;
  av_packet_unref(p);if(!n)break;
 }
#ifdef X08_TWILIGHT
 if(parallel)output_stop();
#endif
 avcodec_free_context(&ctx);av_frame_free(&f);av_packet_free(&p);
 if(live){
  int count=measured>20000?20000:measured;
  qsort(latency,count,sizeof(double),cmp);
  printf("ovl=%d local_p50_ms=%.2f local_p95_ms=%.2f skipped=%d stalls=%d ",
         video_back,latency[count/2],latency[count*95/100],skipped,stalls);
 }
 if(offscreen)report_completion();
 if(hevc)printf("codec=hevc ");
 result("miloco",shown,samples);return !shown||errors;
}
int main(int argc,char **argv){
 started=now();if(argc<2)return 2;
#ifdef X08_TWILIGHT
 int test=!strcmp(argv[1],"camera-ram")||!strcmp(argv[1],"camera-vdec-ram");
 if(!test && strcmp(argv[1],"camera-ovl") && strcmp(argv[1],"camera-vdec-ovl"))return 2;
 if(test && argc>=3 && strcmp(argv[2],"--hevc")){
  notify_fd=atoi(argv[2]);
  if(!viewport_socket(notify_fd))return 2;
  for(int i=2;i<argc;i++)argv[i]=argv[i+1];
  argc--;
 }
#endif
 // The SDK sends complete Annex B access units in the same length-framed
 // protocol. Never send HEVC to the MT8167's H.264 VDEC interface.
 int hevc=argc>=3&&!strcmp(argv[argc-1],"--hevc");
 if(hevc){
  argc--;
  if(!((!strcmp(argv[1],"camera-ram")&&argc==2)||
       (!strcmp(argv[1],"camera-live")&&argc==3)||
       (!strcmp(argv[1],"camera-ovl")&&argc==4)||
       (!strcmp(argv[1],"camera")&&(argc==2||(argc==3&&!strcmp(argv[2],"usb"))))))return 2;
 }
#ifdef X08_FIXTURE_HASH
 if(strcmp(argv[1],"camera-ram")&&strcmp(argv[1],"camera-vdec-ram"))return 2;
#endif
 setenv("TZ","CST-8",1);tzset();
 if(!strcmp(argv[1],"timer")){
  if(argc!=3||!*argv[2]||strspn(argv[2],"0123456789")!=strlen(argv[2])||strlen(argv[2])>2)return 2;
  return timer_set(atoi(argv[2]));
 }
 if(!strcmp(argv[1],"watch"))return watch_cards();
 if(chdir("/x08/apps"))die("apps");
 int hw_ram=!strcmp(argv[1],"camera-vdec-ram"),hw_ovl=!strcmp(argv[1],"camera-vdec-ovl");
 if(hw_ram||!strcmp(argv[1],"camera-ram")){
  if(argc!=2)return 2;
  // Run the real OVL conversion and rotation without ever opening the display.
  struct rlimit core={0,0};
  if(setrlimit(RLIMIT_CORE,&core))return 2;
  fb=mmap(NULL,BYTES,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
  if(fb==MAP_FAILED)return 2;
  offscreen=video_back=1;
  return hw_ram?hardware_camera():camera(1,hevc);
 }
 if(hw_ovl||!strcmp(argv[1],"camera-ovl")){
  if(argc!=4 || !access("/x08/single-plane",F_OK))return 2;
  notify_fd=atoi(argv[3]);
#ifdef X08_TWILIGHT
  if(!viewport_socket(notify_fd))return 2;
#else
  struct stat check;
  if(notify_fd<3||fstat(notify_fd,&check)||!S_ISFIFO(check.st_mode))return 2;
#endif
  video_back=1;
 }
 screen();
 if(!strcmp(argv[1],"clock")){
  home();return 0;
 }
 if(video_back||(!strcmp(argv[1],"camera-live")&&argc==3)){
  // Use the parent's open file description. No display handoff race with
  // desktop, pairing or calibration while switching cameras.
  int fd=atoi(argv[2]);struct stat a,b;
  if(fd<3||fstat(fd,&a)||stat("/run/x08-display",&b)||a.st_dev!=b.st_dev||
     a.st_ino!=b.st_ino||flock(fd,LOCK_EX|LOCK_NB))return 4;
  return hw_ovl?hardware_camera():camera(1,hevc);
 }
 usb=argc==3 && !strcmp(argv[2],"usb");
 int lk=lockui(); for(int k=0;lk<0&&k<10;k++){usleep(10000);lk=lockui();} if(lk<0)return 4;
 if(!strcmp(argv[1],"muse"))return open_muse();
 if(!strcmp(argv[1],"music")){
  int rc=local_music();
  if(rc){music_notice(rc);show();sleep(3);}
  return rc;
 }
 if(!strcmp(argv[1],"calibrate"))return calibrate();
 if(usb)page_input=touch_open();
 if(!strcmp(argv[1],"camera"))return camera(0,hevc);
 if(!strcmp(argv[1],"page")){
  int n=0;for(;;){double start=now();int r=page();if(!r)break;if(r==2)continue;if(!n)first=now()-started;if(n<20000)work[n]=(now()-start)*1000;n++;}
  result("page",n,n<20000?n:20000);return n?0:2;
 }
 if(!strcmp(argv[1],"bench")){
  clockinit();
  for(int i=0;i<80;i++){double s=now();drawclock(time(NULL)+i*60);show();if(!i)first=now()-started;work[i]=(now()-s)*1000;}
  result("twilight",80,80);return 0;
 }
 return 2;
}
