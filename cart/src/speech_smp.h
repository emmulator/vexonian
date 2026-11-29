#ifndef SPEECH_SMP_H
#define SPEECH_SMP_H

#include <stdint.h>

/* Build one .vsmp per playable 52xx phrase from the raw 12 KB speech ROM.
 *
 * A .vsmp is a little-endian u32 rate, a u32 n, then n packed nibbles, low
 * nibble first. speech_smp_build writes each at a 4-byte-aligned offset of
 * `out` and sets blob[k] to it; phrases that are not playable get NULL.
 * Returns the bytes used, or 0 with every blob NULL if they do not fit `max`.
 * No stdio, heap or floating point: this also builds for the cartridge. */
uint32_t speech_smp_build(const uint8_t *rom12k, uint8_t *out, uint32_t max,
                          const uint8_t *blob[16]);

#endif
