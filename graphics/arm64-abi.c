/* Verify the PVR ABI in a private AArch64 glibc directory. No Mesa fallback. */
#include <dlfcn.h>
#include <stdio.h>
#include <unistd.h>
#include <glob.h>
#include <stdlib.h>
#include <string.h>

static void *load(const char *path)
{
    void *h = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!h) { fprintf(stderr, "%s: %s\n", path, dlerror()); exit(1); }
    printf("relocated %s\n", path);
    return h;
}

static void *symbol(void *h, const char *s)
{
    void *f = dlsym(h,s);
    if (!f) { fprintf(stderr,"%s\n",dlerror()); exit(1); }
    return f;
}

int main(void)
{
    setbuf(stdout,NULL);
    symbol(load("./libsrv_um.so"),"PVRSRVConnect");
    load("./libpvr_dri_support.so");
    load("./pvr_dri.so");
    load("./libGLESv2_PVR_MESA.so");
    void *egl=load("./libEGL.so.1");
    symbol(egl,"eglGetPlatformDisplay");
    symbol(load("./libGLESv2.so.2"),"glReadPixels");
    puts("PVR user ABI ready");
    glob_t devices={0};
    int gpu=!glob("/dev/dri/renderD*",0,NULL,&devices);
    globfree(&devices);
    int vpu=access("/dev/vpu",F_OK)==0;
    printf("kernel nodes: render=%d vpu=%d\n",gpu,vpu);
    return gpu && vpu ? 0 : 77;
}
