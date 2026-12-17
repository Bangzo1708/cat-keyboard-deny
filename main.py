#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

A single judged picture, drawn entirely with the Python standard library.
The scene is rendered at 2x and box-downscaled for anti-aliasing, then
written as a 1024x1024 PNG (struct + zlib, no Pillow).

Story in one frame: an orange tabby sits ON a computer keyboard, caught
red-pawed. One front paw is still pressing a glowing key, the other is
raised in a "wasn't me" shrug, its face is all wide-eyed innocence, and
the glowing monitor behind it shows the gibberish it just typed, ending
with the punchline: THE DOG DID IT.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor
IW = SIZE * SS       # internal render width/height

# ---------------------------------------------------------------- palette
INK = (43, 27, 18)            # warm dark-brown outline
BG_TOP = (26, 36, 66)
BG_BOT = (12, 18, 36)
BEZEL = (16, 22, 38)
SCREEN_TOP = (214, 250, 226)
SCREEN_BOT = (168, 232, 205)
SCREEN_TEXT = (18, 92, 84)
HIGHLIGHT = (255, 201, 60)
DESK = (92, 58, 40)
DESK_DARK = (70, 42, 28)
CAT = (245, 155, 60)
CAT_LIGHT = (255, 183, 92)
CAT_DARK = (201, 106, 30)
CREAM = (255, 241, 214)
PINK = (255, 143, 171)
PINK_DARK = (232, 105, 141)
BLUSH = (255, 170, 150)
KB_BASE = (43, 53, 80)
KB_EDGE = (28, 35, 56)
KEY = (232, 236, 245)
KEY_ALT = (185, 196, 221)
KEY_TEXT = (70, 82, 110)
GLOW = (255, 223, 107)
PRESSED = (255, 183, 3)
WHITE = (255, 255, 255)
PUPIL = (30, 22, 18)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """Tiny RGB rasteriser. All coordinates are in final-image space and
    scaled up internally by SS."""

    def __init__(self):
        self.buf = bytearray(IW * IW * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, color):
        """Fill one internal-resolution row segment."""
        if y < 0 or y >= IW:
            return
        x0 = max(0, x0)
        x1 = min(IW, x1)
        if x1 <= x0:
            return
        i = (y * IW + x0) * 3
        self.buf[i:i + (x1 - x0) * 3] = bytes(color) * (x1 - x0)

    # -- shapes (design coordinates) ------------------------------------
    def rect(self, x, y, w, h, color):
        x0, x1 = int(x * SS), int((x + w) * SS)
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x0, x1, color)

    def rounded_rect(self, x, y, w, h, r, color):
        for row in range(int(h * SS)):
            yy = y + row / SS
            # horizontal inset from the corner circles
            if yy < y + r:
                dy = (y + r) - yy
            elif yy > y + h - r:
                dy = yy - (y + h - r)
            else:
                dy = 0.0
            inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0.0
            self.span(int(y * SS) + row,
                      int((x + inset) * SS), int((x + w - inset) * SS),
                      color)

    def ellipse(self, cx, cy, rx, ry, color):
        for row in range(int(-ry * SS), int(ry * SS) + 1):
            t = row / (ry * SS)
            if abs(t) > 1.0:
                continue
            half = rx * math.sqrt(1.0 - t * t)
            self.span(int(cy * SS) + row,
                      int((cx - half) * SS), int((cx + half) * SS), color)

    def polygon(self, pts, color):
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys) * SS), int(max(ys) * SS)
        n = len(pts)
        for yy in range(y0, y1 + 1):
            y = yy / SS
            xs = []
            for i in range(n):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % n]
                if (y_a <= y < y_b) or (y_b <= y < y_a):
                    xs.append(x_a + (y - y_a) * (x_b - x_a) / (y_b - y_a))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, int(xs[i] * SS), int(xs[i + 1] * SS), color)

    def thick_line(self, p1, p2, width, color):
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny),
                      (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)],
                     color)
        self.ellipse(p1[0], p1[1], width / 2, width / 2, color)
        self.ellipse(p2[0], p2[1], width / 2, width / 2, color)

    def polyline(self, pts, width, color):
        for i in range(len(pts) - 1):
            self.thick_line(pts[i], pts[i + 1], width, color)

    def bezier(self, p0, p1, p2, p3, width, color, steps=40):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            u = 1 - t
            x = (u ** 3 * p0[0] + 3 * u * u * t * p1[0]
                 + 3 * u * t * t * p2[0] + t ** 3 * p3[0])
            y = (u ** 3 * p0[1] + 3 * u * u * t * p1[1]
                 + 3 * u * t * t * p2[1] + t ** 3 * p3[1])
            pts.append((x, y))
        self.polyline(pts, width, color)
        return pts

    def ellipse_outline(self, cx, cy, rx, ry, width, color,
                        a0=0.0, a1=2 * math.pi, steps=72):
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        self.ellipse_outline(cx, cy, rx, ry, width, color, a0, a1, 40)


