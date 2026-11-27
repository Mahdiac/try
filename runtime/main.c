/* Harnais de test : charge le PS-X EXE (fourni par l'utilisateur) en RAM puis lance le code recompile. */
#include "runtime.h"

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: %s SCES_015.64\n", argv[0]); return 1; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("exe"); return 1; }
    uint8_t hdr[0x800];
    if (fread(hdr, 1, sizeof hdr, f) != sizeof hdr || memcmp(hdr, "PS-X EXE", 8)) { fprintf(stderr, "pas un PS-X EXE\n"); return 1; }
    uint32_t load, size;
    memcpy(&load, hdr + 0x18, 4);
    memcpy(&size, hdr + 0x1C, 4);
    if (fread(ram + (load & 0x1FFFFF), 1, size, f) != size) { fprintf(stderr, "exe tronque\n"); return 1; }
    fclose(f);
    static CPU cpu;
    cpu.r[28] = exe_gp;
    cpu.r[29] = cpu.r[30] = 0x801FFF00u;
    cpu.cop0[12] = 0x10000000u;
    fprintf(stderr, "[boot] entree 0x%08x, %u fonctions recompilees\n", exe_entry, func_count);
    dispatch(&cpu, exe_entry);
    fprintf(stderr, "[boot] retour du point d'entree\n");
    return 0;
}
