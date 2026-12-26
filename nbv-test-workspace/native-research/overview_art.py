"""Original 38px statistics sprites. Write the game's native BGRA8 DDS format."""
from functools import cache
from math import exp, hypot
from struct import pack


SIZE = 38
# Coordinates are half-open in the final pixel grid. Keep the 2px gaps open.
CHART = ((9, 19, 14, 26), (16.5, 14, 21.5, 26), (24, 9, 29, 26),
         (8, 27, 30, 29))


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
def socket():
    """Recess and lower rim, like the sockets built into the services' backing strip."""
    pixels = bytearray()
    for y in range(48):
        for x in range(48):
            u, v = x - 23.5, y - 23.5
            r = hypot(u, v)
            glow = exp(-((r-19.1)/.78)**2)
            value = round(6 + glow*(26 + 96*max(v/20, 0)**4))
            alpha = min(1, max(0, (24-hypot(u, v-1))/4))
            pixels.extend((value+1, value, value, round(255*alpha)))
    return _header(48) + pixels


@cache
def texture(selected=False, tno=False):
    pixels = bytearray()
    offsets = (.125, .375, .625, .875)
    for y in range(SIZE):
        for x in range(SIZE):
            samples = [_sample(x+i, y+j, selected, tno) for i in offsets for j in offsets]
            visible = [rgb for rgb in samples if rgb]
            rgb = [round(sum(channel)/len(visible)) for channel in zip(*visible)] or [0]*3
            pixels.extend((*reversed(rgb), round(255*len(visible)/len(samples))))
    return _header(SIZE) + pixels
