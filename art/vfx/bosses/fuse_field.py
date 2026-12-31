"""ART-VFX-023 | Ballistic seeds drift independently until crossed by the trigger wave."""
from math import cos, sin, tau, pi
from mathutils import Vector
from common import keys
from .brushes import ASH, ZERO, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'FUSE', ASH, span=13.08, tilt=43, focus=.71)
    rng = fx.rng
    origin = Vector((-4.13, 0, 1.08))
    root = fx.group('Seed origin', origin)
    fx.nucleus(root, .41, 2, 1, dark=True)
    for i in range(4):
        petal = fx.arc('Origin', .62+.08*i, .028, i%3, 4.6, root, rot=(.32*i, 1.27, .18*i),
                       span=3.71, a=i*1.58, lift=.22)
        spin(petal, 1, 54, .76+i*.37, 0)
    size(root, [(1, 0), (8, 1.), (37, .81), (48, 1.14), (54, .06), (58, 0)])
    fx.layer('02 • Detonation wave')
    wave = fx.group('Wavefront')
    move(wave, [(53, (-4.51, 0, .1)), (91, (4.61, 0, .1))])
    size(wave, [(53, 0), (59, 1.), (85, 1.), (94, 0)])
    for i in range(4):
        path = lambda u: (.44*sin(pi*u)-i*.17, 6.43*(u-.5), .12*sin(18*u+i)+.13*i)
        fx.band('Detonator', path, (.41, 0, .67), .91, 2, 2.06, wave, turbulence=3.27)
        fx.line('Flame', [(*path(k/80), sin(pi*k/80)**.5) for k in range(81)], .027, i%2, 4., wave)
    for i in range(5):
        fx.layer(f'0{i+3} • Cluster {i+1}')
        for j in range(3):
            x = -2.89+1.58*i+rng.uniform(-.21, .21)
            y = (j-1)*1.89+rng.uniform(-.32, .32)
            pos = Vector((x, y, .32))
            f = 5+3*i+2*j
            land = f+11+2*i
            hit = 53+round((x+4.51)/.24)
            offset = polar(i*2+j, .42)
            pod = fx.group('Volatile')
            fx.nucleus(pod, .197, 2, 1, dark=True)
            arc = fx.arc('Unstable', .31, .015, 1, 3.85, pod, rot=(.68, .39, .22), span=5.2, wave=.055)
            spin(arc, f, hit, 1.73, 1)
            travel = [(f+(land-f)*u, origin.lerp(pos+offset, u)+Vector((0, 0, 5.93*u*(1-u))))
                      for u in (k/10 for k in range(11))]
            move(pod, travel+[(land+6, pos+offset*.92+Vector((0, 0, .18))),
                              (hit-6, pos-offset*.29), (hit, pos)])
            size(pod, [(f, 0), (f+3, .81), (land, 1.15), (land+4, .84), (hit-7, 1.),
                       (hit-2, 1.44), (hit+1, 0)])
            ground = fx.group('Volatile base', (x, y, .023))
            ring = fx.arc('Ground fuse', .58, .016, 2, 4.12, ground, wave=.051)
            life(ring, land-3, land+2, hit, hit+4)
            spot = fx.disk('Fuel', 1.19, 2, 1.81, ground, turbulence=2.84)
            life(spot, land-2, land+6, hit+3, hit+16)
            fx.blast(ZERO, hit, 1.26, 19, 1, ground, chips=18)
            for k in range(4):
                fx.crack(ground, k*tau/4+i, .87, hit, hit+21, 2)
                a = k*tau/4+.46*i
                h = rng.uniform(.64, 1.92)
                cone = fx.band('Deflagration', lambda u: polar(a, .16+.39*u, h*u), (1, 0, 0),
                               lambda u: .57*(1-u)**.46, 1 if k%2 else 2, 3.26, ground,
                               turbulence=3.27, count=36)
                size(cone, [(hit, 0), (hit+4, 1.), (hit+12, (1.12, 1.12, .83))])
                fx.fade(cone, [(hit, 0.), (hit+4, .96), (hit+12, 0.)])
