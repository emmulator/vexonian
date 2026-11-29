/* mb88.c -- the MB8844 core of the 54xx noise chip (JACK mode).
 *
 * The C port of tools/sound54.py's MB88: every opcode, the timer and the IRQ line. mb88_run() is the fast
 * interpreter: the hot registers live in scalar locals for the whole run (the struct is read once at entry and
 * written once at exit), the cold ones stay in the struct and are touched only by their rare opcodes, and every
 * instruction that writes out[] appends {dt, o} to the caller's log. The combined 10-bit program address is one
 * local `pc`. mb88_step() is one instruction.
 *
 * Behaviour after MAME (BSD-3-Clause): mb88xx.cpp (Ernesto Corvi), namco54.cpp (Aaron Giles),
 * namco06.cpp, and Bosconian's discrete circuit in galaga_a.cpp (Derrick Renaud) with disc_flt.hxx /
 * disc_mth.hxx (K. Wilkins, Derrick Renaud). Our own code. */
#include "mb88.h"
#include <stddef.h>
#include <string.h>

/* st, zf, cf are copied as one 3-byte block; assert the layout that allows it. */
_Static_assert(offsetof(struct mb88, cf) == offsetof(struct mb88, st) + 2,
               "st, zf, cf must be contiguous");

/* read_r: only R0 (the command low nibble) is connected. */
static uint8_t rd(uint8_t cmd, int p)
{
    return p == 0 ? (uint8_t)(cmd & 15) : 0;
}

/* The timer runs only while pio & 0x80; returns 2 (the timer IRQ pending bit) when TH wraps. */
static uint8_t timer_burn(struct mb88 *c, unsigned n)
{
    uint8_t wrap = 0;

    c->TP = (uint8_t)(c->TP + n);
    while (c->TP >= 32) {
        c->TP = (uint8_t)(c->TP - 32);
        c->TL = (uint8_t)((c->TL + 1) & 15);
        if (c->TL == 0) {
            c->TH = (uint8_t)((c->TH + 1) & 15);
            if (c->TH == 0) {
                c->vf = 1;
                wrap = 2;
            }
        }
    }
    return wrap;
}

/* The rare registers: SB, V / S and the stack pointer SI are kept in the struct and touched only by the
 * opcodes that use them. */
static void set_sb(struct mb88 *c, uint8_t v) { c->SB = v; }
static uint8_t get_sb(struct mb88 *c) { return c->SB; }
static uint8_t take_vf(struct mb88 *c) { uint8_t v = c->vf; c->vf = 0; return v; }
static uint8_t take_sf(struct mb88 *c) { uint8_t v = c->sf; c->sf = 0; return v; }

static void call_push(struct mb88 *c, unsigned pc)
{
    c->SP[c->SI] = (uint16_t)pc;
    c->SI = (uint8_t)((c->SI + 1) & 3);
}

static void irq_push(struct mb88 *c, unsigned pc, uint8_t st, uint8_t zf, uint8_t cf)
{
    c->SP[c->SI] = (uint16_t)(pc | (cf << 15) | (zf << 14) | (st << 13));
    c->SI = (uint8_t)((c->SI + 1) & 3);
}

static unsigned irq_rti(struct mb88 *c, uint8_t *st, uint8_t *zf, uint8_t *cf)
{
    uint16_t v;

    c->SI = (uint8_t)((c->SI - 1) & 3);
    v = c->SP[c->SI];
    *st = (uint8_t)((v >> 13) & 1);
    *zf = (uint8_t)((v >> 14) & 1);
    *cf = (uint8_t)((v >> 15) & 1);
    return v & 0x3FFu;
}

static unsigned irq_rts(struct mb88 *c)
{
    uint16_t v;

    c->SI = (uint8_t)((c->SI - 1) & 3);
    v = c->SP[c->SI];
    return v & 0x3FFu;
}

