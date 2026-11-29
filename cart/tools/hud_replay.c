/* hud_replay.c -- desktop replay for the P1-7b HUD and playfield text.
 *
 *     build/hud_replay FRAMES.txt PAL.bin LUT.bin OUT.txt [landscape]
 *
 * PAL.bin is the 32-byte bos1-6.6b colour PROM, LUT.bin the 256-byte bos1-5.4m lookup.  Reads the
 * frames.txt written by tools/vector_frame.py --export (V, R and B records) and writes, for every
 * frame,
 *     F <frame>
 *     S x0 y0 x1 y1 brightness
 * in canvas pixels with two decimals, the same shape as tools/hud.py's output.  The optional 5th
 * argument `landscape` selects the 280 x 224 SCREEN HORIZONTAL layout (tools/hud.py --landscape).
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

#include "hud.h"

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

static int read_file(const char *path, uint8_t *buf, int n)
{
    FILE *fp = fopen(path, "rb");
    size_t got;

    if (!fp)
        return 0;
    got = fread(buf, 1, (size_t)n, fp);
    fclose(fp);
    return got == (size_t)n;
}

int main(int argc, char **argv)
{
    FILE *in, *out;
    static char line[9000];
    struct vex_frame f;
    uint8_t pal[32], lut[256];
    int have = 0;
    long frame = 0;
    int nb = 0;

    if (argc != 5 && !(argc == 6 && strcmp(argv[5], "landscape") == 0)) {
        fprintf(stderr, "usage: %s FRAMES.txt PAL.bin LUT.bin OUT.txt [landscape]\n", argv[0]);
        return 2;
    }
    if (!read_file(argv[2], pal, (int)sizeof pal) ||
        !read_file(argv[3], lut, (int)sizeof lut)) {
        fprintf(stderr, "cannot read %s or %s\n", argv[2], argv[3]);
        return 1;
    }
    hud_init(pal, lut);
    if (argc == 6)
        hud_set_layout(1);

    in = fopen(argv[1], "r");
    if (!in) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 1;
    }
    out = fopen(argv[4], "w");
    if (!out) {
        fprintf(stderr, "cannot open %s\n", argv[4]);
        fclose(in);
        return 1;
    }

    memset(&f, 0, sizeof f);
    while (fgets(line, sizeof line, in)) {
        if (line[0] == 'F') {
            if (have) {
                fprintf(out, "F %ld\n", frame);
                render_hud(&f, write_stroke, out);
            }
            frame = strtol(line + 2, NULL, 10);
            memset(&f, 0, sizeof f);
            nb = 0;
            have = 1;
        } else if (line[0] == 'V') {
            parse_vram(line + 2, f.vram);
        } else if (line[0] == 'R') {
            int sx = 0, sy = 0;

            if (sscanf(line + 2, "%d %d", &sx, &sy) == 2) {
                f.scrollx = (uint8_t)sx;
                f.scrolly = (uint8_t)sy;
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
        render_hud(&f, write_stroke, out);
    }

    fclose(in);
    fclose(out);
    return 0;
}
