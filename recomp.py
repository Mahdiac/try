#!/usr/bin/env python3
"""ps1recomp : recompilation statique MIPS R3000 (PS-X EXE) -> C.

usage: python3 recomp.py SCES_015.64 build/gen [--per-file 150]
Ne contient AUCUNE donnee du jeu : on lui fournit son propre executable extrait de son propre disque.
"""
import os, struct, sys, bisect


def sx16(v):
    return v - 0x10000 if v & 0x8000 else v


class Image:
    def __init__(self, blob):
        assert blob[:8] == b"PS-X EXE", "pas un PS-X EXE"
        self.pc, self.gp, self.base, self.size = struct.unpack_from("<IIII", blob, 0x10)
        self.sp = struct.unpack_from("<I", blob, 0x30)[0]
        self.data = blob[0x800:0x800 + self.size]
        self.end = self.base + self.size

    def in_text(self, a):
        return self.base <= a < self.end and a % 4 == 0

    def word(self, a):
        return struct.unpack_from("<I", self.data, a - self.base)[0]


class Ins:
    __slots__ = ("a", "w", "op", "rs", "rt", "rd", "sa", "fn", "imm", "si")

    def __init__(s, a, w):
        s.a, s.w = a, w
        s.op = w >> 26
        s.rs = (w >> 21) & 31
        s.rt = (w >> 16) & 31
        s.rd = (w >> 11) & 31
        s.sa = (w >> 6) & 31
        s.fn = w & 63
        s.imm = w & 0xFFFF
        s.si = sx16(s.imm)

    @property
    def btarget(s):
        return (s.a + 4 + s.si * 4) & 0xFFFFFFFF

    @property
    def jtarget(s):
        return ((s.a + 4) & 0xF0000000) | ((s.w & 0x3FFFFFF) << 2)


def kind(i):
    op = i.op
    if op == 0:
        return {8: "jr", 9: "jalr"}.get(i.fn, "plain")
    if op == 1:
        if i.rt in (0, 1):
            return "branch"
        if i.rt in (0x10, 0x11):
            return "bal"
        return "plain"
    if op == 2:
        return "j"
    if op == 3:
        return "jal"
    if op in (4, 5, 6, 7):
        return "branch"
    return "plain"


def cond(i):
    rs, rt = f"R({i.rs})", f"R({i.rt})"
    if i.op == 4:
        return f"{rs} == {rt}"
    if i.op == 5:
        return f"{rs} != {rt}"
    if i.op == 6:
        return f"(int32_t){rs} <= 0"
    if i.op == 7:
        return f"(int32_t){rs} > 0"
    return f"(int32_t){rs} < 0" if i.rt in (0, 0x10) else f"(int32_t){rs} >= 0"


ALU3 = {
    0x20: "{s} + {t}", 0x21: "{s} + {t}", 0x22: "{s} - {t}", 0x23: "{s} - {t}",
    0x24: "{s} & {t}", 0x25: "{s} | {t}", 0x26: "{s} ^ {t}", 0x27: "~({s} | {t})",
    0x2A: "(uint32_t)((int32_t){s} < (int32_t){t})", 0x2B: "(uint32_t)({s} < {t})",
}
LOADS = {0x20: "(uint32_t)(int32_t)(int8_t)mem_rb(c, {ad})", 0x21: "(uint32_t)(int32_t)(int16_t)mem_rh(c, {ad})",
         0x23: "mem_rw(c, {ad})", 0x24: "mem_rb(c, {ad})", 0x25: "mem_rh(c, {ad})",
         0x22: "lwl_op(c, R({rt}), {ad})", 0x26: "lwr_op(c, R({rt}), {ad})"}
STORES = {0x28: "mem_wb(c, {ad}, R({rt}));", 0x29: "mem_wh(c, {ad}, R({rt}));", 0x2B: "mem_ww(c, {ad}, R({rt}));",
          0x2A: "swl_op(c, {ad}, R({rt}));", 0x2E: "swr_op(c, {ad}, R({rt}));"}


