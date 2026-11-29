#include "customs.h"

/*
 * Namco 51xx model for Bosconian.
 *
 * The real part is an MB8843 MCU clocked once per frame from vblank.  The
 * model keeps the same per-frame state: credit mode/switch mode, coin
 * debounce, credits, the "game started" latch and the joystick/fire values
 * that the main CPU reads back.
 *
 * The 06xx returns the chip's latched output port; commands written to the
 * chip only become visible on the next frame.  Reads therefore hand out the
 * output bytes computed by the last c51xx_frame() call.
 */

#define C51_MODE_SWITCH 0
#define C51_MODE_CREDIT 1

static uint8_t g_mode;
static uint8_t g_start_enabled;
static uint8_t g_remap;
static uint8_t g_credits;
static uint8_t g_started;
static uint8_t g_started_next;
static uint8_t g_out[3];
static uint8_t g_read_idx;
static uint8_t g_args_left;

/* Inputs sampled at frame n-1, and IN1 at n-2 / n-3 (active low). */
static uint8_t g_s0_in0, g_s0_in1;
static uint8_t g_s1_in1, g_s2_in1;

/*
 * Active-low joystick bits (bit 0 = up, 1 = right, 2 = down, 3 = left) to
 * the chip's 4-bit direction code (0 = up, 2 = right, ... 8 = centre).
 * The 51xx's remap table also covers the impossible 3- and 4-switch states.
 */
static const uint8_t s_dir[16] = {
    8, 4, 6, 5, 0, 8, 7, 6,
    2, 3, 8, 4, 1, 2, 0, 8
};

static uint8_t dir_of(uint8_t in0)
{
    uint8_t low = (uint8_t)(in0 & 0x0f);
    return g_remap ? s_dir[low] : low;
}

static void update_output(void)
{
    uint8_t b1, b2;

    if (g_mode == C51_MODE_SWITCH) {
        g_out[0] = g_s0_in0;
        g_out[1] = g_s0_in1;
        g_out[2] = 0xff;
        return;
    }

    g_out[0] = g_credits;
    if (!g_started) {
        g_out[1] = 0xff;
        g_out[2] = 0xff;
        return;
    }

    /* Player 1: direction, fire held (bit 5), fire-press pulse (bit 4). */
    b1 = (uint8_t)(0x30 | dir_of(g_s0_in0));
    if ((g_s0_in1 & 0x01) == 0)
        b1 &= (uint8_t)~0x20;
    if ((g_s0_in1 & 0x01) == 0 && (g_s1_in1 & 0x01) == 0 && (g_s2_in1 & 0x01) != 0)
        b1 &= (uint8_t)~0x10;
    g_out[1] = b1;

    /* Player 2 is the same, driven by the high nibble of IN0 and IN1 bit 1. */
    b2 = (uint8_t)(0x30 | dir_of((uint8_t)(g_s0_in0 >> 4)));
    if ((g_s0_in1 & 0x02) == 0)
        b2 &= (uint8_t)~0x20;
    if ((g_s0_in1 & 0x02) == 0 && (g_s1_in1 & 0x02) == 0 && (g_s2_in1 & 0x02) != 0)
        b2 &= (uint8_t)~0x10;
    g_out[2] = b2;
}

void c51xx_reset(void)
{
    g_mode = C51_MODE_SWITCH;
    g_start_enabled = 0;
    g_remap = 1;
    g_credits = 0;
    g_started = 0;
    g_started_next = 0;
    g_out[0] = 0xff;
    g_out[1] = 0xff;
    g_out[2] = 0xff;
    g_read_idx = 0;
    g_args_left = 0;
    g_s0_in0 = 0xff;
    g_s0_in1 = 0xff;
    g_s1_in1 = 0xff;
    g_s2_in1 = 0xff;
}

