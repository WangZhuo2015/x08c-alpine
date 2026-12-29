// HD only. Keep one picture to paint and at most one newer picture. Moving
// references preserves FFmpeg's decode chain without copying 4K image data.
static struct {
 pthread_t worker;
 pthread_mutex_t lock;
 pthread_cond_t ready;
 AVFrame *next,*drawing;
 int pending,closing;
} output={.lock=PTHREAD_MUTEX_INITIALIZER,.ready=PTHREAD_COND_INITIALIZER};

static void *output_render(void *unused){
 (void)unused;
 for(;;){
  pthread_mutex_lock(&output.lock);
  while(!output.pending&&!output.closing)
   pthread_cond_wait(&output.ready,&output.lock);
  if(!output.pending){
   pthread_mutex_unlock(&output.lock);
   return NULL;
  }
  av_frame_move_ref(output.drawing,output.next);
  output.pending=0;
  pthread_mutex_unlock(&output.lock);
  present_video(output.drawing,1);
  av_frame_unref(output.drawing);
 }
}
static int output_start(void){
 output.next=av_frame_alloc();
 output.drawing=av_frame_alloc();
 if(output.next && output.drawing &&
    pthread_create(&output.worker,NULL,output_render,NULL)==0)return 1;
 av_frame_free(&output.next);
 av_frame_free(&output.drawing);
 return 0;
}
static void output_latest(AVFrame *f){
 // A reference-only picture must never replace a queued displayable one.
 if(f->pts&1){skipped++;return;}
 pthread_mutex_lock(&output.lock);
 if(output.pending){
  av_frame_unref(output.next);
  skipped++;
 }
 av_frame_move_ref(output.next,f);
 output.pending=1;
 pthread_cond_signal(&output.ready);
 pthread_mutex_unlock(&output.lock);
}
static void output_stop(void){
 pthread_mutex_lock(&output.lock);
 output.closing=1;
 pthread_cond_signal(&output.ready);
 pthread_mutex_unlock(&output.lock);
 pthread_join(output.worker,NULL);
 av_frame_free(&output.next);
 av_frame_free(&output.drawing);
}
