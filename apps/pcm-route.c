// X08C DL1 + mono LINEOUT. Never write external amp switches or capture controls.
#include "pcm-controls.h"

enum operation { STATUS, ENABLE, CHECK, MUTE };

static int fail(const char *name) { perror(name); return 1; }

// Write only known values and verify each write by reading the control back.
static int control(int fd, const char *name, int type, unsigned target, enum operation op)
{
    struct snd_ctl_elem_info info;
    if (pcm_info(fd, name, type, &info)) return fail(name);
    int is_mux = type == SNDRV_CTL_ELEM_TYPE_ENUMERATED;
    if (is_mux) {
        if (info.value.enumerated.items != 2 ||
            strcmp(info.value.enumerated.name, "OPEN")) return 2;
        info.value.enumerated.item = 1;
        if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, &info) < 0 ||
            strcmp(info.value.enumerated.name, "VOICE_AMP")) return 2;
    } else if (type == SNDRV_CTL_ELEM_TYPE_INTEGER &&
               (info.value.integer.min != 0 || info.value.integer.max != 15)) {
        return 2;
    }
    struct snd_ctl_elem_value v = {.id = info.id};
    for (int pass = 0; ; ++pass) {
        if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_READ, &v) < 0) return fail(name);
        long current = is_mux ? (long)v.value.enumerated.item[0] : v.value.integer.value[0];
        if (op == STATUS || current == target || op == CHECK || pass) {
            printf("%s = %ld\n", name, current);
            return (op == STATUS || current == target) ? 0 : 3;
        }
        if (!(info.access & SNDRV_CTL_ELEM_ACCESS_WRITE)) return 2;
        if (is_mux) v.value.enumerated.item[0] = target;
        else v.value.integer.value[0] = target;
        if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_WRITE, &v) < 0) return fail(name);
    }
}

static int route(int fd, enum operation op)
{
    static const char *const digital[] = {
        "O03 I05 Switch", "O04 I06 Switch", "INT ADDA O03_O04 Switch"
    };
    int active = pcm_pa_active(fd);
    if (active < 0) {
        if (errno != ENOENT || op == CHECK || op == MUTE) return fail("X08C PA Active");
        puts("legacy kernel, digital path only");
    } else {
        printf("X08C PA Active = %d\n", active);
        if (op == MUTE)
            return control(fd, "LINEOUT Mux", SNDRV_CTL_ELEM_TYPE_ENUMERATED, 0, MUTE);
        if (op == ENABLE && active) return 3;
        // MT8167 voice gain index 0 is the lowest setting (-18 dB).
        int rc = control(fd, "Voice Amp Playback Volume", SNDRV_CTL_ELEM_TYPE_INTEGER, 0, op);
        if (rc) return rc;
    }
    for (unsigned i = 0; i < sizeof(digital) / sizeof(*digital); ++i) {
        int rc = control(fd, digital[i], SNDRV_CTL_ELEM_TYPE_BOOLEAN, 1, op);
        if (rc) return rc;
    }
    if (active < 0) return 0;
    return control(fd, "LINEOUT Mux", SNDRV_CTL_ELEM_TYPE_ENUMERATED, 1, op);
}

int main(int argc, char **argv)
{
    enum operation op = STATUS;
    if (argc == 2 && !strcmp(argv[1], "enable")) op = ENABLE;
    else if (argc == 2 && !strcmp(argv[1], "--check")) op = CHECK;
    else if (argc == 2 && !strcmp(argv[1], "mute")) op = MUTE;
    else if (argc != 1) {
        fputs("usage: pcm-route [enable|--check|mute]\n", stderr);
        return 2;
    }
    int fd = pcm_open_card(op == ENABLE || op == MUTE);
    if (fd < 0) return fail("X08C sound card");
    int rc = route(fd, op);
    close(fd);
    return rc;
}
