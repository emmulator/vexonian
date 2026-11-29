/* noise54.c -- the C port of tools/noise54.py's Noise54.frame(): the 54xx explosion/shot noise.
 *
 * An approximation, not an emulation. A 17-bit LFSR (seed 0x1FFFF, stepped once per output
 * sample) gives +/-AMP white noise; bursts A and B go through a first-order high-pass and two
 * first-order low-passes (H, L, Q14); burst C (the shot) through a 40 Hz high-pass, then three
 * band-passes in parallel summed with gains. A per-frame loudness table (ENV_A/B/C) and a per-burst
 * step shape it into the three sounds Bosconian plays. Three channels, one per burst type, played at
 * once and summed (a shot no longer cuts off an explosion), one shared LFSR. The state persists
 * across frames. Integer only. */
#include "noise54.h"

#define N54_AMP 8192

/* (H, L) in Q14 per channel: a first-order high-pass, then two first-order low-passes (tools/noise54.py):
 * A 253 / 279 Hz, B 278 / 302 Hz */
static const int32_t FILTER_H[2] = { 15590, 15514 };
static const int32_t FILTER_L[2] = { 873, 943 };

/* Burst C (the shot), refitted 2026-11-27 to MAME's isolated shots (tools/noise54.py): a 40 Hz high-pass,
 * then three band-passes in parallel summed with Q14 gains; the sum has the old chain's RMS, so ENV_C is
 * unchanged. SHOT_BP is (b0, a1, a2) per band-pass: y = (b0 * (x - x2) - a1 * y1 - a2 * y2) >> 14. */
#define SHOT_H 16256
static const int32_t SHOT_BP[3][3] = { { 339, -31541, 15707 }, { 179, -31112, 16027 }, { 489, -26709, 15406 } };
static const int32_t SHOT_G[3] = { 13964, 24701, 9421 };

/* loudness per frame, measured from MAME's 54xx-only track of session 2 (scaled by 3/4 for three channels) */
static const int16_t ENV_A[108] = {
    3330, 8433, 13397, 12626, 11670, 13890, 13212, 13643, 13135, 13044, 13135, 14261, 15417, 15093, 13921,
    13166, 14044, 13011, 12857, 11224, 10407, 11070, 10807, 11809, 11269, 10545, 11701, 12349, 9928, 10838,
    11131, 9976, 10160, 9450, 8479, 9589, 8741, 8927, 7709, 10375, 9774, 9142, 8618, 9512, 8710, 8541, 8279,
    5874, 6274, 6274, 6322, 5905, 6984, 6398, 6475, 6444, 6444, 6414, 5782, 6105, 5535, 5104, 4455, 4903, 4687,
    4780, 5273, 4501, 4132, 4117, 3962, 4656, 3808, 4085, 3546, 3206, 3762, 3376, 3699, 3593, 3470, 3484, 3576,
    3438, 3470, 3685, 3593, 3084, 2498, 2652, 2328, 2605, 2574, 2559, 2375, 2451, 2544, 2467, 2405, 2574, 2235,
    2097, 1896, 1866, 2005, 1896, 1881, 1712
};

static const int16_t ENV_B[128] = {
    3360, 5431, 7123, 5253, 5835, 8130, 7850, 8097, 7727, 8287, 8366, 9363, 10393, 10818, 10572, 9597, 10751,
    10707, 10135, 8589, 8646, 9161, 8869, 9620, 8298, 8601, 8881, 9956, 8388, 8814, 9374, 9430, 9385, 8792,
    8321, 8512, 8176, 8478, 7570, 11199, 9967, 9307, 8982, 10012, 8814, 9385, 9060, 6115, 6238, 6586, 6080,
    5824, 6753, 6563, 7156, 7078, 6653, 6540, 6058, 6697, 5925, 5297, 5018, 5219, 4928, 5320, 5611, 4793, 4055,
    4110, 4256, 5074, 4043, 4435, 3875, 3517, 4144, 3607, 3786, 3988, 3886, 3830, 3808, 3808, 3651, 3886, 3752,
    3069, 2598, 2620, 2330, 2711, 2677, 2609, 2453, 2632, 2688, 2643, 2620, 2811, 2430, 2251, 1960, 2028, 2151,
    2095, 2028, 1837, 1557, 1490, 1568, 1457, 1557, 1231, 1534, 1434, 1243, 1478, 1422, 1299, 1221, 1266, 1288,
    1343, 1254, 1153, 1378, 1321
};