# ------------------------------------------------------------------- font
# Hand-drawn 5x7 bitmap font (only the glyphs the picture needs).
FONT = {
    "A": "01110 10001 10001 11111 10001 10001 10001",
    "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01110 10001 10000 10000 10000 10001 01110",
    "D": "11100 10010 10001 10001 10001 10010 11100",
    "E": "11111 10000 10000 11110 10000 10000 11111",
    "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01110 10001 10000 10111 10001 10001 01111",
    "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "01110 00100 00100 00100 00100 00100 01110",
    "J": "00111 00010 00010 00010 00010 10010 01100",
    "K": "10001 10010 10100 11000 10100 10010 10001",
    "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001",
    "N": "10001 11001 10101 10011 10001 10001 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110",
    "P": "11110 10001 10001 11110 10000 10000 10000",
    "Q": "01110 10001 10001 10001 10101 10010 01101",
    "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110",
    "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110",
    "V": "10001 10001 10001 10001 10001 01010 00100",
    "W": "10001 10001 10001 10101 10101 11011 10001",
    "X": "10001 01010 00100 00100 00100 01010 10001",
    "Y": "10001 01010 00100 00100 00100 00100 00100",
    "Z": "11111 00001 00010 00100 01000 10000 11111",
    ";": "00100 00100 00000 00100 00100 00100 01000",
    ",": "00000 00000 00000 00000 00100 00100 01000",
    ".": "00000 00000 00000 00000 00000 00110 00110",
    "[": "01110 01000 01000 01000 01000 01000 01110",
    "]": "01110 00010 00010 00010 00010 00010 01110",
    "!": "00100 00100 00100 00100 00100 00000 00100",
    "-": "00000 00000 00000 01110 00000 00000 00000",
    "=": "00000 00000 11111 00000 11111 00000 00000",
    "'": "00100 00100 01000 00000 00000 00000 00000",
    " ": "00000 00000 00000 00000 00000 00000 00000",
}


def text_width(text, px, spacing=None):
    spacing = px if spacing is None else spacing
    return len(text) * (5 * px + spacing) - spacing


def draw_text(cv, x, y, text, px, color, spacing=None):
    spacing = px if spacing is None else spacing
    cx = x
    for ch in text.upper():
        glyph = FONT.get(ch, FONT[" "]).split()
        for r, row in enumerate(glyph):
            for c, bit in enumerate(row):
                if bit == "1":
                    cv.rect(cx + c * px, y + r * px, px, px, color)
        cx += 5 * px + spacing
    return cx


# ------------------------------------------------------------------ scene
def draw_background(cv):
    for y in range(0, SIZE, 4):
        cv.rect(0, y, SIZE, 4, lerp(BG_TOP, BG_BOT, y / SIZE))
    # faint wall stars / dust so the dark room is not flat
    stars = [(70, 90), (150, 300), (60, 520), (950, 120), (905, 360),
             (965, 560), (110, 700), (930, 720), (210, 60), (820, 55)]
    for i, (x, y) in enumerate(stars):
        r = 4 if i % 2 else 6
        cv.ellipse(x, y, r, r, (70, 88, 140))
    # desk surface the keyboard sits on
    cv.polygon([(0, 830), (1024, 830), (1024, 1024), (0, 1024)], DESK)
    cv.polygon([(0, 830), (1024, 830), (1024, 858), (0, 858)], DESK_DARK)


