/* Button/control type comparison window.
 *
 * Built for the Tiger/Jaguar demo screenshots to check how AppKit's Puma
 * button artwork is sized.  Key finding (see docs/BUTTON-TYPES.md):
 *
 *   The Aqua rounded push-button bezel is 24 px tall in the Puma art.
 *   An NSButton with NSRoundedBezelStyle and a 22 px frame clips the top
 *   two rows (dark outline + highlight), leaving a flat top and curved
 *   bottom.  A 24 px frame renders the complete bezel; 26 px centres the
 *   same 24 px art with a 1 px margin.  Font size does not clip the
 *   bezel: 24/26 px buttons work at 11 pt and 13 pt, but 13 pt (the
 *   standard Aqua system font size) looks right.
 *
 * Jag/Tiger 10.2 headers use float, not CGFloat, so this compiles on both:
 *   cc -o /tmp/ButtonTest scripts/button-test.m \
 *      -framework AppKit -framework Foundation
 * Put the binary in ButtonTest.app/Contents/MacOS/ButtonTest with an
 * NSApplication Info.plist and launch with `open /tmp/ButtonTest.app`.
 * See docs/BUTTON-TYPES.md.
 */
#import <AppKit/AppKit.h>
#include <stdio.h>

static const float kW = 760.0f;
static const float kH = 340.0f;

/* Top-left layout coordinates -> AppKit bottom-left. */
static NSRect R(float x, float y, float w, float h)
{
    return NSMakeRect(x, kH - y - h, w, h);
}

static NSButton *Push(NSView *cv, float x, float y, float w, float h,
                      float fs, NSString *title, int def, int dis,
                      NSBezelStyle style)
{
    NSButton *b = [[NSButton alloc] initWithFrame:R(x, y, w, h)];
    [b setButtonType:NSMomentaryPushInButton];
    [b setBezelStyle:style];
    [b setTitle:title];
    [b setFont:[NSFont systemFontOfSize:fs]];
    if (def) {
        [b setKeyEquivalent:@"\r"];
        [b setAlternateTitle:title];
    }
    if (dis)
        [b setEnabled:NO];
    [cv addSubview:b];
    return b;
}

static NSButton *Check(NSView *cv, float x, float y, float w, NSString *title,
                       int state, int dis)
{
    NSButton *b = [[NSButton alloc] initWithFrame:R(x, y, w, 18)];
    [b setButtonType:NSSwitchButton];
    [b setTitle:title];
    [b setState:state ? NSOnState : NSOffState];
    [b setFont:[NSFont systemFontOfSize:13.0f]];
    if (dis)
        [b setEnabled:NO];
    [cv addSubview:b];
    return b;
}

static NSButton *Radio(NSView *cv, float x, float y, float w, NSString *title,
                       int state, int dis)
{
    NSButton *b = [[NSButton alloc] initWithFrame:R(x, y, w, 18)];
    [b setButtonType:NSRadioButton];
    [b setTitle:title];
    [b setState:state ? NSOnState : NSOffState];
    [b setFont:[NSFont systemFontOfSize:13.0f]];
    if (dis)
        [b setEnabled:NO];
    [cv addSubview:b];
    return b;
}

static NSTextField *Label(NSView *cv, float x, float y, float w, NSString *s)
{
    NSTextField *f = [[NSTextField alloc] initWithFrame:R(x, y, w, 16)];
    [f setStringValue:s];
    [f setBezeled:NO];
    [f setBordered:NO];
    [f setEditable:NO];
    [f setSelectable:NO];
    [f setDrawsBackground:NO];
    [f setFont:[NSFont systemFontOfSize:12.0f]];
    [cv addSubview:f];
    return f;
}

