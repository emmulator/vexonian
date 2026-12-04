/* main.c -- Vexonian on the UVMC2 (P1-8 bring-up).
 *
 * One loop on core 0 (the kit's core 1 owns the bus and draws the list this loop builds):
 *   1. v_WaitRecal() seals the last frame's list and opens the next; read the controls.
 *   2. Run as many arcade frames as the clock owes: Bosconian's board runs 3,072,000 / 50,688 =
 *      60.606 frames a second and the Vectrex 50, so 1.21 arcade frames per Vectrex frame,
 *      kept exact by an accumulator (plan decision 4: true arcade speed).
 *   3. Sound (SPEAKER mode, ay_map.c): each arcade frame's WSG registers and 54xx commands become AY register
 *      values; the ones that changed are written to the Vectrex's AY once per Vectrex frame.
 *   4. Draw the newest arcade frame through v_directDraw32: the playfield (render.c, P1-7), then the
 *      playfield text and the HUD strip (hud.c, P1-7b).
 *
 * Controls: stick = 8-way stick, button 1 = fire, button 2 = pause, button 3 = coin, button 4 = 1-player start
 * (user's choice, 2026-11-29; before that button 4 was the coin and then, within 10 s, the start). The kit's OPTIONS screen comes first (START IN MENU; hold button 4
 * at start-up to reach it when that is off).
 *
 * The SDK's diagnostics HUD (buttons 1+4 held 2 s) shows two game lines: emulation ms per
 * Vectrex frame and strokes drawn. */
#include <stdint.h>
#include <string.h>
#include "cpus.h"
#include "machine.h"
#include "render.h"
#include "hud.h"
#include "credits.h"
#include "hiscore.h"
#include "ay_map.h"
#include "speech_smp.h"
#ifndef NO_PI
#include "uvm2_smp.h"
#endif
#include "starfield.h"
#ifdef SOUND_JACK
#include "wsg.h"
#include "noise54.h"
#include "speech52.h"
#include "sound54.h"
#include "sound_jack.h"
#endif
#include "romzip.h"
#include "uvm2_font.h"
#if __has_include("build_id.h")
#include "build_id.h"           /* cart/Makefile: the commit, + if the tree was dirty */
#endif
#ifndef BUILD_ID
#define BUILD_ID "DEV"
#endif
#if !defined(NO_PI) && defined(BRINGUP_LED)        /* phase colours cost ~0.3 ms each: off unless asked for */
#include "uvm2_led.h"
#define LED(r, g, b) uvm2_led_rgb(r, g, b)
#else
#define LED(r, g, b) ((void)0)
#endif

extern void     v_init(void);
extern void     v_WaitRecal(void);
extern void     v_directDraw32(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t brightness);
extern uint8_t  v_readButtons(void);
extern void     v_readJoystick1Analog(void);
extern uint8_t  currentButtonState;
extern int8_t   currentJoy1X, currentJoy1Y;
extern void     uvm2_set_refresh(unsigned hz);
extern void     v_writePSG(uint8_t reg, uint8_t val);
/* RP2350 TIMER0 TIMERAWL, the 1 MHz timer (as the kit's aae_perf.h and the P0-7b bench read it) */
#ifdef NO_PI
#define TIMER_US() 0u                            /* desktop harness (tools/cart_sim.c) */
#elif defined(UVM2_PITREX)
extern uint32_t uvm2_now_us(void);               /* a PiTrex (Raspberry Pi): the SDK's microsecond clock */
#define TIMER_US() uvm2_now_us()
#else
#define TIMER_US() (*(volatile uint32_t *)0x400B0028u)
#endif

const char game_romset_name[] = "bosco1.zip";   /* the player's own MAME romset, on the card */

#define VEX_HZ          50u               /* the build's refresh (UVM2_HZ); the OPTIONS screen can change it */

#ifndef NO_PI
#include "uvm2_config.h"
#include "uvm2_draw.h"
/* The kit's standard OPTIONS screen (REFRESH, BRIGHTNESS, CONTROLS, CALIBRATE, START IN MENU), without its
 * Vectrex Studio card (UVM2_INTRO = 0 in cart/Makefile). SCREEN VERTICAL / HORIZONTAL is offered too
 * (UVM2_SETTING_ROTATE): HORIZONTAL turns the picture 90 degrees for a console on its side and the game
 * switches the HUD to the arcade's own landscape layout (hud_set_layout). SOUND JACK / VECTREX
 * (UVM2_SETTING_AUDIO) picks the jack's emulated sound or the Vectrex's own AY; read once at start-up (main). */
#ifdef UVM2_HAS_STAGE_REF
/* What CALIBRATE draws while a STAGE field is selected: the edge of our own picture and the line between the
 * playfield and the panel, in v_directDraw32's units as put() sends them. Without it the kit draws the console's
 * WIN frame, which is smaller than the canvas: a stage fitted to that frame left the lives marker off the tube's
 * lower left corner (console 2026-11-28). Portrait is the 224 x 280 canvas at 128 units a pixel; landscape the
 * 280 x 224 one at 120 (put()'s 15/16), which the kit then turns. */
static const int16_t stage_ref_portrait[] = {
    5, -14336, 17920, 14336, 17920, 14336, -17920, -14336, -17920, -14336, 17920,
    2, -14336, -10752, 14336, -10752, 0 };
static const int16_t stage_ref_landscape[] = {
    5, -16800, 13440, 16800, 13440, 16800, -13440, -16800, -13440, -16800, 13440,
    2, 10080, 13440, 10080, -13440, 0 };
#endif

void uvm2_game_settings(void)
{
    uvm2_config_game("VEXONIAN", UVM2_SETTING_OPTIONS | UVM2_SETTING_ROTATE | UVM2_SETTING_AUDIO);
    uvm2_config_title("VEXONIAN");
#ifdef UVM2_HAS_BUTTON_MAP
    uvm2_config_buttons("FIRE", "PAUSE", "COIN", "START");
#endif
    /* the kit's first load (uvm2_draw_init) runs before this hook has named the game's file, so .conf/VEXONIAN.CFG
     * is only read if the hook loads again (the kit's uvm2_options.c says so; tacscan does it). Without this every
     * game setting saved on the card (SCREEN, SOUND, refresh, brightness, buttons, STAGE) started at its default
     * (console 2026-11-28: the STAGE values were in the file and zero on screen) */
    uvm2_config_load();
#ifdef UVM2_HAS_STAGE_REF
    /* by the SCREEN setting just loaded: the hook runs once, so after changing SCREEN the outline is right from
     * the next start */
    uvm2_config_stage_ref(uvm2_setting_rotate ? stage_ref_landscape : stage_ref_portrait);
#endif
}
#endif

/* the high-score table on the card: .conf/VEXONIAN.HI, 36 bytes (hiscore.c) */
#ifndef NO_PI
#include "uvm2_sd.h"
uint32_t hiscore_file_read(uint8_t *buf, uint32_t max)
{
    return uvm2_sd_read(".conf/VEXONIAN.HI", buf, max);
}
int hiscore_file_write(const uint8_t *buf, uint32_t n)
{
    return uvm2_sd_write(".conf/VEXONIAN.HI", buf, n);
}
#endif

/* arcade cycles owed for this Vectrex frame, by the 1 MHz clock: the arcade keeps its true speed (and the music its
 * tempo) whatever the display manages. Fixed cycles per Vectrex frame slowed the whole game, music included, on any
 * screen that drew past the frame's time (the initials screen, 540 strokes: 57 % speed, console 2026-11-27); now such
 * a screen only shows fewer frames a second. Core 1 draws while core 0 emulates, so there is room for it.
 * At most 3 arcade frames' worth a Vectrex frame (after a pause, or if the emulation itself can't keep up: then it
 * slows down instead of spiralling). The remainder carries, so no cycle is lost. */