def draw_monitor(cv):
    # soft glow halo behind the screen
    cv.rounded_rect(66, 14, 892, 474, 44, (38, 74, 92))
    cv.rounded_rect(84, 30, 856, 442, 36, (52, 104, 116))
    # bezel + screen
    cv.rounded_rect(100, 44, 824, 414, 30, BEZEL)
    for y in range(64, 438, 4):
        cv.rect(122, y, 780, 4,
                lerp(SCREEN_TOP, SCREEN_BOT, (y - 64) / 374))
    cv.rounded_rect(122, 64, 780, 14, 7, SCREEN_TOP)
    # window dots
    for i, col in enumerate([(255, 107, 107), (255, 201, 60),
                             (92, 214, 140)]):
        cv.ellipse(152 + i * 34, 90, 10, 10, col)
    # the gibberish the cat just typed
    lines = ["ASDFGHJKL;;;;", "QWERTYUIOP[]", "ZXCVBNM,,,,,"]
    for i, line in enumerate(lines):
        draw_text(cv, 168, 116 + i * 46, line, 5, SCREEN_TEXT, spacing=5)
    # ...and the punchline, highlighted like freshly typed text.
    # It sits fully above the cat's head so the joke reads at thumbnail
    # size: gibberish first, then the denial.
    punch = "THE DOG DID IT."
    pw = text_width(punch, 6, spacing=5)
    px0 = (SIZE - pw) // 2
    cv.rounded_rect(px0 - 20, 254, pw + 40, 58, 14, HIGHLIGHT)
    draw_text(cv, px0, 262, punch, 6, (74, 44, 8), spacing=5)
    # blinking cursor block right after the full stop
    cv.rect(px0 + pw + 12, 262, 14, 42, SCREEN_TEXT)


def draw_tail(cv):
    # tail curling around the right side, tip up like a question mark
    cv.bezier((700, 800), (920, 820), (975, 700), (905, 610),
              64, INK)
    cv.bezier((700, 800), (920, 820), (975, 700), (905, 610),
              48, CAT)
    # tail stripes
    for t, (x, y) in enumerate([(880, 790), (945, 720), (930, 645)]):
        cv.thick_line((x - 22, y - 14), (x + 20, y + 16), 13, CAT_DARK)
    cv.ellipse(905, 605, 30, 34, CREAM)          # cream tail tip
    cv.ellipse_outline(905, 605, 30, 34, 6, INK)


def draw_body(cv):
    # torso sitting behind/above the keyboard
    cv.ellipse(512, 800, 265, 190, INK)
    cv.ellipse(512, 800, 252, 178, CAT)
    # cream chest bib
    cv.ellipse(512, 825, 130, 130, CREAM)
    # haunches at both sides
    for cx in (268, 756):
        cv.ellipse(cx, 845, 105, 95, INK)
        cv.ellipse(cx, 845, 93, 84, CAT)
        cv.arc(cx, 845, 62, 52, 0.4, 2.6, 9, CAT_DARK)


def draw_raised_paw(cv):
    # left paw raised clear of the head in a shrug: "wasn't me!"
    cv.bezier((320, 800), (205, 775), (152, 705), (150, 648),
              78, INK)
    cv.bezier((320, 800), (205, 775), (152, 705), (150, 648),
              62, CAT)
    # paw pad facing the viewer
    cv.ellipse(150, 612, 58, 64, INK)
    cv.ellipse(150, 612, 50, 56, CAT_LIGHT)
    for dx, dy in [(-34, -34), (-12, -46), (12, -46), (34, -34)]:
        cv.ellipse(150 + dx, 612 + dy, 13, 16, PINK)
    cv.ellipse(150, 626, 24, 19, PINK_DARK)
    cv.ellipse(150, 622, 20, 15, PINK)


