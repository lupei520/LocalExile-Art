"""ART-VFX-010 | A vertical aperture. Incoming details recede along its normal."""
from math import cos, sin, pi, tau, radians
from .brushes import NIGHT, DAY, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'RIFT', NIGHT, span=10.15, tilt=24, focus=1.86)
    rng = fx.rng
    portal = fx.group('Opening', (-.41, .36, 1.89), rot=(radians(83), 0, .39))
    size(portal, [(1, 0), (11, (.035, .79, .04)), (21, (.55, 1.21, .58)), (33, (.91, 1.05, 1)),
                  (54, (.85, 1.04, 1)), (80, (.92, 1.07, 1)), (90, (.42, 1.11, .52)),
                  (95, (.025, .79, .07)), (97, 0)])
    disc = fx.ball('Beyond', 1.54, fx.stone(2, .81, 2.84, .31), portal, segments=64)
    disc.scale = (1, 1, .095)
    spin(disc, 1, 108, 1.23)
    # Crescent arcs, sparse stars and a disk of negative space inside the gate.
    for i in range(9):
        r = 1.46+.052*i
        band = fx.group('Orbit', parent=portal)
        a = tau*i/9
        tone = [1, 2, 3, 1, DAY[1]][i%5]
        fx.band('Nebula', lambda u: polar(a+u*5.13, r+.07*sin(12*u+a), .16+.04*cos(14*u+a)),
                lambda u: polar(a+u*5.13, 1), .44 if i < 4 else .29, tone, 1.4, band, turbulence=3.26)
        fx.arc('Inner lip', r, .028 if i%4 == 1 else .011, tone, 4.9, band, (0, 0, .17),
               a=a, span=4.32, wave=.038, lift=.15)
        spin(band, 1, 108, (-1)**i*(1+i*.092))
    for i in range(6):
        a = i*tau/6
        curl = fx.band('Spiral', lambda u: polar(a+u*3.80, 1.57*(1-u**1.44), .23),
                       lambda u: polar(a+u*3.80, 1), .36, 3 if i%2 else 1, .73, portal,
                       turbulence=3.18, taper=.84)
        spin(curl, 1, 97, 1.43)
    for i in range(95):
        u = rng.random()
        a, r = i*2.4, .22+u*1.93
        star = fx.ball('Star', rng.uniform(.006, .023), fx.solid(i%4, 5.), portal, polar(a, r, .25), segments=6)
        t = rng.uniform(.42, 1.76)
        move(star, [(1+12*j, polar(a+t*j/5, r, .28)) for j in range(9)])
    fx.layer('02 • Traverse')
    for i in range(3):
        f = 27+i*18
        release = fx.group('Escape', (-.41, .36, 1.89))
        for j in range(9):
            h = .36*cos(j*2.4)
            a = -.64 + .29*i
            r = rng.uniform(2.49, 4.27)
            pts = []
            for k in range(53):
                u = k/52
                p = polar(a+.14*sin(4*u+j), u*r, h+(i-1)*u+.21*sin(6*u+j))
                pts.append((*p, sin(pi*u)**.48))
            ob = fx.line('Transit streak', pts, .019 if j%4 else .041, DAY[1] if j%3 else 0, 3.7, release)
            from common import keys
            keys(ob.data, 'bevel_factor_end', [(f, 0.), (f+13, 1.)])
            keys(ob.data, 'bevel_factor_start', [(f+5, 0.), (f+19, 1.)])
            life(ob, f, f+2, f+16, f+20)
        flash = fx.flare(release, 1.26, DAY[0], 4., roll=.16)
        life(flash, f-2, f+2, f+4, f+13)
    fx.layer('03 • Ground light and closing snap')
    for i in range(2):
        ground = fx.disk('Pool', (3.13, 1.47), 1+i, 1.68, at=(-.41, .36, .04), rot=(0, 0, .39), turbulence=2.+i)
        life(ground, 1, 25, 81, 99)
    fx.blast((-.41, .36, 1.89), 95, 1.64, 13, 1, chips=45, ground=False)
