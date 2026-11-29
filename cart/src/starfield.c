/* starfield.c -- Bosconian's scrolling starfield (the Namco 05xx), a direct port of tools/starfield.py.
 *
 * A 16-bit Fibonacci LFSR (taps 16, 13, 11, 6; seed 0x7FFF; period 65,535) steps once per pixel clock,
 * 256 per line.  Only the 256 states with (s & 0xFA14) == 0x7800 are ever stars, and each has a fixed
 * position in the cycle, so a frame needs no per-pixel stepping: the table of hit positions and states is
 * built once by stepping the LFSR 65,535 times.  Integer only. */
#include "starfield.h"

#define SEED      0x7FFFu
#define N         65535u
#define HIT_MASK  0xFA14u
#define HIT_VALUE 0x7800u
#define VIS       (224u * 256u)          /* steps in the visible area */

static const uint16_t PRE[8]  = { 22, 23, 22, 23, 19, 20, 20, 22 };   /* lines before the visible area */
static const uint16_t POST[8] = { 10, 10, 12, 12,  9,  9, 10,  9 };   /* lines after it */
static const int8_t   XADJ[8] = {  0,  1,  2,  3, -4, -3, -2, -1 };   /* extra steps before it */

struct hit { uint16_t idx, state; };
static struct hit hits[256];
static int nhits;

static uint16_t lfsr_step(uint16_t s)
{
    uint16_t b = (uint16_t)((s ^ (s >> 3) ^ (s >> 5) ^ (s >> 10)) & 1u);
    return (uint16_t)((s >> 1) | (b << 15));
}

void starfield_init(void)
{
    uint16_t s = SEED;
    uint32_t i;

    nhits = 0;
    for (i = 0; i < N; i++) {
        if ((s & HIT_MASK) == HIT_VALUE) {
            if (nhits < 256) {
                hits[nhits].idx = (uint16_t)i;
                hits[nhits].state = s;
                nhits++;
            }
        }
        s = lfsr_step(s);
    }
}

void starfield_reset(struct starfield *s)
{
    s->pos = 0;
    s->on = 0;
}

static uint8_t hit_set(uint16_t s)
{
    return (uint8_t)((((s >> 10) & 1u) << 1) | ((s >> 8) & 1u));
}

static uint8_t hit_colour(uint16_t s)
{
    uint8_t c = (uint8_t)(((s >> 5) & 7u) | ((s << 3) & 0x18u) | ((s << 2) & 0x20u));
    return (uint8_t)(~c & 0x3Fu);
}

int starfield_frame(struct starfield *s, uint8_t starcontrol, uint8_t starclr, uint8_t q4, uint8_t q5,
                    struct star *out, int max)
{
    uint8_t ix, iy, seta, setb;
    int32_t p;
    uint16_t pos;
    uint32_t t;
    int pass, h, n = 0;

    if (!starclr) {
        s->pos = 0;
        s->on = 0;
        return 0;
    }
    s->on = 1;
    ix = starcontrol & 7u;
    iy = (starcontrol >> 3) & 7u;
    p = (int32_t)s->pos + (int32_t)PRE[iy] * 256 + XADJ[ix];   /* before the visible area */
    while (p < 0) p += (int32_t)N;
    while (p >= (int32_t)N) p -= (int32_t)N;
    pos = (uint16_t)p;

    seta = q4 & 1u;
    setb = (uint8_t)((q5 & 1u) | 2u);

    /* The hit table is in ascending cycle position.  Hits at or after pos come first in raster order
     * (k = idx - pos), then the wrapped ones (k = idx - pos + N); each group is ascending in k. */
    for (pass = 0; pass < 2; pass++) {
        for (h = 0; h < nhits; h++) {
            uint16_t idx = hits[h].idx;
            uint32_t k;
            uint8_t st;

            if (pass == 0) {
                if (idx < pos) continue;
                k = (uint32_t)(idx - pos);
            } else {
                if (idx >= pos) continue;
                k = (uint32_t)idx + N - pos;
            }
            if (k >= VIS) continue;
            if (k % 256u >= 224u) continue;
            st = hit_set(hits[h].state);
            if (st != seta && st != setb) continue;
            if (n < max) {
                out[n].x = (uint8_t)(k % 256u);
                out[n].y = (uint8_t)(k / 256u);
                out[n].colour = hit_colour(hits[h].state);
                n++;
            }
        }
    }

    t = (uint32_t)pos + VIS + (uint32_t)POST[iy] * 256;          /* the visible area and after it */
    s->pos = (uint16_t)(t % N);
    return n;
}

void starfield_draw(const struct star *st, int n, vex_stroke_fn out, void *user)
{
    int i;

    for (i = 0; i < n; i++) {
        int32_t x = (int32_t)st[i].x * 16;
        int32_t y = (int32_t)st[i].y * 16;
        out(x + 4, y + 8, x + 12, y + 8, 48, user);
    }
}