static uint32_t emu_us, strokes, last_cycles, last_list_us, last_beam_us;
static uint32_t frame_cycles(void)
{
#ifndef NO_PI
    static uint32_t last;
    static uint64_t rem;
    uint32_t now = TIMER_US(), dt = now - last;
    uint64_t c;

    last = now;
    c = (uint64_t)dt * CPU_HZ + rem;
    rem = c % 1000000u;
    c /= 1000000u;
    if (c > 3u * CYCLES_PER_FRAME) {              /* 3 arcade frames */
        c = 3u * CYCLES_PER_FRAME;
        rem = 0;
    }
    /* Recovery: a frame that ran long owes more cycles, so the next one runs long too, and the game locks at 25 or
     * 16.7 frames a second though one frame's worth fits (console 2026-11-27: emu 20 + list 5.5 ms at 25 fps, vs
     * 10.9 + 5.7 at 50). At that rate the kit's sample voice, clocked by the bus, also plays at half speed. When one
     * frame's worth of emulation plus the last list would fit (90% of the frame), owe one frame and drop the rest (a short
     * slow-down, then 50 again). A screen that is slow because of its drawing (the initials) still catches up. */
    /* at the refresh actually running (OPTIONS can set 50, 60 or MAX): one frame's worth and 90% of its time.
     * MAX (0) has no frame period, so no rule. */
    if (uvm2_setting_hz >= 20) {
        uint32_t hz = (uint32_t)uvm2_setting_hz;
        /* The period is the refresh's, or the beam's own time for the last list when that is longer (the kit then
         * free-runs at the list's length and a frame that misses one pass waits for the whole next one). Twice on
         * the credit screen, a 30 ms list (console 2026-11-28): with the rule fixed at 20 ms it dropped time on
         * every frame, 66% speed, the jack dry 4 times a second (the warble on the coin sound); with no rule for
         * long lists it locked at 3 arcade frames a 64 ms frame, 77%, though 1.8 frames a 30 ms pass fit. */
        uint32_t period = 1000000u / hz;
        if (last_beam_us > period) period = last_beam_us;
        uint32_t one = (uint32_t)((uint64_t)CPU_HZ * period / 1000000u), budget = period / 10u * 9u;
        if (c > one + one / 8u && last_cycles) {      /* a missed pass, not the free-running period's jitter */
            uint32_t emu_one = (uint32_t)((uint64_t)emu_us * one / last_cycles);
            if (emu_one + last_list_us < budget) {
                c = one;
                rem = 0;
            }
        }
    }
    last_cycles = (uint32_t)c;
    return (uint32_t)c;
#else
    return CPU_HZ / VEX_HZ;
#endif
}
/* canvas -> device units: 1/16 arcade pixel x 8 = 128 units a pixel. The 224 x 280 portrait canvas
 * becomes +-14,336 x +-17,920, inside the +-18,000 x +-20,500 window the kit measured on the glass
 * (docs/08-api-reference.md, 2026-10-01).  Rotated (SCREEN HORIZONTAL) the canvas is 280 x 224: our long
 * axis then runs along the tube's long axis, so the extents are the same numbers. */
#define CANVAS_W16      (224 * 16)
#define CANVAS_H16      (280 * 16)
#define LAND_W16        (280 * 16)
#define LAND_H16        (224 * 16)
#define DEV_PER_16TH    8
#define VEX_DRONE_P2P   6500                    /* PiTrex: a tone-generator frame quieter than this is the drone */
#define JOY_THRESHOLD   40                      /* of +-127: the stick counts as pushed past this */
#define PULSE_FRAMES    6                       /* arcade frames a coin or start input is held */

/* perf: running totals the USB monitor reads (tools/perfmon.py: `r <addr> <n>`), so the speed can be measured
 * without looking at the screen. All times in us; sums since power-on (the reader takes differences). */
struct perf_block {
    uint32_t magic;                    /* 'VXPF' */
    uint32_t vframes, aframes;         /* Vectrex frames, arcade frames */
    uint32_t emu_sum, emu_max;         /* emulation per Vectrex frame */
    uint32_t wait_sum, wait_max;       /* time inside v_WaitRecal (waiting for the beam / the 50 Hz tick) */
    uint32_t list_sum, list_max;       /* building the drawing list (stars, scene, HUD) */
    uint32_t strokes_sum, strokes_max; /* strokes per Vectrex frame */
    uint32_t jack_short;               /* jack pumps that had fewer samples queued than the jack could take */
    uint32_t star_mode, t_now;         /* button-3 star setting; TIMER_US at the last update */
    uint32_t snd_sum, snd_max;         /* jack audio generation (wsg + 54xx/noise54 + speech52) per Vectrex frame */
    uint32_t scene_sum, hud_sum, star_sum;   /* list_sum split: playfield, HUD, stars (the rest: status, setup) */
};
volatile struct perf_block perf = { 0x46505856u };
#ifdef UVM2_USB_MONITOR
/* the last HIST_N decoded arcade frames, in the PSRAM no one else uses (0x15200000, uncached alias; the romset
 * is at 0x15400000): a pause keeps the 2 s before it for tools/perfmon.py history (edge-warp hunting) */
#define HIST_N 128
#define HIST ((struct vex_frame *)0x15200000u)
volatile uint32_t hist_n;                /* frames written so far; the newest is HIST[(hist_n - 1) % HIST_N] */
/* the spike recorder (tools/perfmon.py spikes): one record per Vectrex frame, the last SPIKE_N (~41 s), in the
 * PSRAM after the field cache (0x15140000, uncached; HIST starts at 0x15200000). Times in microseconds. */
struct spike_rec {
    uint32_t vframe, aframe;            /* this Vectrex frame; the arcade frame count after it */
    uint16_t z80_us, s54_us, s52_us, wsg_us;   /* emulation split: the Z80s, the 54xx, the 52xx, the WSG + mix */
    uint16_t list_us, wait_us;          /* building the list; waiting in v_WaitRecal before it */
    uint16_t switches, strokes;         /* CPU hand-overs; strokes drawn */
    uint8_t afr, noise_n, speech_n, flags;   /* arcade frames run; 54xx / 52xx command bytes; bit 0 panel built,
                                                bit 1 field built */
};
#define SPIKE_N 2048
#define SPIKES ((volatile uint32_t *)0x15140000u)
volatile uint32_t spike_n;               /* records written; the newest is (spike_n - 1) % SPIKE_N */
static struct spike_rec spike;
#endif

/* ---- sound: SPEAKER mode (the Vectrex's AY) ------------------------------------------------- */
static struct ay_map ay;
static uint8_t ay_regs[11], ay_sent[11], ay_valid, ay_reserved;
#ifdef SOUND_JACK
static struct wsg wsg;
static struct noise54 n54;
static struct speech52 s52;
static struct sound54 s54;
static uint8_t rom54[1024];             /* 54xx.bin from the player's namco54.zip, when it is on the card */
static int sound54_ok;                  /* 1: the 54xx's own program is loaded (else noise54 is the fallback) */
uint32_t sound54_fallback = 1;          /* perf-visible: 1 = namco54.zip missing/bad, the noise54 model runs */
#ifndef NO_PI
#endif
static uint8_t wsg_prom[256];
static int16_t wsg_buf[WSG_FRAME_SAMPLES];
static int32_t noise_buf[N54_FRAME_SAMPLES];
/* the namco54.zip file itself (592 bytes) is read into noise_buf at start-up, before any sound is made: a buffer of
 * its own cost 2 KB of the release image's last few hundred bytes of SRAM */
#define zip54     ((uint8_t *)noise_buf)
#define ZIP54_MAX ((uint32_t)sizeof noise_buf)
static int32_t sbuf[S52_FRAME_SAMPLES];
static int jack_running;
#endif
static uint8_t speech_rom[12288];       /* bos1_9.5n + bos1_10.5m + bos1_11.5k (speaker and jack speech) */
#ifndef NO_PI
static const uint8_t *speech_blob[16]; /* the .vsmp built for each 52xx phrase */
static int jack_is_running(void)
{
#ifdef SOUND_JACK
    return jack_running;
#else
    return 0;
#endif
}
#endif

static void sound_frame(void)            /* after each arcade frame */
{
    ay_map_frame(&ay, mach.wsg, mach.noise, mach.noise_n,
                 mach.speech, mach.speech_n, ay_regs);
    mach.noise_n = 0;
    mach.speech_n = 0;
#ifndef NO_PI
    /* SPEAKER mode: a speech command in this arcade frame starts the kit's DAC.
     * With the jack running the jack has the speech, so leave the AY alone. */
    if (!jack_is_running() && ay.started >= 0 && speech_blob[ay.started] != 0)
        uvm2_smp_play(speech_blob[ay.started], 0, 0);
#endif
}