def stmt(i):
    """Instruction 'plain' -> une ligne de C (ou None pour un nop)."""
    op, w = i.op, i.w

    def setr(n, e):
        return None if n == 0 else f"R({n}) = {e};"

    s, t = f"R({i.rs})", f"R({i.rt})"
    ad = f"({s} + (uint32_t)({i.si}))"
    if op == 0:
        fn = i.fn
        if fn == 0:
            return setr(i.rd, f"{t} << {i.sa}")
        if fn == 2:
            return setr(i.rd, f"{t} >> {i.sa}")
        if fn == 3:
            return setr(i.rd, f"(uint32_t)((int32_t){t} >> {i.sa})")
        if fn == 4:
            return setr(i.rd, f"{t} << ({s} & 31)")
        if fn == 6:
            return setr(i.rd, f"{t} >> ({s} & 31)")
        if fn == 7:
            return setr(i.rd, f"(uint32_t)((int32_t){t} >> ({s} & 31))")
        if fn == 0xC:
            return f"syscall_hle(c, 0x{(w >> 6) & 0xFFFFF:x});"
        if fn == 0xD:
            return f"break_hle(c, 0x{(w >> 6) & 0xFFFFF:x});"
        if fn == 0x10:
            return setr(i.rd, "c->hi")
        if fn == 0x12:
            return setr(i.rd, "c->lo")
        if fn == 0x11:
            return f"c->hi = {s};"
        if fn == 0x13:
            return f"c->lo = {s};"
        if fn == 0x18:
            return f"{{ int64_t p = (int64_t)(int32_t){s} * (int32_t){t}; c->lo = (uint32_t)p; c->hi = (uint32_t)(p >> 32); }}"
        if fn == 0x19:
            return f"{{ uint64_t p = (uint64_t){s} * {t}; c->lo = (uint32_t)p; c->hi = (uint32_t)(p >> 32); }}"
        if fn == 0x1A:
            return f"div_op(c, {s}, {t});"
        if fn == 0x1B:
            return f"divu_op(c, {s}, {t});"
        if fn in ALU3:
            return setr(i.rd, ALU3[fn].format(s=s, t=t))
    elif op in (8, 9):
        return setr(i.rt, f"{s} + (uint32_t)({i.si})")
    elif op == 0xA:
        return setr(i.rt, f"(uint32_t)((int32_t){s} < {i.si})")
    elif op == 0xB:
        return setr(i.rt, f"(uint32_t)({s} < (uint32_t)({i.si}))")
    elif op == 0xC:
        return setr(i.rt, f"{s} & 0x{i.imm:x}u")
    elif op == 0xD:
        return setr(i.rt, f"{s} | 0x{i.imm:x}u")
    elif op == 0xE:
        return setr(i.rt, f"{s} ^ 0x{i.imm:x}u")
    elif op == 0xF:
        return setr(i.rt, f"0x{i.imm << 16:08x}u")
    elif op in LOADS:
        e = LOADS[op].format(ad=ad, rt=i.rt)
        return setr(i.rt, e) or f"(void)({e});"
    elif op in STORES:
        return STORES[op].format(ad=ad, rt=i.rt)
    elif op == 0x10:
        if i.rs == 0:
            return setr(i.rt, f"c->cop0[{i.rd}]")
        if i.rs == 4:
            return f"cop0_write(c, {i.rd}, {t});"
        if i.rs == 0x10 and i.fn == 0x10:
            return "cop0_rfe(c);"
    elif op == 0x12:
        if (w >> 25) & 1:
            return f"gte_cmd(c, 0x{w:08x}u);"
        if i.rs == 0:
            return setr(i.rt, f"gte_get_d(c, {i.rd})")
        if i.rs == 2:
            return setr(i.rt, f"gte_get_c(c, {i.rd})")
        if i.rs == 4:
            return f"gte_set_d(c, {i.rd}, {t});"
        if i.rs == 6:
            return f"gte_set_c(c, {i.rd}, {t});"
    elif op == 0x32:
        return f"gte_set_d(c, {i.rt}, mem_rw(c, {ad}));"
    elif op == 0x3A:
        return f"mem_ww(c, {ad}, gte_get_d(c, {i.rt}));"
    return f"unimpl(c, 0x{w:08x}u, 0x{i.a:08x}u);"


def find_jumptable(img, a, jr):
    """Heuristique gcc/psyq : sltiu N ; ... lui hi ; addu ; lw rX, lo(..) ; jr rX."""
    lw = lui = bound = None
    for k in range(1, 17):
        p = a - 4 * k
        if not img.in_text(p):
            break
        x = Ins(p, img.word(p))
        if lw is None:
            if x.op == 0x23 and x.rt == jr.rs:
                lw = x
            continue
        if lui is None and x.op == 0xF:
            lui = x
        if x.op == 0xB and bound is None:
            bound = x.imm
        if lui is not None and bound is not None:
            break
    if lw is None or lui is None:
        return None
    lo = lw.si
    for k in range(1, 17):  # addiu rX, rX, lo juste apres le lui (cas courant de gcc)
        p = lui.a + 4 * k
        if p >= a:
            break
        x = Ins(p, img.word(p))
        if x.op in (8, 9) and x.rt == lui.rt and x.rs == lui.rt:
            lo += x.si
            break
    tab = ((lui.imm << 16) + lo) & 0xFFFFFFFF
    n = bound if bound and bound <= 512 else 512
    out = []
    for k in range(n):
        p = tab + 4 * k
        if not img.in_text(p):
            break
        t = img.word(p)
        if not img.in_text(t):
            break
        out.append(t)
    if bound and len(out) != bound:
        return None
    return out if len(out) >= 2 else None


