// X08C live camera only. A private SOCK_SEQPACKET carries the visible centre
// in 1280 x 800 landscape coordinates. No camera protocol or motor commands.
#include <sys/socket.h>
#include <limits.h>

struct viewport { unsigned scale; int x,y; };
static struct viewport crop = {1,W/2,H/2};
static unsigned source_pixels;

static int viewport_socket(int fd){
 int kind=0; socklen_t bytes=sizeof kind;
 if(fd<3||getsockopt(fd,SOL_SOCKET,SO_TYPE,&kind,&bytes)||kind!=SOCK_SEQPACKET)return 0;
 struct sockaddr_storage peer;
 bytes=sizeof peer;
 return !getpeername(fd,(struct sockaddr *)&peer,&bytes) && peer.ss_family==AF_UNIX;
}

static void viewport_read(int fd){
 // Bound the cost per picture, including if the viewer is shutting down.
 for(int j=0;fd>=3 && j<32;j++){
  uint32_t p[4];
  ssize_t n=recv(fd,p,sizeof p,MSG_DONTWAIT|MSG_TRUNC);
  if(n<=0)break;
  // A single optional stream hint precedes the first view command. Older
  // clients send just the crop and retain the original low-delay decoder.
  if(n==sizeof p && p[0]==0x58303848u && p[1]==1 && p[2] && p[2]<=4096 &&
     p[3] && p[3]<=2304 && !source_pixels){
   source_pixels=p[2]*p[3];
   continue;
  }
  if(n!=sizeof p||p[0]!=0x58303856u||(p[1]!=1&&p[1]!=2&&p[1]!=4)||p[2]>=W||p[3]>=H)
   continue;
  crop=(struct viewport){p[1],(int)p[2],(int)p[3]};
 }
}

static inline int clip_origin(int center,int span,int length,int margin){
 if(margin<0||2*margin>length-span)margin=0;
 int start=center-span/2;
 if(start<margin)return margin;
 if(start>length-margin-span)return length-margin-span;
 return start;
}

// The decoder already writes in panel order. Stretch consecutive pixels in
// each rotated column once, then reuse the column. 1x still renders directly.
static void stretch_view(uint32_t *out,const uint32_t *frame,struct viewport v,int w,int h){
 if((v.scale!=2&&v.scale!=4)||w<=0||h<=0||w>4096||h>2304)return;
 int z=v.scale, cw=W/z,ch=H/z;
 int left=clip_origin(v.x,cw,W,(W-w*H/h)/2);
 int top=clip_origin(v.y,ch,H,(H-h*W/w)/2);
 for(int x=cw-1;x>=0;x--){
  const uint32_t *src=frame+pos(left+x,top);
  uint32_t line[H];
  if(z==2){
   for(int j=0;j<ch;j++)line[2*j]=line[2*j+1]=src[j];
  }else{
   for(int j=0;j<ch;j++)line[4*j]=line[4*j+1]=line[4*j+2]=line[4*j+3]=src[j];
  }
  for(int k=z-1;k>=0;k--)memcpy(out+pos(x*z+k,0),line,sizeof line);
 }
}

static uint32_t *view_begin(void){
 viewport_read(notify_fd);
 if(crop.scale==1)return NULL;
 uint32_t *output=fb;
 fb=wall;
 return output;
}
static void view_end(uint32_t *output,int w,int h){
 if(!output)return;
 fb=output;
 stretch_view(fb,wall,crop,w,h);
}