static const int16_t ENV_C[29] = {
    741, 961, 1085, 1078, 1068, 1078, 1084, 1067, 1017, 862, 856, 850, 850, 848, 842, 834, 740, 681, 695, 680,
    682, 663, 663, 564, 521, 561, 551, 535, 516
};

static const int16_t *const ENV[3] = { ENV_A, ENV_B, ENV_C };
static const int ENV_LEN[3] = { 108, 128, 29 };

void noise54_init(struct noise54 *n)
{
    n->lfsr = 0x1FFFFu;
    n->u = 0;
    for (int k = 0; k < 3; k++) {
        n->hp[k] = n->l1[k] = n->l2[k] = 0;
        n->bq[k][0] = n->bq[k][1] = n->bq[k][2] = n->bq[k][3] = 0;
        n->step[k] = -1;         /* not playing */
    }
    n->skip = 0;
}

int noise54_command(struct noise54 *n, uint8_t b)
{
    if (n->skip) {
        n->skip--;
        return -1;
    }
    unsigned hi = b >> 4;
    if (hi == 1 || hi == 2 || hi == 5) {
        int k = hi == 1 ? 0 : hi == 2 ? 1 : 2;
        n->step[k] = 0;
        return k;
    }
    if (hi == 3 || hi == 4) n->skip = 4;
    else if (hi == 6) n->skip = 5;
    return -1;
}

void noise54_frame(struct noise54 *n, const uint8_t *cmds, int ncmds, int32_t *out)
{
    int32_t env[3];
    for (int k = 0; k < 3; k++) env[k] = n->step[k] >= 0 ? ENV[k][n->step[k]] : 0;
    uint32_t s = n->lfsr;
    int32_t up = n->u;

    for (int i = 0; i < N54_FRAME_SAMPLES; i++) {
        s = (s >> 1) | (((s ^ (s >> 3)) & 1u) << 16);
        const int32_t u = (s & 1u) ? N54_AMP : -N54_AMP;
        int32_t v = 0;
        for (int k = 0; k < 2; k++) {
            n->hp[k] = (FILTER_H[k] * (n->hp[k] + u - up)) >> 14;
            n->l1[k] += (FILTER_L[k] * (n->hp[k] - n->l1[k])) >> 14;
            n->l2[k] += (FILTER_L[k] * (n->l1[k] - n->l2[k])) >> 14;
            v += (n->l2[k] * env[k]) >> 10;
        }
        /* burst C: high-pass, then the three band-passes in parallel (state kept in l2[2] as the output) */
        n->hp[2] = (SHOT_H * (n->hp[2] + u - up)) >> 14;
        const int32_t x = n->hp[2];
        int32_t c = 0;
        for (int j = 0; j < 3; j++) {
            int32_t *q = n->bq[j];       /* x1, x2, y1, y2 */
            const int32_t y = (SHOT_BP[j][0] * (x - q[1]) - SHOT_BP[j][1] * q[2] - SHOT_BP[j][2] * q[3]) >> 14;
            q[1] = q[0];
            q[0] = x;
            q[3] = q[2];
            q[2] = y;
            c += SHOT_G[j] * y;
        }
        n->l2[2] = c >> 14;
        v += (n->l2[2] * env[2]) >> 10;
        up = u;
        out[i] = v;
    }
    n->lfsr = s;
    n->u = up;

    int playing[3], started[3] = { 0, 0, 0 };
    for (int k = 0; k < 3; k++) playing[k] = n->step[k] >= 0;
    for (int i = 0; i < ncmds; i++) {
        int k = noise54_command(n, cmds[i]);
        if (k >= 0) started[k] = 1;
    }
    for (int k = 0; k < 3; k++)
        if (playing[k] && !started[k] && ++n->step[k] >= ENV_LEN[k]) n->step[k] = -1;
}

int16_t noise54_mix(int16_t wsg, int32_t noise)
{
    int32_t v = (((int32_t)wsg * 21) >> 5) + noise;
    if (v < -32768) v = -32768;
    if (v > 32767) v = 32767;
    return (int16_t)v;
}
