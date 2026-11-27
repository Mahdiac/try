#!/bin/sh
# usage: ./build.sh SCES_015.64   -> build/ps1native
set -e
EXE="$1"; [ -n "$EXE" ] || { echo "usage: $0 SCES_015.64"; exit 1; }
python3 recomp.py "$EXE" build/gen ${ENTRIES:+--entries "$ENTRIES"}
cp runtime/runtime.h runtime/runtime.c runtime/main.c build/gen/
cd build/gen
for f in *.c; do gcc -O1 -w -c "$f" -o "${f%.c}.o" || exit 1; done
gcc -o ../ps1native *.o
echo "OK -> build/ps1native"
