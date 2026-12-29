// X08C WebKitGTK. Use the PowerVR copy engine to produce linear BGRA
// from WebKit's full-size framebuffers. Other reads are forwarded to the original GLES
// implementation.
#include <arm_neon.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <stdint.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#ifdef X08_COMPARE
#include <time.h>
#endif
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef void *P;
typedef unsigned U;
enum {
    W = 1280,
    H = 800,
    BYTES = W * H * 4,
    TEX = 0x0de1,
    DRAW = 0x8ca9,
    READ = 0x8ca8,
    SCISSOR = 0x0c11,
    BGRA = 0x80e1,
    UBYTE = 0x1401,
    END = 0x3038
};
#ifdef X08_COMPARE
#define L(...) fprintf(stderr, "transfer " __VA_ARGS__)
#else
#define L(...) ((void)0)
#endif
#define API(ret, name, ...) static ret (*name)(__VA_ARGS__)
API(P, eglGetCurrentContext, void);
API(P, eglGetCurrentDisplay, void);
API(P, eglCreateImageKHR, P, P, U, P, const int *);
API(U, eglDestroyImageKHR, P, P);
API(void, glBindTexture, U, U);
API(void, glGenTextures, int, U *);
API(void, glDeleteTextures, int, const U *);
API(void, glBindFramebuffer, U, U);
API(void, glGenFramebuffers, int, U *);
API(void, glDeleteFramebuffers, int, const U *);
API(void, glFramebufferTexture2D, U, U, U, U, int);
API(void, glEGLImageTargetTexture2DOES, U, P);
API(U, glCheckFramebufferStatus, U);
API(void, glGetIntegerv, U, int *);
API(const char *, glGetString, U);
API(void, glFinish, void);
API(void, glEnable, U);
API(void, glDisable, U);
API(unsigned char, glIsEnabled, U);
API(void, glBlitFramebuffer, int, int, int, int, int, int, int, int, U, U);
API(void, pixels, int, int, int, int, U, U, P);

