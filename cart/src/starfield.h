/* starfield.h -- Bosconian's scrolling starfield (the Namco 05xx), ported from tools/starfield.py. */
#ifndef VEX_STARFIELD_H
#define VEX_STARFIELD_H

#include <stdint.h>
#include "render.h"

struct star { uint8_t x, y, colour; };
struct starfield { uint16_t pos; uint8_t on; };

void starfield_init(void);                         /* builds the hit table if computed at run time */
void starfield_reset(struct starfield *s);
/* one arcade frame: writes up to max stars in raster order, returns how many */
int starfield_frame(struct starfield *s, uint8_t starcontrol, uint8_t starclr, uint8_t q4, uint8_t q5,
                    struct star *out, int max);
/* draw stars as dots through a stroke callback (render.h's vex_stroke_fn): each star a horizontal stroke from
   (x*16 + 4, y*16 + 8) to (x*16 + 12, y*16 + 8), 1/16 px, brightness 48 */
void starfield_draw(const struct star *st, int n, vex_stroke_fn out, void *user);

#endif
