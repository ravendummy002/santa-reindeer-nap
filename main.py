#!/usr/bin/env python3
"""One wordless picture: Santa's reindeer caught napping on the job.

Pure stdlib. Renders at 2x into an RGB framebuffer with hand-written
span-fill primitives, box-downsamples to 1024x1024 for antialiasing,
and writes a PNG with a hand-written encoder (zlib/struct).
"""
import binascii
import math
import os
import random
import struct
import zlib

SS = 2                 # supersample factor
OUT = 1024
W = OUT * SS
H = OUT * SS
FB = bytearray(W * H * 3)

# palette
NAVY_TOP = (13, 24, 64)
NAVY_MID = (24, 52, 96)
TEAL_HOR = (38, 96, 110)
SNOW = (246, 241, 228)
SNOW_SHADOW = (196, 210, 232)
SNOW_DEEP = (168, 188, 220)
MOON = (250, 238, 196)
STAR = (255, 248, 214)
PINE = (18, 64, 62)
PINE_DARK = (12, 44, 48)
OUTLINE = (46, 28, 38)
BROWN = (154, 91, 51)
BROWN_DARK = (116, 64, 34)
BROWN_LIGHT = (186, 124, 74)
CREAM = (244, 222, 188)
MUZZLE = (238, 206, 164)
RED = (196, 34, 44)
RED_DARK = (150, 24, 36)
RED_NOSE = (226, 40, 48)
GOLD = (240, 178, 60)
GOLD_LIGHT = (252, 210, 110)
PINK = (244, 150, 150)
TONGUE = (238, 120, 138)
TEAL_GIFT = (30, 138, 140)
GREEN_GIFT = (44, 140, 84)
PURPLE_GIFT = (122, 82, 168)
SKIN = (246, 196, 158)
WHITE = (255, 252, 246)
PUFF = (226, 234, 248)


def _row_span(y, x0, x1, color):
    if y < 0 or y >= H:
        return
    if x0 < 0:
        x0 = 0
    if x1 >= W:
        x1 = W - 1
    if x1 < x0:
        return
    base = (y * W + x0) * 3
    FB[base:base + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)


def polygon(pts, color):
    """Scanline span-fill polygon. Points in output (1024) space."""
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    y0 = max(0, int(math.floor(min(ys))))
    y1 = min(H - 1, int(math.ceil(max(ys))))
    n = len(p)
    for y in range(y0, y1 + 1):
        yc = y + 0.5
        xs = []
        for i in range(n):
            x1, yy1 = p[i]
            x2, yy2 = p[(i + 1) % n]
            if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                xs.append(x1 + (yc - yy1) * (x2 - x1) / (yy2 - yy1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _row_span(y, int(math.ceil(xs[i] - 0.5)),
                      int(math.floor(xs[i + 1] - 0.5)), color)


def ellipse(cx, cy, rx, ry, color, rot=0.0):
    """Filled ellipse, optionally rotated (degrees), via polygon approx."""
    steps = 56
    cr = math.cos(math.radians(rot))
    sr = math.sin(math.radians(rot))
    pts = []
    for i in range(steps):
        a = 2.0 * math.pi * i / steps
        ex = rx * math.cos(a)
        ey = ry * math.sin(a)
        pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
    polygon(pts, color)


def circle(cx, cy, r, color):
    ellipse(cx, cy, r, r, color)


def ellipse_alpha(cx, cy, rx, ry, color, alpha):
    """Alpha-blended axis-aligned ellipse (for glows)."""
    x0 = max(0, int((cx - rx) * SS))
    x1 = min(W - 1, int((cx + rx) * SS))
    y0 = max(0, int((cy - ry) * SS))
    y1 = min(H - 1, int((cy + ry) * SS))
    inv = 1.0 - alpha
    cr, cg, cb = color
    for y in range(y0, y1 + 1):
        dy = (y / SS - cy) / ry
        if abs(dy) >= 1.0:
            continue
        half = rx * math.sqrt(1.0 - dy * dy) * SS
        xa = max(x0, int(cx * SS - half))
        xb = min(x1, int(cx * SS + half))
        base = (y * W + xa) * 3
        for x in range(xa, xb + 1):
            i = base + (x - xa) * 3
            FB[i] = int(FB[i] * inv + cr * alpha)
            FB[i + 1] = int(FB[i + 1] * inv + cg * alpha)
            FB[i + 2] = int(FB[i + 2] * inv + cb * alpha)


def capsule(x1, y1, x2, y2, width, color):
    """Thick line segment with round caps."""
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy) or 1.0
    nx = -dy / length * width / 2.0
    ny = dx / length * width / 2.0
    polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
             (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
    circle(x1, y1, width / 2.0, color)
    circle(x2, y2, width / 2.0, color)


def polyline(pts, width, color):
    for i in range(len(pts) - 1):
        capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                width, color)


def curve(p0, p1, p2, width, color, steps=24):
    """Quadratic bezier thick curve."""
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        pts.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    polyline(pts, width, color)
    return pts


def rounded_rect(x, y, w, h, r, color):
    polygon([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
             (x + w - r, y + h), (x + r, y + h), (x, y + h - r),
             (x, y + r)], color)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + w - r, y + h - r), (x + r, y + h - r)):
        circle(cx, cy, r, color)


