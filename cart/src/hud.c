/* hud.c -- P1-7b/P1-11: draw the HUD strip and the playfield text as vector strokes.
 *
 * This follows tools/hud.py frame_strokes() exactly: field_text() first (visible font tiles of the
 * playfield tilemap, clipped like render.c), then hud() (the panel rows, the message block, the
 * remaining ships, the radar box, stations and dots).  The font is the UVMC2 kit's 4x6 stroke font
 * (sdk/uvm2-sdk/uvm2_font.h), read straight from the kit; the only tables are the lean glyphs below
 * and the HUD ship icons in cart/src/art_tables.h.  All coordinates are 1/16 pixel: portrait (the
 * default) on the 224 x 280 canvas, landscape (hud_set_layout(1), SCREEN HORIZONTAL) on 280 x 224.
 */
#include "hud.h"
#include "art_tables.h"
#include "uvm2_font.h"

#include <stddef.h>

#define FIX 16
#define FIELD_PX 224
#define ADV 6

#define LEFT 4
#define MID 98         /* centred between the left column (4-52) and the radar (192-220): 46 px gaps */
#define RADAR_X 192     /* hud.py RADAR x; the box is 28 px wide, 4 px from the right edge */
#define ROW_1UP 230
#define ROW_SCORE 238
#define ROW_HILABEL 250
#define ROW_HI 258
#define ROW_MSG 230
#define ROW_SHIPS 274
#define ROW_ROUND 268

#define B_TEXT 96
#define B_SCORE 112
#define B_MSG 127
#define B_BAR 64
#define B_BOX 48
#define B_STATION 96
#define B_DOT 127
#define B_SHIP 96
#define B_FIELDTEXT 100
#define B_TITLE 127

static uint8_t hud_vis[64];
static uint8_t hud_contrast[64];   /* pen 0 and pen 3 differ (tools/hud.py title_contrast) */
static int hud_landscape;
static int hud_text_no_1up;          /* 1: render_hud_text without the 1UP row; -1: only the 1UP row */          /* 0 = portrait (default), 1 = landscape (SCREEN HORIZONTAL) */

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

/* top-left of tilemap cell (r, c) in screen pixels, wrapped near the visible area (vector_frame.tile_screen) */
static void tile_screen(int r, int c, int sx, int sy, int *x, int *y)
{
    int xx = (c * 8 - sx) % 256;
    int yy = (r * 8 - sy - 16) % 256;

    if (xx < 0)
        xx += 256;
    if (yy < 0)
        yy += 256;
    if (xx > 240)
        xx -= 256;
    if (yy > 240)
        yy -= 256;
    *x = xx;
    *y = yy;
}

static int on_field(int x, int y, int margin)
{
    return -margin <= x && x <= FIELD_PX + margin &&
           -margin <= y && y <= FIELD_PX + margin;
}

/* the character a font tile shows: 0-9, then A-Z; $26 is the hyphen; -1 for anything else */
static int tile_char(int code)
{
    if (code < 10)
        return '0' + code;
    if (code < 36)
        return 'A' + (code - 10);
    if (code == 0x26)
        return '-';
    return -1;
}

/* (code, colour) of the panel tile in row r, display column c (0 = left) */
static void panel(const uint8_t *v, int r, int c, int *code, int *col)
{
    int i = r * 32 + ((c + 4) & 7);

    *code = v[i];
    *col = v[0x800 + i] & 0x3F;
}

/* Line-saving glyphs on top of the kit font (tools/hud.py FONT_LEAN, proposal B, 2026-11-26), in the kit's
 * format (cmd 1 = move, 2 = draw; x, y in font units, y up) */
static const uint8_t font_lean_data[] = {
    1,0,0,2,0,6,2,4,6,2,4,3,2,0,3,2,4,0,   /* R */
    1,0,0,2,0,6,2,4,5,2,4,1,2,0,0,   /* D */
    1,0,0,2,0,6,2,4,6,2,4,3,2,0,3,   /* P */
    1,0,6,2,4,6,2,4,3,2,0,0,2,4,0,   /* 2 */
    1,4,6,2,0,6,2,0,0,2,4,0,2,4,3,   /* G */
};
static const struct { char ch; uint8_t off, len; } font_lean[] = {
    { 'R', 0, 18 },
    { 'D', 18, 15 },
    { 'P', 33, 15 },
    { '2', 48, 15 },
    { 'G', 63, 15 },
};

