/* Controlled native Carbon test UI (common API subset of 10.1 and 10.2).
 * Displays a fixed window full of standard Aqua controls plus an inactive
 * window, for pixel comparison between Puma and Jaguar. */
#include <Carbon/Carbon.h>
#include <string.h>

static void c2p(const char *s, Str255 p)
{
    size_t n = strlen(s);
    if (n > 255) n = 255;
    p[0] = (unsigned char)n;
    memcpy(p + 1, s, n);
}

static void AppendCStringMenu(MenuRef m, const char *s)
{
    Str255 p;
    c2p(s, p);
    AppendMenu(m, p);
}

static void SetItemCString(MenuRef m, SInt16 item, const char *s)
{
    CFStringRef cf = CFStringCreateWithCString(NULL, s, kCFStringEncodingMacRoman);
    SetMenuItemTextWithCFString(m, item, cf);
    CFRelease(cf);
}

static WindowRef gMain;
static WindowRef gInactive;

static void MakeWindowControls(WindowRef w)
{
    ControlRef c;
    Rect r;
    Boolean b;
    static ControlTabEntry tabs[3];
    SInt16 smallSize = kControlSizeSmall;

    /* Push buttons */
    SetRect(&r, 24, 24, 124, 46);
    CreatePushButtonControl(w, &r, CFSTR("OK"), &c);

    SetRect(&r, 140, 24, 240, 46);
    CreatePushButtonControl(w, &r, CFSTR("Default"), &c);
    b = true;
    SetControlData(c, kControlEntireControl, kControlPushButtonDefaultTag,
                   sizeof(b), &b);

    SetRect(&r, 256, 24, 356, 46);
    CreatePushButtonControl(w, &r, CFSTR("Cancel"), &c);
    b = true;
    SetControlData(c, kControlEntireControl, kControlPushButtonCancelTag,
                   sizeof(b), &b);

    SetRect(&r, 372, 24, 472, 46);
    CreatePushButtonControl(w, &r, CFSTR("Disabled"), &c);
    DisableControl(c);

    /* Checkboxes */
    SetRect(&r, 24, 70, 224, 90);
    CreateCheckBoxControl(w, &r, CFSTR("Checked box"), 1, true, &c);
    SetRect(&r, 24, 96, 224, 116);
    CreateCheckBoxControl(w, &r, CFSTR("Unchecked box"), 0, true, &c);
    SetRect(&r, 24, 122, 224, 142);
    CreateCheckBoxControl(w, &r, CFSTR("Mixed box"), 2, true, &c);
    SetRect(&r, 24, 148, 224, 168);
    CreateCheckBoxControl(w, &r, CFSTR("Disabled box"), 1, true, &c);
    DisableControl(c);

    /* Radio buttons */
    SetRect(&r, 250, 70, 450, 90);
    CreateRadioButtonControl(w, &r, CFSTR("Radio on"), 1, false, &c);
    SetRect(&r, 250, 96, 450, 116);
    CreateRadioButtonControl(w, &r, CFSTR("Radio off"), 0, false, &c);
    SetRect(&r, 250, 122, 450, 142);
    CreateRadioButtonControl(w, &r, CFSTR("Disabled radio"), 1, false, &c);
    DisableControl(c);

    /* Popup button */
    SetRect(&r, 24, 190, 224, 212);
    CreatePopupButtonControl(w, &r, CFSTR("Popup item"), 132, false,
                             -1, teFlushDefault, normal, &c);

    /* Text fields / labels */
    SetRect(&r, 24, 230, 324, 252);
    CreateEditTextControl(w, &r, CFSTR("Editable text"), false, false,
                          NULL, &c);
    SetRect(&r, 24, 266, 324, 288);
    CreateEditTextControl(w, &r, CFSTR("Password"), true, false,
                          NULL, &c);
    SetRect(&r, 24, 304, 324, 322);
    CreateStaticTextControl(w, &r, CFSTR("Static text label"), NULL, &c);

    /* Small controls */
    SetRect(&r, 350, 190, 450, 208);
    CreatePushButtonControl(w, &r, CFSTR("Small"), &c);
    SetControlData(c, kControlEntireControl, kControlSizeTag,
                   sizeof(SInt16), &smallSize);
    SetRect(&r, 460, 190, 540, 208);
    CreatePushButtonControl(w, &r, CFSTR("Disabled"), &c);
    SetControlData(c, kControlEntireControl, kControlSizeTag,
                   sizeof(SInt16), &smallSize);
    DisableControl(c);

    /* Progress bars */
    SetRect(&r, 24, 344, 324, 364);
    CreateProgressBarControl(w, &r, 40, 0, 100, false, &c);
    SetRect(&r, 350, 344, 650, 364);
    CreateProgressBarControl(w, &r, 0, 0, 100, true, &c);

    /* Slider */
    SetRect(&r, 24, 384, 324, 408);
    CreateSliderControl(w, &r, 50, 0, 100, kControlSliderDoesNotPoint,
                        5, true, NULL, &c);

    /* Scroll bars */
    SetRect(&r, 350, 384, 650, 400);
    CreateScrollBarControl(w, &r, 30, 0, 100, 30, true, NULL, &c);
    SetRect(&r, 680, 24, 696, 240);
    CreateScrollBarControl(w, &r, 20, 0, 100, 40, true, NULL, &c);

    /* Tabs */
    tabs[0].icon = NULL; tabs[0].name = CFSTR("One"); tabs[0].enabled = true;
    tabs[1].icon = NULL; tabs[1].name = CFSTR("Two"); tabs[1].enabled = true;
    tabs[2].icon = NULL; tabs[2].name = CFSTR("Three"); tabs[2].enabled = true;
    SetRect(&r, 24, 430, 360, 470);
    CreateTabsControl(w, &r, kControlTabSizeLarge, kControlTabDirectionNorth,
                      3, tabs, &c);

    /* Group box */
    SetRect(&r, 380, 440, 660, 530);
    CreateGroupBoxControl(w, &r, CFSTR("Group"), true, &c);

    /* Disclosure triangle */
    SetRect(&r, 140, 500, 340, 520);
    CreateDisclosureTriangleControl(w, &r, kControlDisclosureTrianglePointRight,
                                    CFSTR("Disclosure"), 0, true, true, &c);

    /* Separator */
    SetRect(&r, 24, 545, 660, 547);
    CreateSeparatorControl(w, &r, &c);

}

