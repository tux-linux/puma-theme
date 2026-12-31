/* Compact Cocoa Aqua controls + Puma NSTabView window for demo screenshots.
 *
 * Uses standard AppKit controls so it shows the actual themed Cocoa widgets
 * (including the Puma-style NSTabView tabs on Tiger/Jaguar) rather than the
 * Carbon Tabs control, which is still segmented on Tiger (see TODO.md).
 *
 * Build with a screenshot title:
 *   cc -DSHOTUI_TITLE='"Puma on Tiger - Aqua Controls"' \
 *      -o ShotUI scripts/shotui.m -framework AppKit -framework Foundation
 * Put ShotUI in ShotUI.app/Contents/MacOS/ShotUI with an Info.plist and
 * launch with `open /tmp/ShotUI.app`.  See docs/SCREENSHOT-RECIPE.md.
 */
#import <AppKit/AppKit.h>
#include <stdio.h>

#ifndef SHOTUI_TITLE
#define SHOTUI_TITLE "Puma - Aqua Controls"
#endif

static const float kContentW = 640.0f;
static const float kContentH = 326.0f;

/* Convert top-left-origin layout coordinates to AppKit bottom-left. */
static NSRect R(float x, float y, float w, float h)
{
    return NSMakeRect(x, kContentH - y - h, w, h);
}

static NSButton *PushButton(NSView *cv, float x, float y, float w,
                            NSString *title)
{
    /* The Puma Aqua rounded bezel is 24 px tall; a 22 px frame clips the
     * top outline/highlight (flat top, curved bottom).  See
     * scripts/button-test.m and docs/BUTTON-TYPES.md. */
    NSButton *b = [[NSButton alloc] initWithFrame:R(x, y, w, 24.0f)];
    [b setButtonType:NSMomentaryPushInButton];
    [b setBezelStyle:NSRoundedBezelStyle];
    [b setTitle:title];
    [b setFont:[NSFont systemFontOfSize:13.0f]];
    [cv addSubview:b];
    return b;
}

static NSButton *CheckBox(NSView *cv, float x, float y, float w,
                          NSString *title, int state)
{
    NSButton *b = [[NSButton alloc] initWithFrame:R(x, y, w, 18.0f)];
    [b setButtonType:NSSwitchButton];
    [b setTitle:title];
    [b setState:state ? NSOnState : NSOffState];
    [b setFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:b];
    return b;
}

static NSButton *RadioButton(NSView *cv, float x, float y, float w,
                             NSString *title, int state)
{
    NSButton *b = [[NSButton alloc] initWithFrame:R(x, y, w, 18.0f)];
    [b setButtonType:NSRadioButton];
    [b setTitle:title];
    [b setState:state ? NSOnState : NSOffState];
    [b setFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:b];
    return b;
}

static NSTextField *Label(NSView *cv, float x, float y, float w,
                          float h, NSString *text)
{
    NSTextField *f = [[NSTextField alloc] initWithFrame:R(x, y, w, h)];
    [f setStringValue:text];
    [f setBezeled:NO];
    [f setBordered:NO];
    [f setEditable:NO];
    [f setSelectable:NO];
    [f setDrawsBackground:NO];
    [f setFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:f];
    return f;
}