void c51xx_frame(uint8_t in0, uint8_t in1)
{
    if (g_mode == C51_MODE_CREDIT) {
        /* Coin 1 / coin 2: a debounced falling edge adds a credit. */
        if ((g_s0_in1 & 0x10) == 0 && (g_s1_in1 & 0x10) == 0 && (g_s2_in1 & 0x10) != 0) {
            if (g_credits < 99)
                g_credits++;
        }
        if ((g_s0_in1 & 0x20) == 0 && (g_s1_in1 & 0x20) == 0 && (g_s2_in1 & 0x20) != 0) {
            if (g_credits < 99)
                g_credits++;
        }

        if (g_start_enabled) {
            uint8_t st1 = ((g_s0_in1 & 0x04) == 0 && (g_s1_in1 & 0x04) == 0 && (g_s2_in1 & 0x04) != 0);
            uint8_t st2 = ((g_s0_in1 & 0x08) == 0 && (g_s1_in1 & 0x08) == 0 && (g_s2_in1 & 0x08) != 0);
            if ((st1 || st2) && g_credits > 0) {
                g_credits--;
                g_started_next = 1;
            }
        }
    }

    update_output();

    /* A start press enables the player bytes on the following frame. */
    if (g_started_next) {
        g_started = 1;
        g_started_next = 0;
    }

    g_s2_in1 = g_s1_in1;
    g_s1_in1 = g_s0_in1;
    g_s0_in0 = in0;
    g_s0_in1 = in1;
}

void c51xx_select(uint8_t ctrl)
{
    (void)ctrl;
    g_read_idx = 0;
    g_args_left = 0;
}

void c51xx_write(uint8_t data)
{
    uint8_t cmd;

    if (g_args_left) {
        g_args_left--;
        return;
    }

    cmd = (uint8_t)(data & 0x07);
    switch (cmd) {
    case 1: /* set coinage: four argument bytes follow */
        g_args_left = 4;
        break;
    case 2: /* credit mode, start buttons enabled */
        g_mode = C51_MODE_CREDIT;
        g_start_enabled = 1;
        break;
    case 3: /* joystick remapping off */
        g_remap = 0;
        break;
    case 4: /* joystick remapping on */
        g_remap = 1;
        break;
    case 5: /* switch mode */
        g_mode = C51_MODE_SWITCH;
        break;
    default: /* 0, 6, 7: nop */
        break;
    }
}

uint8_t c51xx_read(void)
{
    uint8_t v;

    if (g_read_idx < 3) {
        v = g_out[g_read_idx];
        g_read_idx++;
    } else {
        v = 0xff;
    }
    return v;
}

/*
 * Namco 50xx score/protection model.
 *
 * The real part is an MB8842 MCU.  It keeps a 6-digit BCD score for each
 * player, the configured bonus/high-score thresholds and a small set of
 * read-back flags.  Commands arrive on the 06xx data port; the four bytes
 * read back are the flags followed by the current player's score (high to
 * low), which is what the CPU reads one byte at a time.
 *
 * The traces also show two protection/initialisation quirks:
 *  - the boot sequence sends 0x40 with one argument, which replaces the
 *    first-bonus threshold and makes the first-bonus flag visible;
 *  - a reset transaction that ends with a player select after the increment
 *    mode command leaves a seven-transaction answer sequence behind.
 */

static uint32_t c50_bcd_add(uint32_t a, uint32_t b)
{
    uint32_t res = 0;
    uint32_t carry = 0;
    int i;

    for (i = 0; i < 6; i++) {
        uint32_t da = a & 0x0f;
        uint32_t db = b & 0x0f;
        uint32_t s = da + db + carry;

        if (s >= 10) {
            s -= 10;
            carry = 1;
        } else {
            carry = 0;
        }
        res |= s << (4 * i);
        a >>= 4;
        b >>= 4;
    }
    return res;
}

