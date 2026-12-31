"""ART-VFX-006 | Three discrete launches on one ballistic lane."""
from math import sin, cos, pi, tau
from .brushes import DAY, NIGHT, polar, size, spin, move, life
from .elements import FX
from .actions import comet


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'SUN', DAY, span=11.7, tilt=35, focus=.97)
    rng = fx.rng
    path = fx.group('Volley axis', (-3.75, -1.14, 1.05), rot=(0, 0, .31))
    fx.gather(path, 1, 14, 1.73, 46, 3)
    gate = fx.group('Firing aperture', parent=path, rot=(.25, 1.12, 0))
    life(gate, 1, 13, 39, 56)
    for j in range(6):
        ring = fx.arc('Aperture', .87-j*.06, .021, [3, 0, NIGHT[2]][j%3], 4.2, gate,
                      a=j, span=2.92, wave=.05, lift=.27)
        spin(ring, 1, 55, 1.33*(-1)**j)
    fx.disk('Plasma', 1.7, NIGHT[1], 2.3, gate, turbulence=2.6)
    for i in range(3):
        fx.layer(f'0{i+2} • Projectile {i+1}')
        f = 13+i*12
        hit = f+36
        body = fx.group('Projectile', parent=path)
        tail = comet(fx, body, .43, 1, 2, length=5.4)
        size(tail, [(f, (0, .1, .1)), (f+8, (.22, .64, .64)), (f+26, (.81, 1, 1)), (hit, (1.22, 1, 1))])
        size(body, [(f-8, 0), (f-2, 1.23), (f+3, .83), (hit-2, 1.), (hit, .9), (hit+2, 0)])
        move(body, [(f+36*u, (7.72*(.44*u+.56*u*u), 0., .08*sin(u*pi))) for u in (j/12 for j in range(13))])
        burst = fx.flare(path, 1.16, 0, 5., roll=.31)
        life(burst, f-3, f, f+1, f+7)
        fx.disk('Cast light', (1.30, .72), 1, .92, body, (0, 0, -1.04))
        for j in range(32):
            u = rng.uniform(.15, .97)
            at = (7.72*(.44*u+.56*u*u), rng.uniform(-.25, .25), rng.uniform(-.24, .24))
            t = f+round(36*u)
            ob = fx.line('Shed star', [(-.06, 0, 0, 0), (0, 0, 0, 1), (.08, 0, 0, 0)],
                         rng.uniform(.006, .018), j%2, 4.3, path)
            move(ob, [(t, at), (t+10, (at[0]+.47, at[1]*2, at[2]*3))])
            life(ob, t, t+2, t+4, t+10)
        fx.blast((7.72, 0., 0.), hit, 1.25+.18*i, 21, 1, path, chips=35, ground=False)
