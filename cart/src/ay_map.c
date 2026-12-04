/* SPEAKER sound mode: the per-frame AY-3-8912 register mapping.
 *
 * This is a C port of tools/ay_frames.py (the reference); the tables below
 * and the integer arithmetic are taken from it.  No floating point, stdio
 * or heap here: this file also builds for the cartridge. */

#include "ay_map.h"

/* tools/ay_frames.py: VOL[v] = round(15 + 2 log2(v / 15)), at least 1. */
static const uint8_t VOL[16] = {
    0, 7, 9, 10, 11, 12, 12, 13, 13, 14, 14, 14, 14, 15, 15, 15
};

#define NOISE_PERIOD 31

/* tools/ay_frames.py: ENVELOPE, one AY level per frame of the burst. */
static const uint8_t env_a[60] = {
    11, 13, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 14, 14, 14, 14, 14, 14, 14, 14, 14, 14, 14, 14, 14,
    14, 14, 14, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13,
    13, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12
};
static const uint8_t env_b[60] = {
    11, 12, 13, 13, 13, 13, 13, 13, 13, 13, 13, 14, 14, 14, 14, 14,
    14, 14, 14, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13,
    13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 12,
    12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12
};
static const uint8_t env_c[26] = {       /* the shot */
    15, 14, 14, 13, 13, 12, 12, 11, 11, 10, 10, 10, 9, 9, 9, 8, 8, 8, 7, 7, 7, 6, 6, 6, 5, 5
};
/* tools/ay_frames.py: SHOT_NOISE: the shot's noise period falls from a hiss to the explosions' rumble, then a
 * fading tail there. */
static const uint8_t shot_noise[26] = {
    3, 4, 5, 7, 8, 11, 14, 18, 24, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31, 31
};

static const uint8_t *const ENVELOPE[3] = { env_a, env_b, env_c };
static const uint8_t ENVELOPE_LEN[3] = { 60, 60, 26 };

void ay_map_reset(struct ay_map *m)
{
    int i;

    for (i = 0; i < 32; i++)
        m->wsg[i] = 0;
    m->skip = 0;
    m->burst_i[0] = m->burst_i[1] = m->burst_i[2] = 0xFF;
    for (i = 0; i < 3; i++)
        m->period[i] = 0;
    for (i = 0; i < 16; i++)
        m->speech_n[i] = 0;
    m->phrase = -1;
    m->started = -1;
    m->j = 0;
}

void ay_map_speech_init(struct ay_map *m, const uint8_t *rom12k)
{
    int k;

    for (k = 0; k < 16; k++)
        m->speech_n[k] = 0;
    /* speech52.phrases: ptr[k] = rom[k] | rom[k + 16] << 8; phrase k (k < 15)
     * is playable when ptr[k] < ptr[k + 1] <= 12288. Its length is 2 x bytes. */
    for (k = 0; k < 15; k++) {
        uint16_t a = (uint16_t)(rom12k[k] | (rom12k[k + 16] << 8));
        uint16_t b = (uint16_t)(rom12k[k + 1] | (rom12k[k + 17] << 8));

        if (a < b && b <= 12288)
            m->speech_n[k] = (uint16_t)(2u * (uint32_t)(b - a));
    }
}

static void noise_byte(struct ay_map *m, uint8_t b)
{
    uint8_t hi;

    if (m->skip) {
        m->skip--;
        return;
    }
    hi = (uint8_t)(b >> 4);
    if (hi == 1) {
        m->burst_i[0] = 0;
    } else if (hi == 2) {
        m->burst_i[1] = 0;
    } else if (hi == 5) {
        m->burst_i[2] = 0;
    } else if (hi == 3 || hi == 4) {
        m->skip = 4;
    } else if (hi == 6) {
        m->skip = 5;
    }
}

