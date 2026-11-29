/* jack_rate_check.c -- host test of sound_jack.c's rate matching (the console path):
 *   cc -O2 -DNO_PI -DJACK_RATE_MATCH -Isrc -I<kit>/sdk/uvm2-sdk tools/jack_rate_check.c src/sound_jack.c -lm
 *   ./a.out SPEED [burst]      expect 0 shortfalls from 0.98 to 1.02 and no step over the tone's own
 * Originally: host test of sound_jack.c: a sine produced at SPEED x 32 kHz in 528-sample arcade frames, pumped after each
 * frame and once a 50 Hz frame; the jack consumes exactly 640 a 50 Hz frame and keeps ~1600 queued */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <stdint.h>
#include "sound_jack.h"
static long ahead, written, shorts; static int maxjit, mind = 99999, maxd = -99999; static int16_t prev; static int have; static double maxstep; static long big;
int uvm2_jack_init(void) { return 1; }
int uvm2_jack_space(void) { return ahead >= 1600 ? 0 : (int)(1600 - ahead); }
void uvm2_jack_write(const int16_t *s, int n) {
    for (int i = 0; i < n; i++) { if (have) { double d = fabs((double)s[i] - prev); if (d > maxstep) maxstep = d; if (d > 2000) big++; } prev = s[i]; have = 1; }
    ahead += n; written += n;
}
extern int jack_debug_dev(void);
int main(int argc, char **argv) {
    double speed = atof(argv[1]); double t = 0, ph = 0; int16_t buf[528]; long frames = 0;
    double af = 0;
    for (int v = 0; v < 50 * 60; v++) {                 /* 60 s of 50 Hz frames */
        af += speed * 60.606 / 50.0;
        if (argc > 2 && v % 97 == 0) af += 2;            /* a catch-up burst now and then */
        while (af >= 1) { af -= 1;
            for (int i = 0; i < 528; i++) { buf[i] = (int16_t)(8000 * sin(ph)); ph += 2 * M_PI * 440 / 32000; }
            jack_push(buf, 528); shorts += jack_pump(); frames++; }
        shorts += jack_pump();
        { static int pd, have_pd; int d = jack_debug_dev(); if (have_pd && abs(d - pd) > maxjit) maxjit = abs(d - pd); if (v > 50 * 20) { if (d < mind) mind = d; if (d > maxd) maxd = d; } pd = d; have_pd = 1; }
        ahead -= 640; if (ahead < 0) { printf("DMA ran dry at frame %d\n", v); ahead = 0; }
    }
    printf("speed %.3f: shortfalls %ld, max sample step %.0f (a 440 Hz sine at 8000 steps by up to %.0f), steps >2000: %ld\n",
           speed, shorts, maxstep, 8000 * 2 * M_PI * 440 / 32000 * 1.03, big);
    printf("  rate offset after 20 s between %.2f%% and %.2f%%; largest change per 50 Hz frame %.3f%%\n",
           mind * 100.0 / 65536, maxd * 100.0 / 65536, maxjit * 100.0 / 65536);
}