/* a character's strokes: the lean glyph if there is one, else the kit's; 0 if none */
static int font_glyph(int ch, const uint8_t **data)
{
    int idx = ch - UVM2_FONT_FIRST;
    int n = (int)(sizeof(uvm2_font_offset) / sizeof(uvm2_font_offset[0]));
    unsigned i;

    for (i = 0; i < sizeof(font_lean) / sizeof(font_lean[0]); i++)
        if (font_lean[i].ch == ch) {
            *data = font_lean_data + font_lean[i].off;
            return font_lean[i].len;
        }
    if (idx < 0 || idx >= n)
        return 0;
    *data = uvm2_font_data + uvm2_font_offset[idx];
    return uvm2_font_length[idx];
}

/* emit one glyph in the 8 x 8 cell whose top-left is (x, y), 1 px per font unit; clip is the
 * playfield rule of vector_frame.clip_segments() (glyph points are whole pixels there) */
static void glyph(struct emit_ctx *c, int ch, int x, int y, uint8_t bright, int clip)
{
    const uint8_t *d = 0;
    int len = font_glyph(ch, &d), k;
    int px = 0, py = 0, have = 0;

    for (k = 0; k < len; k += 3) {
        int cmd = d[k];
        int nx = x + 2 + d[k + 1];
        int ny = y + 7 - d[k + 2];

        if (cmd == 1 || !have) {
            px = nx;
            py = ny;
            have = 1;
            continue;
        }
        if (!clip ||
            !((px > nx ? px : nx) < 0 || (px < nx ? px : nx) > FIELD_PX ||
              (py > ny ? py : ny) < 0 || (py < ny ? py : ny) > FIELD_PX))
            emit(c, px * FIX, py * FIX, nx * FIX, ny * FIX, bright);
        px = nx;
        py = ny;
    }
}

/* one panel row as glyphs at fixed cells; hidden tiles leave their cell empty */
static void text_row(struct emit_ctx *c, const uint8_t *v, int r, int x, int y,
                     int ncols, const char *word, uint8_t bright)
{
    int i;

    if (hud_row_begin)
        hud_row_begin();
    if (word) {
        for (i = 0; word[i] != '\0'; i++)
            glyph(c, (unsigned char)word[i], x + i * ADV, y, bright, 0);
        return;
    }
    for (i = 0; i < ncols; i++) {
        int code, col, ch;

        panel(v, r, i, &code, &col);
        ch = tile_char(code);
        if (ch >= 0 && hud_vis[col])
            glyph(c, ch, x + i * ADV, y, bright, 0);
    }
}

/* panel rows 8-11: labels with the CONDITION/FORMATION ligature tiles, bar tiles ($7D) as one line,
 * formation dots ($3D/$3E) as short strokes */
static void message_row(struct emit_ctx *c, const uint8_t *v, int r, int x, int y)
{
    int code[8], vis[8];
    int i, anyvis = 0;
    int first_bar = -1, last_bar = -1;

    if (hud_row_begin)
        hud_row_begin();
    for (i = 0; i < 8; i++) {
        int col;

        panel(v, r, i, &code[i], &col);
        vis[i] = hud_vis[col];
        if (vis[i])
            anyvis = 1;
    }
    if (r == 8 && anyvis) {
        char head[6];

        for (i = 0; i < 5; i++) {
            int ch = tile_char(code[i]);

            head[i] = (char)(ch < 0 ? '?' : ch);
        }
        head[5] = '\0';
        if (head[0] == 'C' && head[1] == 'O' && head[2] == 'N' && head[3] == 'D') {
            text_row(c, v, r, x, y, 8, "CONDITION", B_TEXT);
            return;
        }
        if (head[0] == 'F' && head[1] == 'O' && head[2] == 'R' && head[3] == 'M' && head[4] == 'A') {
            text_row(c, v, r, x, y, 8, "FORMATION", B_TEXT);
            return;
        }
    }
    for (i = 0; i < 8; i++) {
        if (code[i] == 0x7D && vis[i]) {
            if (first_bar < 0)
                first_bar = i;
            last_bar = i;
        }
    }
    if (first_bar >= 0) {
        int32_t yf = (int32_t)y * FIX + 56;   /* y + 3.5 px */

        emit(c, (int32_t)(x + first_bar * ADV) * FIX, yf,
             (int32_t)(x + (last_bar + 1) * ADV) * FIX, yf, B_BAR);
    }
    for (i = 0; i < 8; i++) {
        if ((code[i] == 0x3D || code[i] == 0x3E) && vis[i]) {
            int32_t cx = (int32_t)(x + i * ADV + 3) * FIX;
            int32_t yf = (int32_t)y * FIX + 56;

            emit(c, cx - FIX, yf, cx + FIX, yf, B_MSG);
        }
    }
    text_row(c, v, r, x, y, 8, NULL, B_MSG);
}

