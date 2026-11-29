/* speech_smp.c -- the 52xx speech as the kit's .vsmp samples for SPEAKER mode.
 *
 * tools/ay_frames.py's speech_vsmp() is the reference: for every playable
 * phrase k (speech52.phrases: k < 15, ptr[k] < ptr[k + 1] <= 12288) the blob
 * is the little-endian u32 rate 16000, a u32 n = 8 x the phrase's bytes, then
 * smooth_nibbles() of the phrase's 4 kHz levels packed 2 a byte, low nibble
 * first: 4x linear interpolation, the board's 2,400 Hz low-pass (MAME
 * galaga_a.cpp CHANL4, BSD-3) at 16 kHz, rounded to 4 bits around 8. The kit
 * holds each sample until the next, so the raw levels played as a scratchy
 * staircase. No stdio, heap or floating point here: this file builds for the cart. */
#include "speech_smp.h"

#define SMP_ROM_BYTES 12288u
#define SMP_RATE      16000u
#define SMP_UP        4
#define SMP_HEADER    8u

/* ay_frames.SMP_LP: speech52._filter2(2400, 1 / 0.9, "lp", 16000), Q28 */
static const int64_t LP_B0 = 38170602, LP_B1 = 76341203, LP_B2 = 38170602;
static const int64_t LP_A1 = -217712897, LP_A2 = 101959848;

static int playable(const uint16_t *ptr, int k)
{
    return k >= 0 && k < 15 && ptr[k] < ptr[k + 1] && ptr[k + 1] <= SMP_ROM_BYTES;
}

static int level(const uint8_t *raw, uint32_t bytes, uint32_t i)   /* nibble i - 8; 0 past the end */
{
    if (i >= 2u * bytes) return 0;
    return (int)((i & 1u) ? raw[i >> 1] >> 4 : raw[i >> 1] & 15u) - 8;
}

static void smooth(const uint8_t *raw, uint32_t bytes, uint8_t *pcm)
{
    int64_t x1 = 0, x2 = 0, y1 = 0, y2 = 0;
    uint32_t i, m = 0;
    int f;

    for (i = 0; i < 2u * bytes; i++) {
        int a = level(raw, bytes, i), b = level(raw, bytes, i + 1);

        for (f = 0; f < SMP_UP; f++) {
            int64_t v = (int64_t)(a * (SMP_UP - f) + b * f) * 1024;
            int64_t y = (LP_B0 * v + LP_B1 * x1 + LP_B2 * x2 - LP_A1 * y1 - LP_A2 * y2) >> 28;
            int q;

            x2 = x1; x1 = v; y2 = y1; y1 = y;
            q = (int)((y + 2048) >> 12) + 8;
            if (q < 0) q = 0;
            if (q > 15) q = 15;
            if (m & 1u) pcm[m >> 1] = (uint8_t)(pcm[m >> 1] | (q << 4));
            else pcm[m >> 1] = (uint8_t)q;
            m++;
        }
    }
}

uint32_t speech_smp_build(const uint8_t *rom12k, uint8_t *out, uint32_t max,
                          const uint8_t *blob[16])
{
    uint16_t ptr[16];
    uint32_t off = 0, used;
    int k;

    for (k = 0; k < 16; k++) {
        blob[k] = 0;
        ptr[k] = (uint16_t)(rom12k[k] | (rom12k[k + 16] << 8));
    }

    /* first pass: the aligned size, so a buffer that is too small changes nothing */
    for (k = 0; k < 15; k++) {
        if (playable(ptr, k)) {
            off = (off + 3u) & ~3u;
            off += SMP_HEADER + (uint32_t)SMP_UP * (uint32_t)(ptr[k + 1] - ptr[k]);
        }
    }
    used = off;
    if (used > max)
        return 0;

    /* second pass: the blobs, each at a 4-byte-aligned offset of out */
    off = 0;
    for (k = 0; k < 15; k++) {
        uint32_t bytes, n;

        if (!playable(ptr, k))
            continue;
        off = (off + 3u) & ~3u;
        bytes = (uint32_t)(ptr[k + 1] - ptr[k]);
        n = 2u * SMP_UP * bytes;
        out[off + 0] = (uint8_t)(SMP_RATE & 0xFF);
        out[off + 1] = (uint8_t)((SMP_RATE >> 8) & 0xFF);
        out[off + 2] = (uint8_t)((SMP_RATE >> 16) & 0xFF);
        out[off + 3] = (uint8_t)((SMP_RATE >> 24) & 0xFF);
        out[off + 4] = (uint8_t)(n & 0xFF);
        out[off + 5] = (uint8_t)((n >> 8) & 0xFF);
        out[off + 6] = (uint8_t)((n >> 16) & 0xFF);
        out[off + 7] = (uint8_t)((n >> 24) & 0xFF);
        smooth(rom12k + ptr[k], bytes, out + off + SMP_HEADER);
        blob[k] = out + off;
        off += SMP_HEADER + (uint32_t)SMP_UP * bytes;
    }
    return used;
}
