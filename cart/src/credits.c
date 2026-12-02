/* credits.c -- Vexonian's own title and credits pages, drawn with the UVMC2 kit's 4x6 stroke font.
 *
 * Eight static pages, 5 s each at 50 Hz, each with CREDITS_FOOTER at its foot (baseline y = 258).  Coordinates are 1/16 pixel of the 224 x 280 portrait
 * canvas, x right, y down (the same canvas as hud.c).  Glyphs come from the kit font exactly as
 * hud.c's glyph() reads them: cmd 1 moves the beam, cmd 2 draws; x 0-4 and y 0-6 font units, y up.
 * Lines are centred on x = 112; the block is centred on y = 140 with 16 px from one baseline to the
 * next.  Page 0's first line is 4 px wide and 9 px tall per font unit (24 px per character) at
 * brightness 127; every other line is 1 px per font unit at brightness 100.
 */
#include "credits.h"
#include "version.h"
#include "uvm2_font.h"

#include <stddef.h>

#define FIX             16                  /* 1/16 pixel */
#define CANVAS_CX       (112 * FIX)
#define CANVAS_CY       (140 * FIX)
#define LINE_STEP       (16 * FIX)          /* baseline to baseline */
#define ADV_UNITS       6                   /* font units per character cell */
#define GLYPH_LEFT      2                   /* font x offset of a glyph in its cell */
#define GLYPH_TOP       7                   /* font y offset of a cell's baseline */
#define BRIGHT_TEXT     100
#define BRIGHT_TITLE    127
#define TITLE_X_SCALE   4                   /* px per font unit, page 0 line 0 */
#define TITLE_Y_SCALE   9
#define FOOTER_BASE     (258 * FIX)         /* the footer's baseline */

#define PAGES           8
#define LINES_PER_PAGE  5
#define PAGE_CONTROLS   1                   /* its button lines are left-aligned as a block */

static const char *const page_lines[PAGES][LINES_PER_PAGE] = {
    { "VEXONIAN", "A VECTORIZED BOSCONIAN", "FOR THE UVMC2", "VERSION " VEX_VERSION },
    { "CONTROLS", "1 - FIRE", "2 - PAUSE", "3 - COIN", "4 - START" },
    { "JOHN EMMER", "OPUS 5.5", "DEEPSEEK 4.1 FLASH 1017", "GITHUB.COM/EMMULATOR/VEXONIAN" },
    { "UVMC2 SDK AND KIT", "BY DANI FERRER", "GITHUB.COM/TULLULAH", NULL },
    { "KICK START FROM", "CRAZY CLIMBER UVMC2", "BY NIGEL CARL HARRISON", NULL },
    { "MULTI-Z80 CPU EMULATOR BY", "NEIL BRADLEY", "(NEIL@SYNTHCOM.COM)", NULL },
    { "FATFS BY CHAN", "PUFF BY MARK ADLER", "AAE AND PICO SDK CODE", NULL },
    { "BOSCONIAN (C) 1981 NAMCO", "PLAYS YOUR OWN ROMSET", NULL, NULL },
};

struct emit_ctx {
    vex_stroke_fn out;
    void *user;
    int count;
};

static void emit(struct emit_ctx *c, int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t bright)
{
    c->out(x0, y0, x1, y1, bright, c->user);
    c->count++;
}

/* The kit's font has no '@', '(' or ')': the credit line MZ80's terms ask for, "(neil@synthcom.com)", showed with
 * three gaps (console 2026-11-28). Our own strokes for those three, in the font's format: cmd (1 move, 2 draw),
 * x 0-4, y 0-6 with y up. */
static const uint8_t extra_at[] = {
    1, 3, 2,  2, 1, 2,  2, 1, 4,  2, 3, 4,  2, 3, 2,  2, 4, 2,  2, 4, 5,  2, 3, 6,  2, 1, 6,  2, 0, 5,  2, 0, 1,
    2, 1, 0,  2, 4, 0,
};
static const uint8_t extra_open[]  = { 1, 3, 6,  2, 2, 5,  2, 2, 1,  2, 3, 0 };
static const uint8_t extra_close[] = { 1, 1, 6,  2, 2, 5,  2, 2, 1,  2, 1, 0 };