/* the HUD ship icon (pre-scaled, around its centre), translated by (ox, oy) in 1/16 pixel */
static void emit_art(struct emit_ctx *c, const art_set *s, int32_t ox, int32_t oy)
{
    uint8_t r;

    for (r = 0; r < s->nruns; r++) {
        const art_run *run = &art_runs[s->runs[r]];
        const int16_t *p = art_pool + run->off;
        uint16_t k;

        for (k = 0; k + 1 < run->n; k++)
            emit(c, (int32_t)p[2 * k] + ox, (int32_t)p[2 * k + 1] + oy,
                 (int32_t)p[2 * k + 2] + ox, (int32_t)p[2 * k + 3] + oy, s->bright);
    }
}

/* one segment in 1/16 px, dropped when entirely off the playfield (tools/hud.py clipped()) */
static void emit_clip(struct emit_ctx *c, int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t bright)
{
    if ((x0 > x1 ? x0 : x1) < 0 || (x0 < x1 ? x0 : x1) > FIELD_PX * FIX ||
        (y0 > y1 ? y0 : y1) < 0 || (y0 < y1 ? y0 : y1) > FIELD_PX * FIX)
        return;
    emit(c, x0, y0, x1, y1, bright);
}

/* a font character scaled: font unit (gx, gy) at (ox + gx * sx, oy - gy * sy), all in 1/16 px; only segments
 * wholly on the field */
static void big_glyph(struct emit_ctx *c, int ch, int32_t ox, int32_t oy, int32_t sx, int32_t sy, uint8_t bright)
{
    const uint8_t *d = 0;
    int len = font_glyph(ch, &d), k, have = 0;
    int32_t px = 0, py = 0;

    for (k = 0; k < len; k += 3) {
        int cmd = d[k];
        int32_t nx = ox + d[k + 1] * sx;
        int32_t ny = oy - d[k + 2] * sy;

        if (cmd == 1 || !have) {
            px = nx;
            py = ny;
            have = 1;
            continue;
        }
        /* only segments wholly on the field (tools/hud.py title_lines) */
        if (px >= 0 && px <= FIELD_PX * FIX && nx >= 0 && nx <= FIELD_PX * FIX &&
            py >= 0 && py <= FIELD_PX * FIX && ny >= 0 && ny <= FIELD_PX * FIX)
            emit(c, px, py, nx, ny, bright);
        px = nx;
        py = ny;
    }
}

/* the attract title (tools/hud.py title_lines): the game's name in the HUD font, 3.25 x 9 px per font unit,
 * twice 1.5 px apart, each letter placed by its own tile column (x unwrapped), shown while one of its letter
 * tiles (37) is in a colour where it stands out from the fill (hud_contrast) */
#define TITLE_ROW 18
#define TITLE_COL 2
#define TITLE_PITCH 22
static int title(struct emit_ctx *c, const struct vex_frame *f)
{
    static const char word[] = "BOSCONIAN";
    /* per-letter shift in 1/16 px for equal gaps between the letters (tools/hud.py TITLE_DX) */
    static const int16_t title_dx[] = { 0, -32, -13, 6, 26, 46, 13, -20, 0 };
    const uint8_t *v = f->vram;
    int k, n = 0;

    /* only the real title (141 tiles 37/126 in rows 8-18; the high-score screen's lettering has a few: hud.py) */
    for (k = 8 * 32; k < 19 * 32; k++)
        n += v[0x400 + k] == 37 || v[0x400 + k] == 126;
    if (n < 64)
        return 0;
    for (k = 0; word[k]; k++) {
        int left = 4 + TITLE_PITCH * k;
        int c0 = TITLE_COL + left / 8, sub = left % 8, r, cc, shown = 0, x, y;

        for (r = TITLE_ROW - 6; r <= TITLE_ROW && !shown; r++) {
            for (cc = c0; cc < c0 + 4; cc++) {
                int i = r * 32 + (cc & 31), col = v[0xC00 + i] & 0x3F;

                if (v[0x400 + i] == 37 && hud_contrast[col]) {
                    shown = 1;
                    break;
                }
            }
        }
        if (!shown)
            continue;
        tile_screen(TITLE_ROW, c0 & 31, f->scrollx, f->scrolly, &x, &y);
        x = (c0 * 8 - f->scrollx) & 255;   /* not wrapped: it slides in from the right through the hidden 32 px */
        big_glyph(c, word[k], (int32_t)(x + sub) * FIX + title_dx[k], (int32_t)(y + 8) * FIX, 52, 9 * FIX, B_TITLE);   /* 3.25 x 9 px a unit, once */
    }
    return 1;
}

