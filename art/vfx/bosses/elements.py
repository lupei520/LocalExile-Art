"""Reusable 3D actions. All random streams belong to the current work."""
from math import cos, sin, tau, pi, sqrt
from mathutils import Vector
from common import keys
from .brushes import Studio, ZERO, polar, size, spin, move, life


class FX(Studio):
    def flare(self, parent, reach, index=0, power=4, at=ZERO, roll=0):
        g = self.group('Diffraction', at, parent, self.face)
        for angle, length, width in [(roll, reach, .018), (roll+pi/2, reach*.51, .011)]:
            for sign in (-1, 1):
                self.line('Glint', [(*polar(angle, sign*length*u), (1-u)**3) for u in (0, .13, .4, .7, 1)],
                          width*reach, index, power, g)
        self.disk('Hot spot', reach*.49, index, power, g, exponent=4)
        return g

    def blast(self, at, f, radius, duration, index=1, parent=None, chips=28, ground=True):
        """Outward shock front, short hot centre, then ballistic ejecta."""
        g = self.group('Impact', at, parent)
        end = f+duration
        flash = self.flare(g, radius*.96, 0, 8, (0, 0, .085), self.rng.uniform(-.3, .3))
        size(flash, [(f-1, 0), (f, .82), (f+1, 1), (f+4, .46), (f+9, 0)])
        rot = ZERO if ground else self.face
        pulse = self.disk('Shock light', radius*1.38, index, 3.8, g, (0, 0, .018), rot, 1.65)
        size(pulse, [(f-1, 0), (f+3, 1), (f+duration//2, .46), (end, 0)])
        for j in range(2):
            ring = self.group('Shock front', (0, 0, .05+j*.016), g, rot)
            r = radius*(1-.21*j)
            self.disk('Shock vapour', r*1.12, index, 1.7, ring, turbulence=2.3,
                      ridge=.78, width=.22, exponent=1.65)
            for k in range(5):
                arc = self.arc('Wave crest', r*.9, .013*(1+j*.4), index if k%2 else 0, 3.2,
                               ring, a=k*tau/5+j, span=self.rng.uniform(.67, 1.24), wave=r*.013, count=25)
                keys(arc.data, 'bevel_depth', [(f+j, .018), (f+5+j, .011), (end-2, 0)])
            keys(ring, 'scale', [(f+j, ZERO), (f+5+j, (.66, .66, 1)),
                                  (end-4, (1., 1., 1.)), (end, (1.04, 1.04, 1.))])
            for ob in ring.children:
                if ob.type == 'MESH':
                    self.fade(ob, [(f+j, 1), (f+5+j, .73), (end, 0)])
            size(ring, [(end+1, 0)])
        self.scatter(g, f, duration, radius, chips, index)
        return g

    def scatter(self, parent, f, duration, radius, count, index=1):
        rng = self.rng
        for j in range(count):
            t = rng.uniform(0, tau)
            r = rng.uniform(.34, 1.13)*radius
            h = rng.uniform(.035, .55)*radius
            start = f+rng.randint(0, 3)
            end = min(f+duration, start+max(6, int(duration*rng.uniform(.37, 1.))))
            v = polar(t, r, 3*h).normalized()
            length = rng.uniform(.024, .115)*radius
            pts = [(*(-length*v), .005), (0, 0, 0, 1), (*(length*.28*v), .05)]
            ob = self.line('Ejecta', pts, rng.uniform(.005, .021), 0 if j%4 == 0 else index, 4, parent)
            size(ob, [(start, 0), (start+2, 1), (end-3, .53), (end, 0)])
            move(ob, [(start+(end-start)*u, polar(t, r*(1-(1-u)**1.45), .025+4*h*u*(1-u)))
                      for u in (0, .16, .33, .5, .66, .83, 1)])
            keys(ob, 'rotation_euler', [(start, ZERO), (end, (sin(t)*1.7, -cos(t)*1.7, 0))])

    def gather(self, parent, start, end, radius, count=28, index=1):
        rng = self.rng
        for i in range(count):
            a = tau*(i/count+rng.uniform(-.023, .023))
            r = rng.uniform(.55, 1)*radius
            z = rng.uniform(-.43, .83)*radius
            begin = start+rng.randrange(max(1, (end-start)//3))
            finish = end-rng.randrange(max(1, (end-start)//4))
            arc = rng.uniform(.35, 1.86)
            def pos(u):
                return polar(a+u*arc, r*(1-u), z*(1-u)+.13*sin(u*pi))
            obj = self.line('Infall', [(*(pos(u)-pos(.58)), w) for u, w in ((.46, 0), (.58, 1), (.61, 0))],
                            rng.uniform(.006, .018), index if i%3 else 0, 4.5, parent)
            move(obj, [(begin+(finish-begin)*u, pos(u)) for u in (0, .2, .4, .6, .8, 1)])
            life(obj, begin, begin+2, finish-2, finish)

    def nucleus(self, parent, radius, index=1, halo=2, at=ZERO, dark=False):
        core = self.group('Nucleus', at, parent)
        if dark:
            mat = self.stone(index, 2.8, 3, .68)
        else:
            mat = self.stone(index, 6., 3.8, 1.4)
            self.disk('Inner fire', radius*1.55, 0, 6, core, self.view*radius*1.035, self.face)
        ball = self.ball('Corona', radius, mat, core)
        spin(ball, 1, self.end, 1.2, 1)
        self.disk('Corona mist', radius*3.4, halo, 2.2, core, rot=self.face, turbulence=3.2)
        self.arc('Limb', radius*1.015, .015, index, 6.5, core, rot=self.face)
        return core

    def stream(self, parent, length, width, index=1, fringe=2, strands=6, core=True):
        """Braided plasma sleeve, local X from zero to length. Twist moves about X."""
        if core:
            self.line('Axis', [(length*u, 0, 0, w) for u, w in ((0, .2), (.06, 1.1), (.91, .85), (1, .3))],
                      width*.18, 0, 9., parent)
        for i, (tone, radius, power) in enumerate([(index, 1.5, 5.8), (fringe, 3.5, 1.45)]):
            self.band('Sheath', lambda u: (length*u, 0, .027*sin(16*u)), self.up,
                      lambda u: width*radius*(1+.19*sin(20*u)), tone, power, parent,
                      turbulence=2.9 if i else 1.9, taper=.56)
        rng = self.rng
        for i in range(strands):
            phase, turns = tau*i/strands, rng.uniform(.9, 2.42)
            radius = width*rng.uniform(.47, 1.40)
            def path(u):
                a = phase+turns*tau*u
                r = radius*sin(pi*u)**.55*(1+.27*sin(27*u+phase))
                return (length*u, r*cos(a), r*sin(a))
            if i%2:
                ob = self.band('Plasma fold', path, lambda u: (0, cos(phase+tau*turns*u), sin(phase+tau*turns*u)),
                               width*.79, index if i%3 else fringe, 2.6, parent, turbulence=2.4)
            else:
                pts = [(*path(j/112), sin(pi*j/112)**.63*(.6+.32*sin(39*j/112+phase))) for j in range(113)]
                ob = self.line('Thread', pts, width*(.036 if i%4 else .070), index if i%3 else 0, 4., parent)
            spin(ob, 1, self.end, -turns*self.end/42, 0)

    def crack(self, parent, angle, radius, f, end, index, width=.018):
        rng = self.rng
        pts = []
        for i in range(14):
            u = i/13
            p = polar(angle+rng.uniform(-.09, .09), (.16+.84*u)*radius, .024)
            pts.append((*p, (1-u)**.6))
        ob = self.line('Fissure', pts, width, index, 3.6, parent)
        keys(ob.data, 'bevel_factor_end', [(f, 0.), (f+5, 1.)])
        keys(ob.data, 'bevel_depth', [(f-1, 0), (f+2, width), (end-6, width*.35), (end, 0)])
        return ob
