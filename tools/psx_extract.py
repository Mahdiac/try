#!/usr/bin/env python3
"""Liste et extrait les fichiers d'une image PS1 .bin brute (2352 octets/secteur, Mode 2)."""
import os
import struct
import sys

RAW = 2352


class Disc:
    def __init__(self, path):
        self.f = open(path, "rb")
        self.f.seek(0, 2)
        self.nsec = self.f.tell() // RAW

    def sector(self, lba):
        """Retourne les donnees utiles d'un secteur (Form 1: 2048, Form 2: 2324)."""
        self.f.seek(lba * RAW)
        raw = self.f.read(RAW)
        submode = raw[18]
        if submode & 0x20:  # Form 2
            return raw[24:24 + 2324]
        return raw[24:24 + 2048]

    def read(self, lba, size):
        out = bytearray()
        n = 0
        while len(out) < size:
            out += self.sector(lba + n)
            n += 1
        return bytes(out[:size])


def parse_dir(disc, lba, size, prefix=""):
    data = disc.read(lba, size)
    pos = 0
    entries = []
    while pos < len(data):
        rl = data[pos]
        if rl == 0:  # padding de fin de secteur
            pos = (pos // 2048 + 1) * 2048
            continue
        rec = data[pos:pos + rl]
        ext_lba = struct.unpack_from("<I", rec, 2)[0]
        ext_size = struct.unpack_from("<I", rec, 10)[0]
        flags = rec[25]
        nlen = rec[32]
        name = rec[33:33 + nlen].decode("ascii", "replace")
        pos += rl
        if name in ("\x00", "\x01"):
            continue
        is_dir = bool(flags & 2)
        full = prefix + name.split(";")[0]
        if is_dir:
            entries.append((full + "/", ext_lba, ext_size, True))
            entries += parse_dir(disc, ext_lba, ext_size, full + "/")
        else:
            entries.append((full, ext_lba, ext_size, False))
    return entries


def main():
    if len(sys.argv) < 2:
        print("usage: psx_extract.py image.bin [dossier_sortie]")
        sys.exit(1)
    disc = Disc(sys.argv[1])
    pvd = disc.read(16, 2048)
    assert pvd[1:6] == b"CD001", "PVD introuvable (image non ISO9660 ?)"
    print("Volume :", pvd[40:72].decode().strip(), "| secteurs :", disc.nsec)
    root = pvd[156:190]
    root_lba = struct.unpack_from("<I", root, 2)[0]
    root_size = struct.unpack_from("<I", root, 10)[0]
    entries = parse_dir(disc, root_lba, root_size)

    for name, lba, size, is_dir in entries:
        print(f"{'DIR ' if is_dir else '    '}{name:<40} LBA {lba:>7}  {size:>10} o")

    if len(sys.argv) > 2:
        out = sys.argv[2]
        for name, lba, size, is_dir in entries:
            if is_dir:
                continue
            dest = os.path.join(out, name)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as fo:
                fo.write(disc.read(lba, size))
        print("Extraction terminee ->", out)


if __name__ == "__main__":
    main()
