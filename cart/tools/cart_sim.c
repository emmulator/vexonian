/* cart_sim.c -- runs the cartridge's main.c on the desktop with the kit's calls stubbed (P1-8).
 *
 *     build/cart_sim ROMS.zip VEXFRAMES [SCRIPT]
 *
 * Every Vectrex frame (v_WaitRecal) it prints one line every 50 frames: the frame, the arcade frames run,
 * the strokes drawn and how many sprites were visible. SCRIPT is "frame buttons joyx joyy" lines (buttons as
 * the Vectrex reports them: bit n-1 = button n); between lines the controls hold their last value.
 * It exits after VEXFRAMES frames with "ok". */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>
#include "machine.h"
#include "hiscore.h"
#include "romzip.h"

extern const unsigned char *romzip_host_base;
extern size_t romzip_host_len;
int vex_main(void);

uint8_t currentButtonState;
int8_t currentJoy1X, currentJoy1Y;
static long vframe, limit, strokes, arcade_last;
static FILE *script, *svg;          /* SIM_SVG=VFRAME:PATH draws that Vectrex frame's strokes as an SVG */
static long svg_at = -1;
static long next_at = -1; static int nb, nx, ny;

/* ---- the high-score file on the host ($SIM_SD_DIR/.conf/VEXONIAN.HI) ------------------------- */
static const char *sd_path(char *path, size_t n, int make_dir)
{
    const char *dir = getenv("SIM_SD_DIR");
    if (!dir || !*dir) return NULL;                 /* no SIM_SD_DIR: no file access at all */
    if (make_dir) {
        char conf[1024];
        snprintf(conf, sizeof conf, "%s/.conf", dir);
        mkdir(conf, 0777);
    }
    snprintf(path, n, "%s/.conf/VEXONIAN.HI", dir);
    return path;
}

uint32_t hiscore_file_read(uint8_t *buf, uint32_t max)
{
    char path[1024];
    const char *p = sd_path(path, sizeof path, 0);
    FILE *f;
    long sz;
    size_t got;

    if (!p) return 0;
    f = fopen(p, "rb");
    if (!f) return 0;
    if (fseek(f, 0, SEEK_END) != 0 || (sz = ftell(f)) < 0 || (unsigned long)sz > max) {
        fclose(f);
        return 0;
    }
    rewind(f);
    got = fread(buf, 1, (size_t)sz, f);
    fclose(f);
    return got == (size_t)sz ? (uint32_t)got : 0;
}

int hiscore_file_write(const uint8_t *buf, uint32_t n)
{
    char path[1024];
    const char *p = sd_path(path, sizeof path, 1);
    FILE *f;
    size_t put;

    if (!p) return 0;
    f = fopen(p, "wb");
    if (!f) return 0;
    put = fwrite(buf, 1, n, f);
    fclose(f);
    return put == n;
}

/* ---- SIM_VDUMP / SIM_POKE: the test hooks (off unless set) ----------------------------------- */
static FILE *vdump;
static long poke_at = -1;
#define MAX_POKES 16
static struct { unsigned off; uint8_t len; uint8_t data[32]; } pokes[MAX_POKES];
static int npokes;

static void dump_frame(void)
{
    static const char hex[] = "0123456789abcdef";
    static char line[8193];
    const uint8_t *ram = machine_ram();
    const uint8_t *v = ram + (0x8000u - 0x7800u);
    unsigned i;

    for (i = 0; i < 4096; i++) {
        line[2 * i] = hex[v[i] >> 4];
        line[2 * i + 1] = hex[v[i] & 0x0F];
    }
    line[8192] = 0;
    fprintf(vdump, "F %ld\nV %s\nR 0 0\n", vframe, line);
    fflush(vdump);
}

static void parse_pokes(const char *spec)
{
    char buf[1024];
    char *item;

    if (strlen(spec) >= sizeof buf) return;
    strcpy(buf, spec);
    for (item = strtok(buf, ","); item && npokes < MAX_POKES; item = strtok(NULL, ",")) {
        char *colon = strchr(item, ':');
        char *hex;
        unsigned len = 0;
        unsigned long addr;

        if (!colon) { npokes = 0; return; }
        *colon = 0;
        hex = colon + 1;
        addr = strtoul(item, NULL, 16);
        while (hex[0] && hex[1] && len < sizeof pokes[0].data) {
            char pair[3] = { hex[0], hex[1], 0 };
            char *end;
            unsigned long v = strtoul(pair, &end, 16);
            if (*end) break;
            pokes[npokes].data[len++] = (uint8_t)v;
            hex += 2;
        }
        if (len == 0 || addr < 0x7800 || addr + len > 0x9000) { npokes = 0; return; }
        pokes[npokes].off = (unsigned)(addr - 0x7800);
        pokes[npokes].len = (uint8_t)len;
        npokes++;
    }
}

