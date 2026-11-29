/* host_bench.c -- the desktop side of P0-7b: same workload, same mz80, no Vectrex.
 *
 *   make host && ./build/host_bench
 *
 * Prints the desktop's emulated MHz (a sanity number only) and the workload's average
 * T-states per instruction, counted by stepping one instruction at a time. The cart
 * shows MHz; divide it by this ratio for instructions per second. It also checks the
 * workload runs correctly: the pass counter at $5000 advances and IO stays 0. */
#include <stdio.h>
#include <time.h>
#include "workload.h"

int main(void)
{
    vex_setup();
    /* T-states per instruction: step 1,000,000 instructions */
    unsigned long long t = 0, n = 0;
    for (n = 0; n < 1000000ull; n++) {
        mz80exec(1);
        t += mz80GetElapsedTicks(1);
    }
    double tpi = (double)t / (double)n;
    unsigned passes0 = vex_mem[0x5000];

    vex_setup();
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    unsigned long long tt = 0;
    for (int f = 0; f < 600; f++) {
        mz80exec(BOSCO_T_PER_FRAME);
        tt += mz80GetElapsedTicks(1);
    }
    clock_gettime(CLOCK_MONOTONIC, &b);
    double us = (b.tv_sec - a.tv_sec) * 1e6 + (b.tv_nsec - a.tv_nsec) / 1e3;
    printf("t_per_instr %.3f\n", tpi);
    printf("host_mhz %.1f\n", tt / us);
    printf("frame_t %u emulated %llu\n", BOSCO_T_PER_FRAME, tt / 600);
    printf("passes_after_1M_instr %u io_hits %u\n", passes0, vex_io_hits);
    return (passes0 > 0 && vex_io_hits == 0) ? 0 : 1;
}
