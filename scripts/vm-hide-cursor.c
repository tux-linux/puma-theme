/* Park the hardware cursor in the bottom-right corner and hide it before a
 * demo screen capture.
 *
 * Build on the guest:
 *   cc -o /tmp/parkcursor scripts/vm-hide-cursor.c \
 *      -framework ApplicationServices
 * Run right before capture: /tmp/parkcursor
 *
 * Notes:
 * - UTM `capture screen` on Tiger omits the pointer once CGDisplayHideCursor
 *   has run (the hide-count process exits, but the pointer stays hidden long
 *   enough for the host capture; Warp gives a deterministic fallback).
 * - Jaguar's direct-framebuffer `~/puma-capture` ignores CGDisplayHideCursor
 *   and still reads the cursor layer, so warping the cursor to the extreme
 *   bottom-right screen corner (only a couple of pixels remain visible there)
 *   is what keeps the composed screenshot clean.  Off-screen coordinates are
 *   clamped to the screen edge.
 */
#include <ApplicationServices/ApplicationServices.h>

int main(void)
{
    size_t w = CGDisplayPixelsWide(kCGDirectMainDisplay);
    size_t h = CGDisplayPixelsHigh(kCGDirectMainDisplay);

    if (w > 0 && h > 0)
        CGWarpMouseCursorPosition(CGPointMake((float)(w - 1), (float)(h - 1)));
    CGDisplayHideCursor(kCGDirectMainDisplay);
    return 0;
}