void mb88_init(struct mb88 *c, const uint8_t *rom)
{
    c->rom = rom;
    for (int i = 0; i < 64; i++) c->ram[i] = 0;
    c->cmd = 0;
    c->out[0] = c->out[1] = c->out[2] = 0;
    c->o = 0;
    mb88_reset(c);
}

void mb88_reset(struct mb88 *c)
{
    c->PC = c->PA = 0;
    for (int i = 0; i < 4; i++) c->SP[i] = 0;
    c->SI = 0;
    c->A = c->X = c->Y = 0;
    c->st = 1;
    c->zf = c->cf = c->vf = c->sf = c->iff = 0;
    c->pio = 0;
    c->TH = c->TL = c->TP = 0;
    c->SB = 0;
    c->pending = 0;
    c->in_irq = 0;
    c->cycles = 0;
}

void mb88_irq_line(struct mb88 *c, int state)
{
    if (!c->iff && state && (c->pio & 4)) c->pending |= 4;
    c->iff = state ? 1 : 0;
}

/* Run instructions while cycles < until and the output log is not full. The hot registers are locals; ram,
 * SP[] and out[] stay in the struct through local pointers, and the rare timer / SB / K / I / V / S / stack
 * state is read and written in the struct only where its opcode needs it. */
int mb88_run(struct mb88 *c, uint32_t until, uint32_t base, struct mb88_chg *log, int n, int max)
{
    const uint8_t *rom = c->rom;
    uint8_t *ram = c->ram;
    uint8_t *out = c->out;

    uint8_t A = c->A, X = c->X, Y = c->Y;
    uint8_t fl[3];
    uint8_t st, zf, cf;
    uint8_t pio = c->pio;
    uint32_t cycles = c->cycles;
    unsigned pc = ((unsigned)c->PA << 6) | c->PC;

    memcpy(fl, &c->st, sizeof fl);
    st = fl[0]; zf = fl[1]; cf = fl[2];

#define LOG_OUT() do { \
    log[n].dt = (uint16_t)(cycles - base); \
    log[n].o = (uint16_t)(out[0] | (out[1] << 4) | (out[2] << 8)); \
    n++; \
} while (0)

    while (cycles < until && n < max) {
        uint8_t op = rom[pc];
        unsigned oc = 1;

        pc = (pc + 1) & 1023;
        switch (op) {
        case 0xC0 ... 0xFF:                                   /* jmp */
            if (st) pc = (pc & ~63u) | (op & 0x3Fu);
            st = 1;
            break;
        case 0xB0 ... 0xBF: {                                 /* ci */
            int arg = (op & 15) - A;
            cf = (arg & 0x10) ? 1 : 0;
            arg &= 15;
            st = arg == 0 ? 0 : 1;
            zf = st ^ 1;
            break;
        }
        case 0xA0 ... 0xAF: {                                 /* cyi */
            int arg = (op & 15) - Y;
            cf = (arg & 0x10) ? 1 : 0;
            arg &= 15;
            st = arg == 0 ? 0 : 1;
            zf = st ^ 1;
            break;
        }
        case 0x90 ... 0x9F:                                   /* li */
            A = (uint8_t)(op & 15);
            zf = A == 0;
            st = 1;
            break;
        case 0x80 ... 0x8F:                                   /* ly */
            Y = (uint8_t)(op & 15);
            zf = Y == 0;
            st = 1;
            break;
        case 0x70 ... 0x7F: {                                 /* ai */
            int arg = (op & 15) + A;
            st = (arg & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)(arg & 15);
            zf = A == 0;
            break;
        }
        case 0x60 ... 0x6F: {                                 /* call / jpl */
            uint8_t arg = rom[pc];
            pc = (pc + 1) & 1023;
            oc = 2;
            if (st) {
                if (op < 0x68) call_push(c, pc);              /* call */
                pc = (unsigned)(arg & 0x3F) |
                     ((unsigned)(((op & 7) << 2) | (arg >> 6)) << 6);
            }
            st = 1;
            break;
        }
        case 0x58 ... 0x5F:                                   /* lxi */
            X = (uint8_t)(op & 7);
            zf = X == 0;
            st = 1;
            break;
        case 0x54 ... 0x57: {                                 /* xyd */
            uint8_t a = (uint8_t)((op & 3) + 4);
            uint8_t arg = ram[a];
            ram[a] = (uint8_t)(Y & 15);
            Y = arg;
            zf = Y == 0;
            st = 1;
            break;
        }
        case 0x50 ... 0x53: {                                 /* xd */
            uint8_t a = (uint8_t)(op & 3);
            uint8_t arg = ram[a];
            ram[a] = (uint8_t)(A & 15);
            A = arg;
            zf = A == 0;
            st = 1;
            break;
        }
        case 0x4C ... 0x4F:                                   /* tba */
            st = (A & (1u << (op & 3))) ? 0 : 1;
            break;
        case 0x48 ... 0x4B:                                   /* tstD: read_r(2) is 0 */
            st = 1;
            break;
        case 0x44 ... 0x47:                                   /* rstD: write_r(0, ...) does not reach out[] */
            st = 1;
            break;
        case 0x40 ... 0x43:                                   /* setD: write_r(0, ...) does not reach out[] */
            st = 1;
            break;
        case 0x30 ... 0x33: {                                 /* sbit */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            ram[e] = (uint8_t)(ram[e] | (1u << (op & 3)));
            st = 1;
            break;
        }
        case 0x34 ... 0x37: {                                 /* rbit */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            ram[e] = (uint8_t)(ram[e] & ~(1u << (op & 3)) & 15);
            st = 1;
            break;
        }
        case 0x38 ... 0x3B: {                                 /* tbit */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            st = (ram[e] & (1u << (op & 3))) ? 0 : 1;
            break;
        }
        case 0x3C:                                            /* rti */
            c->in_irq = 0;
            pc = irq_rti(c, &st, &zf, &cf);
            break;
        case 0x3D:                                            /* jpa */
            pc = ((unsigned)(rom[pc] & 0x1F) << 6) | (unsigned)(A * 4);
            oc = 2;
            st = 1;
            break;
        case 0x3E: {                                          /* en */
            uint8_t arg = rom[pc];
            pc = (pc + 1) & 1023;
            pio |= arg;
            oc = 2;
            st = 1;
            break;
        }
        case 0x3F: {                                          /* dis */
            uint8_t arg = rom[pc];
            pc = (pc + 1) & 1023;
            pio &= (uint8_t)(~arg & 0xFF);
            oc = 2;
            st = 1;
            break;
        }

        case 0x00:
            st = 1;
            break;
        case 0x01:                                            /* outO: cf picks the nibble */
            if (cf) out[1] = A;
            else out[0] = A;
            LOG_OUT();
            st = 1;
            break;
        case 0x02:                                            /* outP: not connected */
            st = 1;
            break;
        case 0x03:
            if ((Y & 3) == 1) {
                out[2] = (uint8_t)(A & 15);
                LOG_OUT();
            }
            st = 1;
            break;
        case 0x04:
            Y = A;
            st = 1;
            break;
        case 0x05:
            c->TH = A;
            st = 1;
            break;
        case 0x06:
            c->TL = A;
            st = 1;
            break;
        case 0x07:
            set_sb(c, A);
            st = 1;
            break;
        case 0x08: {                                          /* icy */
            int y = Y + 1;
            st = (y & 0x10) ? 0 : 1;
            Y = (uint8_t)(y & 15);
            zf = Y == 0;
            break;
        }
        case 0x18: {                                          /* dcy */
            int y = Y - 1;
            st = (y & 0x10) ? 0 : 1;
            Y = (uint8_t)(y & 15);
            break;
        }
        case 0x09: {                                          /* icm */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            int arg = ram[e] + 1;
            st = (arg & 0x10) ? 0 : 1;
            arg &= 15;
            zf = arg == 0;
            ram[e] = (uint8_t)arg;
            break;
        }
        case 0x19: {                                          /* dcm */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            int arg = ram[e] - 1;
            st = (arg & 0x10) ? 0 : 1;
            arg &= 15;
            zf = arg == 0;
            ram[e] = (uint8_t)arg;
            break;
        }
        case 0x0A: {                                          /* stic */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            int y;
            ram[e] = A;
            y = Y + 1;
            st = (y & 0x10) ? 0 : 1;
            Y = (uint8_t)(y & 15);
            zf = Y == 0;
            break;
        }
        case 0x1A: {                                          /* stdc */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            int y;
            ram[e] = A;
            y = Y - 1;
            st = (y & 0x10) ? 0 : 1;
            Y = (uint8_t)(y & 15);
            zf = Y == 0;
            break;
        }
        case 0x0B: {                                          /* x */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            uint8_t arg = ram[e];
            ram[e] = A;
            A = arg;
            zf = A == 0;
            st = 1;
            break;
        }
        case 0x0C: {                                          /* rol */
            int a = (A << 1) | cf;
            st = (a & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)(a & 15);
            zf = A == 0;
            break;
        }
        case 0x0D:                                            /* l */
            A = ram[(uint8_t)(((X << 4) + Y) & 63)];
            zf = A == 0;
            st = 1;
            break;
        case 0x0E: {                                          /* adc */
            int arg = ram[(uint8_t)(((X << 4) + Y) & 63)] + A + cf;
            st = (arg & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)(arg & 15);
            zf = A == 0;
            break;
        }
        case 0x0F: {                                          /* and */
            A = (uint8_t)(A & ram[(uint8_t)(((X << 4) + Y) & 63)]);
            zf = A == 0;
            st = zf ^ 1;
            break;
        }
        case 0x10: {                                          /* daa */
            int a = (cf || A > 9) ? A + 6 : A;
            st = (a & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)(a & 15);
            break;
        }
        case 0x11: {                                          /* das */
            int a = (cf || A > 9) ? A + 10 : A;
            st = (a & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)(a & 15);
            break;
        }
        case 0x12:                                            /* inK */
            A = (uint8_t)((c->cmd >> 4) & 15);
            zf = A == 0;
            st = 1;
            break;
        case 0x13:                                            /* inR */
            A = (uint8_t)(rd(c->cmd, Y & 3) & 15);
            zf = A == 0;
            st = 1;
            break;
        case 0x14:
            A = Y;
            zf = A == 0;
            st = 1;
            break;
        case 0x15:
            A = c->TH;
            zf = A == 0;
            st = 1;
            break;
        case 0x16:
            A = c->TL;
            zf = A == 0;
            st = 1;
            break;
        case 0x17:
            A = get_sb(c);
            zf = A == 0;
            st = 1;
            break;
        case 0x1B: {                                          /* xx */
            uint8_t ox = X;
            X = A;
            A = ox;
            zf = A == 0;
            st = 1;
            break;
        }
        case 0x1C: {                                          /* ror */
            int a = A | (cf << 4);
            st = ((a << 4) & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)((a >> 1) & 15);
            zf = A == 0;
            break;
        }
        case 0x1D:                                            /* st */
            ram[(uint8_t)(((X << 4) + Y) & 63)] = A;
            st = 1;
            break;
        case 0x1E: {                                          /* sbc */
            int arg = ram[(uint8_t)(((X << 4) + Y) & 63)] - A - cf;
            st = (arg & 0x10) ? 0 : 1;
            cf = st ^ 1;
            A = (uint8_t)(arg & 15);
            zf = A == 0;
            break;
        }
        case 0x1F: {                                          /* or */
            A = (uint8_t)(A | ram[(uint8_t)(((X << 4) + Y) & 63)]);
            zf = A == 0;
            st = zf ^ 1;
            break;
        }
        case 0x20: {                                          /* setR */
            if ((Y >> 2) == 1) {
                out[2] = (uint8_t)((1u << (Y & 3)) & 15);
                LOG_OUT();
            }
            st = 1;
            break;
        }
        case 0x22: {                                          /* rstR */
            if ((Y >> 2) == 1) {
                out[2] = 0;
                LOG_OUT();
            }
            st = 1;
            break;
        }
        case 0x21:
            cf = 1;
            st = 1;
            break;
        case 0x23:
            cf = 0;
            st = 1;
            break;
        case 0x24:                                            /* tstr */
            st = (rd(c->cmd, Y >> 2) & (1u << (Y & 3))) ? 0 : 1;
            break;
        case 0x25:
            st = c->iff ^ 1;
            break;
        case 0x26:
            st = take_vf(c) ^ 1;
            break;
        case 0x27:
            st = take_sf(c) ^ 1;
            break;
        case 0x28:
            st = cf ^ 1;
            break;
        case 0x29:
            st = zf ^ 1;
            break;
        case 0x2A: {                                          /* sts */
            uint8_t e = (uint8_t)(((X << 4) + Y) & 63);
            uint8_t sb = get_sb(c);
            ram[e] = sb;
            zf = sb == 0;
            st = 1;
            break;
        }
        case 0x2B: {                                          /* ls */
            uint8_t sb = ram[(uint8_t)(((X << 4) + Y) & 63)];
            set_sb(c, sb);
            zf = sb == 0;
            st = 1;
            break;
        }
        case 0x2C:                                            /* rts */
            pc = irq_rts(c);
            st = 1;
            break;
        case 0x2D:                                            /* neg */
            A = (uint8_t)((0 - A) & 15);
            st = A == 0 ? 0 : 1;
            break;
        case 0x2E: {                                          /* c */
            int arg = ram[(uint8_t)(((X << 4) + Y) & 63)] - A;
            cf = (arg & 0x10) ? 1 : 0;
            arg &= 15;
            st = arg == 0 ? 0 : 1;
            zf = st ^ 1;
            break;
        }
        case 0x2F: {                                          /* eor */
            A = (uint8_t)(A ^ ram[(uint8_t)(((X << 4) + Y) & 63)]);
            st = A == 0 ? 0 : 1;
            zf = st ^ 1;
            break;
        }
        default:
            break;
        }

        /* burn(oc): timer prescale 32 when pio & 0x80; then take a waiting IRQ in the same burn,
         * vector PC 2 / PA 0 (external) or PC 4 (timer), at a cost of 3 cycles. */
        cycles += oc;
        if (pio & 0x80) c->pending |= timer_burn(c, oc);
        if (!c->in_irq && (c->pending & pio)) {
            uint8_t p;
            c->in_irq = 1;
            irq_push(c, pc, st, zf, cf);
            p = (uint8_t)(c->pending & pio);
            pc = (p & 4) ? 2u : (p & 2) ? 4u : 6u;
            st = 1;
            c->pending = 0;
            cycles += 3;
            if (pio & 0x80) c->pending |= timer_burn(c, 3);
        }
    }

    c->A = A;
    c->X = X;
    c->Y = Y;
    fl[0] = st; fl[1] = zf; fl[2] = cf;
    memcpy(&c->st, fl, sizeof fl);
    c->pio = pio;
    c->cycles = cycles;
    c->PC = (uint8_t)(pc & 63);
    c->PA = (uint8_t)((pc >> 6) & 31);
#undef LOG_OUT
    return n;
}

void mb88_step(struct mb88 *c)
{
    struct mb88_chg one;
    mb88_run(c, c->cycles + 1, c->cycles, &one, 0, 1);
}
