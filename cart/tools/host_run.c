/* host_run.c -- the Phase 1 desktop harness.
 *
 *   host_run ROMS.zip trace N               the main CPU's PC before each of its first N instructions (P1-2)
 *   host_run ROMS.zip run IODIR N [Q]       run N frames with the inputs of a vexio recording (IODIR/ports.txt),
 *                                           compare $7800-$8FFF after every frame with IODIR/ram.bin (P1-3);
 *                                           Q = cycles per CPU turn (default 512)
 * Same sources as the cart; the romset is read with the kit's romzip, as on the cart. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "cpus.h"
#include "machine.h"
extern unsigned long machine_idle_slices;
#include "romzip.h"

extern const unsigned char *romzip_host_base;
extern size_t romzip_host_len;

static unsigned char *slurp(const char *path, unsigned long *n)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); *n = (unsigned long)ftell(f); fseek(f, 0, SEEK_SET);
    unsigned char *b = malloc(*n ? *n : 1);
    if (fread(b, 1, *n, f) != *n) { fclose(f); free(b); return NULL; }
    fclose(f);
    return b;
}

static unsigned long pchist[3][0x10000];
static unsigned long loopc[2];
static unsigned long busy[3];   /* slices that did not end in the CPU's wait loop (main $3137-$313B, sub's 06xx poll
                                 * $1D2A-$1D2F, sub2 $00A6): HOST_FRAMETIME */
static void slice_end(int cpu, unsigned pc)
{
    pc &= 0xFFFF;
    pchist[cpu][pc]++;
    if (!(cpu == 0 ? pc >= 0x3137 && pc <= 0x313B : cpu == 1 ? pc >= 0x1D2A && pc <= 0x1D2F : pc == 0x00A6))
        busy[cpu]++;
    if (cpu == 0 && ((pc >= 0x3239 && pc <= 0x3241) || (pc >= 0x3113 && pc <= 0x311B))) loopc[0]++;   /* wait C frames */
    if (cpu == 0 && pc >= 0x06F2 && pc <= 0x070C) loopc[1]++;                                       /* main poll */
}
static FILE *iolog;
static int iolog_nopoll;   /* HOST_IOLOG_NOPOLL: leave out reads of the 06xx control registers (busy polls) */
static void log_io(int cpu, int w, unsigned a, unsigned d)
{
    if (iolog_nopoll && !w && (a == 0x7100 || a == 0x9100)) return;
    uint64_t f0 = (uint64_t)mach.frame * CYCLES_PER_FRAME;
    fprintf(iolog, "%u %c %c %04x %02x %.1f\n", mach.frame, "ms2"[cpu], w ? 'W' : 'R', a, d,
            (double)(mach.clk[cpu] - f0) * 1e6 / CPU_HZ);
}

static const char *region(unsigned a)
{
    if (a < 0x8000) return "ram $7800";
    if (a < 0x8400) return "radar/text tiles";
    if (a < 0x8800) return "playfield tiles";
    if (a < 0x8C00) return "radar attrs";
    return "playfield attrs";
}

