/* panel_cache_check.c -- host check of main.c's panel cache against the kit's real list builder (uvm2_draw.c).
 *
 *   python3 tools/panel_cache_check.py PF.txt HUD.txt FRAMES.in      (render_replay / hud_replay output)
 *   K=<kit>/sdk/uvm2-sdk; cc -O2 -DUVM2_HOST -DUVM2_BENCH_NO_CORE1 -DUVM2_SUBUNITS -DUVM2_CMD_CAPACITY=65536u \
 *       -I$K -o /tmp/pcc tools/panel_cache_check.c $K/uvm2_draw.c $K/../vectrex-draw/cabi/target/release/libvectrex_draw_cabi.a -lm
 *   /tmp/pcc FRAMES.in
 * (the vectrex-draw C ABI library is built with cargo build --release in its cabi directory)
 *
 * The check: a frame drawn with the panel's commands replayed must give the same list,
 * byte for byte, as the frame built from scratch, whatever was drawn before the panel */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "uvm2_bus.h"
#include "uvm2_draw.h"
#define VPY_SCALE 127
#define VS_Q4(v) ((int)(((v) < 0 ? (long)(v) * 16 - VPY_SCALE / 2 : (long)(v) * 16 + VPY_SCALE / 2) / VPY_SCALE))
uvm2_stats_t uvm2_stats;
void     uvm2_bus_delay(uint32_t c) { (void)c; }
void     uvm2_via_write(uint32_t r, uint32_t d) { (void)r; (void)d; }
uint8_t  uvm2_via_read(uint32_t r) { (void)r; return 0; }

/* The SDK neighbours uvm2_draw.c calls and that mean nothing here. */
void uvm2_config_load(void) {}
volatile int uvm2_have_calibration = 0;
unsigned uvm2_smp_s_active = 0;   /* uvm2_smp_active() is inline in uvm2_smp.h */
int  uvm2_smp_due(uint32_t c, uint8_t *v) { (void)c; (void)v; return 0; }
uint8_t uvm2_smp_mixer(void) { return 0; }
int  uvm2_smp_needs_latch(void) { return 0; }
void uvm2_smp_frame(uint32_t c) { (void)c; }
uint32_t uvm2_smp_injected = 0;
void rust_eh_personality(void) {}
volatile int32_t uvm2_screen_win_x = 15500, uvm2_screen_win_y = 15500, uvm2_screen_aspect_q8 = 256;   /* uvm2_config.c defaults */
void uvm2_hud_frame(void) {}
uint32_t uvm2_now_us(void) { return 0; }
extern volatile int32_t uvm2_zero_every;
static uint8_t got[65536 * 3]; static uint32_t got_n;
uint32_t uvm2_exec(const uint8_t *c, uint32_t n) { memcpy(got, c, n * 3); got_n = n; return n; }
struct seg { int x0, y0, x1, y1, z; };
#define MAXF 200
static struct seg *part[MAXF][4]; static int pn[MAXF][4]; static int nf;
static void draw(struct seg *s, int n) {
    for (int i = 0; i < n; i++) {
        uvm2_draw_intensity(s[i].z);
        uvm2_draw_move_abs_q4(VS_Q4(s[i].x0), VS_Q4(s[i].y0));
        uvm2_draw_delta_q4(VS_Q4(s[i].x1) - VS_Q4(s[i].x0), VS_Q4(s[i].y1) - VS_Q4(s[i].y0));
    }
}
static uint8_t cache[8192 * 3]; static uint32_t cache_n;
/* mode 0: build the text; 1: build and record; 2: replay the recording */
static void frame(int pf_from, int f, int mode) {
    uvm2_frame_begin();
    uvm2_zero_every = 0;
    draw(part[pf_from][0], pn[pf_from][0]);
    uvm2_zero_every = 16;
    draw(part[f][1], pn[f][1]);
    uvm2_draw_reset(); uvm2_draw_invalidate();
    if (mode == 2) {
        for (uint32_t i = 0; i < cache_n; i++) {
            const uint8_t *c = cache + i * 3; uint32_t v = c[0] | c[1] << 8 | (uint32_t)c[2] << 16;
            uvm2_emit_raw((v >> 8) & 15u, v & 255u, v >> 12);
        }
    } else {
        uint32_t a = uvm2_list_commands();
        draw(part[f][2], pn[f][2]);
        uvm2_draw_reset();
        uint32_t b = uvm2_list_commands();
        if (mode == 1) { cache_n = b - a; memcpy(cache, uvm2_list_buffer() + a * 3, cache_n * 3); }
    }
    uvm2_draw_invalidate();
    uvm2_zero_every = 4;
    draw(part[f][3], pn[f][3]);
    uvm2_zero_every = 0;
    uvm2_frame_end();
}
int main(int argc, char **argv) {
    FILE *fp = fopen(argc > 1 ? argv[1] : "frames.in", "r"); if (!fp) return 3; char line[256];
    while (fgets(line, sizeof line, fp)) {
        int k, a[4];
        if (sscanf(line, "F %d %d %d %d %d", &k, &a[0], &a[1], &a[2], &a[3]) != 5) return 1;
        for (int p = 0; p < 4; p++) {
            pn[nf][p] = a[p]; part[nf][p] = malloc(sizeof(struct seg) * (a[p] + 1));
            for (int i = 0; i < a[p]; i++) { struct seg *s = &part[nf][p][i];
                if (!fgets(line, sizeof line, fp) || sscanf(line, "%d %d %d %d %d", &s->x0, &s->y0, &s->x1, &s->y1, &s->z) != 5) return 2; }
        }
        if (++nf == MAXF) break;
    }
    uvm2_draw_init();
    static uint8_t ref[65536 * 3]; uint32_t ref_n;
    int bad = 0, same_block = 0; uint32_t maxc = 0;
    for (int f = 0; f < nf; f++) {
        int other = (f * 7 + 3) % nf;
        frame(f, f, 1);                                  /* record after this frame's own playfield */
        if (cache_n > maxc) maxc = cache_n;
        static uint8_t rec[8192 * 3]; uint32_t rec_n = cache_n; memcpy(rec, cache, rec_n * 3);
        frame(other, f, 1);                              /* record again after another playfield */
        if (cache_n == rec_n && !memcmp(rec, cache, rec_n * 3)) same_block++;
        frame(other, f, 0); ref_n = got_n; memcpy(ref, got, got_n * 3);
        cache_n = rec_n; memcpy(cache, rec, rec_n * 3);
        frame(other, f, 2);
        if (got_n != ref_n || memcmp(got, ref, ref_n * 3)) {
            uint32_t i = 0; while (i < got_n && i < ref_n && !memcmp(got + 3 * i, ref + 3 * i, 3)) i++;
            if (bad < 5) printf("frame %d: replay differs at command %u of %u/%u\n", f, i, got_n, ref_n);
            bad++;
        }
    }
    printf("%d frames: block identical after another playfield %d; full list identical with the replay %d; max block %u commands\n",
           nf, same_block, nf - bad, maxc);
    return bad != 0;
}
