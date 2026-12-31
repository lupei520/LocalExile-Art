"""ART-VFX-017 | A sequence of local meteor strikes, each with its own warning."""
from math import tau
from .brushes import ASH, ZERO, polar, size, life
from .elements import FX
from .actions import target, meteor, boulders


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'RAIN', ASH, span=13.16, tilt=41, focus=.96)
    rng = fx.rng
    # Keep a moving gap down the middle, with a larger, late strike closing it.
    sites = [(-3.52, .42, .89), (1.26, 2.19, .73), (-1.48, -1.64, .92),
             (2.54, -.51, 1.14), (-.96, 1.01, .85), (3.60, 1.73, .83),
             (-3.48, -1.88, .72), (1.21, -2.14, .88), (-2.59, 2.02, .76),
             (3.75, -1.68, .68), (.12, -.03, 1.37)]
    for j, (x, y, r) in enumerate(sites):
        fx.layer(f'{j+1:02} • Landing {j+1:02}')
        root = fx.group('Impact location', (x, y, .02))
        hit = 26+j*5
        start = hit-25
        target(fx, root, r, start, hit, 1)
        z = 2.96-.70*max(y, 0)+.26*r
        meteor(fx, root, .38*r, (-1.18, .14, z), hit-12, hit, tail_length=2.24)
        fx.blast((0, 0, .07), hit, 1.4*r, 19, 1, root, chips=20)
        boulders(fx, root, hit, hit+24, r*1.47, 11)
        for j2 in range(8):
            fx.crack(root, tau*j2/8, r*rng.uniform(.59, 1.2), hit, 95+rng.randrange(18), j2%2+1, .016)
        scar = fx.disk('Melt', 1.29*r, 2, 3.72, root, turbulence=3.22, ridge=.46, width=.54)
        life(scar, hit, hit+4, 88, 109)
        fx.fade(scar, [(hit+2, 1.), (hit+16, .34), (93, .23), (109, 0.)])
        for i in range(3):
            a = i*2.4
            w = rng.uniform(.33, .81)*r
            ob = fx.band('Hot vapour', lambda u: polar(a+2.61*u, w*(.62+u), .01+u*1.45),
                         fx.up, .54*r, 1 if i%2 else 2, 1.64, root, turbulence=4.4, count=30)
            fx.fade(ob, [(hit-1, 0.), (hit+3, 1), (hit+10, .32), (hit+20, 0.)])
            size(ob, [(hit, .23), (hit+7, 1.), (hit+20, (1.1, 1.1, 1.24))])
