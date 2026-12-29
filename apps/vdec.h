// MT8167 stateful decoder. One process per lens, shared Miloco input framing.
// The driver copies OUTPUT timestamps to CAPTURE. Use a bounded sequence table
// for reordered pictures, without comparing remote PTS to the host clock.
#include <linux/videodev2.h>
#include "mm21.h"
// Coral's MT8167 firmware interface has DEC_MAX_FB_NUM=32. Some 848x480
// streams report a 19-picture DPB, even though 1280x720 needs fewer buffers.
// Keep two spare slots where possible, without preallocating the maximum.
enum { VDEC_SLOTS=32, VDEC_TAGS=64, AU_LIMIT=2<<20 };
struct vmap { uint8_t *ptr; unsigned length; };
struct vqueue {
 enum v4l2_buf_type type;
 unsigned count,planes,streaming;
 struct vmap buf[VDEC_SLOTS][2];
 unsigned busy[VDEC_SLOTS];
};
struct tag { uint64_t id,arrival,pts; unsigned hide; };
struct vdec {
 int fd;
 struct vqueue input,output;
 struct tiled_video fmt;
 struct tag tags[VDEC_TAGS];
 uint64_t next,completed;
 int samples,draining;
};

static int vcall(int fd,unsigned long request,void *arg){
 int r;
 do r=ioctl(fd,request,arg);while(r<0&&errno==EINTR);
 return r;
}
static void vfree(int fd,struct vqueue *q){
 if(q->streaming)vcall(fd,VIDIOC_STREAMOFF,&q->type);
 for(unsigned i=0;i<q->count;i++)for(unsigned j=0;j<q->planes;j++){
  struct vmap *m=&q->buf[i][j];
  if(m->length)munmap(m->ptr,m->length);
 }
}
static int valloc_queue(int fd,struct vqueue *q,unsigned count){
 struct v4l2_requestbuffers r={.type=q->type,.count=count,.memory=V4L2_MEMORY_MMAP};
 if(vcall(fd,VIDIOC_REQBUFS,&r)<0 || r.count<count || r.count>VDEC_SLOTS)return -1;
 q->count=r.count;
 for(unsigned i=0;i<q->count;i++){
  struct v4l2_plane p[2]={0};
  struct v4l2_buffer b={.type=q->type,.index=i,.memory=V4L2_MEMORY_MMAP,
                        .m.planes=p,.length=q->planes};
  if(vcall(fd,VIDIOC_QUERYBUF,&b)<0||b.length!=q->planes||b.index!=i)return -1;
  for(unsigned j=0;j<q->planes;j++){
   if(!p[j].length || p[j].length>8u<<20)return -1;
   void *ptr=mmap(0,p[j].length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,p[j].m.mem_offset);
   if(ptr==MAP_FAILED)return -1;
   q->buf[i][j]=(struct vmap){ptr,p[j].length};
  }
 }
 return 0;
}
static int vqueue_buffer(int fd,struct vqueue *q,unsigned i,unsigned bytes,uint64_t id){
 if(i>=q->count||q->busy[i]||bytes>q->buf[i][0].length)return -1;
 struct v4l2_plane p[2]={0};
 for(unsigned j=0;j<q->planes;j++)p[j].length=q->buf[i][j].length;
 p[0].bytesused=bytes;
 struct v4l2_buffer b={.type=q->type,.index=i,.memory=V4L2_MEMORY_MMAP,.field=V4L2_FIELD_NONE,
        .m.planes=p,.length=q->planes,.timestamp={.tv_sec=id/1000000,.tv_usec=id%1000000}};
 if(vcall(fd,VIDIOC_QBUF,&b)<0)return -1;
 q->busy[i]=1;
 return 0;
}
static int vstart(int fd,struct vqueue *q){
 if(vcall(fd,VIDIOC_STREAMON,&q->type)<0)return -1;
 q->streaming=1;
 return 0;
}
static int vopen_stream(struct vdec *d){
 int fd=d->fd=open("/dev/video0",O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
 if(fd<0)return -1;
 struct v4l2_capability cap={0};
 if(vcall(fd,VIDIOC_QUERYCAP,&cap)<0 ||
    strncmp((char *)cap.driver,"mtk-vcodec-dec",sizeof(cap.driver)))return -1;
 unsigned caps=cap.capabilities&V4L2_CAP_DEVICE_CAPS?cap.device_caps:cap.capabilities;
 unsigned want=V4L2_CAP_VIDEO_M2M_MPLANE|V4L2_CAP_STREAMING;
 if((caps&want)!=want)return -1;
 struct v4l2_event_subscription evt={.type=V4L2_EVENT_SOURCE_CHANGE};
 if(vcall(fd,VIDIOC_SUBSCRIBE_EVENT,&evt)<0)return -1;
 return 0;
}
static int vconfigure(struct vdec *d){
 int fd=d->fd;
 d->input.type=V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE;d->input.planes=1;
 d->output.type=V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;d->output.planes=2;
 struct v4l2_format f={.type=d->input.type};
 struct v4l2_pix_format_mplane *p=&f.fmt.pix_mp;
 p->pixelformat=V4L2_PIX_FMT_H264;p->num_planes=1;p->field=V4L2_FIELD_NONE;
 p->width=d->fmt.width;p->height=d->fmt.height;p->plane_fmt[0].sizeimage=AU_LIMIT;
 if(vcall(fd,VIDIOC_S_FMT,&f)<0||p->pixelformat!=V4L2_PIX_FMT_H264||p->num_planes!=1)return -1;
 // Coral MT8167 sets VSI fb_num_planes only in CAPTURE S_FMT. Its header
 // parser needs that count to copy both fb_sz values before SOURCE_CHANGE.
 // The format reported after header decode still decides layout and stride.
 f=(struct v4l2_format){.type=d->output.type};
 p->pixelformat=V4L2_PIX_FMT_MM21;p->num_planes=2;p->field=V4L2_FIELD_NONE;
 p->width=d->fmt.width;p->height=d->fmt.height;
 if(vcall(fd,VIDIOC_S_FMT,&f)<0||p->pixelformat!=V4L2_PIX_FMT_MM21||p->num_planes!=2)return -1;
 if(valloc_queue(fd,&d->input,4)<0)return -1;
 return vstart(fd,&d->input);
}
static int vsetup_capture(struct vdec *d){
 int fd=d->fd;
 struct v4l2_event e={0};
 if(vcall(fd,VIDIOC_DQEVENT,&e)<0 || e.type!=V4L2_EVENT_SOURCE_CHANGE ||
    !(e.u.src_change.changes&V4L2_EVENT_SRC_CH_RESOLUTION) || d->output.streaming)return -1;
 struct v4l2_format f={.type=d->output.type};
 struct v4l2_pix_format_mplane *p=&f.fmt.pix_mp;
 // The original MT8167 COMPOSE handler passes a rect as v4l2_crop.
 // DEFAULT reads the visible dimensions from picinfo. Only render
 // top-left aligned streams, checked independently on the first IDR.
 struct v4l2_selection s={.type=V4L2_BUF_TYPE_VIDEO_CAPTURE,.target=V4L2_SEL_TGT_COMPOSE_DEFAULT};
 if(vcall(fd,VIDIOC_G_FMT,&f)<0 || p->pixelformat!=V4L2_PIX_FMT_MM21 ||
    p->num_planes!=2 || p->plane_fmt[0].bytesperline!=p->plane_fmt[1].bytesperline ||
    vcall(fd,VIDIOC_G_SELECTION,&s)<0 || s.r.left!=0 || s.r.top!=0 ||
    s.r.width!=d->fmt.width || s.r.height!=d->fmt.height || p->width<s.r.width ||
    p->width>p->plane_fmt[0].bytesperline)return -1;
 d->fmt.stride=p->plane_fmt[0].bytesperline;d->fmt.rows=p->height;
 for(int j=0;j<2;j++)d->fmt.bytes[j]=p->plane_fmt[j].sizeimage;
 if(!tiled_layout(&d->fmt))return -1;
 struct v4l2_control c={.id=V4L2_CID_MIN_BUFFERS_FOR_CAPTURE};
 if(vcall(fd,VIDIOC_G_CTRL,&c)<0||c.value<1||c.value>VDEC_SLOTS)return -1;
 unsigned count=c.value>VDEC_SLOTS-2?VDEC_SLOTS:c.value+2;
 if(valloc_queue(fd,&d->output,count)<0)return -1;
 for(unsigned i=0;i<d->output.count;i++){
  for(int j=0;j<2;j++)if(d->output.buf[i][j].length<d->fmt.bytes[j])return -1;
  if(vqueue_buffer(fd,&d->output,i,0,0)<0)return -1;
 }
 return vstart(fd,&d->output);
}
static int vdisplay(struct vdec *d,const struct v4l2_buffer *b){
 if(b->timestamp.tv_sec<0||b->timestamp.tv_usec<0||b->timestamp.tv_usec>=1000000)return -1;
 uint64_t id=(uint64_t)b->timestamp.tv_sec*1000000+b->timestamp.tv_usec;
 struct tag *t=&d->tags[id%VDEC_TAGS];
 if(!id || t->id!=id)return -1;
 t->id=0;
 struct tiled_video pic=d->fmt;
 for(int j=0;j<2;j++){
  struct vmap m=d->output.buf[b->index][j];
  const struct v4l2_plane *p=&b->m.planes[j];
  if(p->bytesused>m.length || p->bytesused<=p->data_offset)return -1;
  pic.bytes[j]=p->bytesused-p->data_offset;
  if(j==0)pic.y=m.ptr+p->data_offset;else pic.uv=m.ptr+p->data_offset;
 }
 if(!tiled_layout(&pic))return -1;
 d->completed++;
 double start=now(),arrival=t->arrival/1e6;
 if(t->hide||start-arrival>.45){skipped++;return 0;}
#ifdef X08_TWILIGHT
 uint32_t *output=view_begin();
 int rc=paint_mm21(&pic);
 view_end(output,rc?0:pic.width,pic.height);
 if(rc)return -1;
#else
 if(paint_mm21(&pic))return -1;
#endif
 last_picture=now();
 if(!shown)first=last_picture-started;
 if(!shown||stalled)notify_panel('F');
 stalled=0;shown++;
 if(offscreen)record_completion(last_picture,t->pts);
 latency[measured++%20000]=(last_picture-arrival)*1000;
 if(d->samples<20000)work[d->samples++]=(last_picture-start)*1000;
 return 0;
}
static int vtake(struct vdec *d,struct vqueue *q){
 for(unsigned n=0;n<q->count;n++){
  struct v4l2_plane p[2]={0};
  struct v4l2_buffer b={.type=q->type,.memory=V4L2_MEMORY_MMAP,.m.planes=p,.length=q->planes};
  if(vcall(d->fd,VIDIOC_DQBUF,&b)<0)return errno==EAGAIN?0:-1;
  if(b.index>=q->count||!q->busy[b.index]||b.length!=q->planes||
     b.flags&(V4L2_BUF_FLAG_ERROR|V4L2_BUF_FLAG_LAST))return -1;
  q->busy[b.index]=0;
  if(q==&d->output){
   if(vdisplay(d,&b)<0)return -1;
   // The next buffer can be the empty drain marker, not a picture.
   if(d->draining && d->completed==d->next)return 0;
   if(vqueue_buffer(d->fd,q,b.index,0,0)<0)return -1;
  }
 }
 return 0;
}
// Read the stream's colour matrix, quantization and crop from the first IDR.
// This software decode is never displayed or counted as a VDEC output.
static int vprofile(struct tiled_video *v,const uint8_t *src,int size){
 AVCodecContext *ctx=avcodec_alloc_context3(avcodec_find_decoder(AV_CODEC_ID_H264));
 AVPacket *p=av_packet_alloc();AVFrame *f=av_frame_alloc();
 int ok=0;
 if(!ctx||!p||!f)goto done;
 ctx->thread_count=1;ctx->max_pixels=1920*1088;ctx->apply_cropping=0;
 if(avcodec_open2(ctx,ctx->codec,NULL)<0||av_new_packet(p,size)<0)goto done;
 memcpy(p->data,src,size);
 if(avcodec_send_packet(ctx,p)<0||avcodec_receive_frame(ctx,f)<0||
    !(f->flags&AV_FRAME_FLAG_KEY)||f->crop_left||f->crop_top||
    av_frame_apply_cropping(f,0)<0||
    (f->format!=AV_PIX_FMT_YUV420P&&f->format!=AV_PIX_FMT_YUVJ420P))goto done;
 v->full=f->color_range==AVCOL_RANGE_JPEG||f->format==AV_PIX_FMT_YUVJ420P;
 v->hd=f->colorspace==AVCOL_SPC_BT709;
 v->width=f->width;v->height=f->height;
 ok=(f->width==1280&&f->height==720)||(f->width==848&&f->height==480);
done:
 avcodec_free_context(&ctx);av_packet_free(&p);av_frame_free(&f);
 return ok?0:-1;
}
static int vsubmit(struct vdec *d,unsigned i){
 uint32_t h[3];uint64_t pts=0;
 if(!live_read(h,sizeof h))return 0;
 unsigned size=h[0]&~(RESET_REFS|REFERENCE_ONLY);
 uint64_t stamp=h[1]|((uint64_t)h[2]<<32);
 if(!size||size>AU_LIMIT||stamp>INT64_MAX/2||i>=VDEC_SLOTS||
    (d->next&&(h[0]&RESET_REFS)))return -1;
 if(offscreen&&!live_read(&pts,sizeof pts))return -1;
 if(!d->next){
  // Only the initial IDR needs staging. Subsequent units go straight to MMAP.
  uint8_t *first=malloc(size);
  if(!first)return -1;
  int ok=i==0&&live_read(first,size)&&vprofile(&d->fmt,first,size)==0&&
         vconfigure(d)==0&&size<=d->input.buf[0][0].length;
  if(ok)memcpy(d->input.buf[0][0].ptr,first,size);
  free(first);
  if(!ok)return -1;
 }else{
  if(i>=d->input.count||d->input.busy[i])return -1;
  struct vmap m=d->input.buf[i][0];
  if(size>m.length||!live_read(m.ptr,size))return -1;
 }
 uint64_t id=++d->next;
 struct tag *t=&d->tags[id%VDEC_TAGS];
 if(t->id)return -1;
 *t=(struct tag){id,stamp,pts,!!(h[0]&REFERENCE_ONLY)};
 return vqueue_buffer(d->fd,&d->input,i,size,id)<0?-1:1;
}
static int vloop(struct vdec *d){
 if(vopen_stream(d)<0)return -1;
 last_picture=now();
 if(vsubmit(d,0)!=1)return -1;
 double until=0;
 for(;;){
  double t=now(),age=t-last_picture;
  if(d->draining){
   if(d->completed==d->next)return 0;
   if(t>=until)return -1;
  }
  if(age>=(shown?6.:2.5))return -1;
  if(shown&&!stalled&&age>=1.25)pause_notice();
  unsigned i=0;
  while(i<d->input.count&&d->input.busy[i])i++;
  int can_send=!until && i<d->input.count && d->output.streaming;
  struct pollfd events[2]={{.fd=can_send?STDIN_FILENO:-1,.events=POLLIN},
   {.fd=d->fd,.events=POLLPRI|(d->output.streaming?POLLIN|POLLOUT:0)}};
  int n=poll(events,2,100);
  if(n<0&&errno==EINTR)continue;
  if(n<0)return -1;
  short ready=events[1].revents;
  if(ready&(POLLHUP|POLLNVAL))return -1;
  if(ready&POLLPRI){
   if(vsetup_capture(d)<0)return -1;
   continue;
  }
  if(ready&POLLERR)return -1;
  if((ready&POLLIN)&&vtake(d,&d->output)<0)return -1;
  if((ready&POLLOUT)&&vtake(d,&d->input)<0)return -1;
  if(events[0].revents){
   int r=vsubmit(d,i);
   if(r<0)return -1;
   if(!r){
    if(d->completed==d->next)return 0;
    // MT8167 queues the last delayed picture on a zero-length OUTPUT.
    // No timestamp tag is associated with this end-of-stream buffer.
    if(vqueue_buffer(d->fd,&d->input,i,0,0)<0)return -1;
    d->draining=1;
    until=now()+.75;
   }
  }
 }
}
static int hardware_camera(void){
 struct vdec d={.fd=-1};
 av_log_set_level(AV_LOG_QUIET);
 int rc=vloop(&d);
 if(d.fd>=0){
  vfree(d.fd,&d.output);vfree(d.fd,&d.input);close(d.fd);
 }
 if(rc<0||!shown)errors++;
 int count=measured>20000?20000:measured;
 qsort(latency,count,sizeof(double),cmp);
 printf("vdec_frames=%llu ovl=%d local_p50_ms=%.2f local_p95_ms=%.2f skipped=%d stalls=%d ",
        (unsigned long long)d.completed,video_back,latency[count/2],latency[count*95/100],skipped,stalls);
 if(offscreen)report_completion();
 result("miloco",shown,d.samples);
 return errors?77:0;
}