def outlined_ellipse(cx, cy, rx, ry, color, rot=0.0, ow=5.0):
    ellipse(cx, cy, rx + ow, ry + ow, OUTLINE, rot)
    ellipse(cx, cy, rx, ry, color, rot)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_background(rng):
    # sky gradient
    for y in range(H):
        t = y / H
        if t < 0.45:
            c = lerp(NAVY_TOP, NAVY_MID, t / 0.45)
        else:
            c = lerp(NAVY_MID, TEAL_HOR, min(1.0, (t - 0.45) / 0.3))
        base = y * W * 3
        FB[base:base + W * 3] = bytes(c) * W
    # stars
    for _ in range(150):
        x = rng.uniform(8, 1016)
        y = rng.uniform(8, 560)
        r = rng.choice((1.6, 2.2, 2.2, 3.0, 4.0))
        circle(x, y, r, STAR)
        if r >= 4.0:
            capsule(x - 9, y, x + 9, y, 2.4, STAR)
            capsule(x, y - 9, x, y + 9, 2.4, STAR)
    # soft aurora ribbons across the upper sky (solid pre-blended bands)
    for band, (base_y, col) in enumerate(
            ((120, (64, 220, 170)), (190, (80, 190, 230)),
             (262, (150, 120, 235)))):
        sky = lerp(NAVY_TOP, NAVY_MID, min(1.0, base_y / 460.0))
        for half, frac in ((44, 0.13), (27, 0.20)):
            top = []
            bot = []
            for i in range(21):
                x = -60 + i * 56
                y = base_y + 46 * math.sin(i / 4.6 + band * 1.4)
                top.append((x, y - half))
                bot.append((x, y + half))
            polygon(top + bot[::-1], lerp(sky, col, frac))
    # crescent moon upper left
    ellipse_alpha(148, 138, 104, 104, (250, 238, 196), 0.05)
    circle(148, 138, 66, MOON)
    circle(182, 116, 58, lerp(NAVY_TOP, NAVY_MID, 0.35))
    # distant pine silhouettes along horizon
    for px, ph, col in ((30, 190, PINE_DARK), (92, 250, PINE),
                        (168, 170, PINE_DARK), (905, 210, PINE_DARK),
                        (968, 280, PINE), (1006, 180, PINE_DARK),
                        (838, 150, PINE_DARK)):
        base_y = 700
        for k in range(3):
            wdt = (86 - k * 22) * ph / 240.0
            top = base_y - ph + k * ph * 0.26
            bot = top + ph * 0.42
            polygon([(px - wdt / 2, bot), (px + wdt / 2, bot),
                     (px, top)], col)
        polygon([(px - 7, base_y), (px + 7, base_y), (px + 7, base_y - 26),
                 (px - 7, base_y - 26)], (52, 34, 30))
    # snowy hill
    ellipse(512, 1180, 980, 560, SNOW_SHADOW)
    ellipse(500, 1160, 950, 545, SNOW)
    # soft blue shadow drifts
    ellipse(240, 940, 300, 46, SNOW_SHADOW)
    ellipse(820, 900, 260, 40, SNOW_SHADOW)
    ellipse(560, 1010, 420, 44, (228, 234, 246))


def gift(x, y, w, h, color, ribbon):
    rounded_rect(x - 4, y - 4, w + 8, h + 8, 10, OUTLINE)
    rounded_rect(x, y, w, h, 8, color)
    polygon([(x + w / 2 - 7, y), (x + w / 2 + 7, y),
             (x + w / 2 + 7, y + h), (x + w / 2 - 7, y + h)], ribbon)
    polygon([(x, y + h / 2 - 6), (x + w, y + h / 2 - 6),
             (x + w, y + h / 2 + 6), (x, y + h / 2 + 6)], ribbon)
    circle(x + w / 2 - 13, y - 8, 11, ribbon)
    circle(x + w / 2 + 13, y - 8, 11, ribbon)


