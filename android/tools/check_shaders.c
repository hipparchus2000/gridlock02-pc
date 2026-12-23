#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef struct __GLXcontextRec *GLXContext;
typedef unsigned int GLuint; typedef int GLint; typedef int GLsizei; typedef char GLchar;
extern XVisualInfo *glXChooseVisual(Display*,int,int*);
extern GLXContext glXCreateContext(Display*,XVisualInfo*,GLXContext,int);
extern int glXMakeCurrent(Display*,unsigned long,GLXContext);
extern const unsigned char *glGetString(unsigned int);
extern GLuint glCreateShader(unsigned int);
extern void glShaderSource(GLuint,GLsizei,const GLchar*const*,const GLint*);
extern void glCompileShader(GLuint);
extern void glGetShaderiv(GLuint,unsigned int,GLint*);
extern void glGetShaderInfoLog(GLuint,GLsizei,GLsizei*,GLchar*);
extern GLuint glCreateProgram(void);
extern void glAttachShader(GLuint,GLuint);
extern void glLinkProgram(GLuint);
extern void glGetProgramiv(GLuint,unsigned int,GLint*);
extern void glGetProgramInfoLog(GLuint,GLsizei,GLsizei*,GLchar*);
static char *readf(const char *path){FILE*f=fopen(path,"rb");if(!f)return 0;fseek(f,0,SEEK_END);long n=ftell(f);fseek(f,0,SEEK_SET);char*b=malloc(n+1);fread(b,1,n,f);b[n]=0;fclose(f);return b;}
static GLuint comp(unsigned kind,const char*src,const char*name,const char*stage){
  GLuint sh=glCreateShader(kind); glShaderSource(sh,1,&src,0); glCompileShader(sh);
  GLint ok=0; glGetShaderiv(sh,0x8B81,&ok);
  if(!ok){char log[8192];glGetShaderInfoLog(sh,sizeof log,0,log);printf("%s %s FAIL\n%s\n",name,stage,log);return 0;}
  return sh;
}
int main(){
  Display *dpy=XOpenDisplay(0); if(!dpy){puts("no display");return 1;}
  int attrs[]={4,8,8,12,24,0};
  XVisualInfo *vi=glXChooseVisual(dpy,DefaultScreen(dpy),attrs);
  if(!vi){puts("no visual");return 1;}
  GLXContext ctx=glXCreateContext(dpy,vi,0,1);
  Window w=XCreateSimpleWindow(dpy,RootWindow(dpy,vi->screen),0,0,64,64,0,0,0);
  if(!glXMakeCurrent(dpy,w,ctx)){puts("makecurrent fail");return 1;}
  printf("GL %s | %s\n",glGetString(0x1F02),glGetString(0x1F01));
  char *list=readf("/tmp/glcheck/shaders/list.txt");
  int bad=0,total=0;
  for(char *name=strtok(list,"\n");name;name=strtok(0,"\n")){
    total++;
    char path[256];
    snprintf(path,sizeof path,"/tmp/glcheck/shaders/%s.vs",name); char *vs=readf(path);
    snprintf(path,sizeof path,"/tmp/glcheck/shaders/%s.fs",name); char *fs=readf(path);
    GLuint a=comp(0x8B31,vs,name,"VS"); if(!a){bad++;continue;}
    GLuint b=comp(0x8B30,fs,name,"FS"); if(!b){bad++;continue;}
    GLuint p=glCreateProgram(); glAttachShader(p,a); glAttachShader(p,b); glLinkProgram(p);
    GLint ok=0; glGetProgramiv(p,0x8B82,&ok);
    if(!ok){char log[8192];glGetProgramInfoLog(p,sizeof log,0,log);printf("%s LINK FAIL\n%s\n",name,log);bad++;}
    else printf("%s ok\n",name);
  }
  printf("BAD %d of %d\n",bad,total);
  return bad!=0;
}
