/* Device policy for WebKitGTK in Twilight's isolated bwrap root.
 * Keep WebKit's arguments, seccomp, namespaces and descriptors intact.
 * Only a GPU client needs the PowerVR fence and system heap devices beside renderD128.
 * A network process, data store or D-Bus helper gets no extra mounts. */
#include <string.h>
#include <unistd.h>
static int graphics(const char *path) {
    const char *web = "/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1/WebKitWebProcess";
    const char *gpu = "/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1/WebKitGPUProcess";
    return !strcmp(path, web) || !strcmp(path, gpu);
}
int main(int argc, char **argv) {
    char *launcher = "/usr/lib/x08/bwrap";
    if (argc < 1 || argc > 256)
        return 125;
    char *out[266];
    int pos = 0;
    int target = argc > 3 && !strcmp(argv[1], "--args") &&
                 (graphics(argv[3]) || (!strcmp(argv[3], "--") && argc > 4 && graphics(argv[4])));
    out[pos++] = launcher;
    for (int i = 1; i < argc; i++) {
        if (target && i == 3) {
            out[pos++] = "--dev-bind";
            out[pos++] = "/dev/pvr_sync";
            out[pos++] = "/dev/pvr_sync";
            out[pos++] = "--dev-bind";
            out[pos++] = "/dev/dma_heap/system";
            out[pos++] = "/dev/dma_heap/system";
        }
        out[pos++] = argv[i];
    }
    out[pos] = 0;
    execv(launcher, out);
    return 126;
}
