"""Unit-test the patched MT8167 dispatch state machine, without an actual decoder."""
from pathlib import Path
import subprocess as sp,sys,tempfile
src=Path(sys.argv[1]).read_text()
def function(name):
    start=src.index(name)
    return src[start:src.index('\n}',start)+2]+'\n'
preamble=r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <string.h>
enum ipi_id { IPI_VPU_INIT, H264, IPI_MAX };
struct mtk_vpu_plat { int unused; };
struct share_obj { int id; unsigned len; unsigned char share_buf[48]; };
struct vcu_ipi_desc {int (*handler)(void *,unsigned,void *); void *priv;};
struct mtk_vcu {
 struct mtk_vpu_plat base;
 int vcu_mutex[2], response_lock[2], failed[2], ipi_done[2], ipi_got[2], vcuid;
 int ipi_id_ack[IPI_MAX],ack_wq[2],get_wq[2];
 struct share_obj user_obj[2];
 struct vcu_ipi_desc ipi_desc[IPI_MAX];
};
#define to_vcu(v) ((struct mtk_vcu *)(v))
#define vcu_running(v) 1
#define ipi_id_to_inst_id(c,i) 0
#define dev_err(...) ((void)0)
#define mutex_lock(m) do{assert(!*(m));*(m)=1;}while(0)
#define mutex_unlock(m) do{assert(*(m));*(m)=0;}while(0)
#define atomic_set(m,n) (*(m)=(n))
#define atomic_set_release atomic_set
#define atomic_read(m) (*(m))
#define READ_ONCE(m) (m)
#define WRITE_ONCE(m,n) ((m)=(n))
#define ipi_vpu_to_vcu(id) (id)
#define wake_up(w) (++*(w))
#define msecs_to_jiffies(t) (t)
#define IPI_TIMEOUT_MS 4000
static int ack_count,mode;
static int on_ack(void *d,unsigned n,void *p){ack_count++;return 0;}
static struct share_obj reply={.id=H264,.len=4};
'''
test=r'''
static void step(struct mtk_vcu *v,int seq){
 assert(v->vcu_mutex[0] && !v->response_lock[0]);
 if((mode==1 && seq==1)||(mode==2 && seq==0)||(mode==3 && seq==0)){
  assert(vcu_ipi_handler(v,&reply)==0);
 }
 if((mode==1 && seq==0)||(mode==2 && seq==1)||(mode==4 && seq==0)){
  v->ipi_got[0]=0;v->ipi_done[0]=1;
 }
}
#define wait_event_timeout(q,c,t) ({int ok=0; assert((t)==4000); \
 for(int k=0;k<2;k++){step(vcu,k);if(c){ok=1;break;}}ok;})
'''
main=r'''
int main(void){
 for(mode=0;mode<5;mode++){
  struct mtk_vcu v={0};
  v.ipi_desc[H264].handler=on_ack;
  int msg=42;
  int r=vcu_ipi_send(&v.base,H264,&msg,sizeof msg);
  if(mode==1||mode==2){
   assert(!r && !v.failed[0]);
   assert(vcu_ipi_send(&v.base,H264,&msg,sizeof msg)==0);
  }else{
   int prev=ack_count;
   assert(r==-ETIMEDOUT && v.failed[0]);
   assert(vcu_ipi_handler(&v,&reply)==-EIO && ack_count==prev);
   assert(vcu_ipi_send(&v.base,H264,&msg,sizeof msg)==-EIO);
  }
  assert(!v.vcu_mutex[0] && !v.response_lock[0]);
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    binary=Path(tmp)/'test'
    source=preamble+function('static int vcu_ipi_handler(')+test+function('int vcu_ipi_send(')+main
    sp.run(['cc','-Wall','-Werror','-x','c','-','-o',binary],input=source,text=True,check=True)
    sp.run([binary],timeout=4,check=True)
print('PASS both ACK orders, repeat, silent peer, ACK-only, GET-only, late ACK and quarantine')

