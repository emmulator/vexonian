/* hiscore.c -- the arcade's BEST 5 table and HI-SCORE kept on the SD card (P1-11).
 *
 * The board had no battery: the names at $8BC5, the five scores and the HI-SCORE tiles in panel row 3 were
 * reset at power-off. They live in .conf/VEXONIAN.HI:
 *     "VXHI", then 5 entries (3 name tile codes, 3 BCD score bytes, 1ST first), then the 16-bit sum of
 *     bytes 0-33, low byte first.
 * Once the game has written its ROM defaults, the file is restored if it is valid. From then on a table
 * that differs from the last one read or written is written back after it has stayed the same for 250
 * Vectrex frames (5 s), so an untouched table never rewrites the card. */
#include <stdint.h>
#include <string.h>
#include "hiscore.h"

#define RAM_LO       0x7800u
#define OFF_NAMES    (0x8BC5u - RAM_LO)   /* 5 x 3 tile codes, 1ST first */
#define OFF_HI_CODE  (0x8060u - RAM_LO)   /* panel row 3: display column c at (c + 4) & 7 */
#define OFF_HI_COL   (0x8860u - RAM_LO)

/* 1ST-4TH are consecutive, 5TH is elsewhere (0x8BF4 is something else) */
static const uint16_t score_off[5] = {
    0x8BE4u - RAM_LO, 0x8BE8u - RAM_LO, 0x8BECu - RAM_LO, 0x8BF0u - RAM_LO, 0x885Cu - RAM_LO
};
static const uint8_t def_names[15] = {
    0x17, 0x34, 0x17, 0x0A, 0x34, 0x0A, 0x16, 0x34, 0x16, 0x0C, 0x34, 0x0C, 0x18, 0x34, 0x18
};
static const uint8_t def_hi_code[8] = { 0, 0, 0, 2, 0, 0, 0, 0 };
static const uint8_t def_hi_col[8]  = { 0x20, 0x20, 0x20, 0x22, 0x22, 0x22, 0x22, 0x22 };

#define FILE_LEN      36u
#define SUM_LEN       34u
#define STABLE_FRAMES 250u

static uint8_t  last[30];      /* names + the 3 BCD bytes of each score, as last read or written */
static uint8_t  pending[30];
static uint16_t stable;
static uint8_t  restored;

/* the saved table: 15 name bytes, then the 3 BCD bytes of 1ST..5TH (the 0x00 byte is not kept) */
static void table_read(const uint8_t *ram, uint8_t *t)
{
    unsigned k;

    memcpy(t, ram + OFF_NAMES, 15);
    for (k = 0; k < 5; k++)
        memcpy(t + 15 + 3 * k, ram + score_off[k] + 1, 3);
}

/* the ROM defaults the game itself writes at about Vectrex frame 950 */
static int at_defaults(const uint8_t *ram)
{
    unsigned c, k;

    if (memcmp(ram + OFF_NAMES, def_names, sizeof def_names) != 0) return 0;
    for (k = 0; k < 5; k++) {
        const uint8_t *s = ram + score_off[k];
        if (s[0] != 0x00 || s[1] != 0x02 || s[2] != 0x00 || s[3] != 0x00) return 0;
    }
    for (c = 0; c < 8; c++) {
        unsigned j = (c + 4u) & 7u;
        if (ram[OFF_HI_CODE + j] != def_hi_code[c]) return 0;
        /* the panel shows colour & $3F; the game stores $60/$62 for $20/$22 */
        if ((ram[OFF_HI_COL + j] & 0x3Fu) != def_hi_col[c]) return 0;
    }
    return 1;
}

static int file_valid(const uint8_t *b, uint32_t n)
{
    uint16_t sum = 0;
    unsigned i;

    if (n != FILE_LEN || memcmp(b, "VXHI", 4) != 0) return 0;
    for (i = 0; i < SUM_LEN; i++) sum = (uint16_t)(sum + b[i]);
    return b[34] == (uint8_t)(sum & 0xFFu) && b[35] == (uint8_t)(sum >> 8);
}

static void file_build(uint8_t *b, const uint8_t *t)
{
    uint16_t sum = 0;
    unsigned i, k;

    memcpy(b, "VXHI", 4);
    for (k = 0; k < 5; k++) {
        memcpy(b + 4 + 6 * k, t + 3 * k, 3);
        memcpy(b + 4 + 6 * k + 3, t + 15 + 3 * k, 3);
    }
    for (i = 0; i < SUM_LEN; i++) sum = (uint16_t)(sum + b[i]);
    b[34] = (uint8_t)(sum & 0xFFu);
    b[35] = (uint8_t)(sum >> 8);
}

/* the 3 BCD bytes of the 1ST score -> the 8 HI-SCORE digit cells, leading zeros hidden */
static void hi_from_bcd(uint8_t *ram, const uint8_t *bcd)
{
    uint8_t d[8];
    unsigned c, first = 0;

    d[0] = 0;
    d[1] = 0;
    for (c = 0; c < 3; c++) {
        d[2 + 2 * c] = (uint8_t)(bcd[c] >> 4);
        d[3 + 2 * c] = (uint8_t)(bcd[c] & 0x0Fu);
    }
    while (first < 8 && d[first] == 0) first++;
    for (c = 0; c < 8; c++) {
        unsigned j = (c + 4u) & 7u;
        ram[OFF_HI_CODE + j] = d[c];
        ram[OFF_HI_COL + j] = (uint8_t)(c < first ? 0x20 : 0x22);
    }
}

int hiscore_ready(void) { return restored; }

int hiscore_frame(uint8_t *ram, uint32_t *top_bcd)
{
    uint8_t cur[30];

    if (!restored) {
        uint8_t buf[FILE_LEN];
        uint32_t n;
        unsigned k;

        if (!at_defaults(ram)) return 0;
        restored = 1;
        table_read(ram, last);
        n = hiscore_file_read(buf, FILE_LEN);
        if (!file_valid(buf, n)) return 0;        /* missing, short or bad: leave it alone */
        for (k = 0; k < 5; k++) {
            memcpy(ram + OFF_NAMES + 3 * k, buf + 4 + 6 * k, 3);
            ram[score_off[k]] = 0x00;
            memcpy(ram + score_off[k] + 1, buf + 4 + 6 * k + 3, 3);
        }
        hi_from_bcd(ram, buf + 4 + 3);            /* 1ST is the HI-SCORE */
        table_read(ram, last);
        *top_bcd = ((uint32_t)buf[7] << 16) | ((uint32_t)buf[8] << 8) | buf[9];
        return 1;
    }

    table_read(ram, cur);
    if (memcmp(cur, last, sizeof cur) == 0) {
        stable = 0;
        return 0;
    }
    if (stable == 0 || memcmp(cur, pending, sizeof cur) != 0) {
        memcpy(pending, cur, sizeof cur);
        stable = 1;
        return 0;
    }
    if (++stable < STABLE_FRAMES) return 0;
    {
        uint8_t buf[FILE_LEN];
        file_build(buf, pending);
        if (hiscore_file_write(buf, FILE_LEN)) {
            memcpy(last, pending, sizeof last);
            stable = 0;
        } else {
            stable = 0;                           /* try again after another 250 stable frames */
        }
    }
    return 0;
}
