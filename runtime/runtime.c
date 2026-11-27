#include "runtime.h"

uint8_t ram[0x200000];
static uint8_t scratch[0x400];
static unsigned long slow_count;
static uint32_t last_slow;
static int bios_logged;

#define SLOW_LIMIT 2000000UL

static void slow_tick(uint32_t addr) {
    last_slow = addr;
    if (++slow_count > SLOW_LIMIT) {
        fprintf(stderr, "[runtime] bloque : %lu acces hardware, dernier = 0x%08x\n", slow_count, addr);
        exit(3);
    }
}

uint32_t mem_slow_r(CPU *c, uint32_t addr, int size) {
    (void)c;
    uint32_t p = addr & 0x1FFFFFFF;
    if (p >= 0x1F800000 && p < 0x1F800400) {
        uint32_t v = 0;
        memcpy(&v, scratch + (p - 0x1F800000), size);
        return v;
    }
    slow_tick(addr);
    if (getenv("PS1_TRACE_IO")) fprintf(stderr, "[io] read%d 0x%08x\n", size * 8, addr);
    return 0; /* IO / BIOS ROM : pas encore emule */
}

void mem_slow_w(CPU *c, uint32_t addr, uint32_t v, int size) {
    (void)c;
    uint32_t p = addr & 0x1FFFFFFF;
    if (p >= 0x1F800000 && p < 0x1F800400) {
        memcpy(scratch + (p - 0x1F800000), &v, size);
        return;
    }
    slow_tick(addr);
    if (getenv("PS1_TRACE_IO")) fprintf(stderr, "[io] write%d 0x%08x = 0x%08x\n", size * 8, addr, v);
}

uint32_t lwl_op(CPU *c, uint32_t cur, uint32_t addr) {
    static const uint32_t m[4] = {0x00FFFFFF, 0x0000FFFF, 0x000000FF, 0};
    static const int s[4] = {24, 16, 8, 0};
    uint32_t w = mem_rw(c, addr & ~3u);
    return (cur & m[addr & 3]) | (w << s[addr & 3]);
}
uint32_t lwr_op(CPU *c, uint32_t cur, uint32_t addr) {
    static const uint32_t m[4] = {0, 0xFF000000, 0xFFFF0000, 0xFFFFFF00};
    static const int s[4] = {0, 8, 16, 24};
    uint32_t w = mem_rw(c, addr & ~3u);
    return (cur & m[addr & 3]) | (w >> s[addr & 3]);
}
void swl_op(CPU *c, uint32_t addr, uint32_t v) {
    static const uint32_t m[4] = {0xFFFFFF00, 0xFFFF0000, 0xFF000000, 0};
    static const int s[4] = {24, 16, 8, 0};
    uint32_t w = mem_rw(c, addr & ~3u);
    mem_ww(c, addr & ~3u, (w & m[addr & 3]) | (v >> s[addr & 3]));
}
void swr_op(CPU *c, uint32_t addr, uint32_t v) {
    static const uint32_t m[4] = {0, 0x000000FF, 0x0000FFFF, 0x00FFFFFF};
    static const int s[4] = {0, 8, 16, 24};
    uint32_t w = mem_rw(c, addr & ~3u);
    mem_ww(c, addr & ~3u, (w & m[addr & 3]) | (v << s[addr & 3]));
}

void div_op(CPU *c, uint32_t ua, uint32_t ub) {
    int32_t a = (int32_t)ua, b = (int32_t)ub;
    if (b == 0) { c->lo = a < 0 ? 1 : 0xFFFFFFFFu; c->hi = ua; }
    else if (a == INT32_MIN && b == -1) { c->lo = 0x80000000u; c->hi = 0; }
    else { c->lo = (uint32_t)(a / b); c->hi = (uint32_t)(a % b); }
}
void divu_op(CPU *c, uint32_t a, uint32_t b) {
    if (b == 0) { c->lo = 0xFFFFFFFFu; c->hi = a; }
    else { c->lo = a / b; c->hi = a % b; }
}

void cop0_write(CPU *c, int reg, uint32_t v) { c->cop0[reg] = v; }
void cop0_rfe(CPU *c) { c->cop0[12] = (c->cop0[12] & ~0xFu) | ((c->cop0[12] >> 2) & 0xFu); }

/* GTE : a ecrire (registres + commandes RTPS/NCLIP/...). Pour l'instant : registres bruts, commandes ignorees. */
void gte_cmd(CPU *c, uint32_t cmd) { (void)c; (void)cmd; }
uint32_t gte_get_d(CPU *c, int r) { return c->gte_d[r]; }
uint32_t gte_get_c(CPU *c, int r) { return c->gte_c[r]; }
void gte_set_d(CPU *c, int r, uint32_t v) { c->gte_d[r] = v; }
void gte_set_c(CPU *c, int r, uint32_t v) { c->gte_c[r] = v; }

void syscall_hle(CPU *c, uint32_t code) {
    (void)code;
    if (bios_logged++ < 50) fprintf(stderr, "[syscall] a0=%u\n", R(4));
}
void break_hle(CPU *c, uint32_t code) { (void)c; fprintf(stderr, "[break] 0x%x\n", code); exit(4); }

void unimpl(CPU *c, uint32_t word, uint32_t addr) {
    (void)c;
    fprintf(stderr, "[unimpl] instruction 0x%08x a 0x%08x\n", word, addr);
    exit(5);
}

static void bios_call(CPU *c, uint32_t vec) {
    uint32_t fn = R(9) & 0xFF;
    if (bios_logged++ < 200) fprintf(stderr, "[bios] %02X(0x%02x) a0=0x%x a1=0x%x\n", vec, fn, R(4), R(5));
    R(2) = 0; /* HLE du BIOS : a faire fonction par fonction */
}

void dispatch(CPU *c, uint32_t addr) {
    uint32_t p = addr & 0x1FFFFFFF;
    if (p == 0xA0 || p == 0xB0 || p == 0xC0) { bios_call(c, p); return; }
    uint32_t key = 0x80000000u | p;
    uint32_t lo = 0, hi = func_count;
    while (lo < hi) {
        uint32_t mid = (lo + hi) / 2;
        if (func_table[mid].addr < key) lo = mid + 1; else hi = mid;
    }
    if (lo < func_count && func_table[lo].addr == key) { func_table[lo].fn(c); return; }
    fprintf(stderr, "[dispatch] adresse non recompilee : 0x%08x (ra=0x%08x)\n", addr, R(31));
    exit(2);
}
