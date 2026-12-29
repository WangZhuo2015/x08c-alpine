#define main gles_entry
#include "avatar-gles.c"
#undef main
#undef NDEBUG
#include <assert.h>

int main(void) {
    char path[]="/tmp/rgx-metadata-XXXXXX";
    int fd=mkstemp(path);
    assert(fd>=0);
    const off_t size=122880;
    assert(ftruncate(fd,size)==0);
    assert(!firmware_ready(path));
    uint32_t info[]={1,32,8,24,0x0036001e,0x00160028};
    for(int i=0;i<=6;i++){
        if(i<6)info[i]++;
        assert(pwrite(fd,info,sizeof info,size-4096)==sizeof info);
        assert(firmware_ready(path)==(i==6));
        if(i<6)info[i]--;
    }
    info[2]=0;
    assert(pwrite(fd,info,sizeof info,size-4096)==sizeof info);
    assert(!firmware_ready(path));
    assert(!ftruncate(fd,size-1));
    assert(!firmware_ready(path));
    assert(!close(fd)&&!unlink(path));
    assert(!firmware_ready(path));
    puts("PASS synthetic firmware metadata only, validated layout, BVNC, length and missing file");
    return 0;
}
