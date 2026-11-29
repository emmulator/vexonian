/* frame_svg.c -- draw a `frame` dumped off the cart (tools/perfmon.py dump) with the cart's own renderer.
 *
 *     build/frame_svg FRAME.bin OUT.svg
 *
 * FRAME.bin is the raw struct vex_frame (render.h: bytes and int16s, the same layout on the cart and here).
 * Prints the stroke count, the scroll and the visible sprites; the SVG is in arcade screen pixels. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "render.h"

static void line(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b, void *user)
{
    fprintf((FILE *)user, "<line x1='%.2f' y1='%.2f' x2='%.2f' y2='%.2f' stroke='#bfe8ff' stroke-opacity='%.2f' "
            "stroke-width='0.6'/>\n", x0 / 16.0, y0 / 16.0, x1 / 16.0, y1 / 16.0, 0.35 + 0.65 * b / 127.0);
}

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: frame_svg FRAME.bin OUT.svg\n"); return 2; }
    static struct vex_frame f;
    FILE *in = fopen(argv[1], "rb");
    if (!in) { perror(argv[1]); return 1; }
    size_t n = fread(&f, 1, sizeof f, in);
    fclose(in);
    if (n != sizeof f) { fprintf(stderr, "%s: %zu bytes, want %zu\n", argv[1], n, sizeof f); return 1; }
    FILE *out = fopen(argv[2], "w");
    if (!out) { perror(argv[2]); return 1; }
    fprintf(out, "<svg xmlns='http://www.w3.org/2000/svg' viewBox='-16 -16 256 320' width='512' height='640'>"
                 "<rect x='-16' y='-16' width='256' height='320' fill='#05070a'/>\n");
    int k = render_scene(&f, line, out);
    fprintf(out, "</svg>\n");
    fclose(out);
    printf("strokes %d scroll %u %u\n", k, f.scrollx, f.scrolly);
    return 0;
}
