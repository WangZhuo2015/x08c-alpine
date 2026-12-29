// X08C Chrome / ANGLE EGL adapter for the private Xvfb display.
// Eagle renders to GBM. Only X11 presentation uses the CPU.
// This library runs inside the isolated browser, never in the system loader.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
typedef void *P;
typedef unsigned U;
typedef unsigned long Window;
enum {
    END = 0x3038,
    WIDTH = 0x3057,
    HEIGHT = 0x3056,
    SURFACE_TYPE = 0x3033,
    VISUAL_ID = 0x302e,
    VISUAL_TYPE = 0x302f,
    GBM = 0x31d7
};
static P eagle, device, xlib, x11, visual;
static int screen, depth;
static unsigned long visual_id;
static pthread_once_t init = PTHREAD_ONCE_INIT;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct surface {
    P egl, gbm, gc;
    Window win;
    U width, height;
} surfaces[24];
#define API(lib, ret, name, ...) static ret (*name)(__VA_ARGS__)
API(eagle, P, gbm_create_device, int);
API(eagle, P, gbm_surface_create, P, U, U, U, U);
API(eagle, void, gbm_surface_destroy, P);
API(eagle, P, gbm_surface_lock_front_buffer, P);
API(eagle, void, gbm_surface_release_buffer, P, P);
API(eagle, P, gbm_bo_map, P, U, U, U, U, U, U *, P *);
API(eagle, void, gbm_bo_unmap, P, P);
API(eagle, P, getDisplay, U, P, const intptr_t *);
API(eagle, P, proc, const char *);
API(eagle, U, attr, P, P, int, int *);
API(eagle, U, choose, P, const int *, P *, int, int *);
API(eagle, P, create, P, P, P, const int *);
API(eagle, U, destroy, P, P);
API(eagle, U, swap, P, P);
API(xlib, P, XOpenDisplay, const char *);
API(xlib, int, XDefaultScreen, P);
API(xlib, P, XDefaultVisual, P, int);
API(xlib, int, XDefaultDepth, P, int);
API(xlib, unsigned long, XVisualIDFromVisual, P);
API(xlib, int, XGetGeometry, P, Window, Window *, int *, int *, U *, U *, U *, U *);
API(xlib, P, XCreateGC, P, Window, unsigned long, P);
API(xlib, int, XFreeGC, P, P);
API(xlib, P, XCreateImage, P, P, U, int, int, char *, U, U, int, int);
API(xlib, int, XPutImage, P, Window, P, P, int, int, int, int, U, U);
API(xlib, int, XFree, P);
API(xlib, int, XFlush, P);
static void prepare(void) {
    xlib = dlopen("libX11.so.6", RTLD_NOW | RTLD_LOCAL);
    // Eagle uses a private GBM SONAME in its tmpfs copy. Debian's libgbm
    // remains available to Chrome and its other system dependencies.
    P backend = dlopen("/run/gpu/private/libxgb.so.1", RTLD_NOW | RTLD_LOCAL);
    if (backend)
        eagle = dlopen("/run/gpu/eagle.so", RTLD_NOW | RTLD_LOCAL | RTLD_DEEPBIND);
    if (!xlib || !eagle) {
        fprintf(stderr, "X08 EGL loader %s\n", dlerror());
        eagle = NULL;
        return;
    }
#define LOAD(lib, ptr, n)                                                                               \
    if (!((ptr) = dlsym(lib, n))) {                                                                     \
        fprintf(stderr, "X08 EGL missing %s\n", n);                                                     \
        eagle = NULL;                                                                                   \
        return;                                                                                         \
    }
#define GB(n) LOAD(backend, n, #n)
    GB(gbm_create_device)
    GB(gbm_surface_create)
    GB(gbm_surface_destroy)
    GB(gbm_surface_lock_front_buffer) GB(gbm_surface_release_buffer) GB(gbm_bo_map) GB(gbm_bo_unmap)
        LOAD(eagle, getDisplay, "eglGetPlatformDisplay") LOAD(eagle, proc, "eglGetProcAddress")
            LOAD(eagle, attr, "eglGetConfigAttrib") LOAD(eagle, choose, "eglChooseConfig")
                LOAD(eagle, create, "eglCreateWindowSurface") LOAD(eagle, destroy, "eglDestroySurface")
                    LOAD(eagle, swap, "eglSwapBuffers")
#define X(n) LOAD(xlib, n, #n)
                        X(XOpenDisplay) X(XDefaultScreen) X(XDefaultVisual) X(XDefaultDepth)
                            X(XVisualIDFromVisual) X(XGetGeometry) X(XCreateGC) X(XFreeGC)
                                X(XCreateImage) X(XPutImage) X(XFree) X(XFlush) x11 = XOpenDisplay(NULL);
    if (!x11) {
        fprintf(stderr, "X08 EGL no private X display\n");
        return;
    }
    screen = XDefaultScreen(x11);
    depth = XDefaultDepth(x11, screen);
    visual = XDefaultVisual(x11, screen);
    visual_id = XVisualIDFromVisual(visual);
    if (depth != 24 || !visual_id)
        return;
    int fd = open("/dev/dri/renderD128", O_RDWR | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        perror("X08 EGL render node");
        return;
    }
    // Load the vendor's optional modules and initialize its transfer context
    // while EGL is being initialized. Later swaps may only use existing resources.
    for (const char **p = (const char *[]){"libGLESv1_CM_PVR_MESA.so", "libGLESv2_PVR_MESA.so",
                                           "libglslcompiler.so", "libusc.so", NULL};
         *p; p++) {
        if (!dlopen(*p, RTLD_NOW | RTLD_LOCAL))
            fprintf(stderr, "X08 preload %s\n", dlerror());
    }
    device = gbm_create_device(fd);
    if (device) {
        P (*alloc)(P, U, U, U, U) = dlsym(backend, "gbm_bo_create");
        void (*release)(P) = dlsym(backend, "gbm_bo_destroy");
        if (!alloc || !release)
            return;
        P bo = alloc(device, 64, 64, 0x34325258, 4);
        if (bo) {
            U pitch = 0;
            P map = NULL;
            P buf = gbm_bo_map(bo, 0, 0, 64, 64, 1, &pitch, &map);

            if (buf && buf != MAP_FAILED)
                gbm_bo_unmap(bo, map);
            release(bo);
        }
    }
    if (!device) {
        close(fd);
        fprintf(stderr, "X08 EGL GBM initialization failed\n");
    }
}
static P platform(U type, P d, const void *a) {
    (void)type;
    (void)d;
    (void)a;
    pthread_once(&init, prepare);
    P out = device ? getDisplay(GBM, device, NULL) : NULL;
    return out;
}
static P display(P d) { return platform(0, d, NULL); }
static U config(P d, P c, int k, int *v) {
    if (k == VISUAL_ID) {
        *v = (int)visual_id;
        return 1;
    }
    if (k == VISUAL_TYPE) {
        *v = 4;
        return 1;
    }
    if (!attr(d, c, k, v))
        return 0;
    if (k == SURFACE_TYPE && (*v & 4))
        *v |= 1;
    return 1;
}
static U configs(P d, const int *a, P *list, int count, int *n) {
    int b[129], j = 0;
    if (a)
        for (; a[j] != END; j += 2) {
            if (j >= 128)
                return 0;
            b[j] = a[j];
            b[j + 1] = a[j + 1];
            if (a[j] == SURFACE_TYPE && a[j + 1] >= 0 && (a[j + 1] & 1))
                b[j + 1] = (a[j + 1] & ~1) | 4;
        }
    b[j] = END;
    return choose(d, b, list, count, n);
}
static P make(P d, P c, Window win, U width, U height) {
    Window root;
    int x, y, fmt;
    U border, dep;
    if (!device || !attr(d, c, VISUAL_ID, &fmt))
        return NULL;
    if (win && (!XGetGeometry(x11, win, &root, &x, &y, &width, &height, &border, &dep) || dep != 24))
        return NULL;
    if (!width || !height || width > 4096 || height > 4096)
        return NULL;
    pthread_mutex_lock(&lock);
    P out = NULL;
    for (U i = 0; i < sizeof surfaces / sizeof *surfaces; i++)
        if (!surfaces[i].egl) {
            P gbm = gbm_surface_create(device, width, height, fmt, 4);
            if (!gbm)
                break;
            out = create(d, c, gbm, NULL);
            if (out)
                surfaces[i] = (struct surface){out, gbm,   win ? XCreateGC(x11, win, 0, NULL) : NULL,
                                               win, width, height};
            else
                gbm_surface_destroy(gbm);
            break;
        }
    pthread_mutex_unlock(&lock);
    if (!out)
        fprintf(stderr, "X08 EGL surface failed %ux%u format=%x\n", width, height, fmt);
    return out;
}
static P window(P d, P c, Window w, const int *a) {
    (void)a;
    return w ? make(d, c, w, 0, 0) : NULL;
}
static P pbuffer(P d, P c, const int *a) {
    U w = 1, h = 1;
    if (a)
        for (int i = 0; a[i] != END; i += 2) {
            if (a[i] == WIDTH)
                w = a[i + 1];
            if (a[i] == HEIGHT)
                h = a[i + 1];
        }
    return make(d, c, 0, w, h);
}
static U drop(P d, P s) {
    pthread_mutex_lock(&lock);
    U ok = destroy(d, s);
    if (ok)
        for (U i = 0; i < sizeof surfaces / sizeof *surfaces; i++)
            if (surfaces[i].egl == s) {
                struct surface *p = &surfaces[i];
                if (p->gc)
                    XFreeGC(x11, p->gc);
                gbm_surface_destroy(p->gbm);
                *p = (struct surface){0};
                break;
            }
    pthread_mutex_unlock(&lock);
    return ok;
}
enum { W = 1280, H = 736 };
static int framefd = -1;
// Cacheable system memory makes the CPU side of a 1280x736 transfer
// substantially faster than mapping a PowerVR rendering allocation.
static P mapped, frameimage, owner;
static U fbo, tex;
static int sync_frame(uint64_t flags) {
    int rc;
    do
        rc = ioctl(framefd, _IOW('b', 0, uint64_t), &flags);
    while (rc < 0 && (errno == EINTR || errno == EAGAIN));
    return rc;
}
static void init_frame(P d) {
    if (framefd >= 0)
        return;
    int heap = open("/dev/dma_heap/system", O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (heap < 0) {
        perror("X08 heap");
        return;
    }
    struct request {
        uint64_t len;
        U fd, flags;
        uint64_t heap_flags;
    } req = {W * H * 4, 0, O_RDWR | O_CLOEXEC, 0};
    int rc = ioctl(heap, _IOWR('H', 0, struct request), &req);
    close(heap);
    if (rc) {
        perror("X08 alloc");
        return;
    }
    framefd = req.fd;
    mapped = mmap(NULL, W * H * 4, PROT_READ, MAP_SHARED, framefd, 0);
    int a[] = {WIDTH, W,      HEIGHT, H,      0x3271, 0x34325258, 0x3272, framefd, 0x3273,
               0,     0x3274, W * 4,  0x3443, 0,      0x3444,     0,      END};
    P (*import)(P, P, U, P, const int *) = proc("eglCreateImageKHR");
    if (!import || mapped == MAP_FAILED)
        return;
    frameimage = import(d, NULL, 0x3270, NULL, a);
}
static int blit(P d, struct surface *p) {
    if (!frameimage || mapped == MAP_FAILED || p->width != W || p->height != H || !p->gc)
        return 0;

#define GL(r, n, ...)                                                                                   \
    r (*n)(__VA_ARGS__) = proc(#n);                                                                     \
    if (!n)                                                                                             \
    return 0
    GL(void, glBindTexture, U, U);
    GL(void, glGenTextures, int, U *);
    GL(void, glBindFramebuffer, U, U);
    GL(void, glGenFramebuffers, int, U *);
    GL(void, glFramebufferTexture2D, U, U, U, U, int);
    GL(void, glEGLImageTargetTexture2DOES, U, P);
    GL(U, glCheckFramebufferStatus, U);
    GL(void, glGetIntegerv, U, int *);
    GL(void, glFinish, void);
    GL(void, glEnable, U);
    GL(void, glDisable, U);
    GL(unsigned char, glIsEnabled, U);
    GL(void, glBlitFramebuffer, int, int, int, int, int, int, int, int, U, U);
    enum { TEX = 0xde1, DRAW = 0x8ca9, READ = 0x8ca8, SCISSOR = 0xc11 };
    int draw, read;
    glGetIntegerv(0x8ca6, &draw);
    glGetIntegerv(0x8caa, &read);
    P (*current)(void) = dlsym(eagle, "eglGetCurrentContext");
    P (*draw_surface)(int) = dlsym(eagle, "eglGetCurrentSurface");
    if (!current || !draw_surface || draw_surface(0x3059) != p->egl)
        return 0;
    P active = current();
    if (!active || (owner && active != owner))
        return 0;
    if (!fbo) {
        int prev;
        glGetIntegerv(0x8069, &prev);
        glGenTextures(1, &tex);
        glBindTexture(TEX, tex);
        glEGLImageTargetTexture2DOES(TEX, frameimage);
        glBindTexture(TEX, prev);
        glGenFramebuffers(1, &fbo);
        glBindFramebuffer(DRAW, fbo);
        glFramebufferTexture2D(DRAW, 0x8ce0, TEX, tex, 0);
        if (!fbo || !tex || glCheckFramebufferStatus(DRAW) != 0x8cd5) {
            glBindFramebuffer(DRAW, draw);
            frameimage = NULL;
            return 0;
        }
        owner = active;
    } else
        glBindFramebuffer(DRAW, fbo);
    glBindFramebuffer(READ, 0);
    int scissor = glIsEnabled(SCISSOR);
    if (scissor)
        glDisable(SCISSOR);
    glBlitFramebuffer(0, 0, W, H, 0, H, W, 0, 0x4000, 0x2600);
    if (scissor)
        glEnable(SCISSOR);
    glBindFramebuffer(DRAW, draw);
    glBindFramebuffer(READ, read);
    glFinish();

    if (sync_frame(1)) {
        perror("X08 sync");
        return 0;
    }
    P im = XCreateImage(x11, visual, depth, 2, 0, mapped, W, H, 32, W * 4);
    if (im) {
        XPutImage(x11, p->win, p->gc, im, 0, 0, 0, 0, W, H);
        XFree(im);
        XFlush(x11);
    }
    if (sync_frame(5)) {
        frameimage = NULL;
        return 0;
    }
    static int noted;
    if (im && !noted) {
        fprintf(stderr, "X08 EGL DMA present\n");
        noted = 1;
    }
    return im != NULL;
}

static U present(P d, P s) {
    pthread_mutex_lock(&lock);
    int fast = 0;
    for (U i = 0; i < sizeof surfaces / sizeof *surfaces; i++)
        if (surfaces[i].egl == s && surfaces[i].win)
            fast = blit(d, &surfaces[i]);
    pthread_mutex_unlock(&lock);
    if (!swap(d, s)) {
        fprintf(stderr, "X08 swap fail\n");
        return 0;
    }
    U ok = 0;
    pthread_mutex_lock(&lock);
    for (U i = 0; i < sizeof surfaces / sizeof *surfaces; i++)
        if (surfaces[i].egl == s) {
            struct surface *p = &surfaces[i];
            P bo = gbm_surface_lock_front_buffer(p->gbm);
            if (!bo)
                break;
            if (fast || !p->win)
                ok = 1;
            else if (p->gc) {
                U pitch = 0;
                P map = NULL;

                char *pixels = gbm_bo_map(bo, 0, 0, p->width, p->height, 1, &pitch, &map);

                if (pixels && pixels != MAP_FAILED) {
                    P im = pitch >= p->width * 4 ? XCreateImage(x11, visual, depth, 2, 0, pixels,
                                                                p->width, p->height, 32, pitch)
                                                 : NULL;
                    if (im) {
                        XPutImage(x11, p->win, p->gc, im, 0, 0, 0, 0, p->width, p->height);
                        XFree(im);
                        XFlush(x11);
                        ok = 1;
                    }
                    gbm_bo_unmap(bo, map);
                }
            }
            gbm_surface_release_buffer(p->gbm, bo);
            break;
        }
    pthread_mutex_unlock(&lock);
    return ok;
}
static U damage(P d, P s, const int *r, int n) {
    (void)r;
    (void)n;
    return present(d, s);
}
static P ctx(P d, P c, P shared, const int *a) {
    P (*fn)(P, P, P, const int *) = dlsym(eagle, "eglCreateContext");
    if (!fn)
        return NULL;
    P out = fn(d, c, shared, a);
    if (out) {
        pthread_mutex_lock(&lock);
        init_frame(d);
        pthread_mutex_unlock(&lock);
    }
    return out;
}
static U destroy_ctx(P d, P ctx) {
    U (*fn)(P, P) = dlsym(eagle, "eglDestroyContext");
    if (!fn)
        return 0;
    U ok = fn(d, ctx);
    pthread_mutex_lock(&lock);
    if (ok && ctx == owner) {
        owner = NULL;
        fbo = tex = 0;
    }
    pthread_mutex_unlock(&lock);
    return ok;
}
// Eagle 1.11 rejects GL_BGRA8_EXT for immutable texture storage. Use the
// normalized 8-bit backing while retaining the caller's external transfer
// format. The Chrome probe checks both composited DOM and WebGL colors.
static void storage(U target, int levels, U fmt, int width, int height) {
    void (*real)(U, int, U, int, int) = proc("glTexStorage2D");
    real(target, levels, target == 0x0de1 && fmt == 0x93a1 ? 0x8058 : fmt, width, height);
}
// Eagle's BGRA upload to RGBA8 immutable storage can leave stale tiles.
// Convert the CPU pixels to the exact storage format before submission.
static void upload(U t, int level, int x, int y, int w, int h, U fmt, U type, const void *data) {
    void (*send)(U, int, int, int, int, int, U, U, const void *) = proc("glTexSubImage2D");
    if (t == 0x0de1 && fmt == 0x80e1 && type == 0x1401 && data && w > 0 && h > 0 && w <= 8192 &&
        h <= 8192) {
        void (*get)(U, int *) = proc("glGetIntegerv");
        void (*set)(U, int) = proc("glPixelStorei");
        enum { PBO = 0x88ef, ROW = 0xcf2, SKIP = 0xcf4, LINES = 0xcf3, ALIGN = 0xcf5 };
        int pbo = 0, row = 0, skip = 0, lines = 0, align = 0;
        get(PBO, &pbo);
        get(ROW, &row);
        get(SKIP, &skip);
        get(LINES, &lines);
        get(ALIGN, &align);
        if (!pbo && row >= 0 && skip >= 0 && lines >= 0 &&
            (align == 1 || align == 2 || align == 4 || align == 8)) {
            size_t stride = (((size_t)(row ? row : w) * 4 + align - 1) / align) * align;
            const unsigned char *source =
                (const unsigned char *)data + stride * lines + (size_t)skip * 4;
            // Bound transient memory even for long scrolling surfaces.
            int rows = (1024 * 1024) / (4 * w);
            if (rows > h)
                rows = h;
            U *buf = malloc((size_t)w * 4 * rows);
            if (buf) {
                if (lines)
                    set(LINES, 0);
                if (skip)
                    set(SKIP, 0);
                if (row)
                    set(ROW, 0);
                if (align == 8)
                    set(ALIGN, 4);
                for (int start = 0; start < h; start += rows) {
                    int count = h - start < rows ? h - start : rows;
                    for (int j = 0; j < count; j++) {
                        for (int i = 0; i < w; i++) {
                            U pixel;
                            memcpy(&pixel, source + stride * (start + j) + i * 4, 4);
                            buf[j * w + i] = (pixel & 0xff00ff00) | ((pixel << 16) & 0xff0000) |
                                             ((pixel >> 16) & 255);
                        }
                    }
                    send(t, level, x, y + start, w, count, 0x1908, type, buf);
                }
                if (row)
                    set(ROW, row);
                if (align == 8)
                    set(ALIGN, align);
                if (lines)
                    set(LINES, lines);
                if (skip)
                    set(SKIP, skip);
                free(buf);
                return;
            }
        }
    }
    send(t, level, x, y, w, h, fmt, type, data);
}
P eglGetProcAddress(const char *name) {
    pthread_once(&init, prepare);
    if (!eagle || !name)
        return NULL;
#define FN(n, p)                                                                                        \
    if (!strcmp(name, #n))                                                                              \
    return (P)p
    if (!strcmp(name, "glTexStorage2D"))
        return proc(name) ? (P)storage : NULL;
    if (!strcmp(name, "glTexSubImage2D"))
        return proc(name) ? (P)upload : NULL;
    FN(eglDestroyContext, destroy_ctx);
    FN(eglCreateContext, ctx);
    FN(eglGetDisplay, display);
    FN(eglGetPlatformDisplay, platform);
    FN(eglGetPlatformDisplayEXT, platform);
    FN(eglGetConfigAttrib, config);
    FN(eglChooseConfig, configs);
    FN(eglCreateWindowSurface, window);
    FN(eglCreatePbufferSurface, pbuffer);
    FN(eglDestroySurface, drop);
    FN(eglSwapBuffers, present);
    FN(eglSwapBuffersWithDamageEXT, damage);
    FN(eglSwapBuffersWithDamageKHR, damage);
    P p = dlsym(eagle, name);
    return p ? p : proc(name);
}