def draw_sleigh_and_santa():
    # ---- sleigh (right background, front facing left) ----
    ellipse(855, 722, 185, 26, SNOW_DEEP)  # ground shadow
    # runner with front curl
    curl = []
    for i in range(15):
        a = math.pi * 0.95 - i / 14.0 * math.pi * 1.55
        curl.append((742 + 34 * math.cos(a), 664 + 34 * math.sin(a)))
    polyline(curl + [(790, 706), (900, 712), (972, 700)], 17, OUTLINE)
    polyline(curl + [(790, 706), (900, 712), (972, 700)], 10, GOLD)
    for sx in (790, 880, 950):
        capsule(sx, 706, sx + 6, 656, 11, OUTLINE)
        capsule(sx, 706, sx + 6, 656, 6, GOLD)
    # overflowing sack + presents (behind body top edge)
    outlined_ellipse(888, 505, 98, 84, (104, 116, 66), rot=-6)
    ellipse(852, 472, 52, 34, (126, 138, 82), rot=-18)
    gift(796, 398, 74, 62, TEAL_GIFT, GOLD)
    gift(884, 382, 84, 70, PURPLE_GIFT, GOLD_LIGHT)
    gift(928, 448, 62, 54, RED, CREAM)
    # body
    body = [(728, 588), (770, 556), (880, 542), (962, 552), (984, 588),
            (968, 642), (900, 668), (800, 668), (742, 640)]
    polygon([(x + (6 if x > 855 else -6), y + (7 if y > 605 else -7))
             for x, y in body], OUTLINE)
    polygon(body, RED)
    ellipse(858, 612, 96, 34, RED_DARK)
    # tall curved backrest at the rear + raised prow at the front
    curve((958, 640), (992, 560), (962, 492), 30, OUTLINE)
    curve((958, 640), (992, 560), (962, 492), 20, RED)
    circle(962, 488, 15, GOLD)
    curve((742, 632), (716, 566), (742, 512), 28, OUTLINE)
    curve((742, 632), (716, 566), (742, 512), 18, RED)
    circle(744, 508, 13, GOLD)
    for sx in (800, 858, 916):
        capsule(sx, 566, sx, 650, 7, RED_DARK)
    curve((745, 600), (855, 560), (968, 592), 9, GOLD_LIGHT)
    curve((790, 638), (855, 606), (922, 638), 7, GOLD)
    circle(858, 622, 13, GOLD)
    circle(858, 622, 6, GOLD_LIGHT)
    # lantern on front post, warm glow
    ellipse_alpha(724, 500, 92, 92, (255, 196, 92), 0.08)
    ellipse_alpha(724, 500, 56, 56, (255, 210, 120), 0.14)
    capsule(738, 592, 728, 528, 10, OUTLINE)
    capsule(738, 592, 728, 528, 5, GOLD)
    rounded_rect(706, 468, 38, 56, 8, OUTLINE)
    rounded_rect(711, 473, 28, 46, 6, (255, 224, 150))
    ellipse(725, 498, 8, 15, (255, 160, 60))
    circle(725, 462, 7, GOLD)
    # ---- Santa standing beside sleigh, arms crossed, foot tapping ----
    ellipse(672, 724, 62, 15, SNOW_DEEP)
    # tapping motion arcs near lifted boot
    for r in (20, 34):
        pts = [(706 + r * math.cos(a), 700 + r * 0.62 * math.sin(a))
               for a in [math.radians(d) for d in (-70, -35, 0, 35, 70)]]
        polyline(pts, 5, SNOW_DEEP)
    capsule(656, 648, 650, 700, 30, OUTLINE)   # legs
    capsule(656, 648, 650, 700, 22, RED_DARK)
    capsule(690, 648, 700, 688, 30, OUTLINE)   # tapping leg, heel raised
    capsule(690, 648, 700, 688, 22, RED_DARK)
    ellipse(644, 710, 26, 13, OUTLINE)          # planted boot
    ellipse(644, 708, 22, 10, (40, 34, 40))
    ellipse(712, 700, 25, 12, OUTLINE, rot=28)  # tapping boot toe-down
    ellipse(712, 698, 21, 9, (40, 34, 40), rot=28)
    coat = [(634, 536), (712, 536), (722, 664), (626, 664)]
    polygon([(x + (6 if x > 673 else -6), y + (6 if y > 600 else -6))
             for x, y in coat], OUTLINE)
    polygon(coat, RED)
    polygon([(664, 536), (682, 536), (684, 664), (662, 664)], WHITE)
    polygon([(628, 606), (720, 606), (721, 632), (627, 632)], (40, 34, 40))
    rounded_rect(660, 604, 27, 30, 5, GOLD)
    rounded_rect(667, 611, 13, 16, 3, (40, 34, 40))
    # crossed arms
    capsule(638, 556, 706, 596, 34, OUTLINE)
    capsule(638, 556, 706, 596, 26, RED_DARK)
    capsule(708, 554, 642, 598, 34, OUTLINE)
    capsule(708, 554, 642, 598, 26, RED)
    circle(706, 596, 14, WHITE)
    circle(642, 598, 14, WHITE)
    # beard, face, hat; gaze toward the reindeer (left)
    outlined_ellipse(673, 508, 44, 60, WHITE)
    ellipse(673, 470, 35, 32, SKIN)
    circle(648, 486, 10, PINK)
    circle(698, 486, 10, PINK)
    circle(656, 468, 4.5, OUTLINE)
    circle(684, 468, 4.5, OUTLINE)
    capsule(644, 454, 664, 458, 8, WHITE)   # brows, fondly exasperated
    capsule(680, 458, 700, 452, 8, WHITE)
    circle(670, 482, 8, (238, 150, 130))
    polygon([(636, 448), (710, 448), (726, 392), (688, 356),
             (640, 392)], OUTLINE)
    polygon([(641, 446), (705, 446), (718, 398), (688, 366),
             (646, 396)], RED)
    capsule(634, 450, 712, 450, 20, WHITE)
    circle(724, 390, 17, WHITE)


