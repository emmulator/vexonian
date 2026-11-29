/* noise_replay.c -- build/noise_replay raw LOG.txt OUT.raw
 *                   build/noise_replay mix PROM.bin LOG.txt OUT.raw
 *
 * The same samples as `python3 tools/noise54.py raw LOG.txt OUT.raw` (the noise alone) and
 * `python3 tools/noise54.py mix ROMS.zip LOG.txt OUT.raw` (the jack's mix of tools/wsg.py and
 * the noise), with the same replay order: frame 0's commands are taken before the first frame
 * rendered; then every frame f = 1 .. last renders with the state in force and afterwards takes
 * frame f's commands (and, for mix, frame f's WSG registers). Headerless little-endian int16;
 * the noise is clamped to int16 exactly as noise54.py's write_raw does. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "noise54.h"
#include "wsg.h"

static int hexval(int c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* exactly the three-token lines of noise54.py's read_log() / wsg.py's read_log(); returns 1 if the
 * line has 3 fields (a fourth token, or fewer, is ignored) */
static int three_tokens(const char *line, char *a, long *frame, char *b)
{
    char extra[8];
    int n = sscanf(line, "%127s %ld %127s %7s", a, frame, b, extra);
    return n == 3;
}

int main(int argc, char **argv)
{
    int do_mix;
    const char *prom_path = NULL, *log_path, *out_path;
    if (argc == 4 && strcmp(argv[1], "raw") == 0) {
        do_mix = 0; log_path = argv[2]; out_path = argv[3];
    } else if (argc == 5 && strcmp(argv[1], "mix") == 0) {
        do_mix = 1; prom_path = argv[2]; log_path = argv[3]; out_path = argv[4];
    } else {
        fprintf(stderr, "usage: %s raw LOG.txt OUT.raw\n       %s mix PROM.bin LOG.txt OUT.raw\n",
                argv[0], argv[0]);
        return 2;
    }

    uint8_t prom[256];
    if (do_mix) {
        FILE *pf = fopen(prom_path, "rb");
        if (!pf) { perror(prom_path); return 1; }
        size_t got = fread(prom, 1, sizeof prom, pf);
        fclose(pf);
        if (got != sizeof prom) { fprintf(stderr, "%s: want 256 bytes\n", prom_path); return 1; }
    }

    FILE *lf = fopen(log_path, "r");
    if (!lf) { perror(log_path); return 1; }
    char line[1024], t0[128], t2[128];
    long frame, last = 0;
    while (fgets(line, sizeof line, lf))
        if (three_tokens(line, t0, &frame, t2) && frame > last)
            last = frame;

    size_t nframes = (size_t)last + 1;
    uint8_t *regs = NULL, *have = NULL;
    if (do_mix) {
        regs = calloc(nframes, 32);
        have = calloc(nframes, 1);
        if (!regs || !have) { fprintf(stderr, "out of memory\n"); return 1; }
    }

    /* the N commands in log order; grouped per frame below */
    long *cf = NULL;
    uint8_t *cb = NULL;
    size_t ncmd = 0, cap = 0;
    rewind(lf);
    while (fgets(line, sizeof line, lf)) {
        if (!three_tokens(line, t0, &frame, t2)) continue;
        if (strcmp(t0, "N") == 0) {
            if (frame < 0) continue;             /* render() only reads frames 0 .. last */
            if (ncmd == cap) {
                size_t nc = cap ? cap * 2 : 64;
                long *nf = realloc(cf, nc * sizeof *nf);
                uint8_t *nb = realloc(cb, nc);
                if (!nf || !nb) { fprintf(stderr, "out of memory\n"); return 1; }
                cf = nf; cb = nb; cap = nc;
            }
            cf[ncmd] = frame;
            cb[ncmd] = (uint8_t)strtoul(t2, NULL, 16);
            ncmd++;
        } else if (do_mix && strcmp(t0, "W") == 0 && frame >= 0 && (size_t)frame < nframes) {
            uint8_t *r = regs + (size_t)frame * 32;
            for (int i = 0; i < 32; i++) {
                int h = hexval((unsigned char)t2[i]);
                if (h < 0) break;
                r[i] = (uint8_t)h;
            }
            have[frame] = 1;
        }
    }
    fclose(lf);

    /* group the commands by frame, keeping log order within a frame */
    size_t *cnt = calloc(nframes + 1, sizeof *cnt);
    size_t *start = malloc((nframes + 1) * sizeof *start);
    uint8_t *flat = malloc(ncmd ? ncmd : 1);
    size_t *cur = malloc((nframes + 1) * sizeof *cur);
    if (!cnt || !start || !flat || !cur) { fprintf(stderr, "out of memory\n"); return 1; }
    for (size_t i = 0; i < ncmd; i++) cnt[cf[i]]++;
    size_t acc = 0;
    for (size_t f = 0; f <= nframes; f++) { start[f] = acc; cur[f] = acc; acc += cnt[f]; }
    for (size_t i = 0; i < ncmd; i++) flat[cur[cf[i]]++] = cb[i];

    struct noise54 n;
    noise54_init(&n);
    for (size_t i = start[0]; i < start[0] + cnt[0]; i++)
        noise54_command(&n, flat[i]);

    struct wsg g;
    int16_t wbuf[WSG_FRAME_SAMPLES];
    int32_t nbuf[N54_FRAME_SAMPLES];
    uint8_t bytes[N54_FRAME_SAMPLES * 2];
    if (do_mix) {
        wsg_init(&g, prom);
        if (have[0]) wsg_set_regs(&g, regs);
    }

    FILE *of = fopen(out_path, "wb");
    if (!of) { perror(out_path); return 1; }
    for (long f = 1; f <= last; f++) {
        noise54_frame(&n, flat + start[f], (int)cnt[f], nbuf);
        if (do_mix) {
            wsg_frame(&g, have[f] ? regs + (size_t)f * 32 : NULL, wbuf);
            for (int i = 0; i < N54_FRAME_SAMPLES; i++) {
                int16_t v = noise54_mix(wbuf[i], nbuf[i]);
                bytes[2 * i] = (uint8_t)v;
                bytes[2 * i + 1] = (uint8_t)((uint16_t)v >> 8);
            }
        } else {
            for (int i = 0; i < N54_FRAME_SAMPLES; i++) {
                int32_t v = nbuf[i];
                if (v < -32768) v = -32768;
                if (v > 32767) v = 32767;
                bytes[2 * i] = (uint8_t)v;
                bytes[2 * i + 1] = (uint8_t)((uint16_t)v >> 8);
            }
        }
        if (fwrite(bytes, 1, sizeof bytes, of) != sizeof bytes) { perror(out_path); return 1; }
    }
    if (fclose(of) != 0) { perror(out_path); return 1; }
    free(regs); free(have);
    free(cf); free(cb);
    free(cnt); free(start); free(flat); free(cur);
    return 0;
}
