/* speech_replay.c -- build/speech_replay raw ROM12K.bin LOG.txt OUT.raw
 *                    build/speech_replay mix PROM.bin ROM12K.bin LOG.txt OUT.raw
 *
 * The same samples as `python3 tools/speech52.py raw ROMS.zip LOG.txt OUT.raw` (the speech alone)
 * and `python3 tools/speech52.py mix ROMS.zip LOG.txt OUT.raw` (the final jack mix of tools/wsg.py,
 * tools/noise54.py and the speech), with the same replay order: frame 0's commands are taken
 * before the first frame rendered; then every frame f = 1 .. last renders with the state in force
 * and afterwards takes frame f's commands (and, for mix, frame f's WSG registers). ROM12K.bin is
 * the three speech ROMs concatenated; PROM.bin is bos1-1.1d. Headerless little-endian int16. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "speech52.h"
#include "noise54.h"
#include "wsg.h"

#define ROM12K_BYTES 12288

static int hexval(int c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* exactly the three-token lines of speech52.py's read_log() / wsg.py's read_log() */
static int three_tokens(const char *line, char *a, long *frame, char *b)
{
    char extra[8];
    int n = sscanf(line, "%127s %ld %127s %7s", a, frame, b, extra);
    return n == 3;
}

/* one command stream: the bytes in log order, grouped per frame (log order within a frame) */
struct stream {
    long *cf; uint8_t *cb; size_t n, cap;     /* in log order, with frame numbers */
    size_t *cnt, *start, *cur; uint8_t *flat; /* grouped by frame */
};

static int stream_add(struct stream *s, long frame, uint8_t b)
{
    if (s->n == s->cap) {
        size_t nc = s->cap ? s->cap * 2 : 64;
        long *nf = realloc(s->cf, nc * sizeof *nf);
        uint8_t *nb = realloc(s->cb, nc);
        if (!nf || !nb) return 0;
        s->cf = nf; s->cb = nb; s->cap = nc;
    }
    s->cf[s->n] = frame;
    s->cb[s->n] = b;
    s->n++;
    return 1;
}

static int stream_group(struct stream *s, size_t nframes)
{
    s->cnt = calloc(nframes + 1, sizeof *s->cnt);
    s->start = malloc((nframes + 1) * sizeof *s->start);
    s->flat = malloc(s->n ? s->n : 1);
    s->cur = malloc((nframes + 1) * sizeof *s->cur);
    if (!s->cnt || !s->start || !s->flat || !s->cur) return 0;
    for (size_t i = 0; i < s->n; i++) s->cnt[s->cf[i]]++;
    size_t acc = 0;
    for (size_t f = 0; f <= nframes; f++) { s->start[f] = acc; s->cur[f] = acc; acc += s->cnt[f]; }
    for (size_t i = 0; i < s->n; i++) s->flat[s->cur[s->cf[i]]++] = s->cb[i];
    return 1;
}

int main(int argc, char **argv)
{
    int do_mix;
    const char *prom_path = NULL, *rom_path, *log_path, *out_path;
    if (argc == 5 && strcmp(argv[1], "raw") == 0) {
        do_mix = 0; rom_path = argv[2]; log_path = argv[3]; out_path = argv[4];
    } else if (argc == 6 && strcmp(argv[1], "mix") == 0) {
        do_mix = 1; prom_path = argv[2]; rom_path = argv[3]; log_path = argv[4]; out_path = argv[5];
    } else {
        fprintf(stderr, "usage: %s raw ROM12K.bin LOG.txt OUT.raw\n       %s mix PROM.bin ROM12K.bin LOG.txt OUT.raw\n",
                argv[0], argv[0]);
        return 2;
    }

    uint8_t rom[ROM12K_BYTES], prom[256];
    FILE *rf = fopen(rom_path, "rb");
    if (!rf) { perror(rom_path); return 1; }
    size_t got = fread(rom, 1, sizeof rom, rf);
    fclose(rf);
    if (got != sizeof rom) { fprintf(stderr, "%s: want %d bytes\n", rom_path, ROM12K_BYTES); return 1; }
    if (do_mix) {
        FILE *pf = fopen(prom_path, "rb");
        if (!pf) { perror(prom_path); return 1; }
        got = fread(prom, 1, sizeof prom, pf);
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

    struct stream sc = { 0 }, nc = { 0 };   /* S = speech commands, N = 54xx noise commands */
    rewind(lf);
    while (fgets(line, sizeof line, lf)) {
        if (!three_tokens(line, t0, &frame, t2)) continue;
        if (strcmp(t0, "S") == 0) {
            if (frame >= 0 && !stream_add(&sc, frame, (uint8_t)strtoul(t2, NULL, 16))) {
                fprintf(stderr, "out of memory\n"); return 1;
            }
        } else if (do_mix && strcmp(t0, "N") == 0) {
            if (frame >= 0 && !stream_add(&nc, frame, (uint8_t)strtoul(t2, NULL, 16))) {
                fprintf(stderr, "out of memory\n"); return 1;
            }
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
    if (!stream_group(&sc, nframes) || (do_mix && !stream_group(&nc, nframes))) {
        fprintf(stderr, "out of memory\n"); return 1;
    }

    struct speech52 s;
    speech52_init(&s, rom);
    for (size_t i = sc.start[0]; i < sc.start[0] + sc.cnt[0]; i++)
        speech52_command(&s, sc.flat[i]);

    struct noise54 n;
    struct wsg g;
    int16_t wbuf[WSG_FRAME_SAMPLES];
    int32_t nbuf[N54_FRAME_SAMPLES], sbuf[S52_FRAME_SAMPLES];
    uint8_t bytes[S52_FRAME_SAMPLES * 2];
    if (do_mix) {
        noise54_init(&n);
        for (size_t i = nc.start[0]; i < nc.start[0] + nc.cnt[0]; i++)
            noise54_command(&n, nc.flat[i]);
        wsg_init(&g, prom);
        if (have[0]) wsg_set_regs(&g, regs);
    }

    FILE *of = fopen(out_path, "wb");
    if (!of) { perror(out_path); return 1; }
    for (long f = 1; f <= last; f++) {
        speech52_frame(&s, sc.flat + sc.start[f], (int)sc.cnt[f], sbuf);
        if (do_mix) {
            noise54_frame(&n, nc.flat + nc.start[f], (int)nc.cnt[f], nbuf);
            wsg_frame(&g, have[f] ? regs + (size_t)f * 32 : NULL, wbuf);
        }
        for (int i = 0; i < S52_FRAME_SAMPLES; i++) {
            int16_t v;
            if (do_mix) {
                v = jack_mix3(wbuf[i], nbuf[i], sbuf[i]);
            } else {
                int32_t x = sbuf[i];
                if (x < -32768) x = -32768;
                if (x > 32767) x = 32767;
                v = (int16_t)x;
            }
            bytes[2 * i] = (uint8_t)v;
            bytes[2 * i + 1] = (uint8_t)((uint16_t)v >> 8);
        }
        if (fwrite(bytes, 1, sizeof bytes, of) != sizeof bytes) { perror(out_path); return 1; }
    }
    if (fclose(of) != 0) { perror(out_path); return 1; }
    free(regs); free(have);
    free(sc.cf); free(sc.cb); free(sc.cnt); free(sc.start); free(sc.cur); free(sc.flat);
    free(nc.cf); free(nc.cb); free(nc.cnt); free(nc.start); free(nc.cur); free(nc.flat);
    return 0;
}