def draw_reins_and_trail():
    # slack reins trailing in loose S-curves across the snow to the sleigh
    curve((330, 640), (470, 812), (610, 792), 13, OUTLINE)
    curve((330, 640), (470, 812), (610, 792), 8, (122, 44, 40))
    curve((610, 792), (690, 772), (736, 612), 13, OUTLINE)
    curve((610, 792), (690, 772), (736, 612), 8, (122, 44, 40))
    curve((345, 665), (500, 852), (640, 828), 11, OUTLINE)
    curve((345, 665), (500, 852), (640, 828), 6, (150, 62, 52))
    # drag / footprint trail in the snow
    for x, y, r in ((560, 858, 17), (620, 842, 15), (676, 852, 14),
                    (500, 878, 18), (726, 838, 13)):
        ellipse(x, y, r, r * 0.42, SNOW_SHADOW)


def draw_reindeer():
    ellipse(395, 852, 330, 52, SNOW_DEEP)  # ground shadow
    # present used as a pillow
    gift(34, 696, 262, 108, TEAL_GIFT, GOLD)
    # sprawled legs behind body
    capsule(545, 790, 688, 842, 58, OUTLINE)      # hind leg flopped right
    capsule(545, 790, 688, 842, 48, BROWN)
    ellipse(706, 848, 34, 20, OUTLINE, rot=18)
    ellipse(706, 848, 29, 16, (52, 36, 34), rot=18)
    capsule(320, 800, 190, 852, 54, OUTLINE)      # front leg stretched out
    capsule(320, 800, 190, 852, 44, BROWN)
    ellipse(168, 858, 32, 19, OUTLINE, rot=-14)
    ellipse(168, 858, 27, 15, (52, 36, 34), rot=-14)
    # hind leg kicked up in the air
    capsule(540, 668, 604, 548, 62, OUTLINE)
    capsule(540, 668, 604, 548, 52, BROWN)
    capsule(604, 548, 562, 456, 52, OUTLINE)
    capsule(604, 548, 562, 456, 42, BROWN_LIGHT)
    ellipse(558, 442, 30, 19, OUTLINE, rot=-32)
    ellipse(558, 442, 25, 15, (52, 36, 34), rot=-32)
    # tail puff
    circle(622, 712, 34, OUTLINE)
    circle(622, 712, 28, CREAM)
    # big body lying on its side, belly up a little
    outlined_ellipse(405, 708, 238, 132, BROWN, rot=-7, ow=6)
    ellipse(398, 668, 196, 88, BROWN_LIGHT, rot=-7)
    ellipse(420, 752, 172, 82, CREAM, rot=-6)
    # folded front leg over the belly
    capsule(352, 742, 452, 800, 50, OUTLINE)
    capsule(352, 742, 452, 800, 40, BROWN)
    ellipse(468, 806, 28, 17, OUTLINE, rot=24)
    ellipse(468, 806, 23, 13, (52, 36, 34), rot=24)
    # ---- antlers with tangled Christmas lights ----
    antler = (122, 78, 44)
    beams = [
        [(222, 552), (196, 462), (178, 372)],
        [(198, 466), (140, 420)],
        [(188, 416), (238, 372)],
        [(272, 544), (306, 450), (338, 360)],
        [(304, 454), (364, 414)],
        [(322, 406), (282, 350)],
    ]
    for pts in beams:
        polyline(pts, 20, OUTLINE)
    for pts in beams:
        polyline(pts, 13, antler)
    wire = [(178, 372), (228, 430), (196, 466), (262, 500), (306, 450),
            (338, 360)]
    polyline(wire, 4, (30, 60, 44))
    bulb_cols = [(255, 90, 90), (255, 205, 80), (90, 220, 160),
                 (100, 170, 255), (255, 140, 220)]
    bulb_pts = [(178, 372), (206, 404), (228, 430), (210, 452),
                (196, 466), (230, 488), (262, 500), (286, 478),
                (306, 450), (324, 404), (338, 360), (140, 420),
                (364, 414)]
    for i, (bx, by) in enumerate(bulb_pts):
        circle(bx, by, 11, OUTLINE)
        circle(bx, by, 8, bulb_cols[i % len(bulb_cols)])
        circle(bx - 2.5, by - 2.5, 2.6, WHITE)
    # bauble dangling from right antler tip
    capsule(364, 414, 368, 462, 4, GOLD)
    circle(369, 484, 23, OUTLINE)
    circle(369, 484, 19, RED_NOSE)
    circle(362, 476, 6, (255, 190, 190))
    rounded_rect(360, 456, 18, 12, 3, GOLD)
    # ear + Santa hat slipped over it
    ellipse(292, 592, 46, 22, OUTLINE, rot=32)
    ellipse(292, 592, 40, 17, BROWN, rot=32)
    ellipse(294, 594, 26, 10, PINK, rot=32)
    polygon([(238, 556), (322, 528), (356, 452), (306, 428),
             (252, 486)], OUTLINE)
    polygon([(244, 552), (316, 526), (346, 458), (306, 438),
             (258, 488)], RED)
    capsule(236, 560, 326, 530, 24, WHITE)
    circle(358, 448, 19, WHITE)
    # ---- head resting on the present pillow ----
    outlined_ellipse(198, 618, 112, 88, BROWN, rot=12, ow=6)
    ellipse(214, 592, 82, 56, BROWN_LIGHT, rot=12)
    ellipse(122, 656, 66, 48, OUTLINE, rot=14)
    ellipse(122, 656, 60, 42, MUZZLE, rot=14)
    # tongue lolling out
    ellipse(128, 706, 20, 30, OUTLINE, rot=18)
    ellipse(128, 706, 15, 25, TONGUE, rot=18)
    capsule(122, 688, 132, 724, 4, (206, 92, 110))
    # big red nose + sleep puffs rising from it
    circle(72, 638, 31, OUTLINE)
    circle(72, 638, 26, RED_NOSE)
    circle(62, 628, 8, (255, 180, 180))
    for px, py, pr in ((62, 572, 15), (88, 512, 21), (128, 440, 28)):
        for ox, oy, orr in ((0, 0, 1.0), (-0.8, 0.25, 0.66),
                            (0.8, 0.25, 0.66)):
            circle(px + ox * pr, py + oy * pr, pr * orr + 4, SNOW_DEEP)
        for ox, oy, orr in ((0, 0, 1.0), (-0.8, 0.25, 0.66),
                            (0.8, 0.25, 0.66)):
            circle(px + ox * pr, py + oy * pr, pr * orr, PUFF)
    # closed happy eye, relaxed brow, rosy cheek
    curve((168, 606), (192, 626), (220, 604), 9, OUTLINE)
    curve((166, 578), (194, 566), (224, 576), 7, BROWN_DARK)
    ellipse(232, 652, 24, 15, PINK, rot=10)
    curve((104, 682), (128, 694), (154, 684), 6, OUTLINE)  # sleepy smile
    # ---- HALF-ON HARNESS ----
    # strap two: hanging OPEN, dangling loose into the snow, unfastened
    curve((282, 636), (238, 764), (318, 852), 42, OUTLINE)
    curve((282, 636), (238, 764), (318, 852), 32, RED)
    curve((318, 852), (382, 878), (440, 856), 42, OUTLINE)
    curve((318, 852), (382, 878), (440, 856), 32, RED_DARK)
    for hx, hy in ((300, 838), (348, 862), (396, 866)):
        circle(hx, hy, 5, OUTLINE)  # empty buckle holes
    rounded_rect(438, 830, 52, 44, 9, OUTLINE)   # unfastened gold buckle
    rounded_rect(444, 836, 40, 32, 7, GOLD)
    rounded_rect(454, 844, 20, 16, 4, SNOW)
    capsule(464, 844, 464, 860, 5, GOLD)         # loose buckle pin
    # strap one: buckled snugly across the chest, with bells
    curve((306, 584), (356, 706), (326, 832), 46, OUTLINE)
    curve((306, 584), (356, 706), (326, 832), 36, RED)
    curve((318, 596), (362, 706), (338, 818), 8, RED_DARK)
    rounded_rect(322, 682, 54, 48, 10, OUTLINE)  # fastened gold buckle
    rounded_rect(328, 688, 42, 36, 8, GOLD)
    rounded_rect(340, 698, 18, 16, 4, RED_DARK)
    for bx, by in ((322, 622), (344, 764), (336, 812)):
        circle(bx, by, 17, OUTLINE)
        circle(bx, by, 13.5, GOLD)
        capsule(bx - 9, by + 5, bx + 9, by + 5, 4, OUTLINE)
        circle(bx - 4, by - 5, 3.6, GOLD_LIGHT)


