/* sound54_replay.c -- build/sound54_replay 54XX.bin LOG.txt OUT.raw
 *
 * The same samples as `python3 tools/sound54.py raw NAMCO54.zip LOG.txt OUT.raw`: the log's N
 * lines are the 54xx command bytes of each arcade frame, in order; every frame 0 .. last is
 * rendered (528 samples), with the command bytes delivered at their cycle positions inside the
 * frame. Headerless little-endian int16, clamped to +-32767/-32768 as the reference's raw does. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "sound54.h"

static int three_tokens(const char *line, char *a, long *frame, char *b)
{
    char extra[8];
    int n = sscanf(line, "%127s %ld %127s %7s", a, frame, b, extra);
    return n == 3;
}

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "usage: %s 54XX.bin LOG.txt OUT.raw\n", argv[0]);
        return 2;
    }

    uint8_t rom[1024];
    FILE *rf = fopen(argv[1], "rb");
    if (!rf) { perror(argv[1]); return 1; }
    if (fread(rom, 1, sizeof rom, rf) != sizeof rom) {
        fprintf(stderr, "%s: want 1024 bytes\n", argv[1]);
        fclose(rf);
        return 1;
    }
    fclose(rf);

    FILE *lf = fopen(argv[2], "r");
    if (!lf) { perror(argv[2]); return 1; }

    /* first pass: the reference's read_cmds: any three-token line moves `last`; the N lines
     * are the commands (frames 0 .. last are the ones rendered) */
    char line[1024], t0[128], t2[128];
    long frame, last = 0;
    size_t ncmd = 0;
    while (fgets(line, sizeof line, lf)) {
        if (!three_tokens(line, t0, &frame, t2)) continue;
        if (frame > last) last = frame;
        if (strcmp(t0, "N") == 0 && frame >= 0) ncmd++;
    }

    uint8_t **cmds = calloc((size_t)last + 1, sizeof *cmds);
    size_t *cnt = calloc((size_t)last + 1, sizeof *cnt);
    size_t *cap = calloc((size_t)last + 1, sizeof *cap);
    if (!cmds || !cnt || !cap) { fprintf(stderr, "out of memory\n"); return 1; }

    /* second pass: group the N commands by frame, keeping log order within a frame */
    rewind(lf);
    while (fgets(line, sizeof line, lf)) {
        if (!three_tokens(line, t0, &frame, t2)) continue;
        if (strcmp(t0, "N") != 0 || frame < 0 || frame > last) continue;
        if (cnt[frame] == cap[frame]) {
            size_t nc = cap[frame] ? cap[frame] * 2 : 8;
            uint8_t *nb = realloc(cmds[frame], nc);
            if (!nb) { fprintf(stderr, "out of memory\n"); return 1; }
            cmds[frame] = nb;
            cap[frame] = nc;
        }
        cmds[frame][cnt[frame]++] = (uint8_t)strtoul(t2, NULL, 16);
    }
    fclose(lf);
    (void)ncmd;

    struct sound54 s54;
    sound54_init(&s54, rom);

    FILE *of = fopen(argv[3], "wb");
    if (!of) { perror(argv[3]); return 1; }

    int32_t buf[S54_FRAME_SAMPLES];
    uint8_t bytes[S54_FRAME_SAMPLES * 2];
    for (long f = 0; f <= last; f++) {
        sound54_frame(&s54, cnt[f] ? cmds[f] : NULL, (int)cnt[f], buf);
        for (int i = 0; i < S54_FRAME_SAMPLES; i++) {
            int32_t v = buf[i];
            if (v < -32768) v = -32768;
            if (v > 32767) v = 32767;
            bytes[2 * i] = (uint8_t)v;
            bytes[2 * i + 1] = (uint8_t)((uint16_t)v >> 8);
        }
        if (fwrite(bytes, 1, sizeof bytes, of) != sizeof bytes) { perror(argv[3]); return 1; }
    }
    if (fclose(of) != 0) { perror(argv[3]); return 1; }
    for (long f = 0; f <= last; f++) free(cmds[f]);
    free(cmds);
    free(cnt);
    free(cap);
    return 0;
}