void ay_map_frame(struct ay_map *m, const uint8_t *wsg,
                  const uint8_t *noise, int n,
                  const uint8_t *speech, int ns, uint8_t regs[11])
{
    uint32_t freq[3];
    uint8_t vol[3];
    int aud[3];
    uint8_t level[3] = { 0, 0, 0 };
    uint8_t mixer = 0x3F;
    uint8_t noise_period = NOISE_PERIOD;
    int boom = 0;
    int reserved;
    int i, ch;

    if (wsg != 0) {
        for (i = 0; i < 32; i++)
            m->wsg[i] = wsg[i];
    }
    for (i = 0; i < n; i++)
        noise_byte(m, noise[i]);

    m->started = -1;

    /* 1. advance the phrase by one arcade frame (528 output samples); a phrase
     * with less than a frame left ends before this frame's commands. */
    if (m->phrase >= 0) {
        uint32_t nsamples = m->speech_n[(int)m->phrase];

        if (m->j + 528u <= 8u * nsamples)
            m->j += 528u;
        else
            m->phrase = -1;
    }
    /* 2. this frame's 52xx commands, in order: a playable one restarts its phrase. */
    for (i = 0; i < ns; i++) {
        int c = speech[i];

        if (c >= 1 && c <= 15 && m->speech_n[c - 1] > 0) {
            m->phrase = (int8_t)(c - 1);
            m->j = 0;
            m->started = m->phrase;
        }
    }
    /* 3. channel C is the kit's sample DAC while a phrase is current. */
    reserved = (m->phrase >= 0);

    /* voices(): 20-bit WSG frequency per voice; volume at $15/$1A/$1F. */
    for (ch = 0; ch < 3; ch++) {
        uint32_t f = (ch == 0) ? m->wsg[0x10] : 0;

        for (i = 0; i < 4; i++)
            f += (uint32_t)m->wsg[ch * 5 + 0x11 + i] << (4 * (i + 1));
        freq[ch] = f;
        vol[ch] = m->wsg[ch * 5 + 0x15];
        aud[ch] = (vol[ch] > 0 && f > 0);
    }

    for (ch = 0; ch < 3; ch++) {
        if (aud[ch]) {
            /* 1.5 MHz / (16 f) with f = freq * 96000 / 2^20, rounded half up. */
            uint32_t p = (2u * 1024000u + freq[ch]) / (2u * freq[ch]);

            if (p < 1)
                p = 1;
            if (p > 4095)
                p = 4095;
            m->period[ch] = (uint16_t)p;
            level[ch] = VOL[vol[ch]];
            mixer &= (uint8_t)~(1u << ch);
        }
    }

    if (reserved) {
        mixer |= 0x24;                  /* C's tone and noise off: the DAC owns C */
        level[2] = 0;
    }

    /* the three burst types play at once (the 54xx's three outputs), taking channels in the order A, B, C:
     * the first inaudible free channel, else the quietest free one (lowest index on a tie); a burst with no
     * channel left is silent this frame but its envelope still runs. */
    {
        int taken[3] = { 0, 0, 0 };
        int nch = reserved ? 2 : 3;
        int t;

        for (t = 0; t < 3; t++) {
            unsigned idx = m->burst_i[t];

            if (idx == 0xFF)
                continue;
            if (idx < ENVELOPE_LEN[t]) {
                int best = -1;

                if (t != 2)
                    boom = 1;
                else if (!boom)
                    noise_period = shot_noise[idx];

                for (ch = 0; ch < nch; ch++)
                    if (!taken[ch] && !aud[ch]) {
                        best = ch;
                        break;
                    }
                if (best < 0)
                    for (ch = 0; ch < nch; ch++)
                        if (!taken[ch] && (best < 0 || vol[ch] < vol[best]))
                            best = ch;
                if (best >= 0) {
                    taken[best] = 1;
                    mixer |= (uint8_t)(1u << best);
                    mixer &= (uint8_t)~(1u << (3 + best));
                    level[best] = ENVELOPE[t][idx];
                }
                m->burst_i[t] = (uint8_t)(idx + 1);
            } else {
                m->burst_i[t] = 0xFF;
            }
        }
    }

    for (ch = 0; ch < 3; ch++) {
        uint16_t p = m->period[ch];

        regs[ch * 2] = (uint8_t)(p & 0xFF);
        regs[ch * 2 + 1] = (uint8_t)(p >> 8);
    }
    regs[6] = noise_period;
    regs[7] = mixer;
    regs[8] = level[0];
    regs[9] = level[1];
    regs[10] = reserved ? 0xFF : level[2];   /* 0xFF = the caller must not write R10 */
}
