/* sound_jack.c -- a small ring between the arcade frames and the jack's DMA, with rate matching.
 * wsg_frame() makes 528 samples per arcade frame: 32,000 a second only while the game runs at exactly 100%.
 * The jack takes exactly 32,000 a second. At 98% the ring ran dry (the kit's DMA loops over its own ring, so
 * what plays then is old sound, and its catch-up jump is a click), and catching up after a slow patch filled it
 * and dropped samples (another click): the ticks in the opening music and the voices (console 2026-11-28).
 *
 * So jack_pump() resamples (linear interpolation) at a rate steered by how full the ring is on average: below
 * JACK_TARGET it plays slower, above it faster, changing slowly, at most JACK_MAX_DEV either way (3% is ~half a semitone at the limit; the
 * steady case is the game's own shortfall, a percent or two). Only an empty ring holds the last sample, which
 * is a flat line, not a step. Integer only, no heap. */
#include "sound_jack.h"
#include "uvm2_jack.h"

#define JACK_RING     4096
#define JACK_TARGET   1536        /* samples queued here on top of the kit's ~50 ms: ~48 ms more latency */
#define JACK_MAX_DEV  1966        /* 3% of 65536: the most the playback rate moves */
#define JACK_GAIN     4           /* rate change per sample of averaged error: 4/65536 a sample, 3% at ~490 off */
#define JACK_SLEW     8           /* the most the rate moves per pump (~100 a second): 3% takes ~2.5 s */

static int16_t ring[JACK_RING];
static int head, count, primed;
static uint32_t frac;             /* position between ring[head] and ring[head + 1], 1/65536 */
static int16_t last;
static int32_t fill_q8 = JACK_TARGET * 256, dev;   /* the averaged fill (1/256 sample); the rate offset (1/65536) */

int jack_start(void)
{
    return uvm2_jack_init();
}

void jack_push(const int16_t *s, int n)
{
    for (int i = 0; i < n; i++) {
        if (count == JACK_RING) {
            head = (head + 1) & (JACK_RING - 1);
            count--;
        }
        ring[(head + count) & (JACK_RING - 1)] = s[i];
        count++;
    }
}

#if defined(NO_PI) && !defined(JACK_RATE_MATCH)
/* the desktop harness: the kit's host jack asks for a fixed 640 a call and logs what it gets, so pass the samples
 * through unchanged (gates 23, 24 count 528 per arcade frame); tools/jack_rate_check.c tests the console path */
int jack_pump(void)
{
    int n = uvm2_jack_space(), shortfall = n > count;
    if (n > count) n = count;
    if (n <= 0) return shortfall;
    int first = JACK_RING - head;
    if (first > n) first = n;
    uvm2_jack_write(&ring[head], first);
    if (n > first) uvm2_jack_write(&ring[0], n - first);
    head = (head + n) & (JACK_RING - 1);
    count -= n;
    return shortfall;
}
#else
int jack_pump(void)
{
    int space = uvm2_jack_space(), shortfall = 0;
    int16_t out[128];

    if (space <= 0) return 0;
    if (!primed && count >= JACK_TARGET)
        primed = 1;               /* start (and restart after running dry) with the ring at its target */
    /* steer from the fill averaged over ~1 s, and move the rate slowly: the fill swings by 528 with every arcade
     * frame, and following it moved the pitch several times a second, a warble (console 2026-11-28) */
    fill_q8 += (count * 256 - fill_q8) / 64;
    int32_t want = (fill_q8 / 256 - JACK_TARGET) * JACK_GAIN;
    if (want > JACK_MAX_DEV) want = JACK_MAX_DEV;
    if (want < -JACK_MAX_DEV) want = -JACK_MAX_DEV;
    if (want > dev + JACK_SLEW) dev += JACK_SLEW;
    else if (want < dev - JACK_SLEW) dev -= JACK_SLEW;
    else dev = want;
    uint32_t step = (uint32_t)(65536 + dev);
    while (space > 0) {
        int n = space < 128 ? space : 128;
        for (int i = 0; i < n; i++) {
            if (primed && count >= 2) {
                int32_t a = ring[head], b = ring[(head + 1) & (JACK_RING - 1)];
                last = (int16_t)(a + (((b - a) * (int32_t)frac) >> 16));
                frac += step;
                while (frac >= 65536u && count >= 2) {
                    frac -= 65536u;
                    head = (head + 1) & (JACK_RING - 1);
                    count--;
                }
            } else {              /* not started, or empty: hold the last sample (never let the DMA replay old
                                     sound) and refill to the target before going on */
                if (primed) shortfall = 1;
                primed = 0;
            }
            out[i] = last;
        }
        uvm2_jack_write(out, n);
        space -= n;
    }
    return shortfall;
}
#ifdef JACK_RATE_MATCH
int jack_debug_dev(void) { return dev; }   /* tools/jack_rate_check.c */
#endif
#endif
