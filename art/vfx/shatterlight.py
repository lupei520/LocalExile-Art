"""ART-VFX-001: an original refracted cut followed by drifting shards."""

from math import cos, pi, sin, tau
from random import Random

from common import camera, curve, glow, keys


def path(p, offset=0):
    return -1.99 + 3.92*p, 0, -1.04 + 2.10*p + .91*sin(pi*p)**.85 + offset*sin(pi*p)


def ribbon(name, lo, hi, offset, radius, mat, depth=0, skew=0):
    points = []
    for i in range(49):
        u = i/48
        p = lo+(hi-lo)*u
        x, y, z = path(p, offset)
        w = .012 + 1.16*(sin(pi*u)**.88)*(.28 + .72*u)
        points.append((x+skew*sin(pi*u), y+depth, z, w))
    return curve('ARC-'+name, points, radius, mat)


def fade(mat, energy, pairs):
    strength = mat.node_tree.nodes['Emission'].inputs['Strength']
    keys(strength, 'default_value', [(f, e*energy) for f, e in pairs])


def draw(obj, born, full, peel, gone):
    keys(obj.data, 'bevel_factor_end', [(1,0),(born,0),(full,1)])
    keys(obj.data, 'bevel_factor_start', [(1,0),(peel,0),(gone,1)])


def build(scene, seed, energy):
    rng = Random(seed)
    camera(scene, (0, -8, .24), (0,0,.18), 6.25)
    ice = glow('ARC-Glacial edge', (.35,.88,1), 0)
    pearl = glow('ARC-White cutting trace', (.66,.94,1), 0)
    aqua = glow('ARC-Deep teal diffraction', (.025,.59,1), 0)
    gold = glow('ARC-Amber shards', (1,.36,.067), 0)
    pale = glow('ARC-Pale glints', (1,.72,.29), 0)
    for mat, pairs in [
        (ice, [(1,0),(7,.7),(14,9.6),(19,4.8),(25,1.2),(38,0)]),
        (pearl, [(1,0),(8,.7),(12,13),(17,8.5),(22,3),(29,0)]),
        (aqua, [(1,0),(8,.8),(16,6.8),(20,4.1),(28,1.3),(38,0)]),
        (gold, [(1,0),(14,1.2),(22,6),(28,3.8),(39,1.2),(48,0)]),
        (pale, [(1,0),(6,.7),(10,2.5),(15,6.2),(25,7.7),(39,1.5),(48,0)]),
    ]:
        fade(mat, energy, pairs)

    # The pale edge runs ahead of the three displaced refractions. Bands grow
    # from their lower-left endpoints, then erode in the same direction.
    draw(ribbon('Blade body', .015, 1, -.02, .105, ice, depth=.012), 8, 18, 18, 29)
    draw(ribbon('White edge', .01, 1, .066, .038, pearl, depth=-.055), 8, 16, 17, 27)
    draw(ribbon('Azure lower refraction', .04, .94, -.36, .056, aqua, depth=.03), 9, 20, 19, 32)
    draw(ribbon('High refraction', .24, .98, .263, .038, ice, depth=.01, skew=.055), 11, 20, 19, 33)
    draw(ribbon('Torn echo', .10, .44, -.54, .029, aqua, depth=.09), 15, 23, 24, 35)
    draw(ribbon('Cyan hairline', .31, .79, .43, .011, aqua), 12, 19, 19, 31)
    draw(ribbon('Amber refraction', .55, .94, -.22, .017, pale, depth=-.06), 14, 20, 21, 30)

    # A finite bright leader moves along the cut independently of the outline.
    head = curve('ARC-Traveling blade head', [(-.24,-.12,-.02,.10), (.01,-.12,0,1), (.12,-.12,.008,.03)], .071, pearl)
    keys(head, 'location', [(f, path(min(1, (f-8)/9), .067)) for f in range(8,18)])
    keys(head, 'rotation_euler', [(8,(0,-.82,0)),(17,(0,.24,0))])
    keys(head, 'scale', [(1,(.001,)*3),(7,(.001,)*3),(9,(1,)*3),(15,(1,)*3),(18,(.001,)*3),(48,(.001,)*3)])

    for i in range(8):
        angle = tau*i/8 + rng.uniform(-.13,.13)
        sx, _, sz = path(.035)
        mote = curve(f'ARC-Gathering flake {i+1:02d}', [(-.051,-.08,0,.05),(0,-.08,0,1),(.025,-.08,0,.2)], .02, pale)
        reach = rng.uniform(.27,.50)
        keys(mote, 'location', [(2,(sx+cos(angle)*reach,-.01,sz+sin(angle)*reach)), (9,(sx,-.01,sz)), (12,(sx+.48,-.01,sz+.36))])
        keys(mote, 'rotation_euler', [(1,(0,-angle,0)),(9,(0,-angle+.35,0))])
        keys(mote, 'scale', [(1,(.001,)*3),(5,(1,)*3),(9,(.65,)*3),(12,(.001,)*3)])

    # Each fragment is centered on its own origin, so drift and spin do not
    # double the distance from the center as the arc breaks apart.
    for i in range(30):
        p = rng.uniform(.085, .93)
        x, y, z = path(p, rng.uniform(-.20,.24))
        side = -1 if i%3 else 1
        angle = rng.uniform(.37, 1.1)*side
        dx = rng.uniform(.26,.74) * cos(angle)
        dz = rng.uniform(.33,.65) * sin(angle)
        length = rng.uniform(.08,.28)
        shard = curve(f'ARC-Splinter {i+1:02d}', [(-length*.5,-.06,-.014,.03),(0,-.06,0,1),(length*.5,-.06,.023,.01)],
                      rng.uniform(.010,.030), pale if i%6==0 else gold if i%3!=0 else ice)
        born = 17+round(p*8)+rng.randint(-1,2)
        peak, gone = born+rng.randint(2,4), min(48,born+rng.randint(11,19))
        keys(shard, 'scale', [(1,(.001,)*3),(born,(.001,)*3),(peak,(1,)*3),(gone-4,(.24,)*3),(gone,(.001,)*3)])
        keys(shard, 'location', [(born,(x,y,z)),(peak,(x+dx*.30,y,z+dz*.54)), (gone,(x+dx,y+.14,z+dz-.27))])
        keys(shard, 'rotation_euler', [(born,(0,-angle,0)), (gone,(0,-angle+side*.96,.18))])