/* the high-score screen's big block digits (tools/hud.py big_score): the HI-SCORE readout's digits in the HUD
 * font, 4 x 5.25 px a unit, one per equal slot across the block-pixel tiles' area */
static void big_score(struct emit_ctx *c, const struct vex_frame *f)
{
    const uint8_t *v = f->vram;
    int r, cc, n = 0, r0 = 32, r1 = -1, c0 = 32, c1 = -1, k, nd = 0, x, y;
    int32_t slot, oy;
    char dg[8];

    for (r = 8; r < 25; r++)
        for (cc = 0; cc < 32; cc++) {
            int i = r * 32 + cc, t = v[0x400 + i];

            if ((t == 37 || t == 54 || t == 56 || t == 57 || t == 125 || t == 126) && hud_vis[v[0xC00 + i] & 0x3F]) {
                n++;
                if (r < r0) r0 = r;
                if (r > r1) r1 = r;
                if (cc < c0) c0 = cc;
                if (cc > c1) c1 = cc;
            }
        }
    if (n < 8)
        return;
    for (k = 0; k < 8; k++) {
        int code, col;

        panel(v, 3, k, &code, &col);
        if (code < 10 && hud_vis[col])
            dg[nd++] = (char)('0' + code);
    }
    if (!nd)
        return;
    tile_screen(r0, c0, f->scrollx, f->scrolly, &x, &y);
    slot = (int32_t)(c1 - c0 + 1) * 128 / nd;
    oy = (int32_t)(y + (r1 - r0 + 1) * 8) * FIX - 8;
    for (k = 0; k < nd; k++)
        big_glyph(c, dg[k], (int32_t)x * FIX + k * slot + (slot - 256) / 2, oy, 64, 84, B_TITLE);
}

/* visible font tiles of the playfield tilemap (attract text, READY, GAME OVER, ...), the copyright line's
 * sign (40), full stop (52) and maker's name (41, the first of its 7 logo tiles), then the attract title */
static void field_text(struct emit_ctx *c, const struct vex_frame *f)
{
    const uint8_t *v = f->vram;
    int i;

    for (i = 0; i < 1024; i++) {
        int code = v[0x400 + i];
        int col = v[0xC00 + i] & 0x3F;
        int r, cc, x, y;
        int32_t X, Y;

        if (!col || !hud_vis[col] || !(code < 36 || code == 0x26 || code == 40 || code == 41 || code == 52))
            continue;
        r = i / 32;
        cc = i % 32;
        tile_screen(r, cc, f->scrollx, f->scrolly, &x, &y);
        if (!on_field(x + 4, y + 4, 8))
            continue;
        X = (int32_t)x * FIX;
        Y = (int32_t)y * FIX;
        if (code < 36 || code == 0x26) {      /* 0x26: the hyphen (COSMO-MINE) */
            glyph(c, tile_char(code), x, y, B_FIELDTEXT, 1);
        } else if (code == 40) {
            emit_clip(c, X + 64, Y + 8, X + 120, Y + 64, B_FIELDTEXT);
            emit_clip(c, X + 120, Y + 64, X + 64, Y + 120, B_FIELDTEXT);
            emit_clip(c, X + 64, Y + 120, X + 8, Y + 64, B_FIELDTEXT);
            emit_clip(c, X + 8, Y + 64, X + 64, Y + 8, B_FIELDTEXT);
            emit_clip(c, X + 88, Y + 40, X + 40, Y + 40, B_FIELDTEXT);
            emit_clip(c, X + 40, Y + 40, X + 40, Y + 88, B_FIELDTEXT);
            emit_clip(c, X + 40, Y + 88, X + 88, Y + 88, B_FIELDTEXT);
        } else if (code == 52) {
            emit_clip(c, X + 64, Y + 104, X + 64, Y + 120, B_FIELDTEXT);
        } else {
            static const char maker[] = "NAMCO";
            int k;

            for (k = 0; maker[k]; k++)
                glyph(c, maker[k], x + 12 + 6 * k, y, B_FIELDTEXT, 1);
        }
    }
    if (!title(c, f))
        big_score(c, f);
}

