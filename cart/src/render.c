/* render.c -- P1-7: draw one Bosconian playfield frame as vector strokes.
 *
 * This follows tools/vector_frame.py scene() exactly: the same visibility tests, the same object
 * order (sprites, mine/asteroid tiles in index order, stations in index order, bullets), and the
 * same clip rule.  All rotation, flip and scale is baked into cart/src/art_tables.h; here we only
 * add whole-pixel offsets, so integer fixed point (1/16 pixel) is exact enough.
 */
#include "render.h"
#include "art_tables.h"

#define FIELD_PX 224
#define FIELD_FIX (FIELD_PX * 16)

static int32_t imax(int32_t a, int32_t b) { return a > b ? a : b; }
static int32_t imin(int32_t a, int32_t b) { return a < b ? a : b; }

/* Exact form of the reference clip test.  a and b are rounded 1/16 coordinates; e0a/e0b and
 * e224a/e224b are the exact signs at the 0 and 224 edges (see tools/art_to_c.py).  A tiny
 * negative that rounds to 0 must still count as outside. */
static int clip_axis(int32_t a, int32_t b, int8_t e0a, int8_t e0b,
                     int8_t e224a, int8_t e224b)
{
    int32_t hi = a > b ? a : b;
    int32_t lo = a < b ? a : b;

    if (hi < 0)
        return 1;
    if (hi == 0) {
        if (a == 0 && e0a >= 0)
            return 0;
        if (b == 0 && e0b >= 0)
            return 0;
        return 1;
    }
    if (lo > FIELD_FIX)
        return 1;
    if (lo == FIELD_FIX) {
        if (a == FIELD_FIX && e224a <= 0)
            return 0;
        if (b == FIELD_FIX && e224b <= 0)
            return 0;
        return 1;
    }
    return 0;
}

/* one art set, translated by (ox, oy) in 1/16 pixel; clips and emits every segment */
static void emit_set(const art_set *s, int32_t ox, int32_t oy,
                     vex_stroke_fn out, void *user, int *count)
{
    uint8_t r;

    if (!s->nruns)
        return;
    for (r = 0; r < s->nruns; r++) {
        const art_run *run = &art_runs[s->runs[r]];
        const int16_t *p = art_pool + run->off;
        const int8_t *e0 = art_edge0 + run->off;
        const int8_t *e224 = art_edge224 + run->off;
        uint16_t k;

        for (k = 0; k + 1 < run->n; k++) {
            int32_t x0 = (int32_t)p[2 * k] + ox;
            int32_t y0 = (int32_t)p[2 * k + 1] + oy;
            int32_t x1 = (int32_t)p[2 * k + 2] + ox;
            int32_t y1 = (int32_t)p[2 * k + 3] + oy;

            if (clip_axis(x0, x1, e0[2 * k], e0[2 * k + 2],
                          e224[2 * k], e224[2 * k + 2]) ||
                clip_axis(y0, y1, e0[2 * k + 1], e0[2 * k + 3],
                          e224[2 * k + 1], e224[2 * k + 3]))
                continue;
            out(x0, y0, x1, y1, s->bright, user);
            (*count)++;
        }
    }
}

int render_station(int cx, int cy, vex_stroke_fn out, void *user)
{
    const art_station *a = &art_stations[63 * 4];
    int count = 0;

    emit_set(&a->lines, (int32_t)cx * 16, (int32_t)cy * 16, out, user, &count);
    emit_set(&a->eye, (int32_t)cx * 16, (int32_t)cy * 16, out, user, &count);
    return count;
}

static int visible_tile(const uint8_t *v, int i)
{
    return v[0x400 + i] != ART_BLANK && (v[0xC00 + i] & 0x3F) != 0;
}

/* top-left of tilemap cell (r, c) in screen pixels, wrapped near the visible area */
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

static int is_asteroid(int c)
{
    int i;

    for (i = 0; i < ART_ASTEROID_COUNT; i++)
        if (c == art_asteroid_codes[i])
            return 1;
    return 0;
}

