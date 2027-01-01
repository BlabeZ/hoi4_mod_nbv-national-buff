"""Original 38px statistics sprites. Write the game's native BGRA8 DDS format."""
from functools import cache
from math import exp, hypot
from struct import pack


SIZE = 38
# Coordinates are half-open in the final pixel grid. Keep the 2px gaps open.
CHART = ((9, 19, 14, 26), (16.5, 14, 21.5, 26), (24, 9, 29, 26),
         (8, 27, 30, 29))
# Leave the lower right of the integrated emblem for the open ledger.
SERVICE_CHART = ((6, 16, 10, 23), (12, 11, 16, 23), (18, 6, 22, 23),
                 (5, 24, 22, 26))


def _metal(x, y, selected):
    """Matte steel with a raised bevel when idle and a recessed bevel when open."""
    u, v = x + .5 - SIZE/2, y + .5 - SIZE/2
    r = hypot(u, v)
    light = -(0.56*u + 0.83*v) / max(1, r)
    grain = (x*47 + y*73 + x*y*13) % 17 - 8
    if selected:
        face = 92 - .6*v - .5*u - (r/15)**4 * (32 + 34*light)
        rim = 70 - 16*light
        alpha = exp(-.96 * max(0, r - 16.2)**2)
    else:
        face = 82 - 2.2*u - 1.8*v + 12*exp(-((u+12)**2 + (v+6)**2)/27)
        rim = 22 + 174*min(1, max(0, (light + .30)/1.16))
        alpha = exp(-.43 * max(0, r - 16.35)**2)
    # The outer two pixels are for the soft shadow, outside the metal cap.
    bevel = min(1, max(0, (r - 14.9)/1.2))
    shade = (face + (rim - face)*bevel + grain) * min(1, max(0, (17.6 - r)*.91))
    return shade, alpha


def _gilt(level, lit, selected):
    if selected:
        level *= .92
        return (.78*level, level, .75*level)
    return (level, .86*level + 22*lit, .62*level + 15*lit)


def _chart(x, y, selected, shade):
    # A bevel on each bar catches the light. Cast one soft shadow for the
    # entire mark so adjacent edges don't black out the narrow gaps twice.
    distance_sq = float("inf")
    for left, top, right, bottom in SERVICE_CHART:
        if left <= x < right and top <= y < bottom:
            lit = max(0, 1 - (x-left)/1.3, 1 - (y-top)/2.4)
            dark = max(0, 1 - min(right-x, bottom-y)/1.45)
            level = 215 - 3.2*(y-10) - 51*(y-top)/(bottom-top) + 89*lit - 54*dark
            return _gilt(level, lit, selected)
        dx = max(left-x+.55, 0, x-right-.55)
        dy = max(top-y+.8, 0, y-bottom-.8)
        distance_sq = min(distance_sq, dx*dx + dy*dy)
    steel = shade * (1 - .78*exp(-distance_sq/4))
    return (steel, 1.025*steel, steel)


def _emblem(x, y, selected, shade):
    # Project the tilted ledger onto two coordinates, across and down the fold.
    # Bow each leaf up between the spine and its outside edge.
    dx, dy = x - 28.6, y - 15.3
    slant, slope = .82, .45
    u = (dx + slant*dy) / (1 + slant*slope)
    width = 4.6 if u < 0 else 6.6
    t = min(1, abs(u)/width)
    arch = 4*t*(1-t)
    v = dy - slope*u + 1.25*arch
    if abs(u) <= width and 0 <= v <= 9:
        # A narrow gutter separates the lit leaves, fading into the page block.
        lit = max(0, 1 - v/3.5)
        fold = exp(-(u/.72)**2) * (1 - v/9 + .52*exp(-((v-5)/.85)**2))
        level = 207 + 26*arch - 9*v - .9*v*v - 140*fold
        level += 55*lit - 12 if u < 0 else 20*lit
        if v > 7.7:
            level = 91 + 19*arch - 24*(v-7.7)
        return _gilt(max(32, level), lit, selected)

    # The raised pages cast a single shadow over both the chart and the steel.
    du = max(0, abs(u-1) - width)
    dv = max(0, abs(v-5.6) - 4.5)
    shadow = 1 - .86*exp(-(du*du + dv*dv)/4)
    return tuple(c*shadow for c in _chart(x, y, selected, shade))