static int ready;
static pthread_key_t key;
struct Tile {
    P context, display, ptr;
    int fd;
    U fbo, tex;
};
static void release(void *data) {
    struct Tile *t = data;
    // The compositor owns the context. Never touch its GL state after
    // thread teardown. Its textures and framebuffer die with the context.
    if (t) {
        munmap(t->ptr, BYTES);
        close(t->fd);
        free(t);
    }
}
static pthread_once_t once = PTHREAD_ONCE_INIT;
static void init(void) {
    P gl = dlopen("/usr/lib/x08/gles2.so", RTLD_NOW | RTLD_LOCAL | 8);
    if (!gl || !(pixels = dlsym(gl, "glReadPixels")))
        abort();
    P egl = dlopen("/usr/lib/x08/eagle.so", RTLD_NOW | RTLD_LOCAL | 8);
    if (!egl)
        return;
    P (*proc)(const char *) = dlsym(egl, "eglGetProcAddress");
    if (!proc)
        return;
#define LOAD(lib, n)                                                                               \
    if (!(n = dlsym(lib, #n)) && !(n = proc(#n)))                                                  \
    return
    LOAD(egl, eglGetCurrentContext);
    LOAD(egl, eglGetCurrentDisplay);
    LOAD(egl, eglCreateImageKHR);
    LOAD(egl, eglDestroyImageKHR);
    LOAD(gl, glBindTexture);
    LOAD(gl, glGenTextures);
    LOAD(gl, glDeleteTextures);
    LOAD(gl, glBindFramebuffer);
    LOAD(gl, glGenFramebuffers);
    LOAD(gl, glDeleteFramebuffers);
    LOAD(gl, glFramebufferTexture2D);
    LOAD(gl, glEGLImageTargetTexture2DOES);
    LOAD(gl, glCheckFramebufferStatus);
    LOAD(gl, glGetIntegerv);
    LOAD(gl, glGetString);
    LOAD(gl, glFinish);
    LOAD(gl, glEnable);
    LOAD(gl, glDisable);
    LOAD(gl, glIsEnabled);
    LOAD(gl, glBlitFramebuffer);
    ready = !pthread_key_create(&key, release);
    L("functions ready\n");
}
static int sync_dma(int fd, uint64_t flags) {
    struct dma_buf_sync request = {flags};
    int rc;
    do {
        rc = ioctl(fd, DMA_BUF_IOCTL_SYNC, &request);
    } while (rc && (errno == EINTR || errno == EAGAIN));
    return rc;
}
static struct Tile *allocate(P ctx, P display) {
    int heap = open("/dev/dma_heap/system", O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (heap < 0) {
        L("no system heap %d\n", errno);
        return 0;
    }
    struct dma_heap_allocation_data req = {BYTES, 0, O_RDWR | O_CLOEXEC, 0};
    int result = ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &req);
    close(heap);
    if (result) {
        L("no buffer %d\n", errno);
        return 0;
    }
    int fd = req.fd;
    P ptr = mmap(NULL, BYTES, PROT_READ, MAP_SHARED, fd, 0);
    if (ptr == MAP_FAILED)
        goto fail;
    const int a[] = {0x3057, W,      0x3056, H,      0x3271, 0x34325241, 0x3272, fd, 0x3273,
                     0,      0x3274, W * 4,  0x3443, 0,      0x3444,     0,      END};
    P image = eglCreateImageKHR(display, NULL, 0x3270, NULL, a);
    if (!image)
        goto fail;
    int prev = 0, draw = 0;
    glGetIntegerv(0x8069, &prev);
    glGetIntegerv(0x8ca6, &draw);
    U tex = 0, fbo = 0;
    glGenTextures(1, &tex);
    glBindTexture(TEX, tex);
    glEGLImageTargetTexture2DOES(TEX, image);
    glBindTexture(TEX, prev);
    eglDestroyImageKHR(display, image);
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(DRAW, fbo);
    glFramebufferTexture2D(DRAW, 0x8ce0, TEX, tex, 0);
    int ok = tex && fbo && glCheckFramebufferStatus(DRAW) == 0x8cd5;
    glBindFramebuffer(DRAW, draw);
    if (!ok) {
        glDeleteTextures(1, &tex);
        glDeleteFramebuffers(1, &fbo);
        goto fail;
    }
    struct Tile *t = malloc(sizeof(*t));
    if (!t || pthread_setspecific(key, t)) {
        glDeleteTextures(1, &tex);
        glDeleteFramebuffers(1, &fbo);
        free(t);
        goto fail;
    }
    *t = (struct Tile){ctx, display, ptr, fd, fbo, tex};
    L("dma ready %s\n", glGetString(0x1f01));
    return t;
fail:
    if (ptr != MAP_FAILED)
        munmap(ptr, BYTES);
    close(fd);
    L("import failed\n");
    return 0;
}
static int get(U k) {
    int q = 0;
    glGetIntegerv(k, &q);
    return q;
}
// Read each DMA cache line once. Keep a few lines in flight on the A35
// without prefetching beyond the mapping. The GLES destination can be unaligned.
static void copy_linear(unsigned char *restrict dst, const unsigned char *restrict src) {
    enum { AHEAD = 512 };
    _Static_assert(BYTES % 64 == 0, "whole cache lines");
    for (int i = 0; i < BYTES; i += 64) {
        if (i < BYTES - AHEAD)
            __builtin_prefetch(src + i + AHEAD, 0, 0);
        uint8x16x4_t line = vld1q_u8_x4(src + i);
        vst1q_u8_x4(dst + i, line);
    }
}
static int copy_frame(P ptr) {
    P ctx = eglGetCurrentContext();
    P display = eglGetCurrentDisplay();
    if (!ctx || !display)
        return 0;
    struct Tile *tile = pthread_getspecific(key);
    if (!tile) {
        const char *version = glGetString(0x1f02);
        if (!version || strncmp(version, "OpenGL ES 3.", 12))
            return 0;
    } else if (tile->context != ctx || tile->display != display)
        return 0;
    int read = get(0x8caa), draw = get(0x8ca6);
    // GL_PIXEL_PACK_BUFFER_BINDING, PACK_SKIP_ROWS / PIXELS and ROW_LENGTH.
    if (!read || get(0x88ed) || get(0x0d03) || get(0x0d04) || get(0x0d02))
        return 0;
    if (get(0x0c02) != 0x8ce0 || glCheckFramebufferStatus(READ) != 0x8cd5)
        return 0;
    if (!tile && !(tile = allocate(ctx, display)))
        return 0;
    if ((U)read == tile->fbo)
        return 0;
    glBindFramebuffer(DRAW, tile->fbo);
    int scissor = glIsEnabled(SCISSOR);
    if (scissor)
        glDisable(SCISSOR);
    glBlitFramebuffer(0, 0, W, H, 0, 0, W, H, 0x4000, 0x2600);
    if (scissor)
        glEnable(SCISSOR);
    glBindFramebuffer(DRAW, draw);
    glFinish();
    if (sync_dma(tile->fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ))
        return 0;
    copy_linear(ptr, tile->ptr);
    return !sync_dma(tile->fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ);
}

#ifdef X08_COMPARE
static long now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}
#endif
void glReadPixels(int x, int y, int w, int h, U fmt, U type, P buf) {
    pthread_once(&once, init);
    if (ready && buf && !x && !y && w == W && h == H && fmt == BGRA && type == UBYTE) {
#ifndef X08_COMPARE
        if (copy_frame(buf))
            return;
#else
        long start = now();
        int ok = copy_frame(buf);
        long t = now() - start;
        L("DMA %d time %ld\n", ok, t);
        if (ok) {
            {
                P ref = malloc(BYTES);
                if (ref) {
                    start = now();
                    pixels(x, y, w, h, fmt, type, ref);
                    long slow = now() - start;
                    int same = !memcmp(buf, ref, BYTES);
                    L("equal %d dma %ld ref %ld\n", same, t, slow);
                    free(ref);
                }
            }
            return;
        }
#endif
    }
    pixels(x, y, w, h, fmt, type, buf);
}
