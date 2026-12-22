#!/bin/sh
# Cross-compile GRIDLOCK '02 for 64-bit Windows (Zig/MinGW).
set -e
zig c++ -target x86_64-windows-gnu -std=c++17 -O2 \
  -o gridlock.exe gridlock_win.cpp win_gl.cpp \
  -lopengl32 -lgdi32 -luser32 -lwinmm -lshell32 -lole32
echo "Built gridlock.exe"