def analyze(img, start, funcs):
    reach, labels, slots, jt, calls = {}, {start}, set(), {}, set()
    work = [start]
    while work:
        a = work.pop()
        while True:
            if a in reach or not img.in_text(a):
                break
            i = Ins(a, img.word(a))
            reach[a] = i
            k = kind(i)
            if k == "plain":
                a += 4
                continue
            slots.add(a + 4)
            if k == "branch":
                labels.add(i.btarget)
                work.append(i.btarget)
                a += 8
            elif k == "bal":
                calls.add(i.btarget)
                a += 8
            elif k == "jal":
                calls.add(i.jtarget)
                a += 8
            elif k == "jalr":
                a += 8
            elif k == "j":
                t = i.jtarget
                if t == start or t not in funcs:
                    labels.add(t)
                    work.append(t)
                else:
                    calls.add(t)
                break
            else:  # jr
                if i.rs != 31:
                    tab = find_jumptable(img, a, i)
                    if tab:
                        jt[a] = tab
                        for t in tab:
                            labels.add(t)
                            work.append(t)
                break
    return reach, labels, slots, jt, calls


def slot_stmt(img, a):
    if not img.in_text(a):
        return None
    i = Ins(a, img.word(a))
    return stmt(i) if kind(i) == "plain" else f"unimpl(c, 0x{i.w:08x}u, 0x{a:08x}u);"


def emit(img, start, funcs, res):
    reach, labels, slots, jt, _ = res
    labels = set(labels)
    for a, i in reach.items():  # le slot est aussi une cible : il faut un label sur l'instruction qui suit
        if kind(i) in ("branch", "bal", "jal", "jalr") and (a + 4) in labels:
            labels.add(a + 8)
    out = [f"void f_{start:08x}(CPU *c) {{"]
    O = out.append

    def target_call(t):
        return f"f_{t:08x}(c);" if t in funcs else f"dispatch(c, 0x{t:08x}u);"

    for a in sorted(reach):
        if a in slots and a not in labels and a - 4 in reach and kind(reach[a - 4]) != "plain":
            continue
        i = reach[a]
        if a in labels:
            O(f"L_{a:08x}:;")
        k = kind(i)
        sl = slot_stmt(img, a + 4) if k != "plain" else None
        sl = sl or ""
        fall = f" goto L_{a + 8:08x};" if (a + 4) in labels and k in ("branch", "bal", "jal", "jalr") else ""
        if k == "plain":
            s = stmt(i)
            if s:
                O("  " + s)
        elif k == "branch":
            if img.in_text(i.btarget):
                O(f"  {{ int tk = {cond(i)}; {sl} if (tk) goto L_{i.btarget:08x}; }}{fall}")
            else:
                O(f"  unimpl(c, 0x{i.w:08x}u, 0x{a:08x}u);")
        elif k == "bal":
            call = target_call(i.btarget)
            O(f"  {{ int tk = {cond(i)}; R(31) = 0x{a + 8:08x}u; {sl} if (tk) {call} }}{fall}")
        elif k == "jal":
            O(f"  {{ R(31) = 0x{a + 8:08x}u; {sl} {target_call(i.jtarget)} }}{fall}")
        elif k == "jalr":
            setra = f"R({i.rd}) = 0x{a + 8:08x}u;" if i.rd else ""
            O(f"  {{ uint32_t t = R({i.rs}); {setra} {sl} dispatch(c, t); }}{fall}")
        elif k == "j":
            t = i.jtarget
            if t == start or t not in funcs:
                O(f"  {{ {sl} goto L_{t:08x}; }}")
            else:
                O(f"  {{ {sl} f_{t:08x}(c); return; }}")
        else:  # jr
            if i.rs == 31:
                O(f"  {{ {sl} return; }}")
            elif a in jt:
                cases = " ".join(f"case 0x{t:08x}u: goto L_{t:08x};" for t in sorted(set(jt[a])))
                O(f"  {{ uint32_t t = R({i.rs}); {sl} switch (t) {{ {cases} default: dispatch(c, t); return; }} }}")
            else:
                O(f"  {{ uint32_t t = R({i.rs}); {sl} dispatch(c, t); return; }}")
    O("}")
    return "\n".join(out)