def draw_head(cv):
    # ears first (behind the head circle)
    for flip in (1, -1):
        cx = 512 + flip * 205
        ear = [(cx - flip * 105, 478), (cx + flip * 28, 304),
               (cx + flip * 118, 428)]
        cv.polygon(ear, INK)
        inner_ear = [(cx - flip * 82, 462), (cx + flip * 24, 338),
                     (cx + flip * 92, 425)]
        cv.polygon(inner_ear, CAT)
        pink = [(cx - flip * 52, 447), (cx + flip * 20, 362),
                (cx + flip * 66, 418)]
        cv.polygon(pink, PINK)
    # head (kept low enough that the punchline above stays readable)
    cv.ellipse(512, 562, 302, 242, INK)
    cv.ellipse(512, 562, 290, 230, CAT)
    # forehead tabby stripes
    for dx, tilt in [(-72, -14), (0, 0), (72, 14)]:
        cv.thick_line((512 + dx + tilt, 348), (512 + dx, 408), 17,
                      CAT_DARK)
    # cheek stripes
    for flip in (1, -1):
        for i in range(2):
            y = 585 + i * 42
            cv.thick_line((512 + flip * 268, y),
                          (512 + flip * 205, y + 12), 13, CAT_DARK)
    # hair tuft
    for dx in (-34, 0, 34):
        cv.polygon([(512 + dx - 16, 352), (512 + dx + 6, 310),
                    (512 + dx + 22, 354)], CAT)
    # cream muzzle
    cv.ellipse(512, 668, 168, 108, CREAM)
    cv.ellipse(430, 640, 82, 66, CREAM)
    cv.ellipse(594, 640, 82, 66, CREAM)
    # blush
    cv.ellipse(330, 648, 44, 26, BLUSH)
    cv.ellipse(694, 648, 44, 26, BLUSH)

    # --- the innocent face ---
    # raised eyebrows: caught, but oh so innocent
    cv.arc(408, 452, 62, 40, math.pi * 1.12, math.pi * 1.88, 13, INK)
    cv.arc(616, 452, 62, 40, math.pi * 1.12, math.pi * 1.88, 13, INK)
    # huge wide eyes staring straight at the viewer
    for cx in (408, 616):
        cv.ellipse(cx, 528, 66, 76, INK)
        cv.ellipse(cx, 528, 58, 68, WHITE)
        cv.ellipse(cx, 536, 34, 44, PUPIL)
        cv.ellipse(cx - 13, 516, 13, 17, WHITE)   # main highlight
        cv.ellipse(cx + 14, 552, 7, 9, WHITE)     # sparkle
    # nose
    cv.polygon([(486, 622), (538, 622), (512, 650)], PINK_DARK)
    cv.ellipse(512, 624, 27, 13, PINK)
    # tiny "o" mouth of denial
    cv.ellipse(512, 692, 25, 30, INK)
    cv.ellipse(512, 692, 17, 22, (120, 52, 52))
    cv.ellipse(512, 702, 12, 10, PINK)
    # whiskers
    for flip in (1, -1):
        for dy, tilt in [(-16, -26), (4, 0), (24, 26)]:
            cv.thick_line((512 + flip * 105, 652 + dy),
                          (512 + flip * 320, 652 + dy + tilt), 6, INK)
    # sweat-drop of guilt sliding by one ear
    cv.polygon([(824, 452), (800, 510), (848, 510)], (110, 200, 255))
    cv.ellipse(824, 512, 25, 22, (110, 200, 255))
    cv.ellipse(815, 505, 7, 10, WHITE)