static OSStatus WindowHandler(EventHandlerCallRef next, EventRef event,
                              void *userData)
{
    UInt32 kind = GetEventKind(event);
    WindowRef w = NULL;

    GetEventParameter(event, kEventParamDirectObject, typeWindowRef, NULL,
                      sizeof(w), NULL, &w);
    if (w == NULL)
        return noErr;

    if (kind == kEventWindowUpdate || kind == kEventWindowDrawContent) {
        CGrafPtr port = GetWindowPort(w);
        Rect bounds;
        SetPortWindowPort(w);
        GetPortBounds(port, &bounds);
        if (kind == kEventWindowUpdate)
            BeginUpdate(w);
        EraseRect(&bounds);
        DrawControls(w);
        if (kind == kEventWindowUpdate)
            EndUpdate(w);
        QDFlushPortBuffer(port, NULL);
    } else if (kind == kEventWindowClose) {
        QuitApplicationEventLoop();
    }
    return noErr;
}

static void InstallMenuBar(void)
{
    MenuRef m;
    static const char *items[] = {
        "New", "Open", "Save", "Quit",
        "Undo", "Cut", "Copy", "Paste",
        "Show Toolbar", "Customize"
    };
    int i;

    ClearMenuBar();

    CreateNewMenu(128, 0, &m);
    SetMenuTitleWithCFString(m, CFSTR("TestUI"));
    AppendCStringMenu(m, "About TestUI");
    AppendCStringMenu(m, "-");
    AppendCStringMenu(m, "Quit TestUI");
    InsertMenu(m, 0);

    CreateNewMenu(129, 0, &m);
    SetMenuTitleWithCFString(m, CFSTR("File"));
    for (i = 0; i < 4; i++) {
        AppendCStringMenu(m, "x");
        SetItemCString(m, i + 1, items[i]);
    }
    InsertMenu(m, 0);

    CreateNewMenu(130, 0, &m);
    SetMenuTitleWithCFString(m, CFSTR("Edit"));
    for (i = 4; i < 8; i++) {
        AppendCStringMenu(m, "x");
        SetItemCString(m, i - 3, items[i]);
    }
    InsertMenu(m, 0);

    CreateNewMenu(131, 0, &m);
    SetMenuTitleWithCFString(m, CFSTR("View"));
    for (i = 8; i < 10; i++) {
        AppendCStringMenu(m, "x");
        SetItemCString(m, i - 7, items[i]);
    }
    InsertMenu(m, 0);

    DrawMenuBar();

    /* Popup menu */
    CreateNewMenu(132, 0, &m);
    AppendCStringMenu(m, "Alpha");
    AppendCStringMenu(m, "Beta");
    AppendCStringMenu(m, "Gamma");
}

int main(void)
{
    WindowRef w;
    Rect r;
    EventTypeSpec winEvents[] = {
        { kEventClassWindow, kEventWindowUpdate },
        { kEventClassWindow, kEventWindowDrawContent },
        { kEventClassWindow, kEventWindowClose }
    };
    ProcessSerialNumber psn;

    InstallMenuBar();

    SetRect(&r, 120, 70, 1020, 650);
    CreateNewWindow(kDocumentWindowClass,
                    kWindowStandardDocumentAttributes |
                    kWindowStandardHandlerAttribute,
                    &r, &w);
    { Str255 t; c2p("Puma on Jaguar", t); SetWTitle(w, t); }
    gMain = w;
    MakeWindowControls(w);

    SetRect(&r, 120, 690, 1020, 960);
    CreateNewWindow(kDocumentWindowClass,
                    kWindowStandardDocumentAttributes |
                    kWindowStandardHandlerAttribute,
                    &r, &w);
    { Str255 t; c2p("Inactive window", t); SetWTitle(w, t); }
    gInactive = w;
    MakeWindowControls(w);

    InstallWindowEventHandler(gMain, NewEventHandlerUPP(WindowHandler),
                              3, winEvents, NULL, NULL);
    InstallWindowEventHandler(gInactive, NewEventHandlerUPP(WindowHandler),
                              3, winEvents, NULL, NULL);

    ShowWindow(gMain);
    ShowWindow(gInactive);

    GetCurrentProcess(&psn);
    SetFrontProcess(&psn);
    SelectWindow(gMain);
    ActivateWindow(gMain, true);

    RunApplicationEventLoop();
    return 0;
}
