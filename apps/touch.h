// Input axes are independent of the firmware framebuffer orientation.
#include <linux/input.h>
#include <poll.h>
struct finger { int fd,x,y,down,was_down,mode; };
static int touchmode(void) {
 int mode=0;
 FILE *f=fopen("/x08/touch-map","r");
 if(f){if(fscanf(f,"%d",&mode)!=1 || mode<0 || mode>7)mode=0;fclose(f);}
 return mode;
}
static struct finger touch_open(void){
 struct finger s={.fd=-1,.mode=touchmode()};
 for(int i=0;i<16;i++){
  char name[80];snprintf(name,sizeof name,"/dev/input/event%d",i);
  int fd=open(name,O_RDONLY|O_NONBLOCK|O_CLOEXEC);
  if(fd<0)continue;
  struct input_absinfo ax,ay;
  if(ioctl(fd,EVIOCGABS(ABS_MT_POSITION_X),&ax)==0 &&
     ioctl(fd,EVIOCGABS(ABS_MT_POSITION_Y),&ay)==0){
   s.fd=fd;break;
  }
  close(fd);
 }
 return s;
}
static void project(int mode,int a,int b,int *x,int *y){
 int u=(mode&1)?b:a, v=(mode&1)?a:b;
 *x=(mode&2)?W-1-u:u; *y=(mode&4)?H-1-v:v;
}
static int tap(struct finger *s,int *x,int *y){
 if(s->fd<0)return 0;
 struct input_event e;
 while(read(s->fd,&e,sizeof e)==sizeof e){
  if(e.type==EV_KEY && e.code==BTN_TOUCH)s->down=e.value;
  if(e.type==EV_ABS && e.code==ABS_X)s->x=e.value;
  if(e.type==EV_ABS && e.code==ABS_Y)s->y=e.value;
  if(e.type==EV_SYN && e.code==SYN_DROPPED){s->down=s->was_down=1;continue;}
  if(e.type!=EV_SYN || e.code!=SYN_REPORT)continue;
  int hit=s->down&&!s->was_down;s->was_down=s->down;
  if(hit){project(s->mode,s->x,s->y,x,y);return 1;}
 }
 return 0;
}
static int card(int x,int y){
 if(y<626||y>736)return 0;
 if(x>=72&&x<=320)return 1;
 if(x>=340&&x<=588)return 2;
 if(x>=608&&x<=890)return 3;
 if(x>=910&&x<=1208)return 4;
 return 0;
}
static int watch_cards(void){
 struct finger s=touch_open();
 if(s.fd<0)return 2;
 int lock=open("/run/x08-watch",O_RDWR|O_CREAT,0600);
 if(lock<0||flock(lock,LOCK_EX|LOCK_NB)<0)return 3;
 struct pollfd p={.fd=s.fd,.events=POLLIN};
 int x,y;
 while(poll(&p,1,-1)>0 && (p.revents&POLLIN)){
  if(tap(&s,&x,&y)){
   int c=card(x,y);
   if(c==2){int ui=lockui();if(ui<0)continue;close(ui);printf("CARD %d\n",c);return 0;}
  }
 }
 return 1;
}
static int listening(void){
 int fd=open("/run/x08-watch",O_RDONLY);
 if(fd<0)return 0;
 int active=flock(fd,LOCK_EX|LOCK_NB)!=0;
 close(fd);return active;
}
static void box(int x,int y,int w,int h,uint32_t color){
 for(int i=x;i<x+w;i++)for(int j=y;j<y+h;j++)canvas[pos(i,j)]=color;
}
static void message(int id,int cx,int cy){
 // Each alpha mask is 640 x 56 and fits in the landscape canvas.
 static uint8_t alpha[56][640];
 FILE *f=fopen("labels.raw","rb");if(!f)return;
 if(fseek(f,id*sizeof alpha,SEEK_SET)||fread(alpha,1,sizeof alpha,f)!=sizeof alpha){fclose(f);return;}
 fclose(f);
 for(int j=0;j<56;j++)for(int i=0;i<640;i++){
  int x=cx-320+i,y=cy-28+j,k=alpha[j][i]; if(!k||x<0||x>=W||y<0||y>=H)continue;
  unsigned char *p=(unsigned char*)&canvas[pos(x,y)];
  for(int c=0;c<3;c++)p[c]+=((255-p[c])*k+127)/255;
 }
}
static void dot(int x,int y,int r,uint32_t color){
 for(int u=-r;u<=r;u++)for(int v=-r;v<=r;v++)if(u*u+v*v<=r*r)canvas[pos(x+u,y+v)]=color;
}
static int calibrate(void){
 struct finger s=touch_open();s.mode=0;
 if(s.fd<0){puts("touch unavailable");return 2;}
 const int tx[]={98,1181,1181,98,640},ty[]={98,98,701,701,400};
 unsigned possible=255;
 double end=now()+180;
 for(int i=0;i<5;){
  box(0,0,W,H,0xff2d1810);
  message(0,640,255);
  for(int k=0;k<5;k++)dot(tx[k],ty[k],13,k<i?0xffbad054:0xff664734);
  dot(tx[i],ty[i],49,0xff9ac4ff);dot(tx[i],ty[i],39,0xff2d1810);dot(tx[i],ty[i],15,0xff9ac4ff);
  show();
  int a,b;struct pollfd p={.fd=s.fd,.events=POLLIN};
  while(!tap(&s,&a,&b)){
   if(now()>end)return 3;
   if(poll(&p,1,500)<0)return 4;
  }
  unsigned keep=0;
  for(int m=0;m<8;m++){
   int x,y;project(m,a,b,&x,&y);
   if(abs(x-tx[i])<=94&&abs(y-ty[i])<=94)keep|=1u<<m;
  }
  printf("point %d raw %d %d match %02x\n",i+1,a,b,possible&keep);fflush(stdout);
  if(keep&possible){possible&=keep;i++;}
 }
 if(!possible||(possible&(possible-1)))return 5;
 int mode=__builtin_ctz(possible);
 FILE *f=fopen("/x08/touch-map.new","w");if(!f)return 6;
 fprintf(f,"%d\n",mode);
 if(fflush(f)||fsync(fileno(f))||fclose(f)||rename("/x08/touch-map.new","/x08/touch-map"))return 7;
 printf("calibrated mode=%d\n",mode);
 box(0,0,W,H,0xff2d1810);message(1,640,400);show();sleep(1);return 0;
}
static int timer_set(int m){
 if(m<0||m>90||time(NULL)<1735689600)return 2;
 FILE *f=fopen("/x08/timer.new","w");if(!f)die("timer");
 fprintf(f,"%ld\n",m?(long)time(NULL)+m*60:0L);
 if(fflush(f)||fsync(fileno(f))||fclose(f)||rename("/x08/timer.new","/x08/timer"))die("save");
 return 0;
}
#include <sys/wait.h>
static int local_music(void){
 pid_t pid=fork();
 if(pid<0)return 15;
 if(!pid){
  execl("/x08/apps/apple-music","apple-music",(char *)NULL);
  _exit(15);
 }
 int status;
 if(waitpid(pid,&status,0)<0 || !WIFEXITED(status))return 15;
 int rc=WEXITSTATUS(status);
 return rc==0?0:(rc>=11&&rc<=14?rc:15);
}
static void music_notice(int status){
 box(0,0,W,H,0xff2d1810);
 dot(640,180,46,0xff634ccf);
 box(619,168,8,24,0xffffffff);box(636,156,8,48,0xffffffff);box(653,164,8,32,0xffffffff);
 message(10,640,295);message(status,640,408);message(17,640,472);message(16,640,681);
}
static int open_muse(void){
 box(0,0,W,H,0xff2d1810);message(18,640,400);show();
 pid_t pid=fork();
 if(pid<0)return 20;
 if(!pid){
  execl("/usr/bin/python3","python3","-B","/x08/apps/muse.py",(char*)NULL);
  _exit(20);
 }
 int status;
 if(waitpid(pid,&status,0)<0||!WIFEXITED(status)||WEXITSTATUS(status))return 20;
 return 0;
}
static void home(void){
 clockinit();time_t last=0;
 struct finger s=touch_open();double hide=0;
 int popup=0,x,y;
 for(;;){
  time_t t=time(NULL);int fd=lockui();
  if(fd>=0){
   if(!last)s.mode=touchmode();
   if(popup&&now()>hide){popup=0;last=0;}
   while(tap(&s,&x,&y)){
    int c=card(x,y);
    if(popup>=11)popup=0;
    else if(c==1||c==3){
     popup=c==1?open_muse():local_music();hide=now()+15;
     // Drop stale events queued while the foreground child owned the panel.
     if(s.fd>=0)close(s.fd);
     s=touch_open();
    }
    else if(y>=477&&y<=583&&popup==2&&x>=80&&x<1200){
     int minutes[]={5,15,25,45,60,0};
     timer_set(minutes[(x-80)*6/1120]);popup=0;
    }else if(c==4){popup=popup==2?0:2;hide=now()+12;}
    else if(c&&!listening()){popup=3;hide=now()+3;}
    else popup=0;
    last=0;
   }
   if(t!=last){
    drawclock(t);
    if(popup==20){box(0,0,W,H,0xff2d1810);message(19,640,400);}
    else if(popup>=11)music_notice(popup);
    else if(popup==2){
     box(80,477,1120,106,0xff4c2e24);
     for(int i=0;i<6;i++)message(4+i,80+1120*(2*i+1)/12,530);
    }else if(popup==3){
     box(304,476,672,96,0xff4c2e24);message(2,640,524);
    }
    show();last=t;
   }
   close(fd);
  }else{
   while(tap(&s,&x,&y)){}
   popup=0;last=0;
  }
  struct pollfd p={.fd=s.fd,.events=POLLIN};
  poll(&p,1,100);
 }
}
static struct finger page_input={.fd=-1};
static void ack(void){
 int x,y;
 while(tap(&page_input,&x,&y))printf("TAP %d %d\n",x,y);
 fputs("ACK\n",stdout);fflush(stdout);
}