@cache
def service_texture(selected=False):
    """Statistics button for the integrated mod, lit like the service overviews."""
    pixels = bytearray()
    # Feather the raised symbol slightly beyond the pixel to soften the straight
    # edges at 1:1. Sample the steel once per pixel to preserve its fine grain.
    offsets = (-.16, .15, .38, .62, .85, 1.16)
    for y in range(SIZE):
        for x in range(SIZE):
            shade, alpha = _metal(x, y, selected)
            samples = [_emblem(x+i, y+j, selected, shade) for i in offsets for j in offsets]
            rgb = [min(255, round(sum(c)/len(samples))) for c in zip(*samples)]
            pixels.extend((*reversed(rgb), round(255*alpha)))
    return _header(SIZE) + pixels


def _sample(x, y, selected, tno):
    u, v = x - 19, y - 19
    r = hypot(u, v)
    if r >= 19:
        return None
    # A narrow dark lip, turned metal rim, inset seam and domed graphite face.
    light = -(u * 0.39 + v * 0.92) / max(r, 1)
    if r > 18.25:
        shade = 11 + 7 * light
    elif r > 17.35:
        shade = 77 + 72 * light
    elif r > 16.45:
        shade = 24 - 17 * light
    elif r > 15.9:
        shade = 41 - 22 * light
    else:
        shine = exp(-(((u + 5) / 9)**2 + ((v + 10) / 5)**2))
        shade = (83 - 2.3*v - 0.9*u + 80*shine) * (1 - .52*(r/16)**4)
    grain = (int(x)*47 + int(y)*73 + int(x)*int(y)*13) % 11 - 5
    shade = max(7, shade + grain)
    steel = (.93, .96, 1)
    if selected:
        steel = (.74, .78, .76)
    if tno:
        steel = (.08, .27, .32) if r < 17 else (.26, .86, .89)
    color = tuple(shade*c for c in steel)
    for left, top, right, bottom in CHART:
        if left <= x < right and top <= y < bottom:
            # Warm brass fronts with a narrow lit bevel and dark undersides.
            a, b = min(x-left, y-top), min(right-x, bottom-y)
            level = 217 - 4.1*(y-12) + grain + (39 if a < .8 else -55 if b < .9 else 0)
            tint = (1, .87, .63) if not selected else (.68, .97, .65)
            if tno:
                tint = (.65, 1.22, 1.16) if not selected else (.94, 1.3, .85)
                level += 36
            return tuple(min(255, level*c) for c in tint)
        if left-.6 <= x < right+1 and top-.6 <= y < bottom+1.3:
            color = tuple(c*.26 for c in color)
    return color


def _header(size):
    return pack("<4s31I", b"DDS ", 124, 0x100f, size, size, size*4, 0, 0,
                *([0]*11), 32, 0x41, 0, 32, 0xff0000, 0xff00, 0xff, 0xff000000,
                0x1000, 0, 0, 0, 0)


@cache
def socket(*, service=False):
    """Light both edges of the integrated recess. Keep the standalone 0.8.9 trim."""
    pixels = bytearray()
    for y in range(48):
        for x in range(48):
            u, v = x - 23.5, y - 23.5
            r = hypot(u, v)
            if service:
                glow = exp(-((r-19.45)/.67)**2)
                value = round(6 + glow*(52 + 66*(v/19)**4))
            else:
                glow = exp(-((r-19.1)/.78)**2)
                value = round(6 + glow*(26 + 96*max(v/20, 0)**4))
            alpha = min(1, max(0, (24-hypot(u, v-1))/4))
            # A cool shadow shows through between the metal and its seat.
            bgr = (16, 16, 1) if service and r < 18.6 else (value+1, value, value)
            pixels.extend((*bgr, round(255*alpha)))
    return _header(48) + pixels


@cache
def texture(selected=False, tno=False):
    """The standalone 0.8.9 topbar is also a byte-verified archive input."""
    pixels = bytearray()
    offsets = (.125, .375, .625, .875)
    for y in range(SIZE):
        for x in range(SIZE):
            samples = [_sample(x+i, y+j, selected, tno) for i in offsets for j in offsets]
            visible = [rgb for rgb in samples if rgb]
            rgb = [round(sum(channel)/len(visible)) for channel in zip(*visible)] or [0]*3
            pixels.extend((*reversed(rgb), round(255*len(visible)/len(samples))))
    return _header(SIZE) + pixels
