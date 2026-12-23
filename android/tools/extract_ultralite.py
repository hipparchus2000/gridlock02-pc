#!/usr/bin/env python3
"""Extract the exact Android program set (LOW scene families) for Mesa check."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
s = (ROOT / "build" / "gridlock_android.cpp").read_text()
sh = {m.group(1): m.group(2) for m in re.finditer(r'static const char \*(\w+) = R"GLSL\((.*?)\)GLSL";', s, re.S)}
prefix = ("#version 300 es\nprecision highp float;\nprecision highp int;\n"
          "precision highp sampler2D;\nprecision highp sampler2DArray;\n"
          "precision highp sampler2DShadow;\nprecision highp usampler2D;\n")
progs = []
for f in ["P_BASE", "P_GROUND", "P_WALL", "P_RICH", "P_CUT", "P_PANE"]:
    d = sh["LEAF_GLSL"] if f == "P_CUT" else ""
    progs.append((f, "VS_" + f, "FS_" + f, d, False, True))
for f in ["P_BASE", "P_GROUND", "P_WALL", "P_RICH", "P_CUT", "P_PANE"]:
    d = sh["LEAF_GLSL"] if f == "P_CUT" else ""
    progs.append((f + "_FULL", "VS_" + f, "FS_FULL_" + f, d, False, "FULL"))
    progs.append((f + "_FULL_LOW", "VS_" + f, "FS_FULL_LOW_" + f, d, False, "FULL"))
progs += [("ssr_FULL", "VS_FULL", "FS_SSR_FULL", "", False, "FULL"),
          ("ao_FULL", "VS_FULL", "FS_AO_FULL", "", False, "FULL"),
          ("blur_FULL", "VS_FULL", "FS_BLUR_FULL", "", False, "FULL"),
          ("post_FULL", "VS_FULL", "FS_POST_FULL", "", False, "FULL"),
          ("sky_FULL", "VS_FULL", "FS_SKY", "", False, "FULL"),
          ("particles_FULL", "VS_PART", "FS_PART", "", "FULL", "FULL"),
          ("rain_FULL", "VS_RAIN", "FS_RAIN", "", "FULL", "FULL")]
progs += [("depth", "VS_DEPTH", None, "", False, False),
          ("depthcut", "VS_CUTDEPTH", "FS_DEPTH", sh["LEAF_GLSL"], False, False),
          ("sky", "VS_FULL", "FS_SKY", "", False, True),
          ("particles", "VS_PART", "FS_PART", "", True, True),
          ("rain", "VS_RAIN", "FS_RAIN", "", True, True),
          ("linz", "VS_FULL", "FS_LINZ", "", False, True),
          ("ssr", "VS_FULL", "FS_SSR", "", False, True),
          ("ssrmix", "VS_FULL", "FS_SSRMIX", "", False, True),
          ("air", "VS_FULL", "FS_AIR", "", False, True),
          ("copy", "VS_FULL", "FS_COPY", "", False, True),
          ("meter", "VS_FULL", "FS_METER", "", False, True),
          ("ao", "VS_FULL", "FS_AO", "", False, True),
          ("blur", "VS_FULL", "FS_BLUR", "", False, True),
          ("down", "VS_FULL", "FS_DOWN", "", False, True),
          ("up", "VS_FULL", "FS_UP", "", False, True),
          ("post", "VS_FULL", "FS_POST", "", False, True),
          ("ui", "VS_UI", "FS_UI", "", False, False),
          ("ink", "VS_INK", "FS_INK", "", False, False),
          ("plan", "VS_PLAN", "FS_PLAN", "", False, False)]
out = pathlib.Path("/tmp/glcheck/shaders")
out.mkdir(parents=True, exist_ok=True)
names = []
for name, vs, fs, defs, vc, fc in progs:
    v = prefix + defs + (sh["GLSL_COMMON_FULL"] if vc == "FULL" else sh["GLSL_COMMON"] if vc else "") + sh[vs]
    f = prefix + defs + (sh["GLSL_COMMON_FULL"] if fc == "FULL" else sh["GLSL_COMMON"] if fc else "") + (sh[fs] if fs else "void main(){}")
    (out / (name + ".vs")).write_text(v)
    (out / (name + ".fs")).write_text(f)
    names.append(name)
    print(name, "vs", len(v), "fs", len(f))
(out / "list.txt").write_text("\n".join(names) + "\n")
