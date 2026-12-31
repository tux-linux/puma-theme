/* vm-drag: synthesize a left-button mouse drag (or click if start==end)
 * via CGPostMouseEvent.  Coordinates are screen pixels, top-left origin
 * (the same coordinates used by puma-mouse / screenshots).
 * Build on the guest: cc -o /tmp/drag vm-drag.c -framework ApplicationServices
 * Usage: /tmp/drag x1 y1 x2 y2 [steps]
 */
#include <ApplicationServices/ApplicationServices.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    double x1, y1, x2, y2;
    int steps, i;
    CGPoint p;
    if (argc < 5) { fprintf(stderr, "usage: %s x1 y1 x2 y2 [steps]\n", argv[0]); return 2; }
    x1 = atof(argv[1]); y1 = atof(argv[2]);
    x2 = atof(argv[3]); y2 = atof(argv[4]);
    steps = argc > 5 ? atoi(argv[5]) : 24;
    p.x = x1; p.y = y1;
    CGPostMouseEvent(p, true, 1, false); usleep(200000);
    CGPostMouseEvent(p, true, 1, true); usleep(200000);
    for (i = 1; i <= steps; i++) {
        p.x = x1 + (x2 - x1) * i / steps;
        p.y = y1 + (y2 - y1) * i / steps;
        CGPostMouseEvent(p, true, 1, true); usleep(15000);
    }
    CGPostMouseEvent(p, true, 1, false); usleep(200000);
    return 0;
}
