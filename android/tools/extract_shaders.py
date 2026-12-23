import re, json, pathlib
s=pathlib.Path.home().joinpath('workspace/gridlock-android/build/gridlock_android.cpp').read_text()
shaders={}
for m in re.finditer(r'static const char \*(\w+) = R"GLSL\((.*?)\)GLSL";', s, re.S):
    shaders[m.group(1)]=m.group(2)
print('shaders', sorted(shaders))
prefix="#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2D;\nprecision highp sampler2DArray;\nprecision highp sampler2DShadow;\nprecision highp usampler2D;\n"
progs=[]
fam=["P_BASE","P_GROUND","P_WALL","P_RICH","P_CUT","P_PANE"]
for f in fam:
    d=f"#define COLOUR\n#define {f}\n"+(shaders['LEAF_GLSL'] if f=="P_CUT" else "")
    progs.append((f,"VS_SCENE","FS_SCENE",d,False,True))
    if f!="P_PANE":
        progs.append((f+"-low","VS_SCENE","FS_SCENE",d+"#define LOW\n#define MIRROR\n",False,True))
progs += [
 ("depth","VS_SCENE",None,"",False,False),
 ("depthcut","VS_SCENE","FS_DEPTH","#define CUTDEPTH\n"+shaders['LEAF_GLSL'],False,False),
 ("sky","VS_FULL","FS_SKY","",False,True),
 ("particles","VS_PART","FS_PART","",True,True),
 ("rain","VS_RAIN","FS_RAIN","",True,True),
 ("linz","VS_FULL","FS_LINZ","",False,True),
 ("ssr","VS_FULL","FS_SSR","",False,True),
 ("ssrmix","VS_FULL","FS_SSRMIX","",False,True),
 ("air","VS_FULL","FS_AIR","",False,True),
 ("copy","VS_FULL","FS_COPY","",False,True),
 ("meter","VS_FULL","FS_METER","",False,True),
 ("ao","VS_FULL","FS_AO","",False,True),
 ("blur","VS_FULL","FS_BLUR","",False,True),
 ("down","VS_FULL","FS_DOWN","",False,True),
 ("up","VS_FULL","FS_UP","",False,True),
 ("post","VS_FULL","FS_POST","",False,True),
 ("ui","VS_UI","FS_UI","",False,False),
 ("ink","VS_INK","FS_INK","",False,False),
 ("plan","VS_PLAN","FS_PLAN","",False,False),
]
out=[]
for name,vs,fs,defs,vc,fc in progs:
    v=prefix+defs+(shaders['GLSL_COMMON'] if vc else "")+shaders[vs]
    f=prefix+defs+(shaders['GLSL_COMMON'] if fc else "")+(shaders[fs] if fs else "void main(){}")
    out.append({"name":name,"vs":v,"fs":f})
pathlib.Path('/tmp/glcheck/progs.json').write_text(json.dumps(out))
print('progs',len(out))