static uint32_t c50_bcd_sub(uint32_t a, uint32_t b)
{
    uint32_t res = 0;
    int borrow = 0;
    int i;

    for (i = 0; i < 6; i++) {
        int da = (int)(a & 0x0f);
        int db = (int)(b & 0x0f);
        int s = da - db - borrow;

        if (s < 0) {
            s += 10;
            borrow = 1;
        } else {
            borrow = 0;
        }
        res |= (uint32_t)s << (4 * i);
        a >>= 4;
        b >>= 4;
    }
    return res;
}

static uint32_t c50_dec_to_bcd(uint32_t v)
{
    uint32_t res = 0;
    int shift = 0;

    while (v) {
        res |= (v % 10) << (4 * shift);
        v /= 10;
        shift++;
    }
    return res;
}

static uint32_t c50_from3(const uint8_t *b)
{
    return ((uint32_t)b[0] << 16) | ((uint32_t)b[1] << 8) | (uint32_t)b[2];
}

static uint8_t c50_flags(const struct c50xx *c, uint32_t s)
{
    uint8_t f = 0;

    if (s >= c->high)
        f |= 0x80;
    if (s >= c->first)
        f |= 0x40;
    if (s >= c->interval)
        f |= 0x20;
    if (s >= c->extra)
        f |= 0x10;
    return f;
}

static void c50_refresh(struct c50xx *c)
{
    uint32_t s = c->score[c->player];

    c->buf[0] = c->flags[c->player];
    c->buf[1] = (uint8_t)((s >> 16) & 0xff);
    c->buf[2] = (uint8_t)((s >> 8) & 0xff);
    c->buf[3] = (uint8_t)(s & 0xff);
}

static uint32_t c50_inc_value(uint8_t cmd)
{
    static const uint16_t base8[16] = {
        5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 200, 300, 500
    };
    static const uint16_t baseb[16] = {
        10, 20, 30, 40, 50, 60, 80, 100, 120, 140, 160, 180, 200, 400, 600, 1000
    };
    static const uint16_t basee[16] = {
        15, 30, 45, 60, 75, 90, 120, 150, 180, 210, 240, 270, 300, 600, 900, 1500
    };
    uint8_t hi = (uint8_t)(cmd >> 4);
    uint8_t lo = (uint8_t)(cmd & 0x0f);
    uint32_t v = 0;

    switch (hi) {
    case 0x8: v = base8[lo]; break;
    case 0x9: v = (uint32_t)base8[lo] * 10; break;
    case 0xa: v = (uint32_t)base8[lo] * 100; break;
    case 0xb: v = baseb[lo]; break;
    case 0xc: v = (uint32_t)baseb[lo] * 10; break;
    case 0xd: v = (uint32_t)baseb[lo] * 100; break;
    case 0xe: v = basee[lo]; break;
    case 0xf: v = (uint32_t)basee[lo] * 10; break;
    default: break;
    }
    return c50_dec_to_bcd(v);
}

void c50xx_reset(struct c50xx *c)
{
    c->score[0] = 0;
    c->score[1] = 0;
    c->flags[0] = 0;
    c->flags[1] = 0;
    c->high = 0;
    c->first = 0;
    c->interval = 0;
    c->extra = 0;
    c->player = 0;
    c->incmode = 1;
    c->args = 0;
    c->argcmd = 0;
    c->argidx = 0;
    c->argbuf[0] = 0;
    c->argbuf[1] = 0;
    c->argbuf[2] = 0;
    c->buf[0] = 0;
    c->buf[1] = 0;
    c->buf[2] = 0;
    c->buf[3] = 0;
    c->idx = 0;
    c->seq_active = 0;
    c->seqpos = 0;
    c->tx_count = 0;
    c->tx_first_reset = 0;
    c->tx_seen70 = 0;
    c->tx_match = 0;
}

void c50xx_frame(struct c50xx *c)
{
    (void)c;
}

