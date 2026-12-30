/*
 * Puma-style Dock background painter injected into Tiger's Dock executable
 * (a new __PUMA Mach-O segment at 0xAC000; see tools/patch_dock_tiger.py).
 *
 * Compiled on Puma 10.1 with:
 *   cc -O2 -fno-pic -c -o dock_cave.o dock_cave.c
 * It uses only absolute entry points inside the host Jaguar Dock binary
 * (CoreGraphics/CoreFoundation stubs and Dock's own CGPattern helpers), so
 * the object has no external relocations and its text can be copied verbatim.
 */
typedef unsigned int u32;
typedef void *ptr;

#define F_CFURLCreateFromFileSystemRepresentation ((ptr (*)(ptr, const char *, int, int)) 0x97048)
#define F_CFRelease ((void (*)(ptr)) 0x97008)
#define F_CGDataProviderCreateWithURL ((ptr (*)(ptr)) 0x972b8)
#define F_CGDataProviderRelease ((void (*)(ptr)) 0x97298)
#define F_CGImageCreateWithPNGDataProvider ((ptr (*)(ptr, ptr, int, int)) 0x972a8)
#define F_CGImageRelease ((void (*)(ptr)) 0x97288)
#define F_CGPatternCreateWithImage ((ptr (*)(ptr, ptr, float, float, int)) 0x96e78)
#define F_CGContextSaveGState ((void (*)(ptr)) 0x97868)
#define F_CGContextRestoreGState ((void (*)(ptr)) 0x97848)
#define F_CGColorSpaceCreatePattern ((ptr (*)(ptr)) 0x96e68)
#define F_CGColorSpaceRelease ((void (*)(ptr)) 0x98298)
#define F_CGContextSetFillColorSpace ((void (*)(ptr, ptr)) 0x96e58)
#define F_CGContextSetFillPattern ((void (*)(ptr, ptr, const u32 *)) 0x96e48)
#define F_CGContextFillRect ((void (*)(ptr, u32, u32, u32, u32)) 0x96e28)
#define F_CGContextFillRects ((void (*)(ptr, ptr, int)) 0x98d18)
#define F_CGContextSetRGBFillColor ((void (*)(ptr, float, float, float, float)) 0x97858)

#define PATH_MIDDLE ((const char *)0xACC00)
#define PATH_LEFT ((const char *)0xACC80)
#define PATH_RIGHT ((const char *)0xACD00)
#define LEN_MIDDLE 67
#define LEN_LEFT 65
#define LEN_RIGHT 66

/* Saved geometry from the last full background paint (cave data area). */
#define SAVE_FULL ((volatile u32 *)0xACF20)
#define SAVE_RECTS ((volatile u32 *)0xACF30)
#define SAVE_RECT_COUNT ((volatile u32 *)0xACF70)

struct PRect { u32 x, y, w, h; };

static float bits_to_float(u32 u);
static void draw_overlay1_geom(ptr ctx, u32 x, u32 y, u32 w, u32 h);
static int rect_intersect(const struct PRect *a, const struct PRect *b,
                          struct PRect *out);

static ptr ensure_pattern(int idx, const char *path, int len) {
    volatile ptr *cache;
    ptr p, url, provider, image;
    cache = (volatile ptr *)0xACF00;
    p = cache[idx];
    if (p) return p;
    url = F_CFURLCreateFromFileSystemRepresentation(0, path, len, 0);
    if (!url) return 0;
    provider = F_CGDataProviderCreateWithURL(url);
    if (provider) {
        image = F_CGImageCreateWithPNGDataProvider(provider, 0, 0, 0);
        F_CGDataProviderRelease(provider);
        if (image) {
            u32 tf[6];
            tf[0] = 0x3f800000u; tf[1] = 0; tf[2] = 0;
            tf[3] = 0x3f800000u; tf[4] = 0; tf[5] = 0;
            p = F_CGPatternCreateWithImage(image, (ptr)tf, bits_to_float(0x41000000u), bits_to_float(0x41000000u), 1);
            F_CGImageRelease(image);
        }
    }
    F_CFRelease(url);
    cache[idx] = p;
    return p;
}

