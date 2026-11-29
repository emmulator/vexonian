/* libc_min.c -- the one libc call mz80.c makes on the cart (mz80reset prints a line).
 * The cart links -nostdlib; memcpy/memset come from the SDK (sdk_rp2350.c). */
int printf(const char *fmt, ...) { (void)fmt; return 0; }
