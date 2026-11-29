/* star_replay.c -- starfield.py replay in C: REGS.txt -> OUT.txt (P1-9 starfield).
 *
 *     build/star_replay REGS.txt OUT.txt
 *
 * REGS.txt: one line per arcade frame, "<frame> <starcontrol> <starclr> <q4> <q5>" (decimal).
 * OUT.txt: for every frame "F <frame>", then one "S <x> <y> <colour>" per star in raster order. */
#include <stdio.h>
#include <stdint.h>
#include "starfield.h"

int main(int argc, char **argv)
{
    struct starfield sf;
    struct star stars[256];
    char line[256];
    FILE *in, *out;

    if (argc != 3) {
        fprintf(stderr, "usage: star_replay REGS.txt OUT.txt\n");
        return 2;
    }
    in = fopen(argv[1], "r");
    if (!in) {
        perror(argv[1]);
        return 1;
    }
    out = fopen(argv[2], "w");
    if (!out) {
        perror(argv[2]);
        fclose(in);
        return 1;
    }

    starfield_init();
    starfield_reset(&sf);
    while (fgets(line, sizeof line, in)) {
        unsigned f, sc, clr, q4, q5;
        int n, i;

        if (sscanf(line, "%u %u %u %u %u", &f, &sc, &clr, &q4, &q5) != 5) continue;
        fprintf(out, "F %u\n", f);
        n = starfield_frame(&sf, (uint8_t)sc, (uint8_t)clr, (uint8_t)q4, (uint8_t)q5, stars, 256);
        for (i = 0; i < n; i++)
            fprintf(out, "S %u %u %u\n", stars[i].x, stars[i].y, stars[i].colour);
    }

    fclose(in);
    fclose(out);
    return 0;
}