static void sound_out(int silent)        /* once per Vectrex frame, between frames */
{
    int reserved = !silent && ay_regs[10] == 0xFF;

#ifndef NO_PI
    if (silent)
        uvm2_smp_stop(UVM2_SMP_ALL);     /* paused: park the kit's DAC */
#endif
    for (int r = 0; r < 11; r++) {
        uint8_t v = silent && r >= 8 ? 0 : ay_regs[r];

        if (r == 10 && reserved)
            continue;                    /* 0xFF: channel C belongs to the kit's DAC */
        if (r == 7) v &= 0x3F;           /* bit 6 = port A direction: it must stay an input (the buttons) */
        /* the kit left the DAC at its midpoint: write R10 again on the first
         * frame after a reserved one, whatever its old value was */
        if (r == 10 && ay_reserved && !reserved)
            ay_sent[10] = 0xFF;
        if (!ay_valid || v != ay_sent[r]) { v_writePSG((uint8_t)r, v); ay_sent[r] = v; }
    }
    ay_valid = 1;
    ay_reserved = reserved;
}

/* the canvas the kit is drawing in: portrait (224 x 280) or landscape (280 x 224, SCREEN HORIZONTAL) */
static int landscape;

static void put_centre(int32_t cx, int32_t cy, int32_t x0, int32_t y0, int32_t x1, int32_t y1,
                       uint8_t b)
{
    v_directDraw32((x0 - cx) * DEV_PER_16TH, (cy - y0) * DEV_PER_16TH,
                   (x1 - cx) * DEV_PER_16TH, (cy - y1) * DEV_PER_16TH, b);
    strokes++;
}

/* a re-zero before the next stroke (hud_row_begin, set by row_begin below): the kit's count rule at 1 fires on the
 * next jump, then put() puts the interval back */
static int rezero_next;
#ifndef NO_PI
extern volatile int32_t uvm2_zero_every;
#endif

static void put(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b, void *user)
{
    (void)user;
#ifndef NO_PI
    int32_t keep = 0;
    if (rezero_next) { keep = uvm2_zero_every; uvm2_zero_every = 1; }
#endif
    if (landscape) {
        /* 15/16 of the portrait scale: on its side the panel ran into the tube's rounded right edge, where the
         * deflection squeezes the text (console 2026-11-27) */
        const int32_t cx = LAND_W16 / 2, cy = LAND_H16 / 2;
        v_directDraw32((x0 - cx) * 15 / 2, (cy - y0) * 15 / 2, (x1 - cx) * 15 / 2, (cy - y1) * 15 / 2, b);
        strokes++;
    } else
        put_centre(CANVAS_W16 / 2, CANVAS_H16 / 2, x0, y0, x1, y1, b);
#ifndef NO_PI
    if (rezero_next) { uvm2_zero_every = keep; rezero_next = 0; }
#endif
}

/* the credits pages stay centred on the portrait canvas: the tube's middle in either layout */
static void put_portrait(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b, void *user)
{
    (void)user;
    put_centre(CANVAS_W16 / 2, CANVAS_H16 / 2, x0, y0, x1, y1, b);
}

#ifndef NO_PI
/* On its side (SCREEN HORIZONTAL) the tube shows 224 of the page's 280 rows: the footer, at row 258, sat on the
 * bottom edge (console 2026-11-28). Its strokes (everything from row 244 down) move up 30 rows, to row 228. */
#define CREDITS_FOOTER_TOP16  (244 * 16)
#define CREDITS_FOOTER_LIFT16 (30 * 16)
static void put_credits(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b, void *user)
{
    if (uvm2_draw_rotated() && y0 >= CREDITS_FOOTER_TOP16 && y1 >= CREDITS_FOOTER_TOP16) {
        y0 -= CREDITS_FOOTER_LIFT16;
        y1 -= CREDITS_FOOTER_LIFT16;
    }
    put_portrait(x0, y0, x1, y1, b, user);
}
#endif

static void num(char *p, uint32_t v)
{
    char d[12]; int k = 0;
    do { d[k++] = (char)('0' + v % 10); v /= 10; } while (v && k < 10);
    while (k) *p++ = d[--k];
    *p = 0;
}

/* ---- text, for the error screen: the kit's 4x6 stroke font, device units -------------------- */
__attribute__((noinline, noclone, optimize("Os"))) static void text(int32_t x, int32_t y, const char *s, int32_t unit)
{
    for (; *s; s++, x += 6 * unit) {
        int c = *s >= 'a' && *s <= 'z' ? *s - 32 : *s;
        if (c < UVM2_FONT_FIRST || c > UVM2_FONT_LAST) continue;
        const uint8_t *d = uvm2_font_data + uvm2_font_offset[c - UVM2_FONT_FIRST];
        int n = uvm2_font_length[c - UVM2_FONT_FIRST] / 3;
        int32_t px = 0, py = 0;
        for (int k = 0; k < n; k++, d += 3) {
            int32_t nx = x + d[1] * unit, ny = y + d[2] * unit;
            if (d[0] == 2) v_directDraw32(px, py, nx, ny, 100);
            px = nx; py = ny;
        }
    }
}

/* centred on x = 0; a line is len x 6 font units wide (4-unit glyph + 2 gap), so unit = width / (6 len) */
static void text_c(int32_t y, const char *s, int32_t unit)
{
    int32_t len = (int32_t)strlen(s);
    text(-len * 6 * unit / 2 + unit, y, s, unit);
}

extern int      uvm2_romzip_error;           /* uvm2_romzip.c: why the card read failed (uvm2_sd_error) */
extern uint32_t uvm2_romzip_bytes;

#ifdef SOUND_JACK
#ifndef NO_PI
extern char uvm2_romzip_path[];              /* uvm2_romzip.c: the full path bosco1.zip was loaded from */

/* The six memory callbacks of third_party/aae/romzip.c (static there), copied here so the small
 * namco54.zip can be read out of a 2 KB buffer without a file system. */
static size_t zip_read(JZFile *f, void *buf, size_t n)
{
    RomzipMem *m = (RomzipMem *)f;
    if (m->pos >= m->len) return 0;
    if (n > m->len - m->pos) n = m->len - m->pos;
    memcpy(buf, m->base + m->pos, n);
    m->pos += n;
    return n;
}
static size_t zip_tell(JZFile *f) { return ((RomzipMem *)f)->pos; }
static int zip_seek(JZFile *f, size_t off, int whence)
{
    RomzipMem *m = (RomzipMem *)f;
    size_t p;
    if (whence == SEEK_SET)      p = off;
    else if (whence == SEEK_CUR) p = m->pos + off;
    else                         p = m->len - off;
    if (p > m->len) return -1;
    m->pos = p;
    return 0;
}
static int  zip_error(JZFile *f) { (void)f; return 0; }
static void zip_close(JZFile *f) { (void)f; }
static const unsigned char *zip_direct(JZFile *f, unsigned long n)
{
    RomzipMem *m = (RomzipMem *)f;
    const unsigned char *p;
    if (m->pos + n > m->len) return 0;
    p = m->base + m->pos;
    m->pos += n;
    return p;
}

/* namco54.zip next to the romset bosco1.zip came from; 0 when missing, unreadable or bad. */
static int sound54_load_zip(uint8_t rom[1024])
{
    const char *p = uvm2_romzip_path;
    const char *slash = 0;
    const char *name = "namco54.zip";
    char path[96];
    int n = 0;
    uint32_t got;
    RomzipMem m;
    unsigned long out = 0;

    for (const char *q = p; *q; q++)
        if (*q == '/') slash = q;
    if (slash) {
        while (p <= slash) {
            if (n >= (int)sizeof path - 1) return 0;
            path[n++] = *p++;
        }
    }
    while (*name) {
        if (n >= (int)sizeof path - 1) return 0;
        path[n++] = *name++;
    }
    path[n] = 0;

    got = uvm2_sd_read(path, zip54, ZIP54_MAX);
    if (got == 0 || got > ZIP54_MAX) return 0;

    memset(&m, 0, sizeof m);
    m.handle.read = zip_read;
    m.handle.tell = zip_tell;
    m.handle.seek = zip_seek;
    m.handle.error = zip_error;
    m.handle.close = zip_close;
    m.handle.direct = zip_direct;
    m.base = zip54;
    m.len = got;
    m.pos = 0;

    if (romzip_load_named(&m.handle, "54xx.bin", rom, 1024, &out)) return 0;
    return out == 1024;
}
#endif
#endif

/* Every line fits in +-13,000 (the glass shows about +-18,000; 2026-11-26 the first version ran off the
 * right edge): the widest line, 21 characters, at unit 200 is 25,200 wide. */
