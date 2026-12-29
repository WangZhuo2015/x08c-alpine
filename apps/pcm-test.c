// X08C output-only PCM test. 100 ms of digital silence, no mixer changes.
#include "pcm-controls.h"
#include <sys/ioctl.h>
#include <sound/asound.h>
#include <unistd.h>
#include <stdio.h>
#include <limits.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
static void fail(const char *what){perror(what);exit(1);}
static void exact(struct snd_pcm_hw_params *h,int n,int v){
 if(n<=SNDRV_PCM_HW_PARAM_LAST_MASK){
  struct snd_mask *m=h->masks+(n-SNDRV_PCM_HW_PARAM_FIRST_MASK);
  memset(m,0,sizeof *m);m->bits[v/32]=1u<<(v%32);
 }else{
  struct snd_interval *i=h->intervals+(n-SNDRV_PCM_HW_PARAM_FIRST_INTERVAL);i->min=i->max=v;i->integer=1;
 }
}
int main(int argc, char **argv){
 int speaker=argc==2&&!strcmp(argv[1],"--speaker");
 if(argc!=1&&!speaker)return 2;
 alarm(12);
 int ctl=pcm_open_card(0);
 if(ctl<0)fail("X08C sound card");
 if(speaker){
  int active=pcm_pa_active(ctl);
  if(active<0)fail("X08C PA Active");
  printf("PA before playback = %d\n",active);
  if(active)return 4;
 }
 int fd=open("/dev/snd/pcmC0D0p",O_WRONLY|O_CLOEXEC);
 if(fd<0)fail("open");
 struct snd_pcm_hw_params h={.rmask=UINT_MAX};
 memset(h.masks,255,sizeof h.masks);
 for(unsigned i=0;i<sizeof h.intervals/sizeof h.intervals[0];i++)h.intervals[i].max=UINT_MAX;
 exact(&h,SNDRV_PCM_HW_PARAM_ACCESS,SNDRV_PCM_ACCESS_RW_INTERLEAVED);
 exact(&h,SNDRV_PCM_HW_PARAM_FORMAT,SNDRV_PCM_FORMAT_S16_LE);
 exact(&h,SNDRV_PCM_HW_PARAM_SUBFORMAT,SNDRV_PCM_SUBFORMAT_STD);
 exact(&h,SNDRV_PCM_HW_PARAM_CHANNELS,2);exact(&h,SNDRV_PCM_HW_PARAM_RATE,48000);
 exact(&h,SNDRV_PCM_HW_PARAM_PERIOD_SIZE,480);exact(&h,SNDRV_PCM_HW_PARAM_PERIODS,4);
 if(ioctl(fd,SNDRV_PCM_IOCTL_HW_PARAMS,&h)<0)fail("params");
 if(ioctl(fd,SNDRV_PCM_IOCTL_PREPARE)<0)fail("prepare");
 static short silence[4800*2];
 struct snd_xferi frame={.buf=silence,.frames=4800};
 if(ioctl(fd,SNDRV_PCM_IOCTL_WRITEI_FRAMES,&frame)<0)fail("write");
 printf("frames=%ld\n",(long)frame.result);
 int during=speaker?pcm_pa_active(ctl):0;
 if(ioctl(fd,SNDRV_PCM_IOCTL_DRAIN)<0)fail("drain");
 close(fd);
 if(frame.result!=4800)return 3;
 if(speaker){
  int after;
  // ASoC may keep the playback path powered for five seconds.
  for(int n=0; (after=pcm_pa_active(ctl))==1 && n<70; ++n)usleep(100000);
  printf("PA during playback = %d, after shutdown = %d\n",during,after);
  if(during!=1||after!=0)return 4;
 }
 close(ctl);
 puts("drain OK 48kHz stereo S16_LE");
 return 0;
}
