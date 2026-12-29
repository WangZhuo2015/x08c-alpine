// Static ARM64 launcher in the eMMC-disabled, network-free X08C initramfs.
#define _GNU_SOURCE
#include <grp.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <unistd.h>

int main(int argc,char **argv) {
    if (argc!=2 || (strcmp(argv[1],"check") && strcmp(argv[1],"draw") && strcmp(argv[1],"muse"))) return 64;
    struct rlimit limit={0,0};
    if (chdir("/pvr") || setrlimit(RLIMIT_CORE,&limit) ||
        prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0) || setgroups(0,NULL) ||
        setgid(65534) || setuid(65534) || getuid()!=65534 || getgid()!=65534) {
        perror("GPU sandbox");
        return 65;
    }
    char *args[]={"/pvr/ld-linux-aarch64.so.1","--library-path","/pvr",
                  "/pvr/render",!strcmp(argv[1],"check")?"--preflight":
                  !strcmp(argv[1],"muse")?"--muse":NULL,NULL};
    char *env[]={"HOME=/tmp","TMPDIR=/tmp","LIBGL_DRIVERS_PATH=/pvr",
                 "GBM_DRIVERS_PATH=/pvr","LD_LIBRARY_PATH=/pvr","LC_ALL=C",NULL};
    alarm(24);
    execve(args[0],args,env);
    perror("Eagle loader");
    return 66;
}