void v_init(void) {}
static long psg_writes;
void v_writePSG(uint8_t reg, uint8_t val)
{
    if (reg > 10 || (reg == 7 && (val & 0xC0))) { printf("bad PSG write r%u = %02x\n", reg, val); exit(1); }
    psg_writes++;
}
void uvm2_set_refresh(unsigned hz) { (void)hz; }
uint8_t v_readButtons(void) { return currentButtonState; }
void v_readJoystick1Analog(void) {}
static long jack_samples;
int uvm2_jack_init(void) { return 1; }
int uvm2_jack_space(void) { return 4096; }
void uvm2_jack_write(const int16_t *s, int n) { (void)s; jack_samples += n; }
void v_directDraw32(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b)
{
    if (svg && vframe == svg_at)
        fprintf(svg, "<line x1='%d' y1='%d' x2='%d' y2='%d' stroke='#bfe8ff' stroke-opacity='%.2f' stroke-width='60' stroke-linecap='round'/>\n",
                x0, -y0, x1, -y1, 0.35 + 0.65 * b / 127.0);
    if (x0 < -18000 || x0 > 18000 || x1 < -18000 || x1 > 18000 || y0 < -20500 || y0 > 20500 || y1 < -20500 || y1 > 20500) {
        printf("stroke outside the window: %d %d %d %d\n", x0, y0, x1, y1);
        exit(1);
    }
    strokes++;
}
void v_WaitRecal(void)
{
    if (vdump && vframe % 25 == 0) dump_frame();
    if (vframe == poke_at) {
        uint8_t *ram = machine_ram();
        for (int i = 0; i < npokes; i++)
            memcpy(ram + pokes[i].off, pokes[i].data, pokes[i].len);
    }
    if (vframe && vframe % 50 == 0) {
        printf("vframe %ld arcade %u strokes %ld psg writes %ld\n", vframe, mach.frame, strokes, psg_writes);
        fflush(stdout);
    }
    if (vframe && mach.frame - arcade_last > 2) { printf("too many arcade frames in one Vectrex frame\n"); exit(1); }
    arcade_last = mach.frame;
    if (svg && vframe == svg_at) { fprintf(svg, "</svg>\n"); fclose(svg); svg = NULL; }
    strokes = 0;
    if (++vframe > limit) {
#ifdef SOUND_JACK
        printf("jack samples %ld arcade frames %u\n", jack_samples, mach.frame);
#endif
        printf("ok: %ld Vectrex frames, %u arcade frames\n", vframe - 1, mach.frame);
        exit(0);
    }
    while (script && vframe >= next_at) {
        if (next_at >= 0) { currentButtonState = (uint8_t)nb; currentJoy1X = (int8_t)nx; currentJoy1Y = (int8_t)ny; }
        if (fscanf(script, "%ld %d %d %d", &next_at, &nb, &nx, &ny) != 4) { script = NULL; break; }
    }
}

/* the 50xx's new-game reset (ctrl $84, then 10 60 70 on 06xx_0's data page $70xx) says a game started */
static unsigned ctrl0, seq;
static void io(int cpu, int w, unsigned a, unsigned d)
{
    (void)cpu;
    if (!w) return;
    if (a == 0x7100) { ctrl0 = d; seq = 0; return; }
    if ((a & 0xFF00) == 0x7000 && ctrl0 == 0x84) {
        static const unsigned want[3] = { 0x10, 0x60, 0x70 };
        seq = (seq < 3 && d == want[seq]) ? seq + 1 : 0;
        if (seq == 3) printf("new game at arcade frame %u (Vectrex frame %ld)\n", mach.frame, vframe);
    }
}

int main(int argc, char **argv)
{
    extern void (*machine_io_log)(int, int, unsigned, unsigned);
    machine_io_log = io;
    if (argc < 3) { fprintf(stderr, "usage: cart_sim ROMS.zip VEXFRAMES [SCRIPT]\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    static unsigned char z[1 << 20];
    romzip_host_len = fread(z, 1, sizeof z, f);
    fclose(f);
    romzip_host_base = z;
    limit = atol(argv[2]);
    if (getenv("SIM_SVG")) {
        char path[1024];
        if (sscanf(getenv("SIM_SVG"), "%ld:%1023s", &svg_at, path) == 2 && (svg = fopen(path, "w")))
            fprintf(svg, "<svg xmlns='http://www.w3.org/2000/svg' viewBox='-18000 -20500 36000 41000' width='540' height='615'>"
                         "<rect x='-18000' y='-20500' width='36000' height='41000' fill='#05070a'/>\n");
    }
    if (argc > 3) { script = fopen(argv[3], "r"); if (!script) { perror(argv[3]); return 1; } }
    if (getenv("SIM_VDUMP")) {
        vdump = fopen(getenv("SIM_VDUMP"), "w");
        if (!vdump) { perror(getenv("SIM_VDUMP")); return 1; }
    }
    {
        const char *at = getenv("SIM_POKE_AT"), *spec = getenv("SIM_POKE");
        if (at && spec) { poke_at = atol(at); parse_pokes(spec); }
    }
    return vex_main();
}
int uvm2_romzip_error;
uint32_t uvm2_romzip_bytes;
