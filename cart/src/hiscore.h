/* hiscore.h -- the arcade's BEST 5 table and HI-SCORE on the SD card (P1-11). */
#ifndef VEX_HISCORE_H
#define VEX_HISCORE_H
#include <stdint.h>

/* once per Vectrex frame, after the arcade frames; ram is the writable memory from $7800 */
void hiscore_frame(uint8_t *ram);

/* the card side, provided by main.c on the cart and by tools/cart_sim.c on the desktop */
uint32_t hiscore_file_read(uint8_t *buf, uint32_t max);
int hiscore_file_write(const uint8_t *buf, uint32_t n);

#endif