/* A station is 72 x 64 px; the tile wrap (at 240) is for 8-px tiles. Of the station's copies 256 px apart, use
 * the one that puts more of its written (visible) block tiles on the field (vector_frame.py station_wrap()); only
 * a tile whose code belongs at its place in the block counts, so an asteroid in the box can't outvote the station.
 * A tile partly on the field counts: with only whole tiles, a station down to its last half-hidden tiles scored
 * 0 at every copy and was drawn at the far edge (console 2026-12-01). Returns how many are on the field there;
 * 0 means nothing of it shows and it is not drawn. */
static int tile_fits(int c, int a, int b)
{
    uint16_t off = art_station_offsets[c].off;
    uint8_t t, n = art_station_offsets[c].n;

    for (t = 0; t < n; t++)
        if (art_station_offs[2 * (off + t)] == a && art_station_offs[2 * (off + t) + 1] == b)
            return 1;
    return 0;
}

static int h_tile_fits(int c, int a, int b)
{
    uint16_t off = art_h_station_offsets[c].off;
    uint8_t t, n = art_h_station_offsets[c].n;

    for (t = 0; t < n; t++)
        if (art_h_station_offs[2 * (off + t)] == a && art_h_station_offs[2 * (off + t) + 1] == b)
            return 1;
    return 0;
}

#define MAX_STATIONS 128

/* A core tile seen alone is the half that is written: while a station comes in over an edge the game has drawn
 * only the near rows, and both halves of the core carry the same code at rest. Taking it for the first half put
 * the anchor one tile out for a few frames, and the station hopped 8 px at the edge and back (console video
 * 2026-12-01). The cells diagonal to the core say which half it is: the block has visible tiles there on the rows
 * just outside the core (the hub, which stays when a pod is shot) and an unwritten row has none: blanks, or stale
 * codes 0-3 in a colour that does not show. */
static int written(const uint8_t *v, int r, int c)
{
    return visible_tile(v, (r & 31) * 32 + (c & 31));
}

static int station_wrap(const uint8_t *v, int r0, int c0, int *cx, int *cy, int horiz)
{
    int bn = -1, bdx = 0, bdy = 0, dx, dy, a, b;
    int rows = horiz ? ART_H_ROWS : 8;
    int cols = horiz ? ART_H_COLS : 9;
    int ca = horiz ? ART_H_CORE_R : 3;
    int cb = horiz ? ART_H_CORE_C : 4;
    int ox = horiz ? 8 : 4;
    int oy = horiz ? 4 : 8;

    for (dx = -256; dx <= 256; dx += 256) {
        for (dy = -256; dy <= 256; dy += 256) {
            int n = 0;

            for (a = 0; a < rows; a++) {
                for (b = 0; b < cols; b++) {
                    int k = ((r0 + a) & 31) * 32 + ((c0 + b) & 31);
                    int x = *cx + dx - ox + (b - cb) * 8;
                    int y = *cy + dy - oy + (a - ca) * 8;

                    if (visible_tile(v, k) && x > -8 && x < FIELD_PX && y > -8 && y < FIELD_PX &&
                        (horiz ? h_tile_fits(v[0x400 + k], a, b) : tile_fits(v[0x400 + k], a, b)))
                        n++;
                }
            }
            if (n > bn || (n == bn && dx == 0 && dy == 0)) {
                bn = n; bdx = dx; bdy = dy;
            }
        }
    }
    *cx += bdx;
    *cy += bdy;
    return bn;   /* block tiles on the field at the chosen copy */
}

/* Do two station blocks share a cell on the 32 x 32 torus?  Each station's own block size
 * counts (vector_frame.py find_stations.overlap): vertical 8 x 9, horizontal 9 x 8. */
static int blocks_overlap(int r0, int c0, int f0, int r1, int c1, int f1)
{
    int hp = f0 ? ART_H_ROWS : 8, wp = f0 ? ART_H_COLS : 9;
    int hq = f1 ? ART_H_ROWS : 8, wq = f1 ? ART_H_COLS : 9;
    int dr = r1 - r0, dr2, dc = c1 - c0, dc2;

    if (dr < 0)
        dr += 32;
    dr2 = dr ? 32 - dr : 0;
    if (dc < 0)
        dc += 32;
    dc2 = dc ? 32 - dc : 0;
    return (dr < hp || dr2 < hq) && (dc < wp || dc2 < wq);
}