static void fill_rect_with(ptr ctx, int idx, const char *path, int len,
                           u32 x, u32 y, u32 w, u32 h) {
    ptr pat, cs;
    u32 one;
    u32 *oneptr;
    pat = ensure_pattern(idx, path, len);
    if (!pat) return;
    one = 0x3f800000u;
    oneptr = &one;
    F_CGContextSaveGState(ctx);
    cs = F_CGColorSpaceCreatePattern(0);
    F_CGContextSetFillColorSpace(ctx, cs);
    F_CGContextSetFillPattern(ctx, pat, oneptr);
    F_CGContextFillRect(ctx, x, y, w, h);
    F_CGColorSpaceRelease(cs);
    F_CGContextRestoreGState(ctx);
}

u32 fadd_bits(u32 a, u32 b) {
    union { u32 u; float f; } x, y;
    x.u = a; y.u = b;
    x.f = x.f + y.f;
    return x.u;
}

u32 fsub_bits(u32 a, u32 b) {
    union { u32 u; float f; } x, y;
    x.u = a; y.u = b;
    x.f = x.f - y.f;
    return x.u;
}

static float bits_to_float(u32 u) {
    union { u32 u; float f; } x;
    x.u = u;
    return x.f;
}

void fill_middle(ptr ctx, u32 x, u32 y, u32 w, u32 h) {
    u32 leftx, rightx, hh;
    volatile u32 *full;
    full = SAVE_FULL;
    full[0] = x;
    full[1] = y;
    full[2] = w;
    full[3] = h;
    leftx = fadd_bits(x, 0x40400000u);
    rightx = fsub_bits(fadd_bits(x, w), 0x40a00000u);
    hh = fsub_bits(h, 0x40400000u);
    fill_rect_with(ctx, 0, PATH_MIDDLE, LEN_MIDDLE, x, y, w, h);
    fill_rect_with(ctx, 1, PATH_LEFT, LEN_LEFT, leftx, y, 0x40000000u, hh);
    fill_rect_with(ctx, 2, PATH_RIGHT, LEN_RIGHT, rightx, y, 0x40000000u, hh);
    draw_overlay1_geom(ctx, x, y, w, h);
}

static void draw_overlay1_geom(ptr ctx, u32 x, u32 y, u32 w, u32 h) {
    struct PRect r[3];
    float c;
    c = bits_to_float(0x3f6aea74u);
    r[0].x = fadd_bits(x, 0x3f800000u);
    r[0].y = fsub_bits(fadd_bits(y, h), 0x40400000u);
    r[0].w = fsub_bits(w, 0x40000000u);
    r[0].h = 0x40000000u;
    r[1].x = fadd_bits(x, 0x3f800000u);
    r[1].y = y;
    r[1].w = 0x40000000u;
    r[1].h = fsub_bits(h, 0x40400000u);
    r[2].x = fsub_bits(fadd_bits(x, w), 0x40400000u);
    r[2].y = y;
    r[2].w = 0x40000000u;
    r[2].h = fsub_bits(h, 0x40400000u);
    F_CGContextSetRGBFillColor(ctx, c, c, c, bits_to_float(0x3f0ccccdu));
    F_CGContextFillRects(ctx, (ptr)r, 3);
}

void fill_overlay2(ptr ctx, ptr rects, int count) {
    float c;
    volatile u32 *dst;
    const u32 *src;
    int i, n;
    dst = SAVE_RECTS;
    n = count;
    if (n < 0) n = 0;
    if (n > 4) n = 4;
    src = (const u32 *)rects;
    for (i = 0; i < n; i++) {
        dst[i * 4 + 0] = src[i * 4 + 0];
        dst[i * 4 + 1] = src[i * 4 + 1];
        dst[i * 4 + 2] = src[i * 4 + 2];
        dst[i * 4 + 3] = src[i * 4 + 3];
    }
    *SAVE_RECT_COUNT = (u32)n;
    c = bits_to_float(0x3f79999au);
    F_CGContextSetRGBFillColor(ctx, c, c, c, bits_to_float(0x3f4ccccdu));
    F_CGContextFillRects(ctx, rects, count);
}