void c50xx_select(struct c50xx *c, uint8_t ctrl)
{
    static const uint8_t seq[7] = { 0x70, 0x00, 0x40, 0x20, 0x00, 0x10, 0x00 };

    (void)ctrl;

    /* A transaction that reset the chip and then selected a player after
       the increment-mode command leaves a fixed answer sequence. */
    if (c->tx_match) {
        c->tx_match = 0;
        c->seq_active = 1;
        c->seqpos = 0;
        c->flags[0] = 0;
        c->flags[1] = 0;
    }

    c->idx = 0;
    c->tx_count = 0;
    c->tx_first_reset = 0;
    c->tx_seen70 = 0;

    if (c->seq_active) {
        if (c->seqpos < 7) {
            c->buf[0] = seq[c->seqpos];
            c->buf[1] = 0;
            c->buf[2] = 0;
            c->buf[3] = 0;
            c->seqpos++;
        } else {
            c->seq_active = 0;
            c->flags[c->player] = 0;
            c50_refresh(c);
        }
    } else {
        c50_refresh(c);
    }
}

void c50xx_write(struct c50xx *c, uint8_t data)
{
    /* Track the command bytes of this transaction for the reset sequence. */
    if (c->tx_count == 0 && (data >> 4) == 0x1)
        c->tx_first_reset = 1;
    if (data == 0x70)
        c->tx_seen70 = 1;
    if (c->tx_first_reset && c->tx_seen70 && (data == 0x60 || data == 0x68))
        c->tx_match = 1;
    c->tx_count++;

    if (c->args) {
        c->argbuf[c->argidx++] = data;
        c->args--;
        if (c->args == 0) {
            if (c->argcmd == 0x40) {
                c->first = (uint32_t)c->argbuf[0];
            } else {
                uint32_t v = c50_from3(c->argbuf);

                if (c->argcmd == 0x2)
                    c->first = v;
                else if (c->argcmd == 0x3)
                    c->interval = v;
                else if (c->argcmd == 0x5)
                    c->high = v;
            }
            c50_refresh(c);
        }
        return;
    }

    if ((data >> 4) == 0x1) {
        c->score[0] = 0;
        c->score[1] = 0;
        c->flags[0] = 0;
        c->flags[1] = 0;
        c->seq_active = 0;
        c50_refresh(c);
        return;
    }
    if ((data >> 4) == 0x2 || (data >> 4) == 0x3 || (data >> 4) == 0x5) {
        c->argcmd = (uint8_t)(data >> 4);
        c->args = 3;
        c->argidx = 0;
        return;
    }
    if (data == 0x60 || data == 0x68) {
        c->player = (data == 0x68) ? 1 : 0;
        c50_refresh(c);
        return;
    }
    if (data == 0x70) {
        c->incmode = 1;
        c50_refresh(c);
        return;
    }
    if (data >= 0x71 && data <= 0x7f) {
        c->incmode = 0;
        c50_refresh(c);
        return;
    }
    if (data == 0x40) {
        c->argcmd = 0x40;
        c->args = 1;
        c->argidx = 0;
        return;
    }
    if (data == 0x0e) {
        c->first = 0x999999;
        c->interval = 0x999999;
        c->extra = 0x999999;
        c->flags[c->player] = c50_flags(c, c->score[c->player]);
        c50_refresh(c);
        return;
    }
    if (data == 0x01)
        return;
    if (data >= 0x80) {
        uint32_t v = c50_inc_value(data);
        uint32_t s = c->score[c->player];

        if (c->incmode)
            s = c50_bcd_add(s, v);
        else
            s = c50_bcd_sub(s, v);
        c->score[c->player] = s;
        if (s > c->high)
            c->high = s;
        c->flags[c->player] = c50_flags(c, s);
        c50_refresh(c);
        return;
    }
    c50_refresh(c);
}

uint8_t c50xx_read(struct c50xx *c)
{
    uint8_t v;

    if (c->idx < 4) {
        v = c->buf[c->idx];
        c->idx++;
    } else {
        v = 0;
    }
    return v;
}
