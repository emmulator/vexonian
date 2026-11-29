/* hud.h -- P1-7b: the portrait HUD and the playfield text. */
#ifndef HUD_H
#define HUD_H

#include <stdint.h>

#include "render.h"   /* struct vex_frame, vex_stroke_fn */

void hud_init(const uint8_t pal[32], const uint8_t lut[256]);
/* the layout the HUD strip draws in: 0 = portrait (224 x 280), 1 = landscape (280 x 224, the panel in the
   56 px column right of the playfield); the playfield text is the same in both. Default 0. */
void hud_set_layout(int landscape);
/* playfield text (clipped like render.c), then the HUD strip; same order as tools/hud.py frame_strokes();
   x0..y1 in 1/16 pixel of the layout's canvas; returns the stroke count */
int render_hud(const struct vex_frame *f, vex_stroke_fn out, void *user);
/* render_hud in three parts, called in this order they draw exactly what it draws: the playfield text, the panel's
   text and ship icons, the radar (box, stations, dots) */
int render_hud_field(const struct vex_frame *f, vex_stroke_fn out, void *user);
int render_hud_text(const struct vex_frame *f, vex_stroke_fn out, void *user);
int render_hud_radar(const struct vex_frame *f, vex_stroke_fn out, void *user);
/* render_hud_text = render_hud_1up (the blinking 1UP row) + render_hud_text_rest, in that order */
int render_hud_1up(const struct vex_frame *f, vex_stroke_fn out, void *user);
int render_hud_text_rest(const struct vex_frame *f, vex_stroke_fn out, void *user);
/* a hash of everything render_hud_text_rest reads (its panel rows and the layout): equal keys draw equal strokes */
uint32_t hud_text_key(const struct vex_frame *f);

/* Optional, around the radar's station squares (the cart re-centres the beam for each: many short jumps in a
 * column otherwise add up their positioning error into a visible tilt, console 2026-11-26). NULL = nothing. */
extern void (*hud_radar_begin)(void);
/* Optional, at the start of every text row of the panel: the cart re-centres the beam there, so a row's position
 * does not depend on how many ramps came before it (the score moved as 1UP blinked, console 2026-11-28). */
extern void (*hud_row_begin)(void);
extern void (*hud_radar_end)(void);

#endif