/* Positive floats compare identically as unsigned bit patterns. */
static int rect_intersect(const struct PRect *a, const struct PRect *b,
                          struct PRect *out) {
    u32 ax2, ay2, bx2, by2, ix1, iy1, ix2, iy2;
    ax2 = fadd_bits(a->x, a->w);
    ay2 = fadd_bits(a->y, a->h);
    bx2 = fadd_bits(b->x, b->w);
    by2 = fadd_bits(b->y, b->h);
    ix1 = (a->x > b->x) ? a->x : b->x;
    iy1 = (a->y > b->y) ? a->y : b->y;
    ix2 = (ax2 < bx2) ? ax2 : bx2;
    iy2 = (ay2 < by2) ? ay2 : by2;
    if (ix2 <= ix1 || iy2 <= iy1) return 0;
    out->x = ix1;
    out->y = iy1;
    out->w = fsub_bits(ix2, ix1);
    out->h = fsub_bits(iy2, iy1);
    return 1;
}

/* Repaint just the indicator rectangle with the Puma background layers.
 * Dock uses this small fill to clear/refresh the running-indicator area;
 * the stock white 0.4 copy patch shows as a square on our translucent
 * background, so replace it with the actual pinstripe/overlay pixels. */
void fill_indicator(ptr ctx, u32 x, u32 y, u32 w, u32 h) {
    struct PRect target, inter, edge, clip[4];
    volatile u32 *full, *saved;
    u32 fx, fy, fw, fh, leftx, rightx, hh, n, i, nc;
    float c;
    full = SAVE_FULL;
    fx = full[0];
    fy = full[1];
    fw = full[2];
    fh = full[3];
    target.x = x;
    target.y = y;
    target.w = w;
    target.h = h;
    F_CGContextSaveGState(ctx);
    fill_rect_with(ctx, 0, PATH_MIDDLE, LEN_MIDDLE, x, y, w, h);
    if (fw != 0) {
        leftx = fadd_bits(fx, 0x40400000u);
        rightx = fsub_bits(fadd_bits(fx, fw), 0x40a00000u);
        hh = fsub_bits(fh, 0x40400000u);
        edge.x = leftx; edge.y = fy; edge.w = 0x40000000u; edge.h = hh;
        if (rect_intersect(&target, &edge, &inter))
            fill_rect_with(ctx, 1, PATH_LEFT, LEN_LEFT,
                           inter.x, inter.y, inter.w, inter.h);
        edge.x = rightx;
        if (rect_intersect(&target, &edge, &inter))
            fill_rect_with(ctx, 2, PATH_RIGHT, LEN_RIGHT,
                           inter.x, inter.y, inter.w, inter.h);
        /* overlay1 geometry from the last full rect */
        edge.x = fadd_bits(fx, 0x3f800000u);
        edge.y = fsub_bits(fadd_bits(fy, fh), 0x40400000u);
        edge.w = fsub_bits(fw, 0x40000000u);
        edge.h = 0x40000000u;
        nc = 0;
        if (rect_intersect(&target, &edge, &clip[nc])) nc++;
        edge.y = fy;
        edge.w = 0x40000000u;
        edge.h = fsub_bits(fh, 0x40400000u);
        if (rect_intersect(&target, &edge, &clip[nc])) nc++;
        edge.x = fsub_bits(fadd_bits(fx, fw), 0x40400000u);
        if (rect_intersect(&target, &edge, &clip[nc])) nc++;
        if (nc) {
            c = bits_to_float(0x3f6aea74u);
            F_CGContextSetRGBFillColor(ctx, c, c, c, bits_to_float(0x3f0ccccdu));
            F_CGContextFillRects(ctx, (ptr)clip, (int)nc);
        }
        /* overlay2 rects saved from the last full background paint */
        saved = SAVE_RECTS;
        n = *SAVE_RECT_COUNT;
        if (n > 4) n = 4;
        nc = 0;
        for (i = 0; i < n; i++) {
            edge.x = saved[i * 4 + 0];
            edge.y = saved[i * 4 + 1];
            edge.w = saved[i * 4 + 2];
            edge.h = saved[i * 4 + 3];
            if (rect_intersect(&target, &edge, &clip[nc])) nc++;
        }
        if (nc) {
            c = bits_to_float(0x3f79999au);
            F_CGContextSetRGBFillColor(ctx, c, c, c, bits_to_float(0x3f4ccccdu));
            F_CGContextFillRects(ctx, (ptr)clip, (int)nc);
        }
    }
    F_CGContextRestoreGState(ctx);
}
