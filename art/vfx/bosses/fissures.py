"""ART-VFX-019 | Travel time of a circular impulse controls each geyser's rupture."""
from math import cos, sin, tau, pi
from common import keys
from .brushes import ASH, ZERO, polar, size, spin, move, life
from .elements import FX
from .actions import boulders


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'VENT', ASH, span=13.64, tilt=35, focus=.77)
    rng = fx.rng
    origin = (-.76, -.41, .014)
    center = fx.group('Wave centre', origin)
    vents = [(1.32, -.42, 2.52), (1.98, 2.69, 2.11), (2.43, 1.16, 2.52),
             (2.94, -1.96, 2.04), (3.49, .37, 2.89), (3.81, 2.96, 2.33),
             (4.27, -.47, 2.41)]
    # The charging front travels out first. The brighter, slower front detonates it.
    for f, speed, colour in [(1, 4.6, 2), (41, 6.4, 1)]:
        for i in range(2):
            ob = fx.group('Seismic front', parent=center)
            end = f+round(4.63*speed)
            size(ob, [(f+i, 0), (end+i, 4.63)])
            ring = fx.arc('Rupture', 1., .008, colour, 4., ob, wave=.014, count=144)
            keys(ring.data, 'bevel_depth', [(f, .018), (end-7, .005), (end+1, 0)])
            wave = fx.disk('Dust ring', 1.16, colour, 2.48, ob, turbulence=6.8,
                           ridge=.839, width=.161, exponent=1.42, steps=32, count=120)
            fx.fade(wave, [(f, .82), (end-7, .54), (end+1, 0.)])
    fx.blast(ZERO, 41, 1.23, 16, 1, center, 27)
    for i, (radius, angle, height) in enumerate(vents):
        fx.layer(f'{i+2:02} • Vent {i+1}')
        root = fx.group('Location', polar(angle, radius), center)
        arm = 1+round(radius*4.6)
        hit = 41+round(radius*6.4)
        lead = fx.crack(center, angle, radius, max(1, arm-6), hit+17, 2, .031)
        keys(lead.data, 'bevel_factor_end', [(arm, 1.)])
        for j in range(7):
            fx.crack(root, j*tau/7, rng.uniform(.55, 1.24), arm+j%3, hit+27, j%2+1, .014)
        vent = fx.disk('Crust', 1.14, 2, 3.61, root, turbulence=3.39, ridge=.46, width=.54)
        life(vent, arm, arm+6, hit+7, hit+29)
        sigil = fx.arc('Vent rim', .53, .019, 1, 4.03, root, wave=.063)
        spin(sigil, arm, hit+4, .39)
        size(sigil, [(arm, 0), (arm+7, 1.), (hit-4, .77), (hit, 1.24), (hit+6, 0)])
        column = fx.group('Vertical eruption', parent=root)
        size(column, [(arm, 0), (arm+7, (.4, .4, .18)), (hit-5, (.43, .43, .42)),
                      (hit-2, (.33, .33, .13)), (hit+3, (1.15, 1.15, 1.)), (hit+8, (.86, .86, .73)),
                      (hit+15, (.43, .43, .39)), (hit+25, 0)])
        for j in range(7):
            a = j*tau/7
            r = rng.uniform(.19, .62)
            path = lambda u: polar(a+1.8*u, r*(.24+u**1.81), height*u)
            fx.band('Fire jet', path, (1., .15, 0), lambda u: .62*(1-u)**.46,
                    2 if j%3 else 1, 2.96, column, turbulence=2.79+j*.36, count=40)
            pts = [(*path(k/40), (1-k/40)**1.26) for k in range(41)]
            fx.line('Lava spine', pts, .037, 1 if j%2 else 0, 5., column)
        spin(column, arm, hit+22, .64)
        fx.blast((0, 0, .08), hit, 1.39, 17, 1, root, 26)
        boulders(fx, root, hit, hit+24, 1.21, 11)
        for j in range(13):
            a = rng.uniform(0, tau)
            r = rng.uniform(.23, .94)
            h = height*rng.uniform(.41, 1.19)
            mote = fx.line('Spatter', [(0, 0, -.14, 0), (0, 0, 0, 1), (.016, 0, .026, .1)],
                           rng.uniform(.008, .025), j%3, 4., root)
            move(mote, [(hit+18*u, polar(a, r*u, 4*h*u*(1-u))) for u in (k/10 for k in range(11))])
            life(mote, hit, hit+3, hit+13, hit+18)
    for j in range(11):
        fx.crack(center, j*tau/11, 1.41, 41, 104-j, 2)
