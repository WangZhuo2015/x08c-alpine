// Assemble the X08C's existing five OS/data partitions, without editing GPT.
// Run in initramfs only, before mounting the root filesystem.
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static union { struct dm_ioctl io; unsigned char buf[4096]; } req;
static void reset_request(void) {
    memset(&req, 0, sizeof req);
    req.io.version[0] = 4;
    req.io.data_size = sizeof req;
    req.io.data_start = sizeof req.io;
    strcpy(req.io.name, "x08c-linux");
}
static void check_part(unsigned n, const char *attr, const char *value) {
    char path[100], buf[1024] = {0};
    snprintf(path, sizeof path, "/sys/class/block/mmcblk0p%u/%s", n, attr);
    int fd = open(path, O_RDONLY);
    if (fd < 0 || read(fd, buf, sizeof buf-1) <= 0 || !strstr(buf, value)) {
        fprintf(stderr, "Unexpected partition %s\n", path);
        exit(2);
    }
    close(fd);
}
static void check_sectors(unsigned n, const char *attr, unsigned expected) {
    char path[100];
    snprintf(path, sizeof path, "/sys/class/block/mmcblk0p%u/%s", n, attr);
    FILE *f = fopen(path, "r");
    unsigned actual;
    if (!f || fscanf(f,"%u",&actual) != 1 || actual != expected) exit(2);
    fclose(f);
}
int main(void) {
    const unsigned sizes[] = {4194304,4194304,1048576,1048576,4422656};
    const char *names[] = {"system_a","system_b","vendor_a","vendor_b","userdata"};
    unsigned offset=0;
    for (unsigned i=0;i<5;i++) {
        char name[64];
        snprintf(name, sizeof name, "\nPARTNAME=%s\n", names[i]);
        check_part(20+i, "uevent", name);
        check_sectors(20+i, "size", sizes[i]);
        check_sectors(20+i, "start", 327680+offset);
        offset+=sizes[i];
    }
    if (offset != 14908416) return 2;
    int fd=open("/dev/mapper/control", O_RDWR);
    if(fd<0){perror("mapper/control");return 3;}
    reset_request();
    if(ioctl(fd, DM_DEV_CREATE, &req)<0){perror("DM_DEV_CREATE");return 4;}
    reset_request();
    unsigned pos=sizeof req.io;
    offset=0;
    for (unsigned i=0;i<5;i++) {
        struct dm_target_spec *spec=(void *)(req.buf+pos);
        spec->sector_start=offset;
        spec->length=sizes[i];
        strcpy(spec->target_type,"linear");
        int count=snprintf((char *)(spec+1),64,"/dev/mmcblk0p%u 0",20+i);
        spec->next=(sizeof *spec+count+1+7)&~7u;
        pos+=spec->next;
        offset+=sizes[i];
        req.io.target_count++;
    }
    if(ioctl(fd, DM_TABLE_LOAD, &req)<0){perror("DM_TABLE_LOAD");return 5;}
    reset_request();
    if(ioctl(fd, DM_DEV_SUSPEND, &req)<0){perror("DM_DEV_SUSPEND");return 6;}
    close(fd);
    return 0;
}