static void error_screen(const char *what, const char *detail)
{
    char code[24] = "SD ERROR ";
    num(code + 9, (uint32_t)uvm2_romzip_error);
    for (;;) {
        v_WaitRecal();
        text_c(9000, "VEXONIAN", 400);
        text_c(3000, what, 300);
        if (detail) text_c(-1000, detail, 250);
        text_c(-6000, "NEEDS .ROMS/BOSCO1.ZIP", 180);
        text_c(-10000, code, 200);
    }
}

/* ---- the arcade's video state, decoded as the vexdump plugin does (P0-3) --------------------- */
static struct vex_frame frame;

/* the starfield of the newest completed arcade frame (P1-9): at most 128 stars a frame */
static struct starfield starfield;
static struct star stars[128];
static int nstars;

static void grab_frame(void)
{
    const uint8_t *v = machine_shared() + (0x8000 - SHARED_LO);
    memcpy(frame.vram, v, sizeof frame.vram);
    frame.scrollx = mach.scrollx;
    frame.scrolly = mach.scrolly;
    for (int i = 0; i < 6; i++) {
        uint8_t b0 = v[0x3D4 + 2 * i], b1 = v[0x3D5 + 2 * i], c0 = v[0xBD4 + 2 * i], c1 = v[0xBD5 + 2 * i];
        frame.spr[i].code = b0 >> 2;
        frame.spr[i].flipx = b0 & 1;
        frame.spr[i].flipy = (b0 >> 1) & 1;
        frame.spr[i].x = (int16_t)(b1 - 2);
        frame.spr[i].y = (int16_t)(240 - c0);
        frame.spr[i].color = c1 & 0x3F;
    }
    for (int n = 4; n < 16; n++) {
        frame.bx[n - 4] = (int16_t)(v[0x3F0 + n] + ((mach.radarattr[n] & 1) ? 0 : 256) - 2);
        frame.by[n - 4] = (int16_t)(251 - v[0xBF0 + n]);
    }
}

/* ---- controls -> the arcade's IN0 / IN1 (MAME bosco ports: active low) ------------------------ */
static uint8_t prev_buttons, paused;
/* the stroke budget the stars fill up to, tuned on the console as it runs: strokes differ in cost (text is dear),
 * so a fixed count is wrong (190 left no room; 230-270 strokes held 50 Hz). A frame that took longer than 21 ms
 * cuts it by 20; one on time raises it by 2. */
static int star_budget = 220;
static uint32_t coin_pulse, start_pulse;

static void read_controls(uint8_t *in0, uint8_t *in1)
{
    uint8_t b = currentButtonState, pressed = b & ~prev_buttons;
    prev_buttons = b;
    if (pressed & 0x02) paused = !paused;
    if (pressed & 0x04) coin_pulse = PULSE_FRAMES;
    if (pressed & 0x08) start_pulse = PULSE_FRAMES;
    uint8_t i0 = 0xFF, i1 = 0xFF;
    if (currentJoy1Y >  JOY_THRESHOLD) i0 &= ~0x01;   /* up */
    if (currentJoy1X >  JOY_THRESHOLD) i0 &= ~0x02;   /* right */
    if (currentJoy1Y < -JOY_THRESHOLD) i0 &= ~0x04;   /* down */
    if (currentJoy1X < -JOY_THRESHOLD) i0 &= ~0x08;   /* left */
    if (b & 0x01) i1 &= ~0x01;                        /* fire */
    if (start_pulse) i1 &= ~0x04;                     /* start 1 */
    if (coin_pulse) i1 &= ~0x10;                      /* coin 1 */
    *in0 = i0;
    *in1 = i1;
}

static void arcade_frame_done(void)
{
    if (coin_pulse) coin_pulse--;
    if (start_pulse) start_pulse--;
}

/* the SDK's diagnostics HUD asks for two game lines (weak in the SDK) */
void uvm2_hud_game(uint32_t frames, uint32_t us, char lines[2][32])
{
    (void)frames; (void)us;
    memcpy(lines[0], "EMU US ", 8); num(lines[0] + 7, emu_us);
    memcpy(lines[1], "STROKES ", 9); num(lines[1] + 8, strokes);
}

/* ---- bring-up diagnostics (P1-8, 2026-11-26: the first console run sat on a blank screen) ---------------
 * stage(): each start-up step puts its name on screen for half a second, so a hang shows where it stopped
 * (core 1 keeps drawing the last list it was given). status(): a line under the picture every frame. */
static void stage(const char *what)
{
    for (int i = 0; i < VEX_HZ / 2; i++) {
        v_WaitRecal();
        text_c(9000, "VEXONIAN", 400);
        text_c(0, what, 250);
    }
}

static uint32_t vframes;
/* VEX_STATUS=1 on the make line: status(), a line of timings under the picture (it costs strokes and sits too low
 * on the tube to read; tools/perfmon.py on a monitor build says more). Off in the release image (handoff P8). */
#if defined(VEX_STATUS) && !defined(UVM2_USB_MONITOR)
/* status(): every 50 Vectrex frames, the average and worst emulation time (tenths of a ms; the budget is about
 * 150 of the 200 in a frame) and the speed: arcade frames run per wall-clock second against the board's 60.6. */
static uint32_t st_sum, st_max, st_n, st_t0, st_af0, st_avg, st_worst, st_spd;
static void status(void)
{
    st_sum += emu_us; if (emu_us > st_max) st_max = emu_us;
    if (++st_n == 50) {
        uint32_t now = TIMER_US(), dt = now - st_t0;
        st_avg = st_sum / 50u / 100u; st_worst = st_max / 100u;
        st_spd = dt ? (uint32_t)((uint64_t)(mach.frame - st_af0) * 100000000u / ((uint64_t)dt * 606u / 10u)) : 0;
        st_t0 = now; st_af0 = mach.frame; st_sum = st_max = st_n = 0;
    }
    char b[64], *p = b;
    memcpy(p, "EMU ", 4); p += 4; num(p, st_avg); p += strlen(p);
    memcpy(p, " MAX ", 5); p += 5; num(p, st_worst); p += strlen(p);
    memcpy(p, " SPD ", 5); p += 5; num(p, st_spd); p += strlen(p);
    memcpy(p, "% ", 2); p += 2;
    memcpy(p, BUILD_ID, sizeof BUILD_ID);   /* which build the photo shows */
    text_c(-19300, b, 110);
}
#endif

#ifdef VEX_STATUS   /* a bring-up diagnostic, with status(): 2.4 KB and a timer read per slice the release does without */
/* progress(): called after every emulation slice. If a Vectrex frame's emulation has run 20 ms without
 * returning to the loop, publish a frame from here showing where the Z80s are, so a frame that never
 * ends is visible (the kit blanks the beam when core 0 stops publishing). */
static uint32_t prog_t0, prog_slices, prog_shown;
static void progress(int cpu)
{
    prog_slices++;
    /* only a frame stuck for 200 ms publishes from here (a hang shows where it is; normal play never does) */
    if (TIMER_US() - prog_t0 < 200000u) return;
    prog_t0 = TIMER_US();
    prog_shown++;
    char b[64], *p = b;
    memcpy(p, "IN FRAME ", 9); p += 9; num(p, mach.frame); p += strlen(p);
    memcpy(p, " CPU ", 5); p += 5; *p++ = (char)('0' + cpu);
    memcpy(p, " PC ", 4); p += 4;
    unsigned pc = cpus_pc();
    for (int i = 3; i >= 0; i--) *p++ = "0123456789ABCDEF"[(pc >> (4 * i)) & 15];
    *p = 0;
    char c[64];
    memcpy(c, "SLICES ", 7); num(c + 7, prog_slices);
    p = c + strlen(c); memcpy(p, " SHOWN ", 7); num(p + 7, prog_shown);
    v_WaitRecal();
    text_c(3000, b, 160);
    text_c(-3000, c, 160);
}
#endif

/* The radar's station squares are a few pixels apart, below the kit's re-centre distance (UVM2_ZERO_JUMP), so the
 * beam's small positioning error carried from square to square and a column of stations came out tilted (console,
 * 2026-11-26). The kit's count rule re-centres every N ramps: 4 = before each square, for the radar only. */
#ifndef NO_PI
extern volatile int32_t uvm2_zero_every;
#else
static volatile int32_t uvm2_zero_every;     /* the desktop harness has no kit */
#endif
/* the re-zero intervals (ramps between returns to the centre), volatile so the USB monitor can tune them live
 * (`w ADDR`). A re-zero in the panel costs ~530 bus cycles (the flight back from the centre): every 4 ramps took
 * the panel from ~12,900 to ~32,500 cycles a frame, over the 30,000 of a 50 Hz frame on its own (the kit's
 * uvm2_list_count over 60 frames of session 2, 2026-11-28; console 40-47k a frame, 35-42 fps). */