def draw_keyboard(cv):
    # base: a trapezoid widening toward the viewer
    cv.polygon([(92, 792), (932, 792), (1002, 1024), (22, 1024)], KB_EDGE)
    cv.polygon([(104, 802), (920, 802), (986, 1014), (38, 1014)], KB_BASE)

    rows = [
        (816, 40, "QWERTYUIOP"),
        (866, 46, "ASDFGHJKL;"),
        (922, 52, "ZXCVBNM,.-"),
    ]
    pressed = None
    for r, (y, h, letters) in enumerate(rows):
        # horizontal extent of the trapezoid at this row
        t0 = (y - 802) / 212
        t1 = (y + h - 802) / 212
        left0 = 104 - 66 * t0 + 16
        right0 = 920 + 66 * t0 - 16
        left1 = 104 - 66 * t1 + 16
        right1 = 920 + 66 * t1 - 16
        n = len(letters)
        for i, ch in enumerate(letters):
            f0, f1 = i / n, (i + 1) / n
            gap = 5
            quad = [(left0 + (right0 - left0) * f0 + gap, y),
                    (left0 + (right0 - left0) * f1 - gap, y),
                    (left1 + (right1 - left1) * f1 - gap, y + h),
                    (left1 + (right1 - left1) * f0 + gap, y + h)]
            is_pressed = (r == 1 and ch == "K")
            if is_pressed:
                pressed = quad
                continue                      # drawn glowing, below
            cv.polygon([(x, yy + 5) for x, yy in quad], KB_EDGE)
            cv.polygon(quad, KEY_ALT if (i + r) % 4 == 3 else KEY)
            lw = text_width(ch, 4)
            cxk = sum(p[0] for p in quad) / 4
            draw_text(cv, cxk - lw / 2, y + h / 2 - 14, ch, 4, KEY_TEXT)
    # bottom row: a few keys and one big spacebar
    y, h = 984, 30
    for x, w, col in [(70, 110, KEY_ALT), (196, 110, KEY),
                      (322, 380, KEY), (718, 110, KEY),
                      (844, 110, KEY_ALT)]:
        cv.rounded_rect(x, y + 4, w, h, 8, KB_EDGE)
        cv.rounded_rect(x, y, w, h, 8, col)
    # the pressed key glows under the paw
    if pressed:
        cxk = sum(p[0] for p in pressed) / 4
        cyk = sum(p[1] for p in pressed) / 4
        cv.ellipse(cxk, cyk, 88, 48, GLOW)
        cv.polygon([(x, yy + 2) for x, yy in pressed], (176, 116, 0))
        cv.polygon(pressed, PRESSED)
        draw_text(cv, cxk - text_width("K", 4) / 2, cyk - 14, "K", 4,
                  (110, 66, 0))
        # little burst lines: the key is being mashed RIGHT NOW
        for ang in (-2.5, -1.9, -1.2, -0.6):
            x0 = cxk + 92 * math.cos(ang)
            y0 = cyk + 58 * math.sin(ang)
            x1 = cxk + 128 * math.cos(ang)
            y1 = cyk + 82 * math.sin(ang)
            cv.thick_line((x0, y0), (x1, y1), 9, GLOW)
    return pressed


def draw_pressing_paw(cv, pressed):
    cxk = sum(p[0] for p in pressed) / 4
    cyk = sum(p[1] for p in pressed) / 4
    # forearm reaching down from the body onto the key
    cv.bezier((668, 780), (700, 830), (cxk - 6, cyk - 58),
              (cxk, cyk - 34), 86, INK)
    cv.bezier((668, 780), (700, 830), (cxk - 6, cyk - 58),
              (cxk, cyk - 34), 70, CAT)
    cv.thick_line((676, 812), (716, 838), 12, CAT_DARK)   # arm stripe
    # the paw itself, planted on the glowing key but small enough that
    # the lit keycap still shows around and below it
    cv.ellipse(cxk, cyk - 20, 66, 48, INK)
    cv.ellipse(cxk, cyk - 20, 57, 40, CAT_LIGHT)
    # toe separations + pink beans facing the viewer
    for dx in (-36, -12, 12, 36):
        cv.ellipse(cxk + dx, cyk - 44, 12, 14, PINK)
    for dx in (-24, 0, 24):
        cv.thick_line((cxk + dx, cyk - 52), (cxk + dx, cyk - 30), 5, INK)
    cv.ellipse(cxk, cyk - 8, 23, 17, PINK_DARK)
    cv.ellipse(cxk, cyk - 11, 19, 13, PINK)


def render():
    cv = Canvas()
    draw_background(cv)
    draw_monitor(cv)
    draw_tail(cv)
    draw_body(cv)
    draw_raised_paw(cv)
    draw_head(cv)
    pressed = draw_keyboard(cv)
    draw_pressing_paw(cv, pressed)
    return cv


def downscale(cv):
    """Box-downscale the SS render to SIZE x SIZE raw RGB rows."""
    raw = bytearray()
    src = cv.buf
    for y in range(SIZE):
        raw.append(0)                       # PNG filter: none
        row0 = (y * SS) * IW * 3
        row1 = (y * SS + 1) * IW * 3
        for x in range(SIZE):
            i0 = row0 + x * SS * 3
            i1 = row1 + x * SS * 3
            for c in range(3):
                raw.append((src[i0 + c] + src[i0 + 3 + c]
                            + src[i1 + c] + src[i1 + 3 + c]) // 4)
    return bytes(raw)


def write_png(path, raw):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)


def main():
    out = os.environ.get("OUTPUT_PATH", "/output/entry.png")
    cv = render()
    write_png(out, downscale(cv))


if __name__ == "__main__":
    main()
