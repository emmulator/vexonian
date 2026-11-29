/* mz80bench -- P0-7b: how fast does mz80 run on the UVMC2's RP2350?
 *
 * Every frame core 0 runs one Bosconian frame's worth of Z80 time (3 CPUs x 50,688
 * T-states, i.e. full speed with no idle skipping) of the workload in workload.h and
 * times it with the RP2350's 1 MHz timer, while core 1 draws this screen as usual.
 *
 * ON SCREEN
 *   Z80 MHZ    emulated T-states per microsecond, averaged since start
 *   FRAME MS   milliseconds to emulate one full Bosconian frame (budget: 16.5 at the
 *              arcade's 60.6 Hz; skipping the wait loops roughly halves the work)
 *   PASSES     frames timed so far, so you can see it is alive
 *   IO         must stay 0 (the workload never touches an I/O range)
 */
#include <vpy.h>
#include "workload.h"

#define TIMER_US() (*(volatile unsigned int *)0x400B0028u)   /* TIMER0 TIMERAWL, as aae_perf.h */

static unsigned long long s_t;     /* T-states emulated */
static unsigned long long s_us;    /* microseconds spent */
static unsigned s_frames;
static unsigned s_last_us;         /* this frame */

static void put_fixed(int x, int y, const char *label, unsigned tenths)
{
    char b[24];
    int n = 0, i;
    char d[12];
    int k = 0;
    for (i = 0; label[i]; i++) b[n++] = label[i];
    unsigned whole = tenths / 10;
    do { d[k++] = (char)('0' + whole % 10); whole /= 10; } while (whole && k < 10);
    while (k) b[n++] = d[--k];
    b[n++] = '.';
    b[n++] = (char)('0' + tenths % 10);
    b[n] = 0;
    vpy_print_text(x, y, b);
}

static void setup(void)
{
    vex_setup();
}

static void loop(void)
{
    unsigned t0 = TIMER_US();
    mz80exec(BOSCO_T_PER_FRAME);
    unsigned dt = TIMER_US() - t0;
    s_t += mz80GetElapsedTicks(1);
    s_us += dt;
    s_last_us = dt;
    s_frames++;

    unsigned mhz10 = s_us ? (unsigned)(s_t * 10ull / s_us) : 0;
    /* average time for one full Bosconian frame, in tenths of a ms */
    unsigned ms10 = s_frames ? (unsigned)(s_us / s_frames / 100ull) : 0;

    vpy_set_text_size(10);
    vpy_print_text(-70, 100, "MZ80 BENCH");
    vpy_set_text_size(8);
    put_fixed(-110, 50, "Z80 MHZ ", mhz10);
    put_fixed(-110, 20, "FRAME MS ", ms10);
    put_fixed(-110, -10, "LAST MS ", s_last_us / 100u);
    vpy_print_text(-110, -40, "PASSES");
    vpy_print_number(10, -40, (long)s_frames);
    vpy_print_text(-110, -70, "IO");
    vpy_print_number(10, -70, (long)vex_io_hits);
    vpy_draw_rect(-120, -120, 240, 240, 40);
}

int main(void)
{
    vpy_run(setup, loop);
    return 0;
}
