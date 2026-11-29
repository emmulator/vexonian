/* speech52.h -- the 52xx speech ("Alert! Alert!", "Condition red", ...) for JACK mode, synthesised
 * at the jack's 32 kHz. The behaviour is the reference tools/speech52.py (the orchestrator's spec):
 * one speech52_frame() call per arcade frame, S52_FRAME_SAMPLES output samples, integer only. */
#ifndef VEX_SPEECH52_H
#define VEX_SPEECH52_H
#include <stdint.h>

#define S52_FRAME_SAMPLES 528

struct speech52 { const uint8_t *rom; uint16_t ptr[16]; int8_t phrase; /* -1 = none */ uint32_t j;
                 int32_t f[8]; /* board filter: HP x1 x2 y1 y2, LP x1 x2 y1 y2 (8 extra fraction bits) */ };

void speech52_init(struct speech52 *s, const uint8_t *rom12k);      /* reads the pointer table; nothing playing */
void speech52_command(struct speech52 *s, uint8_t c);                /* Speech52.command */
/* one arcade frame (Speech52.frame): S52_FRAME_SAMPLES samples with the state in force, then take cmds */
void speech52_frame(struct speech52 *s, const uint8_t *cmds, int ncmds, int32_t *out);
/* the final jack mix: clamp(((wsg * 21) >> 5) + noise + speech, -32768, 32767) */
int16_t jack_mix3(int16_t wsg, int32_t noise, int32_t speech);

#endif /* VEX_SPEECH52_H */
