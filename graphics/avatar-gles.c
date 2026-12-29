// X08C 288x288 avatar transform. No screen, account, or video input.
// Build for musl (system Mesa) or glibc (isolated PowerVR stack).
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/sysmacros.h>
#include <time.h>
#include <unistd.h>

typedef unsigned U;
typedef void *P;
typedef unsigned char Byte;
enum { N=288, ROUNDS=24, TEX=0x0de1, RGB=0x1907, RGBA=0x1908,
       U8=0x1401, FBO=0x8d40, EGL_END=0x3038 };
static Byte src[N][N][3], pixels[N][N][4], expected[N][N][4];
static void *lib(const char *name) {
    void *h=dlopen(name,RTLD_NOW|RTLD_LOCAL);
    if (!h) { fprintf(stderr,"%s\n",dlerror()); exit(2); }
    return h;
}
#define FN(h,r,name,...) r (*name)(__VA_ARGS__)=dlsym(h,#name); \
    if (!name) {fprintf(stderr,"missing %s\n", #name);exit(2);}
#define REQUIRE(expr) do {if (!(expr)) {fprintf(stderr,"failed: %s\n",#expr);exit(3);}} while(0)

// Clark initializes the device at first DRM open. A failed firmware request
// can leave it BAD until reboot. Check the binding and Eagle's firmware header
// before any open or library initialization. No firmware is bundled here.
static int firmware_ready(const char *path) {
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0)return 0;
    struct stat st;
    uint32_t fields[6];
    int ok=!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size==122880 &&
           pread(fd,fields,sizeof fields,st.st_size-4096)==sizeof fields;
    close(fd);
    // Little-endian AArch64 RGX_FW_INFO_HEADER, RGX_FW_LAYOUT_ENTRY and
    // BVNC 22.40.54.30 as packed in rgx_compat_bvnc.h.
    return ok && fields[0]==1 && fields[1]==32 && fields[2]>0 &&
           fields[2]<=8 && fields[3]==24 && fields[4]==0x0036001e &&
           fields[5]==0x00160028;
}
static int bound_to_clark(void) {
    struct stat node,bound,drv;
    return !lstat("/dev/dri/renderD128",&node) && S_ISCHR(node.st_mode) &&
           major(node.st_rdev)==226 && minor(node.st_rdev)==128 &&
           !stat("/sys/dev/char/226:128/device/driver",&bound) &&
           !stat("/sys/bus/platform/drivers/pvrsrvkm",&drv) &&
           S_ISDIR(drv.st_mode) && bound.st_dev==drv.st_dev && bound.st_ino==drv.st_ino;
}

// Executed separately from device initialization in the private Eagle root.
// Neither the ELF relocation pass nor finding the firmware proves acceleration.
static int preflight(void) {
    REQUIRE(firmware_ready("/lib/firmware/rgx.fw.22.40.54.30"));
    puts("Eagle firmware metadata BVNC 22.40.54.30 OK");
    REQUIRE(dlsym(lib("libsrv_um.so"),"PVRSRVConnect"));
    lib("libpvr_dri_support.so");
    lib("pvr_dri.so");
    lib("libGLESv2_PVR_MESA.so");
    REQUIRE(dlsym(lib("libgbm.so.1"),"gbm_create_device"));
    REQUIRE(dlsym(lib("libEGL.so.1"),"eglGetPlatformDisplay"));
    REQUIRE(dlsym(lib("libGLESv2.so.2"),"glReadPixels"));
    printf("Eagle linkage OK uid=%u gid=%u\n",(unsigned)geteuid(),(unsigned)getegid());
    return 0;
}

static double ms(void) {
    struct timespec t;
    REQUIRE(!clock_gettime(CLOCK_MONOTONIC,&t));
    return t.tv_sec*1000.+t.tv_nsec*1e-6;
}
static int compare(const void *a,const void *b) {
    double x=*(const double*)a,y=*(const double*)b;
    return (x>y)-(x<y);
}
static void timing(const char *label, double *samples) {
    qsort(samples,ROUNDS,sizeof(*samples),compare);
    printf("%s median_ms=%.3f p95_ms=%.3f\n",label,
           (samples[11]+samples[12])*.5,samples[22]);
}
static void pattern(int seed) {
    for(int y=0;y<N;y++)for(int x=0;x<N;x++) {
        Byte *p=src[y][x],*q=expected[N-1-x][y];
        p[0]=q[2]=x+11*y+seed;
        p[1]=q[1]=y+3*seed;
        p[2]=q[0]=(x^y)+7*seed;
        q[3]=255;
    }
}

// Linux dma-heap and dma-buf UAPI, including the explicit CPU access pairing.
struct heap_request { uint64_t len; uint32_t fd,fd_flags; uint64_t heap_flags; };
#include "muse-surface.h"
static void sync_read(int fd,int end) {
    uint64_t flags=1u|(end?4u:0u);
    int rc;
    do rc=ioctl(fd,_IOW('b',0,uint64_t),&flags);
    while(rc<0 && (errno==EINTR || errno==EAGAIN));
    REQUIRE(rc==0);
}
// Exercise the EGL consumer, not just the allocation. XR24 ignores the high byte.
static void roundtrip(P egl,P d,P gl,P gbm,P bo,int fd,U pitch) {
    enum {W=800,H=1280};
    FN(egl,P,eglGetProcAddress,const char *)
    FN(egl,U,eglGetError,void)
    FN(gbm,P,gbm_bo_map,P,U,U,U,U,U,U*,P*)
    FN(gbm,void,gbm_bo_unmap,P,P)
    FN(gbm,uint64_t,gbm_bo_get_modifier,P)
    FN(gl,void,glGenTextures,int,U*)
    FN(gl,void,glBindTexture,U,U)
    FN(gl,void,glGenFramebuffers,int,U*)
    FN(gl,void,glBindFramebuffer,U,U)
    FN(gl,void,glFramebufferTexture2D,U,U,U,U,int)
    FN(gl,U,glCheckFramebufferStatus,U)
    FN(gl,void,glEnable,U)
    FN(gl,void,glScissor,int,int,int,int)
    FN(gl,void,glClearColor,float,float,float,float)
    FN(gl,void,glClear,U)
    FN(gl,void,glFinish,void)
    FN(gl,U,glGetError,void)
    FN(gl,void,glDeleteTextures,int,U*)
    FN(gl,void,glDeleteFramebuffers,int,U*)
    P (*create)(P,P,U,P,const int*)=eglGetProcAddress("eglCreateImageKHR");
    U (*destroy)(P,P)=eglGetProcAddress("eglDestroyImageKHR");
    void (*target)(U,P)=eglGetProcAddress("glEGLImageTargetTexture2DOES");
    if(!create || !destroy || !target)return;
    uint64_t mod=bo?gbm_bo_get_modifier(bo):0;
    printf("%s modifier=%#llx\n",bo?"GBM":"system",(unsigned long long)mod);
    int attrs[]={0x3057,W,0x3056,H,0x3271,0x34325258,0x3272,fd,
                 0x3273,0,0x3274,(int)pitch,0x3443,(int)mod,0x3444,(int)(mod>>32),EGL_END};
    if(mod==0x00ffffffffffffffULL)attrs[12]=EGL_END;
    P image=create(d,NULL,0x3270,NULL,attrs);
    if(!image){printf("XR24 import unavailable EGL=%#x\n",eglGetError());return;}
    U tex=0,fbo=0;
    glGenTextures(1,&tex);
    glBindTexture(TEX,tex);
    target(TEX,image);
    glGenFramebuffers(1,&fbo);
    glBindFramebuffer(FBO,fbo);
    glFramebufferTexture2D(FBO,0x8ce0,TEX,tex,0);
    U status=glCheckFramebufferStatus(FBO);
    printf("XR24 EGL import FBO=%#x GL=%#x\n",status,glGetError());
    if(status==0x8cd5) {
        glEnable(0x0c11);
        double render[ROUNDS],copy[ROUNDS];
        uint32_t *out=malloc(W*H*4);
        REQUIRE(out);
        Byte *shared=NULL;
        if(!bo) {
            shared=mmap(NULL,H*pitch,PROT_READ,MAP_SHARED,fd,0);
            REQUIRE(shared!=MAP_FAILED);
        }
        double wait[ROUNDS];
        for(int sample=-2;sample<ROUNDS;sample++) {
            int cut=80+(sample+2)*19;
            double a=ms();
            glScissor(0,0,cut,H);
            glClearColor(1,0,0,1);
            glClear(0x4000);
            glScissor(cut,0,W-cut,H);
            glClearColor(0,1,1,1);
            glClear(0x4000);
            glFinish();
            REQUIRE(!glGetError());
            double b=ms();
            double started=b;
            if(bo) {
                P handle=NULL;
                U stride=0;
                Byte *buf=gbm_bo_map(bo,0,0,W,H,1,&stride,&handle);
                if(!buf || buf==(P)-1){puts("XR24 map unavailable");break;}
                REQUIRE(stride>=W*4);
                for(int y=0;y<H;y++)memcpy(out+y*W,buf+y*stride,W*4);
                gbm_bo_unmap(bo,handle);
            } else {
                sync_read(fd,0);
                started=ms();
                memcpy(out,shared,H*W*4);
                sync_read(fd,1);
            }
            double c=ms();
            const U red=0xff0000;
            for(int y=0;y<H;y++)for(int x=0;x<W;x++)
                REQUIRE((out[y*W+x]&0xffffff)==(x<cut?red:(0xffffff^red)));
            if(sample>=0){
                copy[sample]=c-b;
                wait[sample]=started-b;
                render[sample]=b-a;
            }
            if(sample==ROUNDS-1){
                timing("XR24 clear_finish",render);
                if(!bo)timing("XR24 begin_cpu_access",wait);
                timing(bo?"XR24 map_copy_unmap":"XR24 sync_copy_sync",copy);
                printf("PASS %s XR24 pixels=%d\n",bo?"GBM":"system",W*H*(ROUNDS+2));
            }
        }
        if(shared)REQUIRE(munmap(shared,H*pitch)==0);
        free(out);
    }
    glDeleteFramebuffers(1,&fbo);
    glDeleteTextures(1,&tex);
    REQUIRE(destroy(d,image));
}

static void sharing(P egl,P d,P gl,P gbm,P device) {
    FN(egl,const char *,eglQueryString,P,int)
    FN(gl,const Byte *,glGetString,U)
    const char *ext=eglQueryString(d,0x3055);
    const char *gles=(const char *)glGetString(0x1f03);
    REQUIRE(ext && gles);
    printf("EGL=%s GLES=%s import=%d modifiers=%d fence=%d external=%d map_range=%d\n",
           eglQueryString(d,0x3054),glGetString(0x1f02),
           !!strstr(ext,"EGL_EXT_image_dma_buf_import"),
           !!strstr(ext,"EGL_EXT_image_dma_buf_import_modifiers"),
           !!strstr(ext,"EGL_ANDROID_native_fence_sync"),
           !!strstr(gles,"GL_OES_EGL_image_external"),
           !!strstr(gles,"GL_EXT_map_buffer_range"));
    FN(gbm,P,gbm_bo_create,P,U,U,U,U)
    FN(gbm,int,gbm_bo_get_fd,P)
    FN(gbm,U,gbm_bo_get_stride,P)
    FN(gbm,void,gbm_bo_destroy,P)
    int heap=open("/dev/dma_heap/system",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(heap>=0) {
        struct heap_request req={.len=800*1280*4,.fd_flags=O_RDWR|O_CLOEXEC};
        REQUIRE(!ioctl(heap,_IOWR('H',0,struct heap_request),&req));
        close(heap);
        roundtrip(egl,d,gl,gbm,NULL,req.fd,3200);
        close(req.fd);
    }
    // A compositor needs a shareable allocation. Do not set scanout on a render node.
    P bo=gbm_bo_create(device,800,1280,0x34325258,4); // XR24, GBM_BO_USE_RENDERING
    if (!bo) { puts("XR24 allocation unavailable"); return; }
    int fd=gbm_bo_get_fd(bo);
    printf("GBM XR24 800x1280 pitch=%u dma_buf_fd=%s\n",
           gbm_bo_get_stride(bo),fd<0?"unavailable":"exported");
    if (fd>=0){
        if(strstr(ext,"EGL_EXT_image_dma_buf_import_modifiers"))
            roundtrip(egl,d,gl,gbm,bo,fd,gbm_bo_get_stride(bo));
        close(fd);
    }
    gbm_bo_destroy(bo);
}
static void draw(P gl,int control) {
#define GL(r,n,...) FN(gl,r,n,__VA_ARGS__)
    GL(const Byte*,glGetString,U)
    GL(U,glGetError,void)
    GL(U,glCreateProgram,void)
    GL(U,glCreateShader,U)
    GL(void,glShaderSource,U,int,const char *const*,const int*)
    GL(void,glCompileShader,U)
    GL(void,glGetShaderiv,U,U,int*)
    GL(void,glAttachShader,U,U)
    GL(void,glDeleteShader,U)
    GL(void,glBindAttribLocation,U,U,const char*)
    GL(void,glLinkProgram,U)
    GL(void,glGetProgramiv,U,U,int*)
    GL(void,glUseProgram,U)
    GL(void,glEnableVertexAttribArray,U)
    GL(void,glVertexAttribPointer,U,int,U,Byte,int,const void*)
    GL(void,glGenTextures,int,U*)
    GL(void,glBindTexture,U,U)
    GL(void,glTexParameteri,U,U,int)
    GL(void,glTexImage2D,U,int,int,int,int,int,U,U,const void*)
    GL(void,glTexSubImage2D,U,int,int,int,int,int,U,U,const void*)
    GL(void,glGenFramebuffers,int,U*)
    GL(void,glBindFramebuffer,U,U)
    GL(void,glFramebufferTexture2D,U,U,U,U,int)
    GL(U,glCheckFramebufferStatus,U)
    GL(void,glDisable,U)
    GL(void,glViewport,int,int,int,int)
    GL(void,glDrawArrays,U,int,int)
    GL(void,glReadPixels,int,int,int,int,U,U,void*)
    const char *renderer=(const char*)glGetString(0x1f01);
    REQUIRE(renderer);
    printf("renderer=%s\n",renderer);
    if (!control && (!strcasestr(renderer,"PowerVR") ||
                     !strcasestr(renderer,"GE8300"))) {
        puts("SKIP no GE8300 renderer");
        exit(77);
    }
    const char *source[2]={
        "attribute vec2 p; varying mediump vec2 uv;"
        "void main(){gl_Position=vec4(p,0.,1.);uv=vec2(-p.y,p.x)*.5+.5;}",
        "precision mediump float; varying mediump vec2 uv; uniform sampler2D frame;"
        "void main(){gl_FragColor=texture2D(frame,uv).bgra;}"
    };
    U program=glCreateProgram();
    int ok=0;
    for(int i=0;i<2;i++) {
        U shader=glCreateShader(i?0x8b30:0x8b31);
        glShaderSource(shader,1,&source[i],NULL);
        glCompileShader(shader);
        glGetShaderiv(shader,0x8b81,&ok);
        REQUIRE(ok);
        glAttachShader(program,shader);
        glDeleteShader(shader);
    }
    glBindAttribLocation(program,0,"p");
    glLinkProgram(program);
    glGetProgramiv(program,0x8b82,&ok);
    REQUIRE(ok);
    glUseProgram(program);
    const float vertices[]={-1,-1,1,-1,-1,1,1,1};
    glVertexAttribPointer(0,2,0x1406,0,0,vertices);
    glEnableVertexAttribArray(0);
    U tex[2],target;
    glGenTextures(2,tex);
    for(int i=0;i<2;i++) {
        U fmt=i?RGB:RGBA;
        glBindTexture(TEX,tex[i]);
        glTexParameteri(TEX,0x2801,0x2600);
        glTexParameteri(TEX,0x2800,0x2600);
        glTexParameteri(TEX,0x2802,0x812f);
        glTexParameteri(TEX,0x2803,0x812f);
        glTexImage2D(TEX,0,fmt,N,N,0,fmt,U8,NULL);
    }
    glGenFramebuffers(1,&target);
    glBindFramebuffer(FBO,target);
    glFramebufferTexture2D(FBO,0x8ce0,TEX,tex[0],0);
    REQUIRE(glCheckFramebufferStatus(FBO)==0x8cd5);
    glDisable(0x0bd0); // no dithering
    glViewport(0,0,N,N);
    REQUIRE(!glGetError());
    double samples[ROUNDS];
    for(int i=-2;i<ROUNDS;i++) {
        pattern(2+i);
        double start=ms();
        glTexSubImage2D(TEX,0,0,0,N,N,RGB,U8,src);
        glDrawArrays(5,0,4);
        glReadPixels(0,0,N,N,RGBA,U8,pixels);
        if(i>=0)samples[i]=ms()-start;
        REQUIRE(!glGetError());
        REQUIRE(!memcmp(expected,pixels,sizeof(pixels)));
    }
    printf("verified_pixels=%d\n",(ROUNDS+2)*N*N);
    timing("upload_draw_readback",samples);
    // Context teardown releases all GL objects in this one-shot process.
}

int main(int argc,char **argv) {
    setbuf(stdout,NULL);
    if(geteuid()==0 || getegid()==0)return 4;
    if(argc==2&&!strcmp(argv[1],"--preflight")) {
        alarm(8);
        return preflight();
    }
    int control=argc==2&&!strcmp(argv[1],"--control");
    int muse=argc==2&&!strcmp(argv[1],"--muse");
    if(!control && !muse && argc!=1)return 4;
    if(control) {
        // Keep the software comparison from probing an unprepared device.
        REQUIRE(!setenv("LIBGL_ALWAYS_SOFTWARE","1",1));
        REQUIRE(!setenv("GALLIUM_DRIVER","llvmpipe",1));
    }
    alarm(20);
    int fd=-1;
    P gbm=NULL,device=NULL;
    if(!control) {
        if(!bound_to_clark()) {
            puts("SKIP renderD128 absent or not bound to pvrsrvkm");
            return 77;
        }
        if(!firmware_ready("/lib/firmware/rgx.fw.22.40.54.30")) {
            puts("SKIP missing or incompatible GE8300 firmware before DRM open");
            return 77;
        }
        puts("opening Clark DRM render node");
        fd=open("/dev/dri/renderD128",O_RDWR|O_NOFOLLOW|O_CLOEXEC);
        if(fd<0){printf("SKIP renderD128: %s\n",strerror(errno));return 77;}
        struct stat st;
        REQUIRE(!fstat(fd,&st) && S_ISCHR(st.st_mode) &&
                major(st.st_rdev)==226 && minor(st.st_rdev)==128);
        gbm=lib("libgbm.so.1");
        FN(gbm,P,gbm_create_device,int)
        device=gbm_create_device(fd);
        REQUIRE(device);
        puts("GBM device ready");
    }
    P egl=lib("libEGL.so.1");
    FN(egl,P,eglGetPlatformDisplay,U,P,const intptr_t*)
    FN(egl,U,eglInitialize,P,int*,int*)
    FN(egl,U,eglChooseConfig,P,const int*,P*,int,int*)
    FN(egl,P,eglCreateContext,P,P,P,const int*)
    FN(egl,U,eglMakeCurrent,P,P,P,P)
    FN(egl,U,eglDestroyContext,P,P)
    FN(egl,U,eglTerminate,P)
    P d=eglGetPlatformDisplay(control?0x31dd:0x31d7,device,NULL);
    REQUIRE(d && eglInitialize(d,NULL,NULL));
    // EGL_SURFACE_TYPE zero allows GBM configurations without pbuffer support.
    const int config[]={0x3033,0,0x3040,4,0x3024,8,0x3023,8,0x3022,8,EGL_END};
    P cfg=NULL;
    int count=0;
    REQUIRE(eglChooseConfig(d,config,&cfg,1,&count)&&count==1);
    P ctx=eglCreateContext(d,cfg,NULL,(int[]){0x3098,2,EGL_END});
    REQUIRE(ctx && eglMakeCurrent(d,NULL,NULL,ctx));
    P gl=lib("libGLESv2.so.2");
    if(muse)muse_surface(egl,d,gl);
    else {
        draw(gl,control);
        if(!control)sharing(egl,d,gl,gbm,device);
    }
    REQUIRE(eglMakeCurrent(d,NULL,NULL,NULL));
    eglDestroyContext(d,ctx);
    eglTerminate(d);
    if(device) {
        FN(gbm,void,gbm_device_destroy,P)
        gbm_device_destroy(device);
        close(fd);
    }
    if(!muse)puts(control?"CONTROL only, no GPU validation":"PASS GE8300 offscreen transform");
    return 0;
}
