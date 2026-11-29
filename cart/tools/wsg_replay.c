/* wsg_replay.c -- build/wsg_replay PROM.bin LOG.txt OUT.raw
 *
 * The same samples as `python3 tools/wsg.py raw ROMS.zip LOG.txt OUT.raw`, with the same replay
 * order: the registers logged at frame 0 are in force for the first frame rendered, then every
 * frame f = 1 .. last renders with the registers in force and afterwards takes frame f's
 * registers if the log has any. Headerless little-endian int16. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "wsg.h"

#define MAX_FRAME_TOKENS 4

static int hexval(int c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* exactly the three-token lines of wsg.py's read_log(); returns 1 if the line has 3 fields */
static int three_tokens(const char *line, char *a, size_t asz, long *frame, char *b, size_t bsz)
{
    char extra[8];
    int n = sscanf(line, "%127s %ld %127s %7s", a, frame, b, extra);
    (void)asz;
    (void)bsz;
    return n == 3;
}

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "usage: %s PROM.bin LOG.txt OUT.raw\n", argv[0]);
        return 2;
    }
    uint8_t prom[256];
    FILE *pf = fopen(argv[1], "rb");
    if (!pf) { perror(argv[1]); return 1; }
    size_t got = fread(prom, 1, sizeof prom, pf);
    fclose(pf);
    if (got != sizeof prom) { fprintf(stderr, "%s: want 256 bytes\n", argv[1]); return 1; }

    FILE *lf = fopen(argv[2], "r");
    if (!lf) { perror(argv[2]); return 1; }
    char line[1024], t0[128], t2[128];
    long frame, last = 0;
    while (fgets(line, sizeof line, lf))
        if (three_tokens(line, t0, sizeof t0, &frame, t2, sizeof t2) && frame > last)
            last = frame;

    size_t nframes = (size_t)last + 1;
    uint8_t *regs = calloc(nframes, 32);
    uint8_t *have = calloc(nframes, 1);
    if (!regs || !have) { fprintf(stderr, "out of memory\n"); return 1; }
    rewind(lf);
    while (fgets(line, sizeof line, lf)) {
        if (!three_tokens(line, t0, sizeof t0, &frame, t2, sizeof t2)) continue;
        if (strcmp(t0, "W") != 0 || frame < 0 || (size_t)frame >= nframes) continue;
        uint8_t *r = regs + (size_t)frame * 32;
        for (int i = 0; i < 32; i++) {
            int h = hexval((unsigned char)t2[i]);
            if (h < 0) break;
            r[i] = (uint8_t)h;
        }
        have[frame] = 1;
    }
    fclose(lf);

    struct wsg g;
    wsg_init(&g, prom);
    if (have[0]) wsg_set_regs(&g, regs);

    FILE *of = fopen(argv[3], "wb");
    if (!of) { perror(argv[3]); return 1; }
    int16_t buf[WSG_FRAME_SAMPLES];
    uint8_t bytes[WSG_FRAME_SAMPLES * 2];
    for (long f = 1; f <= last; f++) {
        wsg_frame(&g, have[f] ? regs + (size_t)f * 32 : NULL, buf);
        for (int i = 0; i < WSG_FRAME_SAMPLES; i++) {
            bytes[2 * i] = (uint8_t)buf[i];
            bytes[2 * i + 1] = (uint8_t)((uint16_t)buf[i] >> 8);
        }
        if (fwrite(bytes, 1, sizeof bytes, of) != sizeof bytes) { perror(argv[3]); return 1; }
    }
    if (fclose(of) != 0) { perror(argv[3]); return 1; }
    free(regs);
    free(have);
    return 0;
}
