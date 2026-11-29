/* speech52.c -- the C port of tools/speech52.py's Speech52.frame(): the 52xx speech.
 *
 * The 52xx is a microcontroller with its own program (not emulated here). The speech ROM is
 * bos1_9.5n + bos1_10.5m + bos1_11.5k (12 KB, in that order); its first 32 bytes are the low and
 * high bytes of 16 phrase pointers. A phrase is 4-bit samples, low nibble first, each level
 * s - 8. Playback is 4,000 samples/s, so 8 output samples per speech sample at 32 kHz. The DAC holds
 * each level (a step), and the board filters it: a 2nd-order high-pass at 80 Hz then a low-pass at
 * 2,400 Hz (MAME galaga_a.cpp bosco_discrete CHANL4, BSD-3; coefficients from tools/speech52.py HP / LP,
 * Q28, 64-bit products, on values with 8 extra fraction bits). Integer only, samples read straight from
 * the ROM. */
#include "speech52.h"

#define S52_ROM_BYTES 12288
#define S52_GAIN      2428

/* tools/speech52.py HP = _filter2(80, 1 / 0.3, "hp"), LP = _filter2(2400, 1 / 0.9, "lp"): b0, b1, b2, a1, a2 */
static const int64_t HP[5] = { 261571260, -523142520, 261571260, -523110248, 254739335 };
static const int64_t LP[5] = { 11682366, 23364732, 11682366, -382006878, 160300886 };

static int playable(const struct speech52 *s, int k)
{
    return k >= 0 && k < 15 && s->ptr[k] < s->ptr[k + 1] && s->ptr[k + 1] <= S52_ROM_BYTES;
}

/* sample i of the phrase playing: low nibble of a byte first, then its high nibble; level - 8 */
static int level(const struct speech52 *s, uint32_t i)
{
    uint8_t b = s->rom[(uint32_t)s->ptr[s->phrase] + (i >> 1)];
    return (int)((i & 1) ? (b >> 4) : (b & 15)) - 8;
}

void speech52_init(struct speech52 *s, const uint8_t *rom12k)
{
    s->rom = rom12k;
    for (int k = 0; k < 16; k++)
        s->ptr[k] = (uint16_t)(rom12k[k] | (rom12k[k + 16] << 8));
    s->phrase = -1;
    s->j = 0;
    for (int k = 0; k < 8; k++)
        s->f[k] = 0;
}

void speech52_command(struct speech52 *s, uint8_t c)
{
    if (c >= 1 && c <= 15 && playable(s, c - 1)) {
        s->phrase = (int8_t)(c - 1);
        s->j = 0;
    }
}

void speech52_frame(struct speech52 *s, const uint8_t *cmds, int ncmds, int32_t *out)
{
    /* nothing playing and both filters at rest: every output is exactly 0 (x = 0 through all-zero state) */
    if (s->phrase < 0 && !(s->f[0] | s->f[1] | s->f[2] | s->f[3] | s->f[4] | s->f[5] | s->f[6] | s->f[7])) {
        for (int n = 0; n < S52_FRAME_SAMPLES; n++)
            out[n] = 0;
        for (int i = 0; i < ncmds; i++) speech52_command(s, cmds[i]);
        return;
    }
    for (int n = 0; n < S52_FRAME_SAMPLES; n++) {
        int32_t x = 0, y, z;
        int32_t *f = s->f;
        if (s->phrase >= 0) {
            uint32_t len = ((uint32_t)s->ptr[s->phrase + 1] - s->ptr[s->phrase]) * 2u;
            uint32_t i = s->j >> 3;
            if (i >= len) {
                s->phrase = -1;
            } else {
                x = (int32_t)((uint32_t)(level(s, i) * S52_GAIN) << 8);
                s->j++;
            }
        }
        y = (int32_t)((HP[0] * x + HP[1] * f[0] + HP[2] * f[1] - HP[3] * f[2] - HP[4] * f[3]) >> 28);
        f[1] = f[0]; f[0] = x; f[3] = f[2]; f[2] = y;
        z = (int32_t)((LP[0] * y + LP[1] * f[4] + LP[2] * f[5] - LP[3] * f[6] - LP[4] * f[7]) >> 28);
        f[5] = f[4]; f[4] = y; f[7] = f[6]; f[6] = z;
        out[n] = z >> 8;
    }
    for (int i = 0; i < ncmds; i++) speech52_command(s, cmds[i]);
}

int16_t jack_mix3(int16_t wsg, int32_t noise, int32_t speech)
{
    int32_t v = (((int32_t)wsg * 21) >> 5) + noise + speech;
    if (v < -32768) v = -32768;
    if (v > 32767) v = 32767;
    return (int16_t)v;
}