volatile int32_t hud_zero_every = 16, radar_zero_every = 4;   /* 16: steady on the console 2026-11-28 */
#ifndef NO_PI
static void radar_begin(void) { uvm2_zero_every = radar_zero_every; }
static void radar_end(void) { uvm2_zero_every = hud_zero_every; }
static void row_begin(void) { rezero_next = 1; }
#endif

/* ---- the panel's text and ship icons, built once and replayed while they do not change ------------------------
 * Building the list cost the panel 3.7-4.7 ms a frame on core 0 (console 2026-11-28, JACK at 31-34 fps), nearly all
 * of it the kit turning ~140 strokes into commands, and the panel changes only with the score, a message or a blink.
 * The block starts and ends with a re-zero, so its commands do not depend on what was drawn before it and leave the
 * builder where it would be after building it: on 120 frames of session 2 the frame with the block replayed was
 * byte-identical to the frame built from scratch (the kit's uvm2_draw.c on the host). Not while a speaker sample
 * plays: the kit slips those into the list by time, and a replay would repeat the old ones. */
#ifndef NO_PI
#define PANEL_CACHE_CMDS 2048u                   /* the largest block seen was 1,782 commands; larger ones are built */
static uint8_t panel_cache[PANEL_CACHE_CMDS * 3u];
static uint32_t panel_n, panel_key, panel_strokes;
static int panel_ok, panel_stale;
static int busy_frame;                          /* this Vectrex frame finished two arcade frames or more */
volatile uint32_t panel_deferred;
volatile int32_t panel_cache_on = 1;             /* 0 over the USB monitor: build every frame */
volatile uint32_t panel_hits, panel_builds;
#ifdef UVM2_USB_MONITOR
static uint32_t spike_pb, spike_fb;     /* the spike recorder's last look at panel_builds / field_builds */
#endif
extern unsigned uvm2_smp_s_active;

/* re-send n stored commands (3 bytes each, as the kit packs them) */
static void __attribute__((noinline)) replay_cmds(const uint8_t *c, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++, c += 3) {
        uint32_t v = (uint32_t)c[0] | (uint32_t)c[1] << 8 | (uint32_t)c[2] << 16;
        uvm2_emit_raw((v >> 8) & 15u, v & 255u, v >> 12);
    }
}

static void panel_text(void)
{
    uint32_t key = hud_text_key(&frame);
    render_hud_1up(&frame, put, 0);             /* live: it blinks (72% of the rebuilds in session 2 were it) */
    uvm2_draw_reset();
    uvm2_draw_invalidate();
    /* In a frame that finished two arcade frames (about every fifth) the panel is not rebuilt: the stored one is
     * shown once more and the rebuild waits a frame, 20 ms. Those frames cost 14.6 ms of emulation, a rebuild
     * 5.4 ms against 3.0 for a replay, and the two together missed the 20 ms frame: 25-33 misses in 41 s of play,
     * each one two 40 ms frames (spike recorder, console 2026-11-28). */
    int stale = key != panel_key;
    if (panel_cache_on && panel_ok && !uvm2_smp_s_active && (!stale || (busy_frame && !panel_stale))) {
        replay_cmds(panel_cache, panel_n);
        strokes += panel_strokes;
        panel_hits++;
        panel_stale = stale;
        if (stale) panel_deferred++;
    } else {
        panel_stale = 0;
        uint32_t a = uvm2_list_commands(), s0 = strokes;
        render_hud_text_rest(&frame, put, 0);
        uvm2_draw_reset();
        uint32_t n = uvm2_list_commands() - a;
        panel_ok = 0;
        if (n <= PANEL_CACHE_CMDS && !uvm2_smp_s_active) {
            memcpy(panel_cache, uvm2_list_buffer() + a * 3u, n * 3u);
            panel_n = n; panel_key = key; panel_strokes = strokes - s0; panel_ok = 1;
        }
        panel_builds++;
    }
    uvm2_draw_invalidate();
}

/* ---- the playfield text (title, PUSH START, bonus lines, messages), the same way ---------------------------------
 * The credit screen draws ~370 strokes of it, 3,451 commands, ~7 ms of core 0 a frame to build (session 2 frame
 * 1860 on the host). Too big for the SRAM left, so the copy lives in the PSRAM, written and read through the
 * uncached alias in words (the kit's romset and speaker samples use only that alias on the UVM2). The key is the strokes themselves, hashed from
 * render_hud_field into hash_put (our code is cheap, the kit's building is not). field_zero_every: the text's
 * re-zero interval, tunable live (the credit screen is over the 50 Hz beam budget at 16: 38,500 cycles). */
#define FIELD_CACHE_CMDS 16384u
#ifdef UVM2_PITREX
static uint32_t field_cache_mem[FIELD_CACHE_CMDS / 128u * 96u];   /* a Pi has the memory: an ordinary array */
#define FIELD_CACHE field_cache_mem
#else
#define FIELD_CACHE ((uint32_t *)0x15100000u)          /* PSRAM +1 MB, uncached: no one else uses it */
#endif
#define FIELD_MIN_STROKES 24                            /* fewer: drawn live, not worth two re-zeros */
static uint32_t field_n, field_key, field_strokes, fh, fh_n;
static int field_ok;
volatile int32_t field_cache_on = 1, field_zero_every = 16;
volatile uint32_t field_hits, field_builds;
static uint32_t field_bounce[96];               /* 128 commands at a time between the PSRAM and the list, in words */

static void hash_put(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b, void *user)
{
    (void)user;
    uint32_t w[5] = { (uint32_t)x0, (uint32_t)y0, (uint32_t)x1, (uint32_t)y1, b };
    for (int i = 0; i < 5; i++) fh = (fh ^ w[i]) * 16777619u;
    fh_n++;
}

static void field_text(void)
{
    fh = 2166136261u ^ (uint32_t)landscape; fh_n = 0;
    render_hud_field(&frame, hash_put, 0);
    rezero_next = 0;                            /* a row start seen by hash_put is not for the next real stroke */
    if (fh_n == 0) return;
    uvm2_zero_every = field_zero_every;
    if (fh_n < FIELD_MIN_STROKES || !field_cache_on || uvm2_smp_s_active) {
        render_hud_field(&frame, put, 0);
        return;
    }
    uvm2_draw_reset();
    uvm2_draw_invalidate();
    if (field_ok && fh == field_key) {
        const volatile uint32_t *src = FIELD_CACHE;
        for (uint32_t i = 0; i < field_n; i += 128) {
            uint32_t k = field_n - i < 128 ? field_n - i : 128, w = (k * 3u + 3u) / 4u;
            for (uint32_t j = 0; j < w; j++) field_bounce[j] = src[j];
            src += 96;
            replay_cmds((const uint8_t *)field_bounce, k);
        }
        strokes += field_strokes;
        field_hits++;
    } else {
        uint32_t a = uvm2_list_commands(), s0 = strokes;
        render_hud_field(&frame, put, 0);
        uvm2_draw_reset();
        uint32_t n = uvm2_list_commands() - a;
        field_ok = 0;
        if (n <= FIELD_CACHE_CMDS && !uvm2_smp_s_active) {
            const uint8_t *l = uvm2_list_buffer() + a * 3u;
            volatile uint32_t *dst = FIELD_CACHE;
            for (uint32_t i = 0; i < n; i += 128) {  /* the same 128-command chunks, each word-aligned at 96 words */
                uint32_t k = n - i < 128 ? n - i : 128, w = (k * 3u + 3u) / 4u;
                memcpy(field_bounce, l + i * 3u, k * 3u);
                for (uint32_t j = 0; j < w; j++) dst[j] = field_bounce[j];
                dst += 96;
            }
            field_n = n; field_key = fh; field_strokes = strokes - s0; field_ok = 1;
        }
        field_builds++;
    }
    uvm2_draw_invalidate();
}
#else
static void panel_text(void) { render_hud_text(&frame, put, 0); }
static void field_text(void) { render_hud_field(&frame, put, 0); }
#endif

#ifndef NO_PI
/* One arcade frame of the board's start-up test, run behind the title pages: everything the main loop does for a
 * frame except making sound and drawing. The sound chips' models still get their commands and the starfield its
 * frame, so their state is the same as if the test had been watched. */