/* the HUD strip below the playfield (portrait), in tools/hud.py hud() order */
static void hud_strip_portrait(struct emit_ctx *c, const struct vex_frame *f)
{
    const uint8_t *v = f->vram;
    int i, k, ships;

    if (hud_text_no_1up <= 0)
        text_row(c, v, 4, LEFT, ROW_1UP, 3, NULL, B_TEXT);
    if (hud_text_no_1up < 0)
        return;
    text_row(c, v, 5, LEFT, ROW_SCORE, 8, NULL, B_SCORE);
    text_row(c, v, 2, LEFT, ROW_HILABEL, 8, NULL, B_TEXT);
    text_row(c, v, 3, LEFT, ROW_HI, 8, NULL, B_SCORE);
    for (k = 0; k < 4; k++)
        message_row(c, v, 8 + k, MID, ROW_MSG + 8 * k);
    text_row(c, v, 29, MID, ROW_ROUND, 8, NULL, B_TEXT);

    /* remaining ships: one icon per visible $30 tile in row 26 */
    ships = 0;
    for (i = 0; i < 8; i++) {
        int code, col;

        panel(v, 26, i, &code, &col);
        if (code == 0x30 && hud_vis[col])
            ships++;
    }
    for (i = 0; i < ships; i++)
        emit_art(c, &art_hud_ship, (int32_t)(LEFT + 4 + 12 * i) * FIX, (int32_t)ROW_SHIPS * FIX);
}

/* the portrait radar: box, stations, dots */
static void hud_radar_portrait(struct emit_ctx *c, const struct vex_frame *f)
{
    const uint8_t *v = f->vram;
    int i, k;

    /* radar: box, stations, dots. The panel's 64 x 112 map at 7/16 (hud.py RADAR = RADAR_X, 227, 28, 49): in 1/16
     * pixel, x = RADAR_X * 16 + (sx - 224) * 7 and y = 227 * 16 + (sy - 80) * 7, exact. */
    if (hud_radar_begin)
        hud_radar_begin();   /* the box too: it came out askew (console, 2026-11-26) */
    emit(c, RADAR_X * FIX, 227 * FIX, (RADAR_X + 28) * FIX, 227 * FIX, B_BOX);
    emit(c, (RADAR_X + 28) * FIX, 227 * FIX, (RADAR_X + 28) * FIX, 276 * FIX, B_BOX);
    emit(c, (RADAR_X + 28) * FIX, 276 * FIX, RADAR_X * FIX, 276 * FIX, B_BOX);
    emit(c, RADAR_X * FIX, 276 * FIX, RADAR_X * FIX, 227 * FIX, B_BOX);

    for (k = 12; k < 26; k++) {
        for (i = 0; i < 8; i++) {
            int code, col;
            int32_t xf, yf;

            panel(v, k, i, &code, &col);
            if (code != 0x27 || !hud_vis[col])
                continue;
            /* radar_xy(224 + c * 8 + 4, r * 8 - 12) */
            xf = RADAR_X * FIX + (i * 8 + 4) * 7;
            yf = 227 * FIX + (k * 8 - 12 - 80) * 7;
            emit(c, xf - FIX, yf - FIX, xf + FIX, yf + FIX, B_STATION);   /* a small x: 2 lines */
            emit(c, xf - FIX, yf + FIX, xf + FIX, yf - FIX, B_STATION);
        }
    }

    if (hud_radar_end)
        hud_radar_end();

    for (i = 0; i < 12; i++) {
        int32_t sx = (int32_t)f->bx[i] + 2;
        int32_t sy = (int32_t)f->by[i] - 14;
        int32_t xf, yf;

        if (!(sx >= 224 && sx < 288 && sy >= 80 && sy < 192))
            continue;
        xf = RADAR_X * FIX + (sx - 224) * 7;
        yf = 227 * FIX + (sy - 80) * 7;
        emit(c, xf - 8, yf, xf + 8, yf, B_DOT);
    }
}