/* a character's strokes and their length in bytes (0: none) */
/* (noinline below: one copy of each helper. The pages are not hot and the cartridge has under 2 KB of RAM to spare) */
__attribute__((noinline)) static const uint8_t *glyph_data(int ch, int *len)
{
    int idx = ch - UVM2_FONT_FIRST;
    int n = (int)(sizeof(uvm2_font_offset) / sizeof(uvm2_font_offset[0]));

    if (ch == '@') { *len = (int)sizeof extra_at;    return extra_at; }
    if (ch == '(') { *len = (int)sizeof extra_open;  return extra_open; }
    if (ch == ')') { *len = (int)sizeof extra_close; return extra_close; }
    if (idx < 0 || idx >= n) { *len = 0; return uvm2_font_data; }
    *len = uvm2_font_length[idx];
    return uvm2_font_data + uvm2_font_offset[idx];
}

/* one glyph at cell top-left (x, y) in 1/16 pixel, scaled by (sx, sy) px per font unit */
__attribute__((noinline)) static void glyph(struct emit_ctx *c, int ch, int32_t x, int32_t y, int sx, int sy, uint8_t bright)
{
    int len, k;
    const uint8_t *d = glyph_data(ch, &len);
    int32_t px = 0, py = 0;
    int have = 0;

    for (k = 0; k < len; k += 3) {
        int cmd = d[k];
        int32_t nx = x + (GLYPH_LEFT + d[k + 1]) * sx * FIX;
        int32_t ny = y + (GLYPH_TOP - d[k + 2]) * sy * FIX;

        if (cmd == 1 || !have) {
            px = nx;
            py = ny;
            have = 1;
            continue;
        }
        emit(c, px, py, nx, ny, bright);
        px = nx;
        py = ny;
    }
}

/* font-unit bounding box of every point of a line (the points hud.c's glyph() walks) */
__attribute__((noinline)) static void line_metrics(const char *s, int *minx, int *maxx, int *miny, int *maxy)
{
    int i, any = 0;

    *minx = *maxx = *miny = *maxy = 0;
    for (i = 0; s[i] != '\0'; i++) {
        int len, k;
        const uint8_t *d = glyph_data((unsigned char)s[i], &len);

        for (k = 0; k < len; k += 3) {
            int gx = d[k + 1];
            int gy = d[k + 2];

            if (!any) {
                *minx = *maxx = gx;
                *miny = *maxy = gy;
                any = 1;
            } else {
                if (gx < *minx) *minx = gx;
                if (gx > *maxx) *maxx = gx;
                if (gy < *miny) *miny = gy;
                if (gy > *maxy) *maxy = gy;
            }
        }
    }
}

int credits_page_count(void)
{
    return PAGES;
}

const char *credits_line(int page, int line)
{
    if (page < 0 || page >= PAGES || line < 0 || line >= LINES_PER_PAGE)
        return NULL;
    return page_lines[page][line];
}