#define BOOT_MAX_FRAMES 1500u            /* the test ends near arcade frame 1140; never wait past this */
/* The wait screen's moving picture: a station with the player's fighter and a spy ship circling it on opposite
 * sides, each turned the way it flies, drawn by the game's own renderer from a frame that holds nothing else.
 * 96 places round the circle, one every two frames (3.8 s a lap); radius 56 about the page's centre (112, 140),
 * clear of the station (72 x 64) and inside the rows a sideways screen shows (28 to 252), with the message below
 * at row CHASE_TEXT_ROW. Both ships are drawn pointing up at frame 0 and turn anticlockwise from there (the
 * fighter 45 degrees a frame, the spy ship 15); the flips give the other quarters. */
#define CHASE_TEXT_ROW 222
/* VEX_WAIT_TEST=6 (make ... VEX_EXTRA=-DVEX_WAIT_TEST=6), a trial build for docs/pitrex.md: the wait screen shows
 * "LISTS n CMDS nnn" in place of its message, n the number of different command lists the station (which does not
 * move) has produced so far, 9 for more than eight, and nnn the commands in its list.
 * VEX_WAIT_TEST=7 (PiTrex only: it does not fit the cart's SRAM): three lines of numbers, times in 0.1 ms.
 * "DT min max" the game's frame period; "EX min max OV n" core 1's time to replay a list and its overruns;
 * "RP n ID n CL n" uvm2_stats.replays, idle_frames and the largest ramps_clamped, all counted from the wait's
 * tenth frame. VEX_WAIT_TEST=8: the same at a refresh forced to 40 Hz, whatever OPTIONS says. */
#ifndef VEX_WAIT_TEST
#define VEX_WAIT_TEST 0
#endif
#if VEX_WAIT_TEST >= 7
#include "uvm2_bus.h"
static char wt_l1[] = "DT 000 000", wt_l2[] = "EX 000 000 OV 000", wt_l3[] = "RP 000 ID 000 CL 000";
static void wt_put(char *d, uint32_t v) { if (v > 999) v = 999; d[0] = (char)('0' + v / 100); d[1] = (char)('0' + v / 10 % 10); d[2] = (char)('0' + v % 10); }
static void wt_measure(void)
{
    static uint32_t prev, n, dmin = ~0u, dmax, emin = ~0u, emax, ov0, rp0, id0, cl;
    uint32_t now = TIMER_US(), dt = now - prev, ex = uvm2_stats.us_exec;
    prev = now;
    if (n++ < 10) { ov0 = uvm2_stats.overrun; rp0 = uvm2_stats.replays; id0 = uvm2_stats.idle_frames; return; }
    if (dt < dmin) dmin = dt;
    if (dt > dmax) dmax = dt;
    if (ex < emin) emin = ex;
    if (ex > emax) emax = ex;
    if (uvm2_stats.ramps_clamped > cl) cl = uvm2_stats.ramps_clamped;
    wt_put(wt_l1 + 3, dmin / 100); wt_put(wt_l1 + 7, dmax / 100);
    wt_put(wt_l2 + 3, emin / 100); wt_put(wt_l2 + 7, emax / 100); wt_put(wt_l2 + 14, uvm2_stats.overrun - ov0);
    wt_put(wt_l3 + 3, uvm2_stats.replays - rp0); wt_put(wt_l3 + 10, uvm2_stats.idle_frames - id0); wt_put(wt_l3 + 17, cl);
}
#define WAIT_MSG wt_l1
#define WAIT_EXTRA() do { credits_message(wt_l2, 40, put_credits, NULL); \
                          credits_message(wt_l3, 60, put_credits, NULL); wt_measure(); } while (0)
#elif VEX_WAIT_TEST == 6
static uint32_t wt_hash[8], wt_n, wt_cmds;
static char wt_msg[] = "LISTS 0 CMDS 000";
#define WAIT_MSG wt_msg
#else
#define WAIT_MSG "INITIALIZING: PLEASE WAIT"
#endif
#ifndef WAIT_EXTRA
#define WAIT_EXTRA() do { } while (0)
#endif
static const int8_t chase_sin[25] = {
    0, 4, 7, 11, 14, 18, 21, 25, 28, 31, 34, 37, 40, 42, 44, 47, 48, 50, 52, 53, 54, 55, 56, 56, 56 };

__attribute__((cold, noinline, optimize("Os"))) static void chase_frame(unsigned t)
{
    memset(&frame, 0, sizeof frame);
    for (unsigned i = 0; i < 2; i++) {
        unsigned k = (t / 2 + i * 48) % 96, q = k / 24, r = k % 24;
        unsigned hq = (q + 1) & 3, f = (hq & 1) ? 24 - r : r;      /* heading: a quarter turn on from the place */
        int sn = chase_sin[r], cs = chase_sin[24 - r];
        int x = (q & 1) ? cs : sn, y = (q & 1) ? sn : -cs;
        struct vex_sprite *sp = &frame.spr[i];

        if (q & 2) { x = -x; y = -y; }
        sp->x = (int16_t)(112 - 8 + x);
        sp->y = (int16_t)(140 + 8 + y);
        sp->color = 1;
        sp->flipx = hq < 2;
        sp->flipy = hq == 1 || hq == 2;
        sp->code = (uint8_t)(i ? 32 + (f + 2) / 4 : 2 * ((f + 6) / 12));
    }
#if VEX_WAIT_TEST == 6
    {
        uint32_t a0 = uvm2_list_commands(), h = 2166136261u, n, i;
        const uint8_t *l;
        render_station(112, 140, put_portrait, 0);
        n = uvm2_list_commands() - a0;
        l = uvm2_list_buffer() + a0 * 3u;
        for (i = 0; i < n * 3u; i++) h = (h ^ l[i]) * 16777619u;
        for (i = 0; i < wt_n; i++) if (wt_hash[i] == h) break;
        if (i == wt_n && wt_n < 8) wt_hash[wt_n++] = h;
        else if (i == wt_n) wt_n = 9;
        wt_cmds = n;
        wt_msg[6] = (char)('0' + (wt_n > 9 ? 9 : wt_n));
        wt_msg[13] = (char)('0' + n / 100 % 10); wt_msg[14] = (char)('0' + n / 10 % 10); wt_msg[15] = (char)('0' + n % 10);
    }
#else
    render_station(112, 140, put_portrait, 0);      /* first: it is at the centre, where the beam starts */
#endif
    render_scene(&frame, put_portrait, 0);
}

__attribute__((cold, noinline, optimize("Os"))) static void boot_step(void)   /* cold: the SRAM has ~2 KB to spare */
{
    uint32_t top;

    machine_run_frame(0xFF, 0xFF);
#ifdef SOUND_JACK
    if (jack_running) {
        if (sound54_ok) sound54_frame(&s54, mach.noise, mach.noise_n, noise_buf);
        else noise54_frame(&n54, mach.noise, mach.noise_n, noise_buf);
        speech52_frame(&s52, mach.speech, mach.speech_n, sbuf);
    }
#endif
    sound_frame();
#ifdef SOUND_JACK
    if (jack_running) wsg_frame(&wsg, mach.wsg, wsg_buf);        /* its state only: nothing goes to the jack */
#endif
    arcade_frame_done();
    grab_frame();
    nstars = starfield_frame(&starfield, mach.starcontrol, mach.starclr,
                             mach.videolatch[4], mach.videolatch[5], stars, 128);
    if (hiscore_frame(machine_ram(), &top))
        machine_set_high_score(top);
}
#endif

