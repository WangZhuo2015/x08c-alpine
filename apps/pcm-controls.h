// Small raw ALSA helpers shared by the X08C route and silent diagnostics.
#ifndef X08C_PCM_CONTROLS_H
#define X08C_PCM_CONTROLS_H
#include <errno.h>
#include <stdio.h>
#include <fcntl.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sound/asound.h>
#include <unistd.h>

static int pcm_open_card(int writable)
{
    int fd = open("/dev/snd/controlC0", (writable ? O_RDWR : O_RDONLY) | O_CLOEXEC);
    struct snd_ctl_card_info card = {0};
    if (fd < 0) return -1;
    if (ioctl(fd, SNDRV_CTL_IOCTL_CARD_INFO, &card) == 0 &&
        !strcmp((const char *)card.id, "mt8167ses7243"))
        return fd;
    close(fd);
    errno = ENODEV;
    return -1;
}

static int pcm_info(int fd, const char *name, int type, struct snd_ctl_elem_info *info)
{
    memset(info, 0, sizeof(*info));
    info->id.iface = SNDRV_CTL_ELEM_IFACE_MIXER;
    snprintf((char *)info->id.name, sizeof(info->id.name), "%s", name);
    if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, info) < 0) return -1;
    if (info->type != type || info->count != 1 || !(info->access & SNDRV_CTL_ELEM_ACCESS_READ)) {
        errno = EPROTO;
        return -1;
    }
    return 0;
}

// This volatile, read-only control exists only in the X08C DAPM profile.
static inline int pcm_pa_active(int fd)
{
    struct snd_ctl_elem_info info;
    if (pcm_info(fd, "X08C PA Active", SNDRV_CTL_ELEM_TYPE_BOOLEAN, &info)) return -1;
    if ((info.access & SNDRV_CTL_ELEM_ACCESS_WRITE) || !(info.access & SNDRV_CTL_ELEM_ACCESS_VOLATILE)) {
        errno = EPROTO;
        return -1;
    }
    struct snd_ctl_elem_value v = {.id = info.id};
    if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_READ, &v) < 0) return -1;
    if (v.value.integer.value[0] == 0 || v.value.integer.value[0] == 1)
        return (int)v.value.integer.value[0];
    errno = EPROTO;
    return -1;
}
#endif
