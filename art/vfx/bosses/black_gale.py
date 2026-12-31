"""ART-VFX-015 | A storm eye travels with its lethal ground footprint."""
from math import cos, sin, pi, tau
from common import keys
from .brushes import ASH, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'GALE', ASH, span=14.26, tilt=45, focus=.82)
    rng = fx.rng
    wind = fx.group('Drift path')
    move(wind, [(1, (-2.05, .23, 0)), (37, (-1.74, .26, 0)), (57, (-.94, .09, 0)),
                (76, (.36, -.31, 0)), (101, (1.89, -.16, 0)), (124, (2.07, .05, 0))])
    size(wind, [(1, 0), (11, .28), (23, .81), (39, 1), (81, 1.04), (101, 1.),
                (113, (.47, .47, 1.14)), (120, (.12, .12, .65)), (124, 0)])
    # The eye stays dark against the hot base, even at maximum emission.
    eye = fx.ball('Umbra', 1.50, fx.stone(2, .41, 3.91, .4), wind, (0, 0, .63))
    eye.scale = (1.12, 1.12, .63)
    spin(eye, 1, 124, 1.3)
    pupil = fx.nucleus(wind, .68, 2, 2, (0, 0, 1.83), dark=True)
    pupil.scale = (1.12, 1.12, .81)
    for i in range(5):
        strand = fx.arc('Inner lightning', .82+i*.17, .025 if i%2 else .014,
                        1 if i%2 else 2, 4.51, wind, (0, 0, 1.92-i*.08),
                        a=i*1.9, span=4.52, wave=.114, lift=.23)
        spin(strand, 1, 124, 1.39+.39*i)
    fx.disk('Hazard', 3.78, 2, 3.4, wind, ridge=.74, width=.26, exponent=1.54,
            turbulence=1.74, steps=34, count=128)
    fx.disk('Inner ember', 3.56, 1, 1.84, wind, ridge=.56, width=.44, turbulence=2.36, steps=34)
    fx.layer('02 • Vortex  |  dust and occluding clouds')
    for j in range(16):
        a = j*tau/16
        r = rng.uniform(2.65, 3.69)
        sweep = rng.uniform(1.74, 3.23)
        h = rng.uniform(.96, 2.36)
        arm = fx.group('Fold', parent=wind)
        spin(arm, 1, 124, .66+.24*(j%4))
        def path(u):
            return polar(a+sweep*u, r*(1-.66*u**1.32), .04+h*u+.13*sin(14*u+a))
        axis = lambda u: polar(a+sweep*u, .77, .56+.33*sin(6*u))
        fx.band('Cinder stratum', path, axis, lambda u: .86+.29*sin(8*u),
                2 if j%4 else 1, 1.54 if j%4 else .68, arm, turbulence=2.81, count=86)
        fx.band('Veil', path, (0, 0, 1), .79, 4, 1.64, arm, turbulence=4.16, count=80)
        if j%2 == 0:
            pts = [(*path(k/90), sin(pi*k/90)**.55) for k in range(91)]
            fx.line('Swirl', pts, .014, 2, 2.71, arm)
        for k in range(4):
            u = .17+.19*k
            ob = fx.ball('Cloud bank', rng.uniform(.24, .48), fx.stone(2, .38, 3.77, .31),
                         arm, path(u), rough=.19, segments=14)
            ob.scale = (.71, 1.57, 1.05)
            ob.rotation_euler.z = a+sweep*u+.38
            spin(ob, 1, 124, -1.27, 1)
    fx.layer('03 • Branching discharges')
    for j in range(38):
        a = tau*j/38
        f = 14+(17*j)%87
        bolt = fx.group('Fork', parent=wind)
        pts = []
        for k in range(18):
            u = k/17
            p = polar(a+.43*u+rng.uniform(-.074, .074), .37+2.93*u,
                      2.46*(1-u)**1.35+.14+rng.uniform(-.10, .10))
            pts.append((*p, (.91-u*.7)*rng.uniform(.62, 1.42)))
        trunk = fx.line('Arc', pts, .032, 1 if j%4 else 0, 7., bolt)
        fork = [pts[10]] + [(*polar(a+.27+.41*u, 2.18+u*.58, .67*(1-u)+.07*sin(23*u)), 1-u)
                            for u in (k/9 for k in range(1, 10))]
        fx.line('Fork', fork, .016, 2, 8., bolt)
        keys(trunk.data, 'bevel_factor_end', [(f, .04), (f+2, 1.)])
        keys(trunk.data, 'bevel_factor_start', [(f+4, 0.), (f+8, 1.)])
        life(bolt, f, f+1, f+6, f+8)
    fx.layer('04 • Lofted stone')
    mat = fx.stone(2, .81, 2.31, .19, True)
    for i in range(110):
        a = i*2.4
        f, r = rng.randrange(7, 87), rng.uniform(2.5, 3.91)
        ob = fx.ball('Scoria', rng.uniform(.021, .105), mat if i%3 else fx.solid(1, 3.4),
                     wind, rough=.36, segments=6)
        move(ob, [(f+30*u, polar(a+u*2.44, r*(1-.64*u*u), .14+2.38*u)) for u in (j/12 for j in range(13))])
        spin(ob, f, f+30, 1.12, 1)
        life(ob, f, f+5, f+22, f+30)
