#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct CPU {
    uint32_t r[32];
    uint32_t hi, lo;
    uint32_t cop0[32];
    uint32_t gte_d[32], gte_c[32];
} CPU;

typedef void (*GenFn)(CPU *);
typedef struct { uint32_t addr; GenFn fn; } FuncEntry;

#define R(n) (c->r[n])

extern uint8_t ram[0x200000];
extern const FuncEntry func_table[];
extern const uint32_t func_count, exe_entry, exe_gp;

/* memoire : chemin rapide RAM (2 Mo, miroir x4), le reste passe par mem_*_slow */
uint32_t mem_slow_r(CPU *c, uint32_t addr, int size);
void mem_slow_w(CPU *c, uint32_t addr, uint32_t v, int size);

static inline uint32_t mem_rb(CPU *c, uint32_t a) { uint32_t p = a & 0x1FFFFFFF; return p < 0x800000 ? ram[p & 0x1FFFFF] : mem_slow_r(c, a, 1); }
static inline uint32_t mem_rh(CPU *c, uint32_t a) { uint32_t p = a & 0x1FFFFFFF; if (p < 0x800000) { uint16_t v; memcpy(&v, ram + (p & 0x1FFFFE), 2); return v; } return mem_slow_r(c, a, 2); }
static inline uint32_t mem_rw(CPU *c, uint32_t a) { uint32_t p = a & 0x1FFFFFFF; if (p < 0x800000) { uint32_t v; memcpy(&v, ram + (p & 0x1FFFFC), 4); return v; } return mem_slow_r(c, a, 4); }
static inline void mem_wb(CPU *c, uint32_t a, uint32_t v) { uint32_t p = a & 0x1FFFFFFF; if (p < 0x800000) ram[p & 0x1FFFFF] = (uint8_t)v; else mem_slow_w(c, a, v, 1); }
static inline void mem_wh(CPU *c, uint32_t a, uint32_t v) { uint32_t p = a & 0x1FFFFFFF; if (p < 0x800000) { uint16_t x = (uint16_t)v; memcpy(ram + (p & 0x1FFFFE), &x, 2); } else mem_slow_w(c, a, v, 2); }
static inline void mem_ww(CPU *c, uint32_t a, uint32_t v) { uint32_t p = a & 0x1FFFFFFF; if (p < 0x800000) memcpy(ram + (p & 0x1FFFFC), &v, 4); else mem_slow_w(c, a, v, 4); }

uint32_t lwl_op(CPU *c, uint32_t cur, uint32_t addr);
uint32_t lwr_op(CPU *c, uint32_t cur, uint32_t addr);
void swl_op(CPU *c, uint32_t addr, uint32_t v);
void swr_op(CPU *c, uint32_t addr, uint32_t v);
void div_op(CPU *c, uint32_t a, uint32_t b);
void divu_op(CPU *c, uint32_t a, uint32_t b);

void dispatch(CPU *c, uint32_t addr);
void syscall_hle(CPU *c, uint32_t code);
void break_hle(CPU *c, uint32_t code);
void unimpl(CPU *c, uint32_t word, uint32_t addr);
void cop0_write(CPU *c, int reg, uint32_t v);
void cop0_rfe(CPU *c);
void gte_cmd(CPU *c, uint32_t cmd);
uint32_t gte_get_d(CPU *c, int r);
uint32_t gte_get_c(CPU *c, int r);
void gte_set_d(CPU *c, int r, uint32_t v);
void gte_set_c(CPU *c, int r, uint32_t v);
