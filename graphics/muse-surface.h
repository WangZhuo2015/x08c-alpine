// Device-local Muse page rotation. FD 0 is an unnamed SOCK_SEQPACKET pair.
// The client never passes a device or arbitrary descriptors to the renderer.
#include <sys/socket.h>
#include <poll.h>

static void muse_surface(P egl,P d,P gl) {
    FN(egl,P,eglGetProcAddress,const char *)
    P (*create)(P,P,U,P,const int*)=eglGetProcAddress("eglCreateImageKHR");
    U (*release)(P,P)=eglGetProcAddress("eglDestroyImageKHR");
    void (*target)(U,P)=eglGetProcAddress("glEGLImageTargetTexture2DOES");
    REQUIRE(create && release && target);
    FN(gl,const Byte*,glGetString,U)
    const char *name=(const char*)glGetString(0x1f01);
    REQUIRE(name && strstr(name,"PowerVR") && strstr(name,"GE8300"));
    FN(gl,void,glGenTextures,int,U*)
    FN(gl,void,glBindTexture,U,U)
    FN(gl,void,glTexParameteri,U,U,int)
    FN(gl,void,glGenFramebuffers,int,U*)
    FN(gl,void,glBindFramebuffer,U,U)
    FN(gl,void,glFramebufferTexture2D,U,U,U,U,int)
    FN(gl,U,glCheckFramebufferStatus,U)
    FN(gl,void,glFinish,void)
    FN(gl,U,glGetError,void)
    FN(gl,void,glDisable,U)
    FN(gl,U,glCreateProgram,void)
    FN(gl,U,glCreateShader,U)
    FN(gl,void,glShaderSource,U,int,const char *const*,const int*)
    FN(gl,void,glCompileShader,U)
    FN(gl,void,glGetShaderiv,U,U,int*)
    FN(gl,void,glAttachShader,U,U)
    FN(gl,void,glDeleteShader,U)
    FN(gl,void,glBindAttribLocation,U,U,const char*)
    FN(gl,void,glLinkProgram,U)
    FN(gl,void,glGetProgramiv,U,U,int*)
    FN(gl,void,glUseProgram,U)
    FN(gl,int,glGetUniformLocation,U,const char*)
    FN(gl,void,glUniform1f,int,float)
    FN(gl,void,glEnableVertexAttribArray,U)
    FN(gl,void,glVertexAttribPointer,U,int,U,Byte,int,const void*)
    FN(gl,void,glViewport,int,int,int,int)
    FN(gl,void,glDrawArrays,U,int,int)
    int heap=open("/dev/dma_heap/system",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    REQUIRE(heap>=0);
    U tex[2],fbo;
    int fds[2];
    P images[2];
    glGenTextures(2,tex);
    for(int i=0;i<2;i++){
        int w=i?800:1280,h=i?1280:800;
        struct heap_request req={.len=800*1280*4,.fd_flags=O_RDWR|O_CLOEXEC};
        REQUIRE(!ioctl(heap,_IOWR('H',0,struct heap_request),&req));
        fds[i]=req.fd;
        int attrs[]={0x3057,w,0x3056,h,0x3271,0x34324241,0x3272,fds[i],
                     0x3273,0,0x3274,w*4,0x3443,0,0x3444,0,EGL_END};
        images[i]=create(d,NULL,0x3270,NULL,attrs);
        REQUIRE(images[i]);
        glBindTexture(TEX,tex[i]);
        glTexParameteri(TEX,0x2801,0x2600);
        glTexParameteri(TEX,0x2800,0x2600);
        glTexParameteri(TEX,0x2802,0x812f);
        glTexParameteri(TEX,0x2803,0x812f);
        target(TEX,images[i]);
        REQUIRE(!glGetError());
    }
    close(heap);
    glGenFramebuffers(1,&fbo);
    glBindFramebuffer(FBO,fbo);
    glFramebufferTexture2D(FBO,0x8ce0,TEX,tex[1],0);
    REQUIRE(glCheckFramebufferStatus(FBO)==0x8cd5);
    glBindTexture(TEX,tex[0]);
    glDisable(0x0bd0);
    glViewport(0,0,800,1280);
    const char *srcs[]={
        "attribute vec2 p; varying highp vec2 uv;"
        "void main(){gl_Position=vec4(p,0.,1.);uv=vec2(-p.y,p.x)*.5+.5;}",
        "precision highp float; varying highp vec2 uv; uniform sampler2D page;"
        "uniform float opaque; void main(){vec4 v=texture2D(page,uv);"
        "gl_FragColor=vec4(v.rgb,max(v.a,opaque));}"
    };
    U program=glCreateProgram();
    int ok=0;
    for(int i=0;i<2;i++){
        U shader=glCreateShader(i?0x8b30:0x8b31);
        glShaderSource(shader,1,&srcs[i],NULL);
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
    int opacity=glGetUniformLocation(program,"opaque");
    REQUIRE(opacity>=0);
    const float vertices[]={-1,-1,1,-1,-1,1,1,1};
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0,2,0x1406,0,0,vertices);
    REQUIRE(!glGetError());
    union {struct cmsghdr align; Byte data[CMSG_SPACE(sizeof fds)];} control={0};
    struct iovec io={.iov_base="GE8300",.iov_len=6};
    struct msghdr msg={.msg_iov=&io,.msg_iovlen=1,
                       .msg_control=control.data,.msg_controllen=sizeof control.data};
    struct cmsghdr *c=CMSG_FIRSTHDR(&msg);
    c->cmsg_level=SOL_SOCKET;c->cmsg_type=SCM_RIGHTS;c->cmsg_len=CMSG_LEN(sizeof fds);
    memcpy(CMSG_DATA(c),fds,sizeof fds);
    REQUIRE(sendmsg(0,&msg,MSG_NOSIGNAL)==6);
    alarm(0);
    for(;;) {
        struct pollfd pfd={0,POLLIN,0};
        if(poll(&pfd,1,300000)<=0)break;
        char op;
        if(recv(0,&op,1,MSG_TRUNC)!=1 || (op!='R' && op!='A'))break;
        glUniform1f(opacity,op=='R'?1.f:0.f);
        glDrawArrays(5,0,4);
        glFinish();
        REQUIRE(!glGetError());
        if(send(0,"K",1,MSG_NOSIGNAL)!=1)break;
    }
    for(int i=0;i<2;i++){
        release(d,images[i]);
        close(fds[i]);
    }
}