int main(void)
{
    NSAutoreleasePool *pool = [[NSAutoreleasePool alloc] init];
    NSApplication *app = [NSApplication sharedApplication];
    NSWindow *w = [[NSWindow alloc]
        initWithContentRect:NSMakeRect(0, 0, kW, kH)
                  styleMask:(NSTitledWindowMask | NSClosableWindowMask)
                    backing:NSBackingStoreBuffered
                      defer:NO];
    NSView *cv = [w contentView];
    NSButton *b;
    NSPopUpButton *pop;
    const char *titles[6];
    float xs[6];
    int i;

    [w setTitle:@"Button Types - Aqua Controls"];
    for (i = 0; i < 6; i++)
        xs[i] = 16.0f + i * 122.0f;

    Label(cv, 16, 12, 720,
          @"Rounded push buttons: frame height 22 clips the top bezel; 24/26 are complete");

    /* Row 1: height/font matrix. */
    {
        const float hs[6]  = { 22, 22, 24, 24, 26, 24 };
        const float fss[6] = { 11, 13, 11, 13, 13, 13 };
        const char *ts[6]  = { "h22 f11 BAD", "h22 f13 BAD",
                               "h24 f11 ok", "h24 f13 ok",
                               "h26 f13 ok", "sizeToFit" };
        for (i = 0; i < 6; i++) {
            if (i == 5)
                b = Push(cv, xs[i], 34, 110, 24, 13, @"sizeToFit", 0, 0,
                         NSRoundedBezelStyle);
            else {
                titles[i] = ts[i];
                b = Push(cv, xs[i], 34, 110, hs[i], fss[i],
                         [NSString stringWithUTF8String:ts[i]], 0, 0,
                         NSRoundedBezelStyle);
            }
        }
        [b sizeToFit];
    }

    Label(cv, 16, 74, 720, @"Default and disabled rounded push buttons");

    /* Row 2: default/disabled at clipped 22 and full 24/26 heights. */
    {
        const float hs[6]  = { 22, 24, 26, 22, 24, 26 };
        const int defs[6]  = { 1, 1, 1, 0, 0, 0 };
        const int diss[6]  = { 0, 0, 0, 1, 1, 1 };
        const char *ts[6]  = { "def 22 BAD", "def 24 ok", "def 26 ok",
                               "off 22 BAD", "off 24 ok", "off 26 ok" };
        for (i = 0; i < 6; i++)
            Push(cv, xs[i], 96, 110, hs[i], 13,
                 [NSString stringWithUTF8String:ts[i]], defs[i], diss[i],
                 NSRoundedBezelStyle);
    }

    Label(cv, 16, 138, 720, @"Checkboxes, radios and popup");

    Check(cv, 16, 160, 150, @"Checked", 1, 0);
    Check(cv, 176, 160, 150, @"Unchecked", 0, 0);
    Check(cv, 336, 160, 150, @"Disabled", 1, 1);
    Radio(cv, 496, 160, 120, @"Radio on", 1, 0);
    Radio(cv, 616, 160, 130, @"Radio off", 0, 0);

    pop = [[NSPopUpButton alloc] initWithFrame:R(16, 190, 180, 24) pullsDown:NO];
    [pop addItemWithTitle:@"Popup item"];
    [pop addItemWithTitle:@"Second item"];
    [pop selectItemAtIndex:0];
    [pop setFont:[NSFont systemFontOfSize:13.0f]];
    [cv addSubview:pop];

    Label(cv, 16, 232, 720, @"Other bezel styles (Jaguar 10.2)");

    Push(cv, 16, 254, 130, 24, 13, @"Regular square", 0, 0,
         NSRegularSquareBezelStyle);
    Push(cv, 160, 254, 130, 24, 13, @"Thick square", 0, 0,
         NSThickSquareBezelStyle);
    Push(cv, 304, 254, 130, 24, 13, @"Thicker square", 0, 0,
         NSThickerSquareBezelStyle);
    Push(cv, 448, 254, 130, 24, 13, @"Shadowless", 0, 0,
         NSShadowlessSquareBezelStyle);
    Push(cv, 592, 254, 130, 24, 13, @"Circular", 0, 0,
         NSCircularBezelStyle);

    Label(cv, 16, 296, 720,
          @"Use 24 px frames (and 13 pt system font) for rounded push buttons.");

    [w setFrameOrigin:NSMakePoint(580.0f,
        [[NSScreen mainScreen] frame].size.height - 300.0f - [w frame].size.height)];
    [w makeKeyAndOrderFront:nil];
    [app activateIgnoringOtherApps:YES];
    fprintf(stderr, "ready\n");
    fflush(stderr);
    [app run];
    [pool release];
    return 0;
}