int main(int argc, char **argv)
{
    NSAutoreleasePool *pool = [[NSAutoreleasePool alloc] init];
    NSApplication *app = [NSApplication sharedApplication];
    NSWindow *w;
    NSView *cv;
    NSButton *b;
    NSProgressIndicator *pi;
    NSSlider *sl;
    NSScroller *sc;
    NSPopUpButton *pop;
    NSTextField *tf;
    NSSecureTextField *sf;
    NSTabView *tv;
    NSTabViewItem *ti;
    NSBox *box;
    NSRect screen;

    w = [[NSWindow alloc] initWithContentRect:NSMakeRect(0.0f, 0.0f, kContentW, kContentH)
                                     styleMask:(NSTitledWindowMask | NSClosableWindowMask)
                                       backing:NSBackingStoreBuffered
                                         defer:NO];
    [w setTitle:[NSString stringWithUTF8String:SHOTUI_TITLE]];
    cv = [w contentView];

    /* Push buttons */
    PushButton(cv, 16, 12, 100, @"OK");
    b = PushButton(cv, 128, 12, 100, @"Default");
    [b setKeyEquivalent:@"\r"];
    [w setDefaultButtonCell:[b cell]];
    b = PushButton(cv, 240, 12, 100, @"Cancel");
    [b setKeyEquivalent:@"\e"];
    b = PushButton(cv, 352, 12, 100, @"Disabled");
    [b setEnabled:NO];

    /* Checkboxes */
    CheckBox(cv, 16, 46, 166, @"Checked box", 1);
    CheckBox(cv, 192, 46, 166, @"Unchecked box", 0);
    b = CheckBox(cv, 368, 46, 166, @"Disabled box", 1);
    [b setEnabled:NO];

    /* Radio buttons */
    RadioButton(cv, 16, 74, 150, @"Radio on", 1);
    RadioButton(cv, 176, 74, 150, @"Radio off", 0);
    b = RadioButton(cv, 336, 74, 150, @"Disabled radio", 1);
    [b setEnabled:NO];

    /* Popup, editable text field, password field */
    pop = [[NSPopUpButton alloc] initWithFrame:R(16, 106, 180, 22) pullsDown:NO];
    [pop addItemWithTitle:@"Popup item"];
    [pop addItemWithTitle:@"Second item"];
    [pop selectItemAtIndex:0];
    [pop setFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:pop];

    tf = [[NSTextField alloc] initWithFrame:R(212, 106, 200, 22)];
    [tf setStringValue:@"Editable text"];
    [tf setBezeled:YES];
    [tf setBordered:YES];
    [tf setEditable:YES];
    [tf setFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:tf];

    sf = [[NSSecureTextField alloc] initWithFrame:R(428, 106, 200, 22)];
    [sf setStringValue:@"Password"];
    [sf setBezeled:YES];
    [sf setBordered:YES];
    [sf setEditable:YES];
    [sf setFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:sf];

    /* Small buttons? AppKit rounded buttons use the standard control height. */
    b = PushButton(cv, 16, 136, 90, @"Button");
    [b setFont:[NSFont systemFontOfSize:13.0f]];
    b = PushButton(cv, 112, 136, 90, @"Disabled");
    [b setEnabled:NO];
    Label(cv, 212, 138, 220, 18, @"Static text label");

    /* Progress bars */
    pi = [[NSProgressIndicator alloc] initWithFrame:R(16, 166, 294, 16)];
    [pi setStyle:NSProgressIndicatorBarStyle];
    [pi setIndeterminate:NO];
    [pi setMinValue:0.0];
    [pi setMaxValue:100.0];
    [pi setDoubleValue:40.0];
    [cv addSubview:pi];

    pi = [[NSProgressIndicator alloc] initWithFrame:R(326, 166, 294, 16)];
    [pi setStyle:NSProgressIndicatorBarStyle];
    [pi setIndeterminate:YES];
    [cv addSubview:pi];
    [pi startAnimation:nil];

    /* Slider and horizontal scrollbar */
    sl = [[NSSlider alloc] initWithFrame:R(16, 198, 294, 22)];
    [sl setMinValue:0.0];
    [sl setMaxValue:100.0];
    [sl setDoubleValue:50.0];
    [sl setContinuous:YES];
    [cv addSubview:sl];

    sc = [[NSScroller alloc] initWithFrame:R(326, 202, 294, 15)];
    [sc setArrowsPosition:NSScrollerArrowsNone];
    [sc setFloatValue:0.3f knobProportion:0.3f];
    [sc checkSpaceForParts];
    [sc setEnabled:YES];
    [cv addSubview:sc];
    [sc setNeedsDisplay:YES];

    /* NSTabView: shows the themed Puma raised tabs (not Carbon Tabs). */
    tv = [[NSTabView alloc] initWithFrame:R(16, 230, 300, 78)];
    [tv setTabViewType:NSTopTabsBezelBorder];
    [tv setFont:[NSFont systemFontOfSize:11.0f]];
    {
        int i;
        static const char *names[3] = { "One", "Two", "Three" };
        for (i = 0; i < 3; i++) {
            NSView *v = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, 280, 46)];
            ti = [[NSTabViewItem alloc] initWithIdentifier:[NSNumber numberWithInt:i]];
            [ti setLabel:[NSString stringWithUTF8String:names[i]]];
            [ti setView:v];
            [tv addTabViewItem:ti];
            [ti release];
            [v release];
        }
        /* Small label inside the selected tab pane */
        {
            NSTextField *pl = [[NSTextField alloc] initWithFrame:NSMakeRect(10, 10, 260, 16)];
            [pl setStringValue:@"Puma tab content"];
            [pl setBezeled:NO];
            [pl setBordered:NO];
            [pl setEditable:NO];
            [pl setSelectable:NO];
            [pl setDrawsBackground:NO];
            [pl setFont:[NSFont systemFontOfSize:11.0f]];
            [[[tv tabViewItemAtIndex:0] view] addSubview:pl];
            [pl release];
        }
        [tv selectTabViewItemAtIndex:0];
    }
    [cv addSubview:tv];

    /* Group box */
    box = [[NSBox alloc] initWithFrame:R(332, 236, 288, 54)];
    [box setBoxType:NSBoxPrimary];
    [box setTitle:@"Group"];
    [box setTitleFont:[NSFont systemFontOfSize:11.0f]];
    [cv addSubview:box];

    /* Separator */
    box = [[NSBox alloc] initWithFrame:R(16, 312, 604, 1)];
    [box setBoxType:NSBoxSeparator];
    [cv addSubview:box];

    /* Place window top-left at (640, 720) on the 1920x1200 demo screen. */
    screen = [[NSScreen mainScreen] frame];
    {
        NSRect fr = [w frame];
        [w setFrameOrigin:NSMakePoint(640.0f,
            screen.size.height - 720.0f - fr.size.height)];
    }
    [w makeKeyAndOrderFront:nil];
    [app activateIgnoringOtherApps:YES];
    fprintf(stderr, "ready\n");
    fflush(stderr);
    [app run];
    [pool release];
    return 0;
}
