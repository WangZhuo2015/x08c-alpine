#define _GNU_SOURCE
#include <stdio.h>
#include <fcntl.h>
#include <unistd.h>
#include <string.h>
#include <stdint.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <linux/fb.h>
#include <linux/reboot.h>
int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1],"bootloader")) {
        sync();
        return syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
                       LINUX_REBOOT_CMD_RESTART2, "bootloader");
    }
    int fd=open("/dev/fb0",O_RDWR);
    struct fb_fix_screeninfo f;
    struct fb_var_screeninfo v;
    if(fd<0 || ioctl(fd,FBIOGET_FSCREENINFO,&f) || ioctl(fd,FBIOGET_VSCREENINFO,&v))return 1;
    if(v.xres!=800 || v.yres!=1280 || v.bits_per_pixel!=32 || v.xoffset ||
       v.yoffset>2560 || f.line_length!=3200 || f.smem_len<3200*(v.yoffset+1280))return 2;
    unsigned char *base=mmap(NULL,f.smem_len,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(base==MAP_FAILED)return 3;
    uint32_t *p=(uint32_t *)(base+3200*v.yoffset);
    if(fread(p,3200,1280,stdin)!=1280)return 4;
    v.activate=FB_ACTIVATE_VBL;
    if(ioctl(fd,FBIOPAN_DISPLAY,&v)) {perror("fbpan");return 5;}
    munmap(base,f.smem_len);
    close(fd);
    return 0;
}