def draw_props_and_snow(rng):
    # alarm clock half-buried in the snow, ignored (dots/hands, no words)
    circle(512, 884, 56, OUTLINE)
    circle(512, 884, 50, RED)
    circle(512, 884, 41, CREAM)
    for dx, dy in ((0, -32), (32, 0), (0, 32), (-32, 0)):
        circle(512 + dx, 884 + dy, 4.5, OUTLINE)
    capsule(512, 884, 512, 858, 7, OUTLINE)
    capsule(512, 884, 534, 894, 7, OUTLINE)
    circle(512, 884, 6, RED)
    circle(474, 838, 17, OUTLINE)
    circle(474, 838, 13, GOLD)
    circle(550, 838, 17, OUTLINE)
    circle(550, 838, 13, GOLD)
    capsule(488, 852, 474, 840, 7, OUTLINE)
    capsule(536, 852, 550, 840, 7, OUTLINE)
    ellipse(512, 934, 78, 26, SNOW)        # snow burying its bottom half
    ellipse(470, 922, 44, 18, SNOW_SHADOW)
    # gentle falling snow
    for _ in range(240):
        x = rng.uniform(4, 1020)
        y = rng.uniform(4, 1010)
        r = rng.choice((2.4, 3.2, 4.2, 5.6))
        circle(x, y, r, WHITE)
    # sparkles on the snowfield
    for _ in range(26):
        x = rng.uniform(20, 1004)
        y = rng.uniform(730, 1000)
        capsule(x - 4.5, y, x + 4.5, y, 2.0, WHITE)
        capsule(x, y - 4.5, x, y + 4.5, 2.0, WHITE)


def downsample():
    out = bytearray(OUT * OUT * 3)
    src = FB
    for y in range(OUT):
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        dst = y * OUT * 3
        for x in range(OUT):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            j = dst + 3 * x
            out[j] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[j + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1]
                          + src[i1 + 4]) >> 2
            out[j + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2]
                          + src[i1 + 5]) >> 2
    return out


def write_png(path, pixels):
    raw = bytearray()
    stride = OUT * 3
    for y in range(OUT):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", OUT, OUT, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    rng = random.Random(20261225)
    draw_background(rng)
    draw_sleigh_and_santa()
    draw_reins_and_trail()
    draw_reindeer()
    draw_props_and_snow(rng)
    pixels = downsample()
    try:
        os.makedirs("/output", exist_ok=True)
        path = "/output/entry.png"
        size = write_png(path, pixels)
    except OSError:
        os.makedirs("output", exist_ok=True)
        path = os.path.join("output", "entry.png")
        size = write_png(path, pixels)
    print(f"wrote {path}: {OUT}x{OUT} PNG, {size} bytes")


if __name__ == "__main__":
    main()
