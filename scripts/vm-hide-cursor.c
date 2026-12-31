/* Hide the hardware cursor for a cursor-free UTM screen capture.
 * Build on the guest: cc -o /tmp/hidecursor vm-hide-cursor.c -framework ApplicationServices
 * Run before UTM capture: /tmp/hidecursor
 */
#include <ApplicationServices/ApplicationServices.h>
int main(void)
{
    CGDisplayHideCursor(kCGDirectMainDisplay);
    return 0;
}