int render_scene(const struct vex_frame *f, vex_stroke_fn out, void *user)
{
    const uint8_t *v = f->vram;
    int count = 0;
    int i;

    /* sprites */
    for (i = 0; i < 6; i++) {
        const struct vex_sprite *s = &f->spr[i];
        int base, flip;
        const art_set *a;

        if (!s->color)
            continue;
        base = art_sprite_base[s->code];
        if (base < 0)
            continue;
        if (s->y <= 0 || s->y >= 240)
            continue;
        if (s->x <= -16 || s->x >= FIELD_PX)
            continue;
        flip = (s->flipx ? 1 : 0) | (s->flipy ? 2 : 0);
        if (art_leader_colour[s->color & 63] && art_leader_base[s->code] >= 0)
            base = art_leader_base[s->code];          /* the formation leader's own design */
        a = &art_sprites[base * 4 + flip];
        if (art_flash_colour[s->color & 63]) {        /* the one-frame hit flash: full brightness */
            art_set flash = *a;

            flash.bright = ART_FLASH_BRIGHT;
            emit_set(&flash, (int32_t)(s->x + 8) * 16, (int32_t)(s->y - 8) * 16, out, user, &count);
        } else {
            emit_set(a, (int32_t)(s->x + 8) * 16, (int32_t)(s->y - 8) * 16, out, user, &count);
        }
    }

    /* 2x2 tile objects: mines and asteroids (top-left tile of the group) */
    for (i = 0; i < 1024; i++) {
        int c, r, cc, x, y;
        const art_set *a;

        if (!visible_tile(v, i))
            continue;
        c = v[0x400 + i];
        if (art_tile_burst_of[c] >= 0) {
            /* a tile-layer explosion (pod / asteroid 2 x 2, cosmo-mine 4 x 4): its block's top-left code */
            int k = art_tile_burst_of[c], h = art_tile_burst_half[k];

            tile_screen(i / 32, i % 32, f->scrollx, f->scrolly, &x, &y);
            if (on_field(x + h, y + h, 8))
                emit_set(&art_tile_burst[k], (int32_t)(x + h) * 16, (int32_t)(y + h) * 16, out, user, &count);
            continue;
        }
        if (c == ART_MINE)
            a = &art_mine;
        else if (is_asteroid(c))
            a = &art_asteroid;
        else
            continue;
        r = i / 32;
        cc = i % 32;
        tile_screen(r, cc, f->scrollx, f->scrolly, &x, &y);
        if (!on_field(x + 8, y + 8, 8))
            continue;
        emit_set(a, (int32_t)(x + 8) * 16, (int32_t)(y + 8) * 16, out, user, &count);
    }

    /* the base explosion: an 8 x 8 tile block of four mirrored quarters in three stages (corner codes
     * art_station_burst_of: 64, 80, 96; each corner's flip bits say which corner it is);
     * anchored on its top-left cell from whichever corner is written, once per block (vector_frame.py scene) */
    {
        int16_t seen[16];
        int nseen = 0, k;

        for (i = 0; i < 1024; i++) {
            int b = v[0x400 + i], s = art_station_burst_of[b], r, c, r0, c0, x, y, cx, cy, dup = 0;

            if (s < 0 || !visible_tile(v, i))
                continue;
            r = i / 32;
            c = i % 32;
            /* the corner from its flip bits (0x40 left half, 0x80 bottom half), as tools/vector_frame.py */
            c0 = (v[0xC00 + i] & 0x40) ? c : ((c - 7) & 31);
            r0 = (v[0xC00 + i] & 0x80) ? ((r - 7) & 31) : r;
            for (k = 0; k < nseen; k++)
                if (seen[k] == r0 * 32 + c0)
                    dup = 1;
            if (dup || nseen >= 16)
                continue;
            seen[nseen++] = (int16_t)(r0 * 32 + c0);
            /* centred from the corner tile's own wrapped place (vector_frame.py): wrapping the centre at 240
             * put an explosion leaving the top or left edge on the far edge (console 2026-11-27) */
            tile_screen(r, c, f->scrollx, f->scrolly, &x, &y);
            cx = (v[0xC00 + i] & 0x40) ? x + 32 : x - 24;
            cy = (v[0xC00 + i] & 0x80) ? y - 24 : y + 32;
            if (on_field(cx, cy, 48))
                emit_set(&art_station_burst[s], (int32_t)cx * 16, (int32_t)cy * 16, out, user, &count);
        }
    }

    /* stations: vertical cores (tilemap index order), then vertical voted stations, then horizontal
     * cores (tilemap index order), then horizontal voted stations; votes >= 4, each accepted unless its
     * block overlaps a station accepted before it.  Voted stations have door stage 0. */
    {
        static int16_t vote[1024];      /* votes per anchor */
        static int16_t cand[1024];      /* candidate anchors, packed r0 * 32 + c0 */
        /* at most MAX_STATIONS kept: non-overlapping blocks fit ~14 in the 32 x 32 map, the power-on RAM test's noise
         * raises 17; 4096 entries cost 20 KB and overflowed the cart's RAM by 14.7 KB */
        static int16_t anchor[MAX_STATIONS];    /* cores then accepted voted anchors, in acceptance order */
        static int8_t anchor_door[MAX_STATIONS];
        static int8_t anchor_h[MAX_STATIONS];   /* facing: 0 vertical, 1 horizontal */
        int nstations = 0, ncand = 0, j;
        uint32_t seen[32] = { 0 };      /* 1024 bits, core anchor dedupe */

        for (i = 0; i < 1024; i++) {
            int c = v[0x400 + i];
            int door = art_door_stage[c];
            int r, cc, r0, c0, idx;

            if (door < 0 || !visible_tile(v, i))
                continue;
            r = i / 32;
            cc = i % 32;
            if (art_door_stage[v[0x400 + (((r - 1) & 31) * 32 + cc)]] >= 0)
                continue;  /* lower half of the core: use the upper tile */
            r0 = (r - 3) & 31;
            c0 = (cc - 4) & 31;
            /* alone, with the block's tiles below it and none above: the lower half (see written()) */
            if (art_door_stage[v[0x400 + (((r + 1) & 31) * 32 + cc)]] < 0 &&
                (written(v, r + 1, cc - 1) || written(v, r + 1, cc + 1)) &&
                !written(v, r - 1, cc - 1) && !written(v, r - 1, cc + 1))
                r0 = (r - 4) & 31;
            idx = r0 * 32 + c0;
            if (seen[idx >> 5] & (1u << (idx & 31)))
                continue;
            seen[idx >> 5] |= 1u << (idx & 31);
            if (nstations >= MAX_STATIONS)
                continue;
            anchor[nstations] = (int16_t)idx;
            anchor_door[nstations] = (int8_t)door;
            anchor_h[nstations] = 0;
            nstations++;
        }

        /* one vote per visible table tile at every block offset it can occupy */
        for (i = 0; i < 1024; i++)
            vote[i] = 0;
        for (i = 0; i < 1024; i++) {
            int c;
            uint16_t off;
            uint8_t n, t;

            if (!visible_tile(v, i))
                continue;
            c = v[0x400 + i];
            off = art_station_offsets[c].off;
            n = art_station_offsets[c].n;
            for (t = 0; t < n; t++) {
                int r0 = (i / 32 - art_station_offs[2 * (off + t)]) & 31;
                int c0 = (i % 32 - art_station_offs[2 * (off + t) + 1]) & 31;

                vote[r0 * 32 + c0]++;
            }
        }

        /* candidates: >= 4 votes, sorted by votes descending then anchor ascending */
        for (i = 0; i < 1024; i++)
            if (vote[i] >= 4)
                cand[ncand++] = (int16_t)i;
        for (i = 1; i < ncand; i++) {
            int16_t key = cand[i];
            int vk = vote[key];

            j = i - 1;
            while (j >= 0 && (vote[cand[j]] < vk ||
                              (vote[cand[j]] == vk && cand[j] > key))) {
                cand[j + 1] = cand[j];
                j--;
            }
            cand[j + 1] = key;
        }

        /* accept unless its block overlaps a station accepted before it */
        for (i = 0; i < ncand; i++) {
            int a = cand[i];
            int r0 = a / 32, c0 = a % 32;
            int ok = 1;

            for (j = 0; j < nstations; j++) {
                if (blocks_overlap(r0, c0, 0, anchor[j] / 32, anchor[j] % 32, anchor_h[j])) {
                    ok = 0;
                    break;
                }
            }
            if (!ok)
                continue;
            if (nstations >= MAX_STATIONS)
                continue;
            anchor[nstations] = (int16_t)a;
            anchor_door[nstations] = 0;
            anchor_h[nstations] = 0;
            nstations++;
        }

        /* horizontal cores: H_CORE_TILES at row 4, cols 3-4; the left tile of the pair is used */
        for (i = 0; i < 1024; i++) {
            int c = v[0x400 + i];
            int r, cc, r0, c0, ok = 1;

            if (!art_h_core[c] || !visible_tile(v, i))
                continue;
            r = i / 32;
            cc = i % 32;
            if (art_h_core[v[0x400 + r * 32 + ((cc - 1) & 31)]])
                continue;  /* right half of the core: use the left tile */
            r0 = (r - 4) & 31;
            c0 = (cc - 3) & 31;
            /* alone, with the block's tiles to its right and none to its left: the right half */
            if (!art_h_core[v[0x400 + r * 32 + ((cc + 1) & 31)]] &&
                (written(v, r - 1, cc + 1) || written(v, r + 1, cc + 1)) &&
                !written(v, r - 1, cc - 1) && !written(v, r + 1, cc - 1))
                c0 = (cc - 4) & 31;
            for (j = 0; j < nstations; j++) {
                if (blocks_overlap(r0, c0, 1, anchor[j] / 32, anchor[j] % 32, anchor_h[j])) {
                    ok = 0;
                    break;
                }
            }
            if (!ok)
                continue;
            if (nstations >= MAX_STATIONS)
                continue;
            anchor[nstations] = (int16_t)(r0 * 32 + c0);
            anchor_door[nstations] = (int8_t)(art_h_core[c] - 1);   /* art_h_core = door stage + 1 */
            anchor_h[nstations] = 1;
            nstations++;
        }

        /* horizontal votes: only H_VOTE_CODES vote, using H_TILE_OFFSETS */
        for (i = 0; i < 1024; i++)
            vote[i] = 0;
        for (i = 0; i < 1024; i++) {
            int c;
            uint16_t off;
            uint8_t n, t;

            if (!visible_tile(v, i))
                continue;
            c = v[0x400 + i];
            if (!art_h_vote[c])
                continue;
            off = art_h_station_offsets[c].off;
            n = art_h_station_offsets[c].n;
            for (t = 0; t < n; t++) {
                int r0 = (i / 32 - art_h_station_offs[2 * (off + t)]) & 31;
                int c0 = (i % 32 - art_h_station_offs[2 * (off + t) + 1]) & 31;

                vote[r0 * 32 + c0]++;
            }
        }

        ncand = 0;
        for (i = 0; i < 1024; i++)
            if (vote[i] >= 4)
                cand[ncand++] = (int16_t)i;
        for (i = 1; i < ncand; i++) {
            int16_t key = cand[i];
            int vk = vote[key];

            j = i - 1;
            while (j >= 0 && (vote[cand[j]] < vk ||
                              (vote[cand[j]] == vk && cand[j] > key))) {
                cand[j + 1] = cand[j];
                j--;
            }
            cand[j + 1] = key;
        }

        for (i = 0; i < ncand; i++) {
            int a = cand[i];
            int r0 = a / 32, c0 = a % 32;
            int ok = 1;

            for (j = 0; j < nstations; j++) {
                if (blocks_overlap(r0, c0, 1, anchor[j] / 32, anchor[j] % 32, anchor_h[j])) {
                    ok = 0;
                    break;
                }
            }
            if (!ok)
                continue;
            if (nstations >= MAX_STATIONS)
                continue;
            anchor[nstations] = (int16_t)a;
            anchor_door[nstations] = 0;
            anchor_h[nstations] = 1;
            nstations++;
        }

        /* draw: cores in index order, then voted stations in acceptance order */
        for (j = 0; j < nstations; j++) {
            int r0 = anchor[j] / 32, c0 = anchor[j] % 32;
            int door = anchor_door[j];
            int horiz = anchor_h[j];
            int podbits = 0, x, y, cx, cy;
            const art_station *a;
            int k2, p;

            for (k2 = 0; k2 < 6; k2++) {
                int pr = horiz ? art_h_pods[k2][0] : art_vert_pods[k2][0];
                int pc = horiz ? art_h_pods[k2][1] : art_vert_pods[k2][1];
                int a2, b2;

                if (horiz) {
                    int seen = 0, intact = 1;

                    for (a2 = 0; a2 < 2; a2++) {
                        for (b2 = 0; b2 < 2; b2++) {
                            int cell = ((r0 + pr + a2) & 31) * 32 + ((c0 + pc + b2) & 31);
                            int want = art_h_intact[pr + a2][pc + b2];

                            if (visible_tile(v, cell)) {
                                seen = 1;
                                if (!want || want != v[0x400 + cell])
                                    intact = 0;
                            }
                        }
                    }
                    if (seen && intact)
                        podbits |= 1 << k2;
                } else {
                    int codes[4];
                    int ncodes = 0;
                    int intact;

                    for (a2 = 0; a2 < 2; a2++) {
                        for (b2 = 0; b2 < 2; b2++) {
                            int cell = ((r0 + pr + a2) & 31) * 32 + ((c0 + pc + b2) & 31);

                            if (visible_tile(v, cell))
                                codes[ncodes++] = v[0x400 + cell];
                        }
                    }
                    intact = ncodes > 0;
                    for (p = 0; p < ncodes; p++) {
                        if (codes[p] >= ART_FRAG_LO && codes[p] <= ART_FRAG_HI) {
                            intact = 0;
                            break;
                        }
                    }
                    if (intact)
                        podbits |= 1 << k2;
                }
            }

            if (horiz) {
                tile_screen((r0 + ART_H_CORE_R) & 31, (c0 + ART_H_CORE_C) & 31,
                            f->scrollx, f->scrolly, &x, &y);
                cx = x + 8;
                cy = y + 4;
            } else {
                tile_screen((r0 + 3) & 31, (c0 + 4) & 31, f->scrollx, f->scrolly, &x, &y);
                cx = x + 4;
                cy = y + 8;
            }
            /* none of its tiles on the field: left over in the hidden margin, or wholly past the edge: not shown */
            if (station_wrap(v, r0, c0, &cx, &cy, horiz) == 0)
                continue;
            if (!on_field(cx, cy, 48))
                continue;
            a = horiz ? &art_stations_h[podbits * 4 + door] : &art_stations[podbits * 4 + door];
            emit_set(&a->lines, (int32_t)cx * 16, (int32_t)cy * 16, out, user, &count);
            emit_set(&a->wreck, (int32_t)cx * 16, (int32_t)cy * 16, out, user, &count);
            emit_set(&a->eye, (int32_t)cx * 16, (int32_t)cy * 16, out, user, &count);
        }
    }

    /* bullets in the playfield */
    for (i = 0; i < 12; i++) {
        int32_t x = f->bx[i];
        int32_t y = (int32_t)f->by[i] - 16;

        if (x >= 0 && x < FIELD_PX && y >= 0 && y < FIELD_PX) {
            int32_t x0 = (x + 2) * 16;
            int32_t y0 = (y + 1) * 16;
            int32_t x1 = (x + 2) * 16;
            int32_t y1 = (y + 3) * 16;

            if (imax(x0, x1) < 0 || imin(x0, x1) > FIELD_FIX ||
                imax(y0, y1) < 0 || imin(y0, y1) > FIELD_FIX)
                continue;
            out(x0, y0, x1, y1, 127, user);
            count++;
        }
    }

    return count;
}
