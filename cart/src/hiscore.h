/* hiscore.h -- the arcade's BEST 5 table and HI-SCORE on the SD card (P1-11). */
#ifndef VEX_HISCORE_H
#define VEX_HISCORE_H
#include <stdint.h>

/* once per Vectrex frame, after the arcade frames; ram is the writable memory from $7800. Returns 1 on the one
 * frame it restored the saved table, with the 1ST score in *top_bcd (6 BCD digits): the caller gives that to the
 * score chip (machine_set_high_score), which keeps its own high score. Otherwise 0. */
int hiscore_frame(uint8_t *ram, uint32_t *top_bcd);

/* 1 once the game has written its ROM defaults (the moment the saved table is restored): the arcade's start-up
 * test is over and the attract mode is about to begin. main.c runs the test behind the title pages up to here. */
int hiscore_ready(void);

/* the card side, provided by main.c on the cart and by tools/cart_sim.c on the desktop */
uint32_t hiscore_file_read(uint8_t *buf, uint32_t max);
int hiscore_file_write(const uint8_t *buf, uint32_t n);

#endif
