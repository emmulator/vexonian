/* render.h -- P1-7: the Bosconian playfield vector renderer. */
#ifndef RENDER_H
#define RENDER_H

#include <stdint.h>

struct vex_sprite { uint8_t code, flipx, flipy, color; int16_t x, y; };
struct vex_frame  { uint8_t vram[0x1000]; uint8_t scrollx, scrolly; struct vex_sprite spr[6]; int16_t bx[12], by[12]; };
/* x0..y1 in 1/16 arcade pixel; called once per stroke, in scene() order; returns the stroke count */
typedef void (*vex_stroke_fn)(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t bright, void *user);
int render_scene(const struct vex_frame *f, vex_stroke_fn out, void *user);
/* a whole vertical station, doors shut, centred on its core at (cx, cy) arcade pixels: for the wait screen */
int render_station(int cx, int cy, vex_stroke_fn out, void *user);

#endif