int credits_frame(int t, vex_stroke_fn out, void *user)
{
    struct emit_ctx c;
    int page, i, nlines = 0;
    int minx[LINES_PER_PAGE], maxx[LINES_PER_PAGE];
    int miny[LINES_PER_PAGE], maxy[LINES_PER_PAGE];
    int sx[LINES_PER_PAGE], sy[LINES_PER_PAGE];
    uint8_t bright[LINES_PER_PAGE];
    int len[LINES_PER_PAGE];
    int min_off = 0, max_off = 0, base;

    c.out = out;
    c.user = user;
    c.count = 0;

    page = (t / CREDITS_PAGE_FRAMES) % PAGES;
    if (page < 0)
        page += PAGES;

    for (i = 0; i < LINES_PER_PAGE; i++) {
        const char *s = page_lines[page][i];

        if (!s)
            break;
        len[i] = 0;
        while (s[len[i]] != '\0')
            len[i]++;
        line_metrics(s, &minx[i], &maxx[i], &miny[i], &maxy[i]);
        if (page == 0 && i == 0) {
            sx[i] = TITLE_X_SCALE;
            sy[i] = TITLE_Y_SCALE;
            bright[i] = BRIGHT_TITLE;
        } else {
            sx[i] = 1;
            sy[i] = 1;
            bright[i] = BRIGHT_TEXT;
        }
        nlines++;
    }
    if (nlines == 0)
        return 0;

    /* baseline i sits at base + i * 16 px; choose base so the block's stroke box is centred on y = 140 */
    for (i = 0; i < nlines; i++) {
        int top = i * LINE_STEP - maxy[i] * sy[i] * FIX;
        int bottom = i * LINE_STEP - miny[i] * sy[i] * FIX;

        if (i == 0 || top < min_off) min_off = top;
        if (i == 0 || bottom > max_off) max_off = bottom;
    }
    base = CANVAS_CY - (min_off + max_off) / 2;

    for (i = 0; i < nlines; i++) {
        const char *s = page_lines[page][i];
        int32_t x0, y0, span;
        int k;

        /* centre this line's stroke box on x = 112 */
        span = ((len[i] - 1) * ADV_UNITS + (maxx[i] - minx[i])) * sx[i] * FIX;
        x0 = CANVAS_CX - (GLYPH_LEFT + minx[i]) * sx[i] * FIX - span / 2;
        if (page == PAGE_CONTROLS && i > 0) {
            /* the four button lines share a left edge: where the longest of them would start if centred */
            int j, longest = 0;

            for (j = 1; j < nlines; j++)
                if (len[j] > longest) longest = len[j];
            x0 = CANVAS_CX - longest * ADV_UNITS * FIX / 2;
        }
        y0 = base + i * LINE_STEP - GLYPH_TOP * sy[i] * FIX;
        for (k = 0; k < len[i]; k++)
            glyph(&c, (unsigned char)s[k], x0 + k * ADV_UNITS * sx[i] * FIX, y0, sx[i], sy[i], bright[i]);
    }

    /* the footer, centred on x = 112 */
    {
        const char *s = CREDITS_FOOTER;
        int n = 0, fminx, fmaxx, fminy, fmaxy, k;
        int32_t x0, span;

        while (s[n] != '\0')
            n++;
        line_metrics(s, &fminx, &fmaxx, &fminy, &fmaxy);
        span = ((n - 1) * ADV_UNITS + (fmaxx - fminx)) * FIX;
        x0 = CANVAS_CX - (GLYPH_LEFT + fminx) * FIX - span / 2;
        for (k = 0; k < n; k++)
            glyph(&c, (unsigned char)s[k], x0 + k * ADV_UNITS * FIX, FOOTER_BASE - GLYPH_TOP * FIX, 1, 1, BRIGHT_TEXT);
    }
    return c.count;
}

int credits_message(const char *s, int row, vex_stroke_fn out, void *user)
{
    struct emit_ctx c;
    int n = 0, minx, maxx, miny, maxy, k;
    int32_t x0, span;

    c.out = out;
    c.user = user;
    c.count = 0;
    while (s[n] != '\0')
        n++;
    line_metrics(s, &minx, &maxx, &miny, &maxy);
    span = ((n - 1) * ADV_UNITS + (maxx - minx)) * FIX;
    x0 = CANVAS_CX - (GLYPH_LEFT + minx) * FIX - span / 2;
    for (k = 0; k < n; k++)
        glyph(&c, (unsigned char)s[k], x0 + k * ADV_UNITS * FIX, (row - GLYPH_TOP) * FIX, 1, 1, BRIGHT_TEXT);
    return c.count;
}
