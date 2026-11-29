#ifndef CART_CUSTOMS_H
#define CART_CUSTOMS_H

#include <stdint.h>

/* Namco 51xx I/O and coin chip, as wired on Bosconian's main 06xx. */
void    c51xx_reset(void);
void    c51xx_frame(uint8_t in0, uint8_t in1);   /* once per frame, before that frame's transactions */
void    c51xx_select(uint8_t ctrl);              /* a control write that selects the 51xx (starts a transaction) */
void    c51xx_write(uint8_t data);               /* one byte of a W transaction */
uint8_t c51xx_read(void);                        /* one byte of an R transaction */

/*
 * Namco 50xx score/protection chip.  Bosconian has two independent instances:
 * one on the main CPU's 06xx and one on the sub CPU's.
 */
struct c50xx {
    uint32_t score[2];      /* player 1 / player 2 score, 6-digit BCD */
    uint8_t  flags[2];      /* read-back flags per player */
    uint32_t high;          /* high score, 6-digit BCD */
    uint32_t first;         /* first bonus score, 6-digit BCD */
    uint32_t interval;      /* interval bonus score, 6-digit BCD */
    uint32_t extra;         /* extra-life threshold, 6-digit BCD */
    uint8_t  player;        /* 0 = player 1, 1 = player 2 */
    uint8_t  incmode;       /* 1 = increment, 0 = decrement */
    uint8_t  args;          /* argument bytes still expected */
    uint8_t  argcmd;        /* command that owns the arguments */
    uint8_t  argidx;
    uint8_t  argbuf[3];
    uint8_t  buf[4];        /* current read-back answer */
    uint8_t  idx;
    uint8_t  seq_active;    /* reset/protection answer sequence running */
    uint8_t  seqpos;
    uint8_t  tx_count;      /* bytes seen in the current transaction */
    uint8_t  tx_first_reset;
    uint8_t  tx_seen70;
    uint8_t  tx_match;      /* last transaction was a reset+70+60 sequence */
};

void    c50xx_reset(struct c50xx *c);
void    c50xx_frame(struct c50xx *c);                 /* once per frame (may do nothing) */
void    c50xx_select(struct c50xx *c, uint8_t ctrl);  /* a control write that selects this chip */
void    c50xx_write(struct c50xx *c, uint8_t data);
uint8_t c50xx_read(struct c50xx *c);

#endif
