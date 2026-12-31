"""ART-VFX-014 | Three offset exits, followed by a meteor and a ring-by-ring collapse."""
from math import sin, cos, pi, tau
from .brushes import ASH, polar, size, spin, move, life
from .elements import FX
from .actions import monolith, meteor, target, boulders


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'CALDERA', ASH, span=13.82, tilt=51, focus=.19)
    rng = fx.rng
    center = fx.group('Landing point')
    fx.gather(center, 1, 14, 1.81, 51, 1)
    fx.blast((0, 0, .06), 9, 1.13, 15, 2, center, 14)
    target(fx, center, .97, 10, 79)
    for j, (r, angle, count) in enumerate([(1.33, -.85, 24), (2.49, 2.53, 44), (3.66, .14, 65)]):
        fx.layer(f'0{j+2} • Wall {j+1} and gate')
        f = 8+j*5
        end = 88+j*4
        root = fx.group('Ring %d' % (j+1), parent=center, rot=(0, 0, angle))
        gap = .58/r
        for i in range(count):
            u = (i+.5)/count
            a = gap+u*(tau-2*gap)
            h = rng.uniform(.39, .68)*(.86+j*.108)
            monolith(fx, root, polar(a, r), a, .17, .189, h, f+round(7*u), end+rng.randint(0, 5))
        for k in (-1, 1):
            edge = fx.arc('Wall foundation', r+.16*k, .017, 2, 5.3, root, a=gap,
                          span=tau-2*gap, wave=.022, count=138)
            life(edge, f-1, f+6, end-5, end)
            post = fx.group('Gatepost', polar(k*gap, r, .02), root)
            fx.line('Beacon', [(0, 0, 0, .26), (0, 0, .54, 1), (0, 0, 1.03, .0)], .038, 0, 6.4, post)
            fx.disk('Fire', .61, 1, 3.1, post, (0, 0, .32), rot=fx.face, turbulence=4.)
            life(post, f+6, f+12, 77, 84)
        base = fx.disk('Subsurface', r+.59, 2, 1.16, center, turbulence=2.56, ridge=r/(r+.59),
                       width=.58/(r+.59), steps=42)
        life(base, f, f+7, 80+j*3, 98+j*3)
        for i in range(3):
            arrow = fx.line('Exit cue', [(-.16, -.23, 0, .12), (0, 0, .03, 1), (-.16, .23, 0, .12)],
                            .038, 0, 5., root)
            move(arrow, [(f+9, (r-.32+i*.23, 0, .06)), (78, (r-.06+i*.23, 0, .06))])
            life(arrow, f+9+i*3, f+15+i*3, 76, 82)
    fx.layer('05 • Re-entry')
    meteor(fx, center, .84, (1.91, .21, 3.75), 64, 79, tail_length=2.12)
    for i in range(3):
        pulse = fx.disk('Danger', 1.21+i*1.1, 2, 2.25, center, turbulence=1.59)
        life(pulse, 44+7*i, 68+3*i, 79, 97)
    fx.layer('06 • Crater')
    fx.blast((0, 0, .06), 79, 3.87, 34, 1, center, 110)
    boulders(fx, center, 79, 116, 4., 75)
    for i in range(42):
        fx.crack(center, i*tau/42, rng.uniform(1.34, 3.73), 79+rng.randrange(4), rng.randint(102, 120), i%2+1, .023)
    for i in range(15):
        a = tau*i/15
        r = rng.uniform(1.46, 3.0)
        h = rng.uniform(.64, 2.)
        plume = fx.band('Plume', lambda u: polar(a+.19*u, r*u, h*(1-(1-u)**2)),
                        polar(a+pi/2, 1), lambda u: .66*(1-u**2), 1 if i%4 else 2, 4., center, turbulence=2.65)
        size(plume, [(79, 0), (85, 1.), (94, (1.12, 1.12, 1.26))])
        fx.fade(plume, [(85, 1.), (91, .3), (101, 0.)])
