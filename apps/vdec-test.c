// Exercise syscall boundaries on ARM64 with a RAM-backed V4L2 queue.
// No real media nodes, display or network. Not evidence of silicon decoding.
#define _GNU_SOURCE
#include <sys/ioctl.h>
#include <linux/videodev2.h>
#include <sys/mman.h>
#include <errno.h>
#include <unistd.h>
#include <string.h>
#include <stdint.h>
#include <fcntl.h>
#undef NDEBUG
#include <assert.h>
static int mock_ioctl(int fd,unsigned long op,void *arg);
#define ioctl(fd,op,arg) mock_ioctl(fd,op,arg)
#define main x08_entry
#include "x08.c"
#undef main
#undef ioctl
static int compressed,streams,active,captures,wrong_index,queued;
static int configured,refuse,minimum=2;
static unsigned expected_output=4;
static unsigned width,height;
static uint64_t deliver;
enum { PITCH=1280,ROWS=736,LUMA=PITCH*ROWS,CHROMA=LUMA/2 };
static int mock_ioctl(int fd,unsigned long op,void *arg){
 (void)fd;
 switch(op){
  case VIDIOC_S_FMT:{
   struct v4l2_format *f=arg;
   struct v4l2_pix_format_mplane *p=&f->fmt.pix_mp;
   assert(!streams&&!queued&&p->width==width&&p->height==height);
   if(!configured){
    assert(f->type==V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE);
    assert(p->pixelformat==V4L2_PIX_FMT_H264&&p->num_planes==1);
    assert(p->plane_fmt[0].sizeimage==AU_LIMIT);
   }else{
    assert(configured==1&&f->type==V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);
    assert(p->pixelformat==V4L2_PIX_FMT_MM21&&p->num_planes==2);
    if(refuse==1){errno=EINVAL;return -1;}
    if(refuse==2)p->num_planes=1;
    if(refuse==3)p->pixelformat=V4L2_PIX_FMT_MT21C;
   }
   configured++;
   return 0;
  }
  case VIDIOC_DQEVENT:{
   struct v4l2_event *e=arg;
   e->type=V4L2_EVENT_SOURCE_CHANGE;e->u.src_change.changes=V4L2_EVENT_SRC_CH_RESOLUTION;
   return 0;
  }
  case VIDIOC_G_FMT:{
   struct v4l2_pix_format_mplane *p=&((struct v4l2_format*)arg)->fmt.pix_mp;
   p->width=PITCH;p->height=ROWS;p->num_planes=2;
   p->pixelformat=compressed?V4L2_PIX_FMT_MT21C:V4L2_PIX_FMT_MM21;
   for(int j=0;j<2;j++){
    p->plane_fmt[j].bytesperline=PITCH;
    p->plane_fmt[j].sizeimage=LUMA>>j;
   }
   return 0;
  }
  case VIDIOC_G_SELECTION:{
   struct v4l2_selection *s=arg;
   assert(s->type==V4L2_BUF_TYPE_VIDEO_CAPTURE);
   assert(s->target==V4L2_SEL_TGT_COMPOSE_DEFAULT);
   s->r.width=width;s->r.height=height;return 0;
  }
  case VIDIOC_G_CTRL:((struct v4l2_control*)arg)->value=minimum;return 0;
  case VIDIOC_REQBUFS:{
   assert(configured==2&&!refuse);
   struct v4l2_requestbuffers *b=arg;
   assert(b->count==(b->type==V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE?expected_output:4));
   assert(b->memory==V4L2_MEMORY_MMAP);return 0;
  }
  case VIDIOC_QUERYBUF:{
   struct v4l2_buffer *b=arg;
   assert(b->index<(b->length==2?expected_output:4));
   for(unsigned i=0;i<b->length;i++){
    b->m.planes[i].length=b->length==2?LUMA>>i:AU_LIMIT;
    b->m.planes[i].m.mem_offset=b->index*AU_LIMIT+(i?LUMA:0);
   }
   return 0;
  }
  case VIDIOC_STREAMON:streams++;return 0;
  case VIDIOC_STREAMOFF:streams--;return 0;
  case VIDIOC_QBUF:{
   struct v4l2_buffer *b=arg;
   assert(b->index<(b->length==2?expected_output:4));
   if(b->length==2)captures++;
   else {assert(b->m.planes[0].bytesused>0);queued++;assert(b->timestamp.tv_usec==queued);}
   return 0;
  }
  case VIDIOC_DQBUF:{
   if(!active){errno=EAGAIN;return -1;}
   active=0;
   struct v4l2_buffer *b=arg;
   b->index=wrong_index?VDEC_SLOTS:0;b->timestamp.tv_usec=deliver;
   b->m.planes[0].bytesused=LUMA;b->m.planes[1].bytesused=CHROMA;
   return 0;
  }
  default:assert(0);return -1;
 }
}
static void send_packet(struct vdec *d,FILE *source,int hidden,int lag){
 uint32_t size;
 assert(fread(&size,4,1,source)==1&&size>0&&size<AU_LIMIT);
 FILE *tmp=tmpfile();assert(tmp);
 uint64_t stamp=(now()-lag)*1000000,pts=queued*67;
 uint32_t header[]={size|(hidden?REFERENCE_ONLY:0),stamp,stamp>>32};
 assert(fwrite(header,12,1,tmp)==1&&fwrite(&pts,8,1,tmp)==1);
 uint8_t *au=malloc(size);assert(au);
 assert(fread(au,size,1,source)==1&&fwrite(au,size,1,tmp)==1);free(au);
 rewind(tmp);assert(dup2(fileno(tmp),STDIN_FILENO)==STDIN_FILENO);
 last_picture=now();assert(vsubmit(d,queued)==(refuse?-1:1));fclose(tmp);
}
static struct vdec make_decoder(void){
 struct vdec d={.fd=memfd_create("mm21-test",MFD_CLOEXEC)};
 assert(d.fd>=0&&ftruncate(d.fd,VDEC_SLOTS*AU_LIMIT)==0);
 configured=queued=0;
 return d;
}
int main(void){
 started=now();fb=canvas;offscreen=video_back=1;
 width=848;height=480;
 FILE *small=fopen("small.au","rb");assert(small);
 for(refuse=3;refuse>=0;refuse--){
  struct vdec thumb=make_decoder();
  rewind(small);send_packet(&thumb,small,0,0);
  assert(thumb.fmt.width==width&&thumb.fmt.height==height);
  if(refuse)assert(!streams&&!queued&&!thumb.input.count);
  else assert(streams==1&&configured==2&&queued==1);
  vfree(thumb.fd,&thumb.input);close(thumb.fd);
  assert(!streams);
 }
 refuse=0;
 const int limits[][2]={{0,0},{19,21},{30,32},{31,32},{32,32},{33,0}};
 for(unsigned i=0;i<sizeof limits/sizeof limits[0];i++){
  minimum=limits[i][0];expected_output=limits[i][1];captures=0;
  struct vdec test=make_decoder();
  rewind(small);send_packet(&test,small,0,0);
  assert((vsetup_capture(&test)==0)==(expected_output!=0));
  assert(test.output.count==expected_output&&captures==(int)expected_output);
  vfree(test.fd,&test.output);vfree(test.fd,&test.input);close(test.fd);
  assert(!streams);
 }
 captures=0;minimum=2;expected_output=4;
 puts("PASS live DPB 19+2, 30/31/32 bounded at 32, invalid 0/33 refused");
 fclose(small);
 puts("PASS 848x480 first IDR, input before MM21, no queue after CAPTURE errors or substituted format");
 refuse=0;width=1280;height=720;
 struct vdec d=make_decoder();
 FILE *f=fopen("recovery.au","rb");assert(f);
 send_packet(&d,f,0,0);
 assert(configured==2&&streams==1);
 assert(d.fmt.width==1280&&d.fmt.height==720);
 compressed=1;assert(vsetup_capture(&d)<0&&captures==0);
 compressed=0;assert(!vsetup_capture(&d)&&streams==2&&captures==4);
 assert(vsetup_capture(&d)<0);
 send_packet(&d,f,1,0);send_packet(&d,f,0,1);
 fclose(f);
 // Content-independent checks. Never label this as a real VDEC completion.
 for(int j=0;j<2;j++)memset(d.output.buf[0][j].ptr,j?128:235,LUMA>>j);
 for(unsigned i=1;i<=3;i++){
  deliver=i;active=1;assert(!vtake(&d,&d.output));
  assert(shown==1&&skipped==(int)i-1&&captures==4+(int)i);
 }
 assert(canvas[pos(0,0)]==0xff000000&&canvas[pos(45,700)]==0xffffffff);
 active=1;wrong_index=1;assert(vtake(&d,&d.output)<0);
 active=1;wrong_index=0;assert(vtake(&d,&d.output)<0);
 vfree(d.fd,&d.output);vfree(d.fd,&d.input);close(d.fd);
 assert(streams==0);
 puts("PASS mock V4L2 queues, IDR metadata, crop, MM21, MT21C refusal, stale and hidden frames, invalid indices, duplicate timestamp, teardown");
}
