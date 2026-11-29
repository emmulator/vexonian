/* wsg.c -- the C port of tools/wsg.py's Wsg.frame(): Namco's 3-voice waveform sound
 * generator. The chip ticks at 96 kHz and every voice adds a 20-bit frequency to a 20-bit
 * phase; its sample is one 4-bit entry of the waveform PROM. Three ticks make one output
 * sample at 32 kHz; an arcade frame is 528 of them. Integer only. */
#include <string.h>
#include "wsg.h"

#define WSG_TICKS 3
#define WSG_SCALE 24

static uint32_t voice_freq(const uint8_t *r, int v)
{
    uint32_t f = v == 0 ? r[0x10] : 0;
    for (int i = 0; i < 4; i++)
        f += (uint32_t)r[v * 5 + 0x11 + i] << (4 * (i + 1));
    return f;
}

void wsg_init(struct wsg *g, const uint8_t *prom256)
{
    g->phase[0] = g->phase[1] = g->phase[2] = 0;
    memset(g->regs, 0, sizeof g->regs);
    g->prom = prom256;
}

void wsg_set_regs(struct wsg *g, const uint8_t regs[32])
{
    memcpy(g->regs, regs, sizeof g->regs);
}

void wsg_frame(struct wsg *g, const uint8_t *next, int16_t *out)
{
    uint32_t freq[3];
    uint8_t wave[3], vol[3];

    for (int v = 0; v < 3; v++) {
        freq[v] = voice_freq(g->regs, v);
        wave[v] = g->regs[v * 5 + 5] & 7;
        vol[v] = g->regs[v * 5 + 0x15];
    }
    /* a silent voice (volume 0) adds nothing: only its phase moves, by the whole frame's ticks at once */
    int live[3], nl = 0;
    for (int v = 0; v < 3; v++) {
        if (vol[v]) live[nl++] = v;
        else g->phase[v] = (g->phase[v] + freq[v] * (uint32_t)(WSG_TICKS * WSG_FRAME_SAMPLES)) & 0xFFFFFu;
    }
    for (int s = 0; s < WSG_FRAME_SAMPLES; s++) {
        int32_t acc = 0;
        for (int t = 0; t < WSG_TICKS; t++) {
            for (int k = 0; k < nl; k++) {
                int v = live[k];
                g->phase[v] = (g->phase[v] + freq[v]) & 0xFFFFFu;
                int sample = (g->prom[wave[v] * 32 + (g->phase[v] >> 15)] & 15) - 8;
                acc += sample * vol[v];
            }
        }
        out[s] = (int16_t)(acc * WSG_SCALE);
    }
    if (next) memcpy(g->regs, next, sizeof g->regs);
}
