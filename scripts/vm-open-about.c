/* vm-open-about: open Apple menu -> "About This Mac".
 *
 * Critical detail: move VERTICALLY first from the Apple logo (27,11) to
 * (27,34), *then* horizontally to (70,34).  A diagonal move crosses the
 * Finder menu title while still in the menu bar and opens
 * "About The Finder..." instead.  Release over the first Apple-menu item.
 * Build on the guest: cc -o /tmp/menupath vm-open-about.c -framework ApplicationServices
 */
#include <ApplicationServices/ApplicationServices.h>
#include <stdlib.h>
#include <unistd.h>
int main(void) {
    CGPoint p; int i;
    p.x=27; p.y=11;
    CGPostMouseEvent(p,true,1,false); usleep(300000);
    CGPostMouseEvent(p,true,1,true); usleep(700000);
    for(i=1;i<=10;i++){ p.y=11+(34-11)*i/10; CGPostMouseEvent(p,true,1,true); usleep(50000); }
    usleep(300000);
    for(i=1;i<=10;i++){ p.x=27+(70-27)*i/10; CGPostMouseEvent(p,true,1,true); usleep(50000); }
    usleep(500000);
    CGPostMouseEvent(p,true,1,false); usleep(300000);
    return 0;
}