int main(void)
{
    v_init();
    starfield_init();
    starfield_reset(&starfield);
#ifndef NO_PI
    uvm2_set_refresh((unsigned)uvm2_setting_hz);   /* the build's 50 Hz unless OPTIONS changed it (0 = MAX) */
#if VEX_WAIT_TEST == 8
    uvm2_set_refresh(40);
#endif
#else
    uvm2_set_refresh(VEX_HZ);
#endif

    stage("OPENING ROMSET");
    RomzipMem m;
    if (!romzip_open_cart(&m)) error_screen("NO ROMSET", 0);
    stage("LOADING ROMS");
    const char *bad = 0;
    if (cpus_load(&m.handle, &bad)) error_screen("ROM MISSING", bad);
    /* the colour PROMs decide which panel tiles show (hud.c): read from the same romset */
    static uint8_t pal[32], lut[256];
    unsigned long got = 0;
    if (romzip_load_named(&m.handle, "bos1-6.6b", pal, sizeof pal, &got) || got != sizeof pal) error_screen("ROM MISSING", "bos1-6.6b");
    if (romzip_load_named(&m.handle, "bos1-5.4m", lut, sizeof lut, &got) || got != sizeof lut) error_screen("ROM MISSING", "bos1-5.4m");
    if (romzip_load_named(&m.handle, "bos1_9.5n", speech_rom, 4096, &got) || got != 4096) error_screen("ROM MISSING", "bos1_9.5n");
    if (romzip_load_named(&m.handle, "bos1_10.5m", speech_rom + 4096, 4096, &got) || got != 4096) error_screen("ROM MISSING", "bos1_10.5m");
    if (romzip_load_named(&m.handle, "bos1_11.5k", speech_rom + 8192, 4096, &got) || got != 4096) error_screen("ROM MISSING", "bos1_11.5k");
#ifdef SOUND_JACK
    /* one image for both sound paths: OPTIONS' SOUND JACK (0, the kit's default) runs the emulated sound on the
     * cartridge's jack, SOUND VECTREX the AY mapping (ay_map) on the console. Read once, here, as the kit asks. */
#if defined(VEX_AY_ONLY)
    int want_jack = 0;                   /* a trial build: the AY mapping on a board whose OPTIONS has no SOUND line */
#elif !defined(NO_PI)
    int want_jack = uvm2_setting_audio == 0;
#else
    int want_jack = 1;
#endif
    if (want_jack) {
    if (romzip_load_named(&m.handle, "bos1-1.1d", wsg_prom, sizeof wsg_prom, &got) || got != sizeof wsg_prom) error_screen("ROM MISSING", "bos1-1.1d");
    wsg_init(&wsg, wsg_prom);
    noise54_init(&n54);
    speech52_init(&s52, speech_rom);
    /* the 54xx's own program from namco54.zip, once, next to the other ROM loads. A missing or bad
     * file is not an error screen: the noise54 model stays as the fallback. */
    sound54_fallback = 1;
#ifndef NO_PI
    sound54_ok = sound54_load_zip(rom54);
#endif
    if (sound54_ok) {
        sound54_init(&s54, rom54);
        sound54_fallback = 0;
    }
    jack_running = jack_start();
    }
#endif
    hud_init(pal, lut);
    ay_map_reset(&ay);
    ay_map_speech_init(&ay, speech_rom);
#ifndef NO_PI
    /* SPEAKER mode: build the kit's .vsmp samples once, in the free PSRAM area.
     * With the jack running it has the speech itself, so build nothing. */
    if (!jack_is_running()) {
        uint32_t smp_max = 0;
        uint8_t *smp_buf = (uint8_t *)uvm2_smp_bundle_buffer(&smp_max);

        speech_smp_build(speech_rom, smp_buf, smp_max, speech_blob);
    }
#endif

    stage("STARTING Z80S");
    machine_reset(512);
    /* the two wait loops whose skip leaves the shared RAM byte-identical over the attract recording and session 2
     * (host_run IDLE=..., 2026-11-26): main $3139 "CP (HL); JR Z" on $807C, sub2 $00A6 "JR $" (NMI-driven).
     * The sub's $1D2A poll of 06xx_1 is NOT safe: skipping it moves the sub's NMI exits (RAM differs at frame 1005). */
    machine_idle_pc[CPU_MAIN] = 0x3139;
    machine_idle_pc[CPU_SUB2] = 0x00A6;
    /* three more wait loops fast-forwarded exactly (machine.c): shared RAM, interrupt counts, 52xx bytes and star
     * registers identical on all five recordings (gate 35); 21% of the play session's cycles, 2026-11-28 */
    machine_ffwd = 7;

#ifndef NO_PI
    /* Vexonian's own title and credits pages (Task 28): 5 s a page, round and round until button 4 starts the
     * game; button 1 turns to the next page at once. A button held over from the OPTIONS screen is not a new press.
     *
     * The board's start-up test (about 19 s of RAM and ROM checks before the attract mode) runs behind the pages,
     * at the arcade's own speed: each Vectrex frame runs the arcade cycles the clock owes, as the main loop does,
     * and never more than 22 ms' worth, so a frame that ran long does not make the next one longer still (a first
     * version that used all the time the last frame took stretched the frames to 60 ms and blanked the pages in
     * the emulator). When it is done the board is held, so the
     * attract mode starts from its beginning when button 4 comes. Button 4 before that shows a wait message until
     * it is done (a player took the test for a crash, 2026-12-01). */
    {
        uint8_t held = currentButtonState;
        int t = 0, page = 0, pages = credits_page_count(), ready = 0, go = 0;
        uint32_t t_prev = TIMER_US();
        uint64_t boot_target = machine_frame_end() - CYCLES_PER_FRAME;

        for (;;) {
            uint8_t b, pressed;

            v_WaitRecal();
            v_readButtons();
            if (!ready) {
                uint32_t now = TIMER_US(), dt = now - t_prev;

                t_prev = now;
                if (dt > 22000u) dt = 22000u;
                boot_target += (uint64_t)dt * CPU_HZ / 1000000u;
                while (!ready && machine_frame_end() <= boot_target) {
                    boot_step();
                    ready = hiscore_ready() || (uint32_t)mach.frame >= BOOT_MAX_FRAMES;
                }
                if (!ready) machine_run_partial(boot_target);
            }
            if (go) {
                /* The picture first, from the centre where the beam starts, with the kit's re-zero by distance
                 * alone, as the game draws its scene; then the message, after a re-zero of its own. With a
                 * re-zero by count in the picture (4, then the HUD's 16) a PiTrex drew part of the station or a
                 * ship in the wrong place for a frame, a few times in the wait (console 2026-12-02/03: without
                 * the station it was steadier, without the text no different), which the game's scene never
                 * did. */
                uvm2_zero_every = 0;
                chase_frame((unsigned)t++);
                uvm2_draw_reset();
                uvm2_draw_invalidate();
                uvm2_zero_every = 4;
                credits_message(WAIT_MSG, CHASE_TEXT_ROW, put_credits, NULL);
                WAIT_EXTRA();
            } else {
                uvm2_zero_every = 4;
                credits_frame(page * CREDITS_PAGE_FRAMES + t, put_credits, NULL);
            }
            uvm2_zero_every = 0;
            b = currentButtonState;
            pressed = (uint8_t)(b & (uint8_t)~held);
            held = b;
            if (pressed & 0x08)
                go = 1;                                  /* button 4: start the game, once the test is done */
            if (go && ready)
                break;
            if (go)
                continue;
            if ((pressed & 0x01) || ++t >= CREDITS_PAGE_FRAMES) {
                page = (page + 1) % pages;               /* button 1, or 5 s: the next page */
                t = 0;
            }
        }
        prev_buttons = currentButtonState;
    }
#endif

    /* arcade cycles owed so far: from where the board stands (the start-up test already run behind the pages) */
    uint64_t target = machine_frame_end() - CYCLES_PER_FRAME;
#ifdef VEX_STATUS
    machine_progress = progress;
#endif
#ifndef NO_PI
    hud_radar_begin = radar_begin;
    hud_radar_end = radar_end;
    hud_row_begin = row_begin;
#endif
    for (;;) {
        LED(0, 0, 60);                                   /* blue: in the kit (frame hand-over, controls) */
        uint32_t tw = TIMER_US();
        v_WaitRecal();
        tw = TIMER_US() - tw;
        {
            static uint32_t t_prev;
            uint32_t t = TIMER_US(), period = t - t_prev;
            t_prev = t;
            if (period > 21000u) { star_budget -= 20; if (star_budget < 120) star_budget = 120; }
            else if (star_budget < 400) star_budget += 2;
        }
        perf.wait_sum += tw; if (tw > perf.wait_max) perf.wait_max = tw;
        v_readButtons();
        v_readJoystick1Analog();
        uint8_t in0, in1;
        read_controls(&in0, &in1);
        uint32_t snd_us = 0;
        if (!paused) {
            LED(60, 0, 60);                              /* magenta: emulating */
            uint32_t t0 = TIMER_US();
#ifdef VEX_STATUS
            prog_t0 = t0;
#endif
            /* the arcade cycles the clock owes (frame_cycles(): 61,440 a 50 Hz frame), split mid-frame where they fall,
             * instead of 1 or 2 whole arcade frames: every Vectrex frame costs about the same (a 2-frame one ran
             * ~17 ms and missed the 20 ms deadline, console 2026-11-26). Each completed arcade frame is snapshotted
             * for drawing, so the picture is never half-updated. */
            target += frame_cycles();
            while (machine_frame_end() <= target) {
                machine_run_frame(in0, in1);
#ifdef SOUND_JACK
                if (jack_running) {
                    uint32_t ts = TIMER_US();
#ifdef UVM2_USB_MONITOR
                    spike.noise_n += mach.noise_n; spike.speech_n += mach.speech_n;
#endif
                    if (sound54_ok) sound54_frame(&s54, mach.noise, mach.noise_n, noise_buf);
                    else noise54_frame(&n54, mach.noise, mach.noise_n, noise_buf);
#ifdef UVM2_USB_MONITOR
                    uint32_t t5 = TIMER_US(); spike.s54_us += (uint16_t)(t5 - ts);
#endif
                    speech52_frame(&s52, mach.speech, mach.speech_n, sbuf);
#ifdef UVM2_USB_MONITOR
                    spike.s52_us += (uint16_t)(TIMER_US() - t5);
#endif
                    snd_us += TIMER_US() - ts;
                }
#endif
                sound_frame();
#ifdef SOUND_JACK
                if (jack_running) {
                    uint32_t ts = TIMER_US();
                    wsg_frame(&wsg, mach.wsg, wsg_buf);
#ifdef UVM2_PITREX
                    /* A PiTrex plays this mix through the console's 4-bit volume register, and the SDK turns the
                     * level up to whatever is loudest at the moment. The game's steady background drone (the tone
                     * generator at about 6,000 peak to peak, against 24,000 for the music) is a quiet bed on the
                     * jack; here it came out as loud as everything else whenever nothing louder played, and buried
                     * the effects (console 2026-12-02). A frame of the tone generator that quiet is left out. */
                    {
                        int lo = wsg_buf[0], hi = wsg_buf[0];
                        for (int i = 1; i < WSG_FRAME_SAMPLES; i++) {
                            if (wsg_buf[i] < lo) lo = wsg_buf[i];
                            if (wsg_buf[i] > hi) hi = wsg_buf[i];
                        }
                        if (hi - lo < VEX_DRONE_P2P) memset(wsg_buf, 0, sizeof wsg_buf);
                    }
#endif
                    for (int i = 0; i < WSG_FRAME_SAMPLES; i++)
                        wsg_buf[i] = jack_mix3(wsg_buf[i], noise_buf[i], sbuf[i]);
#ifdef UVM2_USB_MONITOR
                    spike.wsg_us += (uint16_t)(TIMER_US() - ts);
#endif
                    snd_us += TIMER_US() - ts;
                    jack_push(wsg_buf, WSG_FRAME_SAMPLES);
                    (void)jack_pump();           /* top up the DMA now too: a long redraw ran it dry between
                                                  * once-a-frame pumps (jack_short, console 2026-11-28) */
                }
#endif
                arcade_frame_done();
                grab_frame();
#ifdef UVM2_USB_MONITOR
                memcpy((void *)&HIST[hist_n % HIST_N], &frame, sizeof frame);
                hist_n++;
#endif
                nstars = starfield_frame(&starfield, mach.starcontrol, mach.starclr,
                                         mach.videolatch[4], mach.videolatch[5], stars, 128);
            }
            machine_run_partial(target);
            emu_us = TIMER_US() - t0;
        }
        {
            uint32_t top;
            if (hiscore_frame(machine_ram(), &top))          /* restore once, then save a changed table */
                machine_set_high_score(top);                 /* the score chip keeps its own high score */
        }
        LED(60, 60, 0);                                  /* yellow: sound and drawing */
#ifdef SOUND_JACK
        if (jack_running) { if (jack_pump()) perf.jack_short++; }
        sound_out(jack_running ? 1 : paused);
#else
        sound_out(paused);
#endif
        uint32_t tl = TIMER_US();
        strokes = 0;
#ifndef NO_PI
        {
            static uint32_t bf_prev;
            busy_frame = (uint32_t)mach.frame - bf_prev >= 2u;
            bf_prev = (uint32_t)mach.frame;
        }
#endif
        /* the kit rotated the drawing on its OPTIONS screen (SCREEN HORIZONTAL): use the arcade's landscape
         * layout and centre the 280 x 224 canvas; NO_PI builds have no rotation and stay portrait */
#ifndef NO_PI
        landscape = uvm2_draw_rotated();
#else
        landscape = 0;
#endif
        hud_set_layout(landscape);
        uint32_t tp = TIMER_US();
        render_scene(&frame, put, 0);
        perf.scene_sum += TIMER_US() - tp;
        tp = TIMER_US();
        uvm2_zero_every = hud_zero_every;    /* the HUD's text too, less often than the credits' 4 (it costs beam
                                              * time in play); radar_begin/end switch to the radar's and back */
        field_text();
        uvm2_zero_every = hud_zero_every;
        panel_text();
        render_hud_radar(&frame, put, 0);
        uvm2_zero_every = 0;
        perf.hud_sum += TIMER_US() - tp;
        tp = TIMER_US();
        /* the stars get what is left of the stroke budget (console 2026-11-26: ~110 us of beam per stroke, 50 Hz
         * holds up to ~200 strokes a frame); a rotating start so every star shows in turn (a twinkle) */
        {
            /* the count shown eases toward what fits (at most 2 fewer or 1 more a frame) and never drops below
             * 12, so a busy scene thins the stars out instead of switching them all off at once */
            static int shown;
            int room = star_budget - (int)strokes;
            if (room < shown - 2) shown -= 2; else if (room > shown) shown++; else shown = room;
            if (shown < 12) shown = 12;
            int n = nstars < shown ? nstars : shown;
            static int rot;
            static struct star pick[128];
            if (n > 0) {                            /* spread over the whole list (it is in raster order) */
                for (int i = 0; i < n; i++) pick[i] = stars[(rot + (i * nstars) / n) % nstars];
                rot = (rot + 1) % nstars;
                starfield_draw(pick, n, put, 0);
            }
        }
        perf.star_sum += TIMER_US() - tp;
        vframes++;
#if defined(VEX_STATUS) && !defined(UVM2_USB_MONITOR)  /* monitor builds: tools/perfmon.py instead (88 strokes) */
        status();
#endif
        tl = TIMER_US() - tl;
        last_list_us = tl;
#ifndef NO_PI
        last_beam_us = uvm2_list_cycles() * 2u / 3u;   /* 1.5 MHz bus */
#endif
#ifdef UVM2_USB_MONITOR
        {
            static uint32_t sw0, af0;
            spike.vframe = vframes; spike.aframe = mach.frame;
            spike.afr = (uint8_t)(mach.frame - af0); af0 = mach.frame;
            uint32_t snd = (uint32_t)spike.s54_us + spike.s52_us + spike.wsg_us;
            spike.z80_us = (uint16_t)(paused ? 0 : (emu_us > snd ? emu_us - snd : 0));
            spike.list_us = (uint16_t)tl; spike.wait_us = (uint16_t)tw;
            spike.switches = (uint16_t)(cpu_switches - sw0); sw0 = cpu_switches;
            spike.strokes = (uint16_t)strokes;
            spike.flags = (uint8_t)((panel_builds != spike_pb) | (field_builds != spike_fb) << 1);
            spike_pb = panel_builds; spike_fb = field_builds;
            volatile uint32_t *d = SPIKES + (spike_n % SPIKE_N) * (sizeof spike / 4);
            uint32_t s[sizeof spike / 4];   /* memcpy, not a cast: read as uint32_t the compiler dropped the 16-bit
                                               fields' stores before the memset below (console 2026-11-28) */
            memcpy(s, &spike, sizeof s);
            for (unsigned i = 0; i < sizeof spike / 4; i++) d[i] = s[i];
            spike_n++;
            memset(&spike, 0, sizeof spike);
        }
#endif
        perf.list_sum += tl; if (tl > perf.list_max) perf.list_max = tl;
        perf.emu_sum += paused ? 0 : emu_us; if (!paused && emu_us > perf.emu_max) perf.emu_max = emu_us;
        perf.snd_sum += paused ? 0 : snd_us; if (!paused && snd_us > perf.snd_max) perf.snd_max = snd_us;
        perf.strokes_sum += strokes; if (strokes > perf.strokes_max) perf.strokes_max = strokes;
        perf.vframes = vframes; perf.aframes = mach.frame; perf.star_mode = (uint32_t)star_budget << 8;   /* low byte: the old button-3 star setting, always 0 */ perf.t_now = TIMER_US();
    }
    return 0;
}
