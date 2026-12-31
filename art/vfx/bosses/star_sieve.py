"""ART-VFX-008 | A hemisphere intercepts inward volleys. Grazing shots continue past it."""
from math import cos, sin, tau, pi, sqrt
from common import keys
from .brushes import NIGHT, DAY, polar, size, spin, move, life
from .elements import FX
from .actions import comet


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'SIEVE', NIGHT, span=13.55, tilt=49, focus=.49)
    rng = fx.rng
    shield = fx.group('Sanctuary')
    radius = 1.46
    size(shield, [(1, 0), (8, (1.12, 1.12, .32)), (16, 1), (104, 1), (112, (1, 1, .36)), (120, 0)])
    # A true half sphere, additive at grazing angles and nearly clear at the pole.
    verts, faces, mask = [], [], []
    for i in range(25):
        a = i*pi/48
        for j in range(96):
            pt = polar(tau*j/96, radius*cos(a), radius*sin(a))
            verts.append(pt)
            mask.append(.013+1.06*(1-abs(pt.normalized().dot(fx.view)))**3)
            if i:
                k = (i-1)*96
                l, r = k+j, k+(j+1)%96
                faces.append((l, r, r+96, l+96))
    fx.mesh('Haven', verts, faces, fx.gas(DAY[1], 1.86), parent=shield, mask=mask)
    fx.disk('Floor shield', radius*1.22, DAY[1], 1.43, shield, ridge=.81, width=.19)
    fx.arc('Limit', radius, .023, DAY[0], 5., shield)
    for j in range(8):
        a = tau*j/8
        pts = [(*polar(a+.46*u, radius*cos(pi*u*.5), radius*sin(pi*u*.5)), (.09+.72*sin(pi*u)))
               for u in (k/48 for k in range(49))]
        fx.line('Meridian', pts, .015, DAY[1], 2.61, shield)
    for j in range(3):
        arc = fx.arc('Refraction', 1.29, .012, DAY[0], 4., shield, a=tau*j/3, span=1.68)
        spin(arc, 1, 119, .7)
    fx.layer('02 • Off-axis streams')
    for i in range(82):
        # Parallel chords miss the shield. The visible safe zone has a real gap.
        angle = rng.choice([-.63, .10, .71, 2.43, 3.08, 3.7])+rng.uniform(-.21, .21)
        lateral = rng.choice([-1, 1])*rng.uniform(1.85, 3.29)
        side = polar(angle+pi/2, lateral, rng.uniform(.22, .79))
        v = polar(angle, 1.)
        half = sqrt(4.17**2-lateral**2)
        f = 14+(i*23)%68
        d = rng.randint(21, 29)
        ob = fx.group('Graze', rot=(0, 0, angle))
        r = rng.uniform(.065, .128)
        comet(fx, ob, r, 1 if i%2 else 3, 2, thin=True, length=8.)
        move(ob, [(f, side-v*half), (f+d, side+v*half)])
        life(ob, f, f+5, f+d-4, f+d)
    fx.layer('03 • Intercept and scatter')
    for i in range(34):
        a = i*2.40+rng.uniform(-.17, .17)
        h = rng.uniform(.28, 1.15)
        dest = polar(a, sqrt(radius**2-h**2), h)
        start = polar(a, 3.61+1.57*cos(a)**2, h)
        f = 15+2*i
        hit = f+rng.randint(15, 20)
        ob = fx.group('Intercept', rot=(0, 0, a+pi))
        comet(fx, ob, rng.uniform(.104, .153), 1 if i%3 else 3, 2, thin=True, length=6.)
        move(ob, [(f, start), (hit, dest)])
        life(ob, f, f+5, hit-1, hit+1)
        site = fx.group('Shield contact', dest)
        spark = fx.flare(site, .53, DAY[0], 6., roll=a)
        life(spark, hit-1, hit, hit+1, hit+7)
        pulse = fx.arc('Deflection', .4, .018, DAY[1], 4., site, rot=dest.to_track_quat('Z', 'Y').to_euler())
        size(pulse, [(hit, 0), (hit+3, 1.), (hit+8, 1.26)])
        keys(pulse.data, 'bevel_depth', [(hit, .017), (hit+8, 0.)])
        fx.scatter(site, hit, 10, .48, 5, 1)
