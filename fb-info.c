/* Read the Linux fbdev scanout description without changing the display. */
#include <fcntl.h>
#include <linux/fb.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "Usage: %s framebuffer-device\n", argv[0]);
        return 2;
    }
    int fd = open(argv[1], O_RDONLY);
    if (fd < 0) {
        perror("open framebuffer");
        return 1;
    }
    struct fb_fix_screeninfo fix = {0};
    struct fb_var_screeninfo var = {0};
    if (ioctl(fd, FBIOGET_FSCREENINFO, &fix) < 0 ||
        ioctl(fd, FBIOGET_VSCREENINFO, &var) < 0) {
        perror("read framebuffer geometry");
        close(fd);
        return 1;
    }
    close(fd);
    printf("driver=%.16s base=%#lx bytes=%u stride=%u type=%u visual=%u\n",
           fix.id, fix.smem_start, fix.smem_len, fix.line_length, fix.type, fix.visual);
    printf("visible=%ux%u virtual=%ux%u offset=%u,%u bpp=%u rotate=%u\n",
           var.xres, var.yres, var.xres_virtual, var.yres_virtual,
           var.xoffset, var.yoffset, var.bits_per_pixel, var.rotate);
    const struct fb_bitfield channels[] = {var.red, var.green, var.blue, var.transp};
    const char *names[] = {"red", "green", "blue", "alpha"};
    for (unsigned i = 0; i < 4; i++)
        printf("%s offset=%u length=%u msb_right=%u\n", names[i],
               channels[i].offset, channels[i].length, channels[i].msb_right);
    printf("fbdev timing pixclock_ps=%u left=%u right=%u upper=%u lower=%u hsync=%u vsync=%u\n",
           var.pixclock, var.left_margin, var.right_margin, var.upper_margin,
           var.lower_margin, var.hsync_len, var.vsync_len);
    return 0;
}