int main(int argc, char **argv)
{
    if (argc < 4) { fprintf(stderr, "usage: host_run ROMS.zip trace N | run IODIR N [Q]\n"); return 2; }
    unsigned long zn;
    unsigned char *z = slurp(argv[1], &zn);
    if (!z) { fprintf(stderr, "cannot read %s\n", argv[1]); return 1; }
    romzip_host_base = z; romzip_host_len = zn;
    RomzipMem m;
    if (!romzip_open_cart(&m)) { fprintf(stderr, "not a zip\n"); return 1; }
    const char *bad = NULL;
    int e = cpus_load(&m.handle, &bad);
    if (e) { fprintf(stderr, "romset: error %d on %s\n", e, bad ? bad : "?"); return 1; }

    if (!strcmp(argv[2], "trace")) {
        machine_reset(512);
        long n = atol(argv[3]);
        cpus_select(CPU_MAIN);
        for (long i = 0; i < n; i++) { printf("%04X\n", cpus_pc()); mz80exec(1); }
        return 0;
    }
    if (!strcmp(argv[2], "run") && argc >= 5) {
        char path[4096];
        long frames = atol(argv[4]);
        unsigned q = argc > 5 ? (unsigned)atoi(argv[5]) : 512;
        snprintf(path, sizeof path, "%s/ram.bin", argv[3]);
        unsigned long rn; unsigned char *ref = slurp(path, &rn);
        snprintf(path, sizeof path, "%s/ports.txt", argv[3]);
        FILE *pf = fopen(path, "r");
        if (!pf) { fprintf(stderr, "cannot read %s/ports.txt\n", argv[3]); return 1; }
        if (ref) {                                   /* no ram.bin: a scripted run, nothing to compare */
            long nref = (long)(rn / SHARED_N);
            if (frames > nref) frames = nref;
        }
        static unsigned in0[1 << 16], in1[1 << 16];
        char line[256];
        for (long i = 0; i < (1 << 16); i++) in0[i] = in1[i] = 0xFF;
        while (fgets(line, sizeof line, pf)) {      /* "# frame :DSWA :DSWB :IN0 :IN1" then "f dswa dswb in0 in1" */
            unsigned f, a, b, c, d;
            if (line[0] != '#' && sscanf(line, "%u %x %x %x %x", &f, &a, &b, &c, &d) == 5 && f < (1u << 16)) { in0[f] = c; in1[f] = d; }
        }
        if (getenv("VBL")) VBLANK_LINE = (unsigned)atoi(getenv("VBL"));
        extern int SNAP_OFFSET;
        if (getenv("SNAP")) SNAP_OFFSET = atoi(getenv("SNAP"));
        extern int IRQ_ACCEPT_CYCLES;
        if (getenv("IRQCYC")) IRQ_ACCEPT_CYCLES = atoi(getenv("IRQCYC"));
        extern int NMI_ACCEPT_CYCLES;
        if (getenv("NMICYC")) NMI_ACCEPT_CYCLES = atoi(getenv("NMICYC"));
        extern int X06_PHASE;
        if (getenv("PHASE")) X06_PHASE = atoi(getenv("PHASE"));
        extern unsigned START_DELAY;
        if (getenv("DELAY")) START_DELAY = (unsigned)atoi(getenv("DELAY"));
        machine_reset(q);
        extern unsigned machine_idle_pc[3];          /* IDLE=main,sub,sub2 in hex (0 = none) */
        if (getenv("FFWD")) machine_ffwd = atoi(getenv("FFWD"));
        if (getenv("IDLE")) sscanf(getenv("IDLE"), "%x,%x,%x", &machine_idle_pc[0], &machine_idle_pc[1], &machine_idle_pc[2]);
        extern void (*machine_slice_hook)(int, unsigned);
        if (getenv("HOST_PCHIST") || getenv("HOST_FRAMETIME")) machine_slice_hook = slice_end;
        extern void (*machine_io_log)(int, int, unsigned, unsigned);
        if (getenv("HOST_IOLOG")) { iolog = fopen(getenv("HOST_IOLOG"), "w"); machine_io_log = log_io;
            iolog_nopoll = getenv("HOST_IOLOG_NOPOLL") != NULL; }
        long matched = 0, first_bad = -1;
        extern FILE *machine_trace; extern unsigned machine_trace_from, machine_trace_to;
        if (getenv("MTRACE")) { machine_trace = fopen("build/mtrace.txt", "w");
            sscanf(getenv("MTRACE"), "%u-%u", &machine_trace_from, &machine_trace_to); }
        FILE *dump = getenv("HOST_DUMP") ? fopen(getenv("HOST_DUMP"), "wb") : NULL;
        /* HOST_STATS=file: per frame "frame irq_main irq_sub nmi_main nmi_sub nmi_sub2" (counts in that frame) */
        FILE *stats = getenv("HOST_STATS") ? fopen(getenv("HOST_STATS"), "w") : NULL;
        /* HOST_STARREGS=file: per arcade frame "frame starcontrol starclr q4 q5" for tools/starfield.py */
        FILE *starregs = getenv("HOST_STARREGS") ? fopen(getenv("HOST_STARREGS"), "w") : NULL;
        /* HOST_SPEECH=file: after every arcade frame, "S <frame> <byte>" for each 52xx byte captured */
        FILE *speech = getenv("HOST_SPEECH") ? fopen(getenv("HOST_SPEECH"), "w") : NULL;
        /* HOST_FRAMETIME=file: per arcade frame "frame ns switches idle_slices noise_bytes speech_bytes busy_main busy_sub
         * busy_sub2" (busy: slices that ended outside the CPU's wait loop): the host's
         * time for the frame (a proxy for the cart's; run it a few times and take the smallest) and what was in it */
        FILE *ftime = getenv("HOST_FRAMETIME") ? fopen(getenv("HOST_FRAMETIME"), "w") : NULL;
        unsigned long prev[5] = { 0 }, psw = 0, pidle = 0, pnb = 0, psb = 0;
        for (long f = 0; f < frames; f++) {
            struct timespec ta, tb;
            if (ftime) clock_gettime(CLOCK_MONOTONIC, &ta);
            machine_run_frame((uint8_t)in0[f + 1], (uint8_t)in1[f + 1]);
            if (ftime) {
                clock_gettime(CLOCK_MONOTONIC, &tb);
                fprintf(ftime, "%ld %ld %lu %lu %lu %lu %lu %lu %lu %lu %lu\n", f,
                        (long)((tb.tv_sec - ta.tv_sec) * 1000000000L + (tb.tv_nsec - ta.tv_nsec)),
                        cpu_switches - psw, machine_idle_slices - pidle, mach.noise_bytes - pnb, mach.speech_bytes - psb,
                        busy[0], busy[1], busy[2], loopc[0], loopc[1]);
                busy[0] = busy[1] = busy[2] = loopc[0] = loopc[1] = 0;
                psw = cpu_switches; pidle = machine_idle_slices; pnb = mach.noise_bytes; psb = mach.speech_bytes;
                mach.noise_n = 0;
            }
            if (speech) {
                for (int i = 0; i < mach.speech_n; i++)
                    fprintf(speech, "S %u %02x\n", mach.frame, mach.speech[i]);
                mach.speech_n = 0;
            }
            if (starregs)
                fprintf(starregs, "%u %u %u %u %u\n", mach.frame, mach.starcontrol, mach.starclr,
                        mach.videolatch[4], mach.videolatch[5]);
            if (stats) {
                unsigned long now[5] = { mach.irqs[0], mach.irqs[1], mach.nmis[0], mach.nmis[1], mach.nmis[2] };
                fprintf(stats, "%ld %lu %lu %lu %lu %lu\n", f, now[0] - prev[0], now[1] - prev[1],
                        now[2] - prev[2], now[3] - prev[3], now[4] - prev[4]);
                memcpy(prev, now, sizeof prev);
            }
            if (!ref) continue;
            const uint8_t *s = machine_shared(), *r = ref + f * SHARED_N;
            if (dump) fwrite(s, 1, SHARED_N, dump);
            if (getenv("PCS") && f >= atol(getenv("PCS")) && f < atol(getenv("PCS")) + 6) {
                static unsigned long lastn;
                printf("  main nmis this frame %lu, x0 ctrl %02X active %u period %llu\n", mach.nmis[0] - lastn, mach.x[0].ctrl, mach.x[0].active, (unsigned long long)mach.x[0].period);
                lastn = mach.nmis[0];
                cpus_select(CPU_MAIN);
                printf("frame %ld: main pc %04X iff %u sp %04X | sub pc %04X iff %u | sub2 pc %04X\n", f, cpu_ctx[0].z80pc,
                       cpu_ctx[0].z80iff, cpu_ctx[0].z80sp, cpu_ctx[1].z80pc, cpu_ctx[1].z80iff, cpu_ctx[2].z80pc);
            }
            unsigned diff = 0, first = 0;
            for (unsigned i = 0; i < SHARED_N; i++) if (s[i] != r[i]) { if (!diff) first = i; diff++; }
            if (!diff) matched++;
            else if (first_bad < 0) {
                first_bad = f;
                printf("first difference: frame %ld, %u bytes differ, first at $%04X (%s): got %02X want %02X\n",
                       f, diff, SHARED_LO + first, region(SHARED_LO + first), s[first], r[first]);
            }
        }
        if (stats) fclose(stats);
        if (starregs) fclose(starregs);
        if (speech) fclose(speech);
        if (getenv("HOST_PCHIST")) {             /* the 12 commonest slice-end PCs per CPU */
            for (int c = 0; c < 3; c++) {
                printf("cpu %d:", c);
                for (int k = 0; k < 12; k++) {
                    unsigned best = 0;
                    for (unsigned a = 1; a < 0x10000; a++) if (pchist[c][a] > pchist[c][best]) best = a;
                    if (!pchist[c][best]) break;
                    printf(" %04X:%lu", best, pchist[c][best]);
                    pchist[c][best] = 0;
                }
                printf("\n");
            }
        }
        if (iolog) fclose(iolog);
        printf("nmis main %lu sub %lu sub2 %lu, irqs main %lu sub %lu, switches %lu\n", mach.nmis[0], mach.nmis[1],
               mach.nmis[2], mach.irqs[0], mach.irqs[1], cpu_switches);
        if (machine_ffwd) printf("fast-forwarded cycles %lu\n", machine_ffwd_cycles);
        printf("frames %ld, identical %ld, first difference %ld, accesses above $98FF %lu\n", frames, matched, first_bad, mach.high_hits);
        return 0;
    }
    fprintf(stderr, "unknown mode %s\n", argv[2]);
    return 2;
}
