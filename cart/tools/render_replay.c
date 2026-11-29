/* render_replay.c -- desktop replay for the P1-7 playfield renderer.
 *
 *     build/render_replay FRAMES.txt OUT.txt
 *
 * Reads the frames.txt written by tools/vector_frame.py --export and writes, for every frame,
 *     F <frame>
 *     S x0 y0 x1 y1 brightness
 * in arcade screen pixels with two decimals, the same shape as strokes.txt.
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

#include "render.h"

static void write_stroke(int32_t x0, int32_t y0, int32_t x1, int32_t y1,
                         uint8_t bright, void *user)
{
    FILE *fp = (FILE *)user;

    fprintf(fp, "S %.2f %.2f %.2f %.2f %u\n",
            (double)x0 / 16.0, (double)y0 / 16.0,
            (double)x1 / 16.0, (double)y1 / 16.0, (unsigned)bright);
}

static int hex_digit(int c)
{
    if (c >= '0' && c <= '9')
        return c - '0';
    if (c >= 'a' && c <= 'f')
        return c - 'a' + 10;
    if (c >= 'A' && c <= 'F')
        return c - 'A' + 10;
    return 0;
}

static void parse_vram(const char *p, uint8_t *vram)
{
    int i;

    for (i = 0; i < 0x1000; i++) {
        int hi = hex_digit((unsigned char)p[0]);
        int lo = hex_digit((unsigned char)p[1]);

        vram[i] = (uint8_t)((hi << 4) | lo);
        p += 2;
    }
}

int main(int argc, char **argv)
{
    FILE *in, *out;
    static char line[9000];
    struct vex_frame f;
    int have = 0;
    long frame = 0;
    int nsp = 0, nb = 0;

    if (argc != 3) {
        fprintf(stderr, "usage: %s FRAMES.txt OUT.txt\n", argv[0]);
        return 2;
    }
    in = fopen(argv[1], "r");
    if (!in) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 1;
    }
    out = fopen(argv[2], "w");
    if (!out) {
        fprintf(stderr, "cannot open %s\n", argv[2]);
        fclose(in);
        return 1;
    }

    memset(&f, 0, sizeof f);
    while (fgets(line, sizeof line, in)) {
        if (line[0] == 'F') {
            if (have) {
                fprintf(out, "F %ld\n", frame);
                render_scene(&f, write_stroke, out);
            }
            frame = strtol(line + 2, NULL, 10);
            memset(&f, 0, sizeof f);
            nsp = nb = 0;
            have = 1;
        } else if (line[0] == 'V') {
            parse_vram(line + 2, f.vram);
        } else if (line[0] == 'R') {
            int sx = 0, sy = 0;

            if (sscanf(line + 2, "%d %d", &sx, &sy) == 2) {
                f.scrollx = (uint8_t)sx;
                f.scrolly = (uint8_t)sy;
            }
        } else if (line[0] == 'P') {
            int code = 0, x = 0, y = 0, fx = 0, fy = 0, col = 0;

            if (sscanf(line + 2, "%d %d %d %d %d %d", &code, &x, &y, &fx, &fy, &col) == 6 &&
                nsp < 6) {
                f.spr[nsp].code = (uint8_t)code;
                f.spr[nsp].flipx = (uint8_t)fx;
                f.spr[nsp].flipy = (uint8_t)fy;
                f.spr[nsp].color = (uint8_t)col;
                f.spr[nsp].x = (int16_t)x;
                f.spr[nsp].y = (int16_t)y;
                nsp++;
            }
        } else if (line[0] == 'B') {
            int x = 0, y = 0;

            if (sscanf(line + 2, "%d %d", &x, &y) == 2 && nb < 12) {
                f.bx[nb] = (int16_t)x;
                f.by[nb] = (int16_t)y;
                nb++;
            }
        }
    }
    if (have) {
        fprintf(out, "F %ld\n", frame);
        render_scene(&f, write_stroke, out);
    }

    fclose(in);
    fclose(out);
    return 0;
}
