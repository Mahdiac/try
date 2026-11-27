# ps1recomp

Recompilation statique d'un exécutable PlayStation 1 (MIPS R3000) vers du C natif — projet d'apprentissage,
testé sur *Ape Escape* (PAL, SCES-01564).

**Ce dépôt ne contient aucune donnée du jeu.** Il faut fournir ta propre copie, dumpée depuis ton propre disque.
Ne versionne ni le disque, ni l'exécutable extrait, ni le C généré (c'est du code dérivé du jeu).

## Utilisation

```sh
# 1. extraire les fichiers du disque (image .bin brute, 2352 octets/secteur)
python3 tools/psx_extract.py jeu.bin extract/

# 2. recompiler + compiler + lier
./build.sh extract/SCES_015.64

# 3. lancer le harnais de test
./build/ps1native extract/SCES_015.64
```

Si le runtime signale `[dispatch] adresse non recompilee : 0x...`, ajoute l'adresse dans un fichier
(une par ligne, en hexadécimal) puis : `ENTRIES=entries.txt ./build.sh extract/SCES_015.64`.

## État (Ape Escape, exécutable principal)

- 1549 fonctions détectées, ~65 % du segment couvert (le reste est surtout des données), 65 jump tables résolues.
- Le code recompilé démarre, passe l'init des libs Psy-Q (appels BIOS, `syscall` Enter/ExitCriticalSection,
  OpenEvent/EnableEvent, enregistrement des interruptions) puis **boucle en attendant une interruption**
  (VSync / événement), car il n'y a pas encore d'émulation des interruptions ni du hardware.

## Reste à faire

1. Interruptions + timers + événements BIOS (OpenEvent/WaitEvent/TestEvent…) — bloque le boot actuellement.
2. GPU (rasterizer ou backend OpenGL/Vulkan), GTE (RTPS, NCLIP, MVMVA…), SPU, CD-ROM, manettes, memory cards.
3. Chargement des données depuis le disque (`KKIIDDZZ.HED/.DAT`), overlays des minijeux (`MINIx.EXE` à `0x80100000`).
4. Load delay slots (ignorés pour l'instant), `jr` non résolus (≈44, dont les stubs BIOS), code atteint seulement via
   des pointeurs construits à l'exécution.

## Structure

- `recomp.py` — analyse (flood-fill par fonction, jump tables, graines de pointeurs) + génération du C.
- `runtime/` — `runtime.h/.c` (mémoire, dispatch, HLE BIOS minimal, GTE à écrire), `main.c` (harnais de test).
- `tools/psx_extract.py` — lecture ISO9660 d'une image brute Mode 2.
- `build.sh` — pipeline complet.
