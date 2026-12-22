@echo off
rem Build GRIDLOCK '02 on Windows with MinGW-w64 g++ on PATH.
g++ -std=c++17 -O2 -o gridlock.exe gridlock_win.cpp win_gl.cpp -lopengl32 -lgdi32 -luser32 -lwinmm -lshell32 -lole32
if %ERRORLEVEL% EQU 0 echo Built gridlock.exe
