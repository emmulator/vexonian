/* ay_replay -- replay a vexsound log through the C AY mapping and write one
 * register line per arcade frame, exactly like tools/ay_frames.py.
 *
 *     build/ay_replay LOG.txt OUT.txt [SPEECH.bin]
 *
 * The log has `W <frame> <32 hex nibbles>`, `N <frame> <byte>` and
 * `S <frame> <byte>` lines. Without the optional raw 12 KB speech ROM the
 * S lines are ignored and the output is unchanged; with it, the 52xx phrases
 * are followed and a reserved frame prints `--` for R10 (0xFF: the kit's
 * sample DAC owns channel C). */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "ay_map.h"

#define SPEECH_ROM_BYTES 12288u

static int hexval(int c)
{
    if (c >= '0' && c <= '9')
        return c - '0';
    if (c >= 'a' && c <= 'f')
        return c - 'a' + 10;
    if (c >= 'A' && c <= 'F')
        return c - 'A' + 10;
    return -1;
}

int main(int argc, char **argv)
{
    FILE *f, *out;
    char line[512];
    unsigned long last = 0;
    unsigned long *counts = NULL, *starts = NULL, *cursor = NULL;
    unsigned long *scounts = NULL, *sstarts = NULL, *scursor = NULL;
    unsigned long total = 0, stotal = 0;
    uint8_t *wsg = NULL, *has_wsg = NULL, *noise = NULL, *speech = NULL;
    uint8_t srom[SPEECH_ROM_BYTES];
    const uint8_t *sromp = NULL;
    struct ay_map m;
    uint8_t regs[11];
    unsigned long i;
    int j;

    if (argc != 3 && argc != 4)
        return 2;

    f = fopen(argv[1], "r");
    if (!f) {
        perror(argv[1]);
        return 1;
    }
    if (argc == 4) {
        FILE *rf = fopen(argv[3], "rb");

        if (!rf) {
            perror(argv[3]);
            fclose(f);
            return 1;
        }
        if (fread(srom, 1, sizeof srom, rf) != sizeof srom) {
            fprintf(stderr, "%s: expected %u bytes\n", argv[3], (unsigned)sizeof srom);
            fclose(rf);
            fclose(f);
            return 1;
        }
        fclose(rf);
        sromp = srom;
    }

    /* first pass: the last frame in the log (any line kind counts) */
    while (fgets(line, sizeof(line), f)) {
        char kind;
        unsigned long fr;

        if (sscanf(line, " %c %lu", &kind, &fr) == 2 && fr > last)
            last = fr;
    }
    rewind(f);

    counts = calloc((size_t)last + 1, sizeof(*counts));
    starts = calloc((size_t)last + 1, sizeof(*starts));
    cursor = calloc((size_t)last + 1, sizeof(*cursor));
    scounts = calloc((size_t)last + 1, sizeof(*scounts));
    sstarts = calloc((size_t)last + 1, sizeof(*sstarts));
    scursor = calloc((size_t)last + 1, sizeof(*scursor));
    wsg = calloc((size_t)last + 1, 32);
    has_wsg = calloc((size_t)last + 1, 1);
    if (!counts || !starts || !cursor || !scounts || !sstarts || !scursor ||
        !wsg || !has_wsg) {
        fprintf(stderr, "out of memory\n");
        return 1;
    }

    /* second pass: WSG snapshots and per-frame noise / speech counts */
    while (fgets(line, sizeof(line), f)) {
        char kind;
        unsigned long fr;
        char hex[64];

        if (sscanf(line, " %c %lu", &kind, &fr) != 2)
            continue;
        if (kind == 'W') {
            if (sscanf(line, " W %lu %63s", &fr, hex) == 2 && strlen(hex) == 32) {
                for (j = 0; j < 32; j++) {
                    int v = hexval((unsigned char)hex[j]);

                    if (v < 0)
                        break;
                    wsg[fr * 32 + j] = (uint8_t)v;
                }
                if (j == 32)
                    has_wsg[fr] = 1;
            }
        } else if (kind == 'N') {
            counts[fr]++;
        } else if (kind == 'S') {
            scounts[fr]++;
        }
    }

    for (i = 0; i <= last; i++) {
        starts[i] = total;
        total += counts[i];
        sstarts[i] = stotal;
        stotal += scounts[i];
    }

    if (total > 0) {
        noise = malloc((size_t)total);
        if (!noise) {
            fprintf(stderr, "out of memory\n");
            return 1;
        }
    }
    if (stotal > 0) {
        speech = malloc((size_t)stotal);
        if (!speech) {
            fprintf(stderr, "out of memory\n");
            return 1;
        }
    }
    memcpy(cursor, starts, ((size_t)last + 1) * sizeof(*cursor));
    memcpy(scursor, sstarts, ((size_t)last + 1) * sizeof(*scursor));

    /* third pass: all noise and speech bytes, grouped by frame in file order */
    rewind(f);
    while (fgets(line, sizeof(line), f)) {
        char kind;
        unsigned long fr;
        unsigned int b;

        if (sscanf(line, " %c %lu", &kind, &fr) != 2)
            continue;
        if (kind == 'N' && sscanf(line, " N %lu %x", &fr, &b) == 2)
            noise[cursor[fr]++] = (uint8_t)b;
        else if (kind == 'S' && sscanf(line, " S %lu %x", &fr, &b) == 2)
            speech[scursor[fr]++] = (uint8_t)b;
    }
    fclose(f);

    ay_map_reset(&m);
    if (sromp)
        ay_map_speech_init(&m, sromp);
    out = fopen(argv[2], "w");
    if (!out) {
        perror(argv[2]);
        return 1;
    }
    for (i = 0; i <= last; i++) {
        const uint8_t *w = has_wsg[i] ? &wsg[i * 32] : NULL;
        const uint8_t *nz = counts[i] ? &noise[starts[i]] : NULL;
        const uint8_t *sp = scounts[i] ? &speech[sstarts[i]] : NULL;

        ay_map_frame(&m, w, nz, (int)counts[i], sp, (int)scounts[i], regs);
        fprintf(out, "%lu", i);
        for (j = 0; j < 11; j++) {
            if (sromp && j == 10 && regs[j] == 0xFF)
                fputs(" --", out);
            else
                fprintf(out, " %02x", regs[j]);
        }
        putc('\n', out);
    }
    fclose(out);

    free(speech);
    free(noise);
    free(scursor);
    free(sstarts);
    free(scounts);
    free(cursor);
    free(starts);
    free(counts);
    free(has_wsg);
    free(wsg);
    return 0;
}
