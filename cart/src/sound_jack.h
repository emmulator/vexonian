/* sound_jack.h -- the queue between the arcade frames and the UVMC2's headphone jack. */
#ifndef VEX_SOUND_JACK_H
#define VEX_SOUND_JACK_H
#include <stdint.h>

int  jack_start(void);                        /* uvm2_jack_init(); 1 = running */
void jack_push(const int16_t *s, int n);      /* append to a 4096-sample ring; when full, drop the oldest */
int  jack_pump(void);                         /* write min(uvm2_jack_space(), queued) samples, oldest first;
                                                 returns 1 if fewer were queued than the jack could take */

#endif /* VEX_SOUND_JACK_H */