/* landscape (SCREEN HORIZONTAL, tools/hud.py L_*): a 280 x 224 canvas, the panel in the 56 px column right
 * of the playfield, every element on the arcade's own panel row (row r at y = 8 r - 16); the radar is the
 * panel's 64 x 112 map at 7/8 (56 x 98, 4 x the portrait radar's area), station marks and dots 1.5 / 0.75 px,
 * ship icons at 3/4.  Every coordinate is exact in 1/16 px. */
#define L_TEXT_X 226
#define L_MSG_X 225
#define L_RADAR_X 224
#define L_RADAR_Y 87
#define L_RADAR_W 56
#define L_RADAR_H 98
#define L_SHIP_X 232
#define L_SHIP_DX 14
#define L_SHIP_Y 198
/* tools/hud.py L_ROW / L_MSG_DY: the top block spread, ROUND lifted (console 2026-11-27) */
#define L_ROW2 2
#define L_ROW3 13
#define L_ROW4 28
#define L_ROW5 39
#define L_ROW29 209
#define L_MSG_DY 3
#define L_STATION 24    /* 1.5 px */
#define L_DOT 12        /* 0.75 px */

static void hud_strip_landscape(struct emit_ctx *c, const struct vex_frame *f)
{
    const uint8_t *v = f->vram;
    int i, k, ships;

    if (hud_text_no_1up <= 0)
        text_row(c, v, 4, L_TEXT_X, L_ROW4, 3, NULL, B_TEXT);
    if (hud_text_no_1up < 0)
        return;
    text_row(c, v, 5, L_TEXT_X, L_ROW5, 8, NULL, B_SCORE);
    text_row(c, v, 2, L_TEXT_X, L_ROW2, 8, NULL, B_TEXT);
    text_row(c, v, 3, L_TEXT_X, L_ROW3, 8, NULL, B_SCORE);
    for (k = 0; k < 4; k++)
        message_row(c, v, 8 + k, L_MSG_X, 8 * (8 + k) - 16 + L_MSG_DY);
    text_row(c, v, 29, L_TEXT_X, L_ROW29, 8, NULL, B_TEXT);

    /* remaining ships: one icon per visible $30 tile in row 26 */
    ships = 0;
    for (i = 0; i < 8; i++) {
        int code, col;

        panel(v, 26, i, &code, &col);
        if (code == 0x30 && hud_vis[col])
            ships++;
    }
    for (i = 0; i < ships; i++)
        emit_art(c, &art_hud_ship_l, (int32_t)(L_SHIP_X + L_SHIP_DX * i) * FIX,
                 (int32_t)L_SHIP_Y * FIX);
}

/* the landscape radar: box, stations, dots */
static void hud_radar_landscape(struct emit_ctx *c, const struct vex_frame *f)
{
    const uint8_t *v = f->vram;
    int i, k;

    /* radar: box, stations, dots. x = 224 * 16 + (sx - 224) * 14 and y = 87 * 16 + (sy - 80) * 14, exact */
    if (hud_radar_begin)
        hud_radar_begin();
    emit(c, L_RADAR_X * FIX, L_RADAR_Y * FIX,
         (L_RADAR_X + L_RADAR_W) * FIX, L_RADAR_Y * FIX, B_BOX);
    emit(c, (L_RADAR_X + L_RADAR_W) * FIX, L_RADAR_Y * FIX,
         (L_RADAR_X + L_RADAR_W) * FIX, (L_RADAR_Y + L_RADAR_H) * FIX, B_BOX);
    emit(c, (L_RADAR_X + L_RADAR_W) * FIX, (L_RADAR_Y + L_RADAR_H) * FIX,
         L_RADAR_X * FIX, (L_RADAR_Y + L_RADAR_H) * FIX, B_BOX);
    emit(c, L_RADAR_X * FIX, (L_RADAR_Y + L_RADAR_H) * FIX,
         L_RADAR_X * FIX, L_RADAR_Y * FIX, B_BOX);

    for (k = 12; k < 26; k++) {
        for (i = 0; i < 8; i++) {
            int code, col;
            int32_t xf, yf;

            panel(v, k, i, &code, &col);
            if (code != 0x27 || !hud_vis[col])
                continue;
            /* radar_xy(224 + c * 8 + 4, r * 8 - 12): 7/8 of a panel px = 14/16 */
            xf = L_RADAR_X * FIX + (i * 8 + 4) * 14;
            yf = L_RADAR_Y * FIX + (k * 8 - 12 - 80) * 14;
            emit(c, xf - L_STATION, yf - L_STATION, xf + L_STATION, yf + L_STATION, B_STATION);
            emit(c, xf - L_STATION, yf + L_STATION, xf + L_STATION, yf - L_STATION, B_STATION);
        }
    }

    if (hud_radar_end)
        hud_radar_end();

    for (i = 0; i < 12; i++) {
        int32_t sx = (int32_t)f->bx[i] + 2;
        int32_t sy = (int32_t)f->by[i] - 14;
        int32_t xf, yf;

        if (!(sx >= 224 && sx < 288 && sy >= 80 && sy < 192))
            continue;
        xf = L_RADAR_X * FIX + (sx - 224) * 14;
        yf = L_RADAR_Y * FIX + (sy - 80) * 14;
        emit(c, xf - L_DOT, yf, xf + L_DOT, yf, B_DOT);
    }
}