def looks_like_func(img, v):
    """v est-il un debut de fonction plausible ? prologue 'addiu sp,sp,-N' proche, ou juste apres un 'jr ra' + slot."""
    if not img.in_text(v):
        return False
    for q in range(3):
        if img.in_text(v + 4 * q):
            w = img.word(v + 4 * q)
            if (w >> 16) == 0x27BD and (w & 0x8000):
                return True
    return img.in_text(v - 8) and img.word(v - 8) == 0x03E00008


def pointer_seeds(img):
    seeds = set()
    for off in range(0, img.size - 3, 4):
        v = struct.unpack_from("<I", img.data, off)[0]
        if v != img.base + off and looks_like_func(img, v):
            seeds.add(v)
    return seeds


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    exe, outdir = sys.argv[1], sys.argv[2]
    per_file = int(sys.argv[sys.argv.index("--per-file") + 1]) if "--per-file" in sys.argv else 150
    img = Image(open(exe, "rb").read())
    funcs = {img.pc} | pointer_seeds(img)
    if "--entries" in sys.argv:  # adresses supplementaires (une par ligne, hex), ex. issues des logs du runtime
        for line in open(sys.argv[sys.argv.index("--entries") + 1]):
            line = line.split("#")[0].strip()
            if line:
                funcs.add(int(line, 16))
    print(f"entry={img.pc:#x} base={img.base:#x} size={img.size:#x} seeds={len(funcs)}")
    done = {}
    while True:
        new = [f for f in funcs if f not in done]
        if not new:
            break
        for f in new:
            done[f] = analyze(img, f, funcs)
            funcs |= {c for c in done[f][4] if img.in_text(c)}
    results = {f: analyze(img, f, funcs) for f in sorted(funcs)}
    while True:  # pointeurs de fonction construits par lui+addiu/ori dans le code atteint
        extra = set()
        for r in results.values():
            for a, i in r[0].items():
                if i.op != 0xF:
                    continue
                for k in (1, 2, 3):
                    p = a + 4 * k
                    if not img.in_text(p):
                        break
                    x = Ins(p, img.word(p))
                    if x.op in (9, 0xD) and x.rs == i.rt:
                        v = ((i.imm << 16) + (x.si if x.op == 9 else x.imm)) & 0xFFFFFFFF
                        if v not in funcs and looks_like_func(img, v):
                            extra.add(v)
                        break
        if not extra:
            break
        funcs |= extra
        while True:
            new = [f for f in funcs if f not in done]
            if not new:
                break
            for f in new:
                done[f] = analyze(img, f, funcs)
                funcs |= {c for c in done[f][4] if img.in_text(c)}
        results = {f: analyze(img, f, funcs) for f in sorted(funcs)}
    os.makedirs(outdir, exist_ok=True)
    order = sorted(results)
    ninst = len({a for r in results.values() for a in r[0]})
    jts = sum(len(r[3]) for r in results.values())
    unresolved = sum(1 for r in results.values() for a, i in r[0].items()
                     if kind(i) == "jr" and i.rs != 31 and a not in r[3])
    unimp = 0
    chunks = [order[k:k + per_file] for k in range(0, len(order), per_file)]
    for n, ch in enumerate(chunks):
        body = [emit(img, f, funcs, results[f]) for f in ch]
        text = '#include "runtime.h"\n#include "gen.h"\n\n' + "\n\n".join(body) + "\n"
        unimp += text.count("unimpl(c,")
        open(os.path.join(outdir, f"gen_{n:03d}.c"), "w").write(text)
    with open(os.path.join(outdir, "gen.h"), "w") as h:
        h.write('#pragma once\n#include "runtime.h"\n')
        for f in order:
            h.write(f"void f_{f:08x}(CPU *c);\n")
    with open(os.path.join(outdir, "gen_table.c"), "w") as t:
        t.write('#include "runtime.h"\n#include "gen.h"\n\nconst FuncEntry func_table[] = {\n')
        for f in order:
            t.write(f"  {{0x{f:08x}u, f_{f:08x}}},\n")
        t.write("};\n")
        t.write(f"const uint32_t func_count = {len(order)};\n")
        t.write(f"const uint32_t exe_entry = 0x{img.pc:08x}u, exe_gp = 0x{img.gp:08x}u;\n")
    print(f"fonctions={len(order)} instructions_couvertes={ninst}/{img.size // 4} "
          f"({100 * ninst / (img.size // 4):.1f}%) jump_tables={jts} jr_non_resolus={unresolved} "
          f"opcodes_inconnus={unimp} fichiers={len(chunks)}")


if __name__ == "__main__":
    main()
