// Unit test only. A private pipe supplies input_event records, never a real input device.
#define main x08_program
#include "x08.c"
#undef main
#undef NDEBUG
#include <assert.h>
static void emit(int fd,int type,int code,int val){
 struct input_event e={.type=type,.code=code,.value=val};
 assert(write(fd,&e,sizeof e)==sizeof e);
}
int main(void){
 int io[2];assert(pipe2(io,O_NONBLOCK)==0);
 for(int mode=0;mode<8;mode++){
  struct finger s={.fd=io[0],.mode=mode};
  for(int c=0;c<4;c++){
   const int center[]={196,464,749,1059};
   int x=center[c],y=680;
   int u=mode&2?W-1-x:x,v=mode&4?H-1-y:y,a=mode&1?v:u,b=mode&1?u:v;
   emit(io[1],EV_KEY,BTN_TOUCH,1);
   emit(io[1],EV_ABS,ABS_X,a);emit(io[1],EV_ABS,ABS_Y,b);
   emit(io[1],EV_SYN,SYN_REPORT,0);
   int dx,dy;
   assert(tap(&s,&dx,&dy)&&dx==x&&dy==y&&card(dx,dy)==c+1);
   emit(io[1],EV_SYN,SYN_REPORT,0);
   emit(io[1],EV_KEY,BTN_TOUCH,0);
   emit(io[1],EV_SYN,SYN_REPORT,0);
   assert(!tap(&s,&dx,&dy)&&!s.was_down);
  }
 }
 assert(!card(321,680)&&!card(1010,740));
 close(io[0]);close(io[1]);puts("OK 8 orientations x 4 cards, release and edge tests");
 return 0;
}
