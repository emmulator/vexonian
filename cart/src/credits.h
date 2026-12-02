/* credits.h -- Vexonian's own title and credits pages, shown before the arcade starts. */
#ifndef CREDITS_H
#define CREDITS_H

#include "render.h"                      /* vex_stroke_fn */

#define CREDITS_PAGE_FRAMES 250          /* 5 s at 50 Hz */
#define CREDITS_FOOTER "NEXT PAGE: 1  GO TO GAME: 4"   /* at the foot of every page */

int credits_page_count(void);            /* 8 */
const char *credits_line(int page, int line);   /* the line's text; NULL after the page's last line */
int credits_frame(int t, vex_stroke_fn out, void *user);   /* draws page (t / CREDITS_PAGE_FRAMES) % 8;
                                                              returns the stroke count */

/* one line centred across the page with its baseline on row `row`, in the pages' small text, no footer: returns
 * the stroke count */
int credits_message(const char *s, int row, vex_stroke_fn out, void *user);

#endif