static void hud_strip(struct emit_ctx *c, const struct vex_frame *f)
{
    if (hud_landscape) {
        hud_strip_landscape(c, f);
        hud_radar_landscape(c, f);
    } else {
        hud_strip_portrait(c, f);
        hud_radar_portrait(c, f);
    }
}

void (*hud_row_begin)(void);
void (*hud_radar_begin)(void);
void (*hud_radar_end)(void);

void hud_init(const uint8_t pal[32], const uint8_t lut[256])
{
    int c, p;

    for (c = 0; c < 64; c++) {
        int any = 0;

        for (p = 0; p < 4; p++) {
            int idx = lut[c * 4 + p] & 0x0F;

            if (pal[idx | 0x10] != 0) {
                any = 1;
                break;
            }
        }
        hud_vis[c] = (uint8_t)any;
        hud_contrast[c] = (uint8_t)((pal[(lut[c * 4] & 0x0F) | 0x10] != 0) != (pal[(lut[c * 4 + 3] & 0x0F) | 0x10] != 0));
    }
}

void hud_set_layout(int landscape)
{
    hud_landscape = landscape ? 1 : 0;
}

/* the three parts of render_hud, in its order: render_hud = render_hud_field + render_hud_text + render_hud_radar */
int render_hud_field(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    struct emit_ctx c;

    c.out = out;
    c.user = user;
    c.count = 0;
    field_text(&c, f);
    return c.count;
}

/* the 1UP row alone: it blinks, so the cart draws it live and caches the rest (render_hud_text_rest) */
int render_hud_1up(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    int n;

    hud_text_no_1up = -1;                    /* the strip draws its 1UP row and stops */
    n = render_hud_text(f, out, user);
    hud_text_no_1up = 0;
    return n;
}

int render_hud_text_rest(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    int n;

    hud_text_no_1up = 1;
    n = render_hud_text(f, out, user);
    hud_text_no_1up = 0;
    return n;
}

int render_hud_text(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    struct emit_ctx c;

    c.out = out;
    c.user = user;
    c.count = 0;
    if (hud_landscape)
        hud_strip_landscape(&c, f);
    else
        hud_strip_portrait(&c, f);
    return c.count;
}

int render_hud_radar(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    struct emit_ctx c;

    c.out = out;
    c.user = user;
    c.count = 0;
    if (hud_landscape)
        hud_radar_landscape(&c, f);
    else
        hud_radar_portrait(&c, f);
    return c.count;
}

/* everything render_hud_text_rest reads: the panel tiles (code and colour) of its rows and the layout. Equal keys,
 * equal strokes (hud_vis and the font are fixed after hud_init). FNV-1a. */
uint32_t hud_text_key(const struct vex_frame *f)
{
    static const uint8_t rows[] = { 2, 3, 5, 8, 9, 10, 11, 26, 29 };   /* not 4: render_hud_text_rest */
    uint32_t h = 2166136261u ^ (uint32_t)hud_landscape;
    unsigned k;
    int i;

    for (k = 0; k < sizeof rows; k++)
        for (i = 0; i < 8; i++) {
            int code, col;

            panel(f->vram, rows[k], i, &code, &col);
            h = (h ^ (uint32_t)code) * 16777619u;
            h = (h ^ (uint32_t)col) * 16777619u;
        }
    return h;
}

int render_hud(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    struct emit_ctx c;

    c.out = out;
    c.user = user;
    c.count = 0;
    field_text(&c, f);
    hud_strip(&c, f);
    return c.count;
}
