/* X08C GDK3 bridge. X11 owns the visual IDs. GLES contexts, surfaces
 * and swaps live on the board EGL/GBM implementation. For this private
 * fixed-size display only. No desktop GL or pixmap texture support. */
typedef unsigned long XID;
typedef void *P;
typedef unsigned int Bool;
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define L(msg, ...)                                                                                \
    do {                                                                                           \
        if (getenv("TWILIGHT_TRACE"))                                                              \
            fprintf(stderr, "Twilight GLX " msg "\n", ##__VA_ARGS__);                              \
    } while (0)
static P client, egl, display, config, x11;
static P (*getproc)(const char *);
static P lookup(const char *name) {
    P fn = dlsym(egl, name);
    return fn ? fn : getproc(name);
}
static pthread_once_t init_flag = PTHREAD_ONCE_INIT, gdk_flag = PTHREAD_ONCE_INIT;
static __thread XID current;
static __thread P active, xdpy;
P glXGetCurrentDisplay(void) { return xdpy; }
static void init(void) {
    client = dlopen("/usr/lib/aarch64-linux-gnu/libGLX.so.0", RTLD_NOW | 8 /* RTLD_DEEPBIND */);
    if (!client)
        L("client %s", (char *)dlerror());
}
static P query(const char *name) {
    pthread_once(&init_flag, init);
    return client ? dlsym(client, name) : 0;
}
static void gdk_init(void) {
    x11 = dlopen("libX11.so.6", RTLD_NOW);
    egl = dlopen("/usr/lib/x08/eagle.so", RTLD_NOW | 8 /* RTLD_DEEPBIND */);
    if (!egl || !x11)
        return;
    getproc = dlsym(egl, "eglGetProcAddress");
    P (*platform)(unsigned, P, const int *) = dlsym(egl, "eglGetPlatformDisplay");
    Bool (*initialize)(P, int *, int *) = dlsym(egl, "eglInitialize");
    Bool (*choose)(P, const int *, P *, int, int *) = dlsym(egl, "eglChooseConfig");
    if (!getproc || !platform || !initialize || !choose)
        return;
    // No DRM master, DRI2 or scanout ownership. The GTK window uses X11,
    // its GL context uses EGL_MESA_platform_surfaceless on renderD128.
    display = platform(0x31dd, 0, 0);
    if (!display || !initialize(display, 0, 0))
        return;
    const int props[] = {0x3033, 1, 0x3040, 4, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3038};
    int count = 0;
    if (!choose(display, props, &config, 1, &count) || count < 1) {
        config = 0;
        return;
    }
    L("EGL pbuffer ready");
}
static int prepare(void) {
    pthread_once(&gdk_flag, gdk_init);
    return config != 0;
}
#define RELAY(ret, name, params, args, fallback)                                                   \
    ret name params {                                                                              \
        ret(*fn) params = query(#name);                                                            \
        return fn ? fn args : fallback;                                                            \
    }
RELAY(int, glXQueryVersion, (P d, int *a, int *b), (d, a, b), 0)
RELAY(int, glXQueryExtension, (P d, int *a, int *b), (d, a, b), 0)
RELAY(P, glXGetFBConfigs, (P d, int screen, int *n), (d, screen, n), 0)
RELAY(P, glXChooseFBConfig, (P d, int screen, const int *attrs, int *count),
      (d, screen, attrs, count), 0)
RELAY(P, glXGetVisualFromFBConfig, (P d, P cfg), (d, cfg), 0)
RELAY(int, glXGetFBConfigAttrib, (P d, P c, int k, int *v), (d, c, k, v), 2)
RELAY(int, glXGetConfig, (P d, P v, int a, int *ret), (d, v, a, ret), 2)
const char *glXQueryExtensionsString(P d, int screen) {
    return prepare() ? "GLX_ARB_create_context GLX_ARB_create_context_profile "
                       "GLX_EXT_create_context_es2_profile GLX_ARB_get_proc_address"
                     : "";
}
const char *glXQueryServerString(P d, int screen, int key) {
    if (key == 3)
        return glXQueryExtensionsString(d, screen);
    const char *(*fn)(P, int, int) = query("glXQueryServerString");
    return fn ? fn(d, screen, key) : 0;
}
const char *glXGetClientString(P d, int key) {
    if (key == 3)
        return glXQueryExtensionsString(d, 0);
    const char *(*fn)(P, int) = query("glXGetClientString");
    return fn ? fn(d, key) : 0;
}
P glXCreateContextAttribsARB(P d, P cfg, P share, int direct, const int *attr) {
    int version = 2, es = 0;
    if (attr)
        for (int i = 0; i < 128 && attr[i]; i += 2) {
            if (attr[i] == 0x2091)
                version = attr[i + 1];
            if (attr[i] == 0x9126)
                es = attr[i + 1] & 4;
        }
    L("create ES=%d version=%d", es, version);
    if (!prepare() || !es || (version != 2 && version != 3))
        return 0;
    Bool (*bind)(unsigned) = lookup("eglBindAPI");
    P (*create)(P, P, P, const int *) = lookup("eglCreateContext");
    if (!bind || !create || !bind(0x30a0))
        return 0;
    return create(display, config, share, (int[]){0x3098, version, 0x3038});
}
P glXCreateNewContext(P d, P c, int rt, P s, int direct) {
    L("rejected legacy context");
    return 0;
}
int glXIsDirect(P d, P c) { return c != 0; }
P glXGetCurrentContext(void) { return active; }
XID glXGetCurrentDrawable(void) { return current; }
struct surface {
    P dpy, buf;
    XID window;
    unsigned width, height, depth;
};
static P buffer(XID v) { return v ? ((struct surface *)v)->buf : 0; }
XID glXCreateWindow(P d, P cfg, XID win, const int *a) {
    if (!prepare())
        return 0;
    int (*geometry)(P, XID, XID *, int *, int *, unsigned *, unsigned *, unsigned *, unsigned *) =
        dlsym(x11, "XGetGeometry");
    unsigned w, h, b, depth;
    XID root;
    int x, y;
    if (!geometry || !geometry(d, win, &root, &x, &y, &w, &h, &b, &depth) || !w || !h || w > 1280 ||
        h > 800)
        return 0;
    P (*create)(P, P, const int *) = lookup("eglCreatePbufferSurface");
    if (!create)
        return 0;
    struct surface *s = calloc(1, sizeof *s);
    if (!s)
        return 0;
    s->buf = create(display, config, (int[]){0x3057, (int)w, 0x3056, (int)h, 0x3038});
    if (!s->buf) {
        free(s);
        return 0;
    }
    s->width = w;
    s->height = h;
    s->depth = depth;
    s->window = win;
    s->dpy = d;
    L("pbuffer %ux%u", w, h);
    return (XID)s;
}
void glXDestroyWindow(P d, XID id) {
    if (!id)
        return;
    ((Bool (*)(P, P))lookup("eglDestroySurface"))(display, buffer(id));
    free((P)id);
}
void glXDestroyContext(P d, P ctx) {
    if (ctx)
        ((Bool (*)(P, P))lookup("eglDestroyContext"))(display, ctx);
}
int glXMakeContextCurrent(P d, XID draw, XID read, P ctx) {
    if (!prepare())
        return 0;
    Bool (*fn)(P, P, P, P) = lookup("eglMakeCurrent");
    if (!fn || !fn(display, buffer(draw), buffer(read), ctx))
        return 0;
    current = draw;
    active = ctx;
    xdpy = ctx ? d : 0;
    if (ctx) {
        const char *(*glGetString)(unsigned) = lookup("glGetString");
        if (glGetString)
            L("current %s", glGetString(0x1f01));
    }
    return 1;
}
int glXMakeCurrent(P d, XID win, P ctx) { return glXMakeContextCurrent(d, win, win, ctx); }
// WebKit presents its own SHM surfaces. This handles a GTK GL window
// swapping its pbuffer, without handing a GLX drawable to the PVR driver.
void glXSwapBuffers(P d, XID id) {
    if (!id || current != id)
        return;
    struct surface *s = (P)id;
    if (s->dpy != d || (s->depth != 24 && s->depth != 32))
        return;
    unsigned w = s->width, h = s->height;
    unsigned *buf = calloc(w * h, 4);
    if (!buf)
        return;
    void (*read)(int, int, int, int, unsigned, unsigned, P) = lookup("glReadPixels");
    if (!read) {
        free(buf);
        return;
    }
    read(0, 0, w, h, 0x1908, 0x1401, buf);
    for (unsigned t = 0; t < (h + 1) / 2; t++)
        for (unsigned x = 0; x < w; x++) {
            unsigned i = t * w + x, j = (h - 1 - t) * w + x, u = buf[i], v = buf[j];
            buf[j] = (u & 0xff00ff00) | ((u & 255) << 16) | ((u >> 16) & 255);
            buf[i] = (v & 0xff00ff00) | ((v & 255) << 16) | ((v >> 16) & 255);
        }
    int screen = ((int (*)(P))dlsym(x11, "XDefaultScreen"))(d);
    P visual = ((P (*)(P, int))dlsym(x11, "XDefaultVisual"))(d, screen);
    P image = ((P (*)(P, P, unsigned, int, int, P, unsigned, unsigned, int, int))dlsym(
        x11, "XCreateImage"))(d, visual, s->depth, 2, 0, buf, w, h, 32, w * 4);
    if (image) {
        P gc = ((P (*)(P, XID, XID, P))dlsym(x11, "XCreateGC"))(d, s->window, 0, 0);
        if (gc) {
            ((int (*)(P, XID, P, P, int, int, int, int, unsigned, unsigned))dlsym(
                x11, "XPutImage"))(d, s->window, gc, image, 0, 0, 0, 0, w, h);
            ((int (*)(P, P))dlsym(x11, "XFreeGC"))(d, gc);
        }
        ((int (*)(P))dlsym(x11, "XFree"))(image);
    }
    free(buf);
}
void glXWaitX(void) {
    if (prepare())
        ((Bool (*)(int))lookup("eglWaitNative"))(0x305b);
}
P glXGetProcAddress(const char *n) {
#define MAP(x)                                                                                     \
    if (!strcmp(n, #x))                                                                            \
        return (P)x;
    MAP(glXGetCurrentDisplay)
    MAP(glXGetCurrentContext) MAP(glXCreateContextAttribsARB) MAP(glXMakeContextCurrent)
        MAP(glXGetCurrentDrawable) MAP(glXGetFBConfigs) MAP(glXChooseFBConfig)
            MAP(glXQueryExtension) MAP(glXQueryVersion) MAP(glXGetVisualFromFBConfig)
                MAP(glXGetFBConfigAttrib) MAP(glXGetConfig) MAP(glXQueryExtensionsString)
                    MAP(glXIsDirect) MAP(glXCreateWindow) MAP(glXDestroyWindow)
                        MAP(glXDestroyContext) MAP(glXMakeCurrent) MAP(glXSwapBuffers) MAP(glXWaitX)
                            MAP(glXCreateNewContext) if (!strncmp(n, "glX", 3)) return 0;
    return prepare() ? lookup(n) : 0;
}
P glXGetProcAddressARB(const char *n) { return glXGetProcAddress(n); }
