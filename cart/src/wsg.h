/* wsg.h -- Namco's 3-voice waveform sound generator, synthesised at the jack's 32 kHz.
 * The behaviour is the reference tools/wsg.py (the orchestrator's spec): one wsg_frame()
 * call per arcade frame, WSG_FRAME_SAMPLES output samples, integer only. */
#ifndef VEX_WSG_H
#define VEX_WSG_H
#include <stdint.h>

#define WSG_FRAME_SAMPLES 528

struct wsg { uint32_t phase[3]; uint8_t regs[32]; const uint8_t *prom; };

void wsg_init(struct wsg *g, const uint8_t *prom256);     /* phases 0, registers 0 */
void wsg_set_regs(struct wsg *g, const uint8_t regs[32]); /* replace the registers in force */
/* one arcade frame: WSG_FRAME_SAMPLES samples with the registers in force, then, if next is not NULL,
   take next as the registers in force (wsg.py Wsg.frame) */
void wsg_frame(struct wsg *g, const uint8_t *next, int16_t *out);

#endif /* VEX_WSG_H */
