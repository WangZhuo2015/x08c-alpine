// Grow only an ext4 volume with the expected X08C starting geometry.
#include <unistd.h>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
int main(int argc,char **argv){
 if(argc!=3)return 2;
 int dev=open(argv[1],O_RDONLY),mnt=open(argv[2],O_RDONLY|O_DIRECTORY);
 struct stat d,m; struct statfs fs; uint64_t bytes=0;
 if(dev<0||mnt<0||fstat(dev,&d)||fstat(mnt,&m)||fstatfs(mnt,&fs)||!S_ISBLK(d.st_mode)||d.st_rdev!=m.st_dev||fs.f_type!=0xef53||fs.f_bsize!=4096||ioctl(dev,BLKGETSIZE64,&bytes)||bytes!=14908416ULL*512)return 3;
 uint32_t n[256];
 if(pread(dev,n,sizeof n,1024)!=1024 || n[1]!=524288 || n[6]!=2 || (n[14]&65535)!=0xef53)return 4;
 uint64_t blocks=bytes/4096;
 sync();
 if(ioctl(mnt,_IOW('f',16,uint64_t),&blocks)<0){perror("EXT4_IOC_RESIZE_FS");return 5;}
 sync();
 if(pread(dev,n,sizeof n,1024)!=1024 || n[1]!=blocks)return 6;
 printf("GROWN %u blocks\n",n[1]);return 0;
}
