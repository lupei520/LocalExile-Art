"""ART-VFX-005. Original dark channel with a traveling front and a gold corona.

All geometry, noise, surface discharges and keyframes are generated here.
The screen composition intentionally carries the persistent beam past the frame.
"""
from math import cos, sin, pi, tau, sqrt, asin, atan2

from mathutils import Vector, Quaternion
from common import keys
from .brushes import Shader, size, move, life
from .elements import FX

GOLD = ((1., .94, .43), (1., .73, .055), (1., .40, .024),
        (.06, .21, .60), (.014, .012, .038))
HEAD = 1.46
NECK = 2.08
LENGTH = 17.0
BORE = .83
IGNITION = 21
DECAY = 82
REVISION = '0.4.0'
TRAVEL = ((1, .115), (IGNITION, .115), (22, .29), (23, .56), (24, .83),
          (25, 1.), (83, 1.), (85, .70), (87, .36), (89, .11), (91, .014))


def smooth(t):
    t = min(1., max(0., t))
    return t*t*(3-2*t)


def radius(x):
    """C1 transition from a round head through its shoulder into the channel."""
    join = .70
    shoulder = sqrt(HEAD * HEAD - join * join)
    if x < join:
        return sqrt(max(0., HEAD * HEAD - x * x))
    if x < NECK:
        t = (x - join) / (NECK - join)
        slope = -join / shoulder * (NECK - join)
        return ((2*t**3 - 3*t*t + 1)*shoulder +
                (t**3 - 2*t*t + t)*slope + (-2*t**3 + 3*t*t)*BORE)
    taper = 4.7
    if x > LENGTH-taper:
        return BORE*max(0., cos(.5*pi*(x-LENGTH+taper)/taper))**.84
    return BORE


def surface(x, angle, lift=0.):
    r = radius(x)
    # The two rigid pieces share an exact circular joint and radial normal. The
    # texture field is shared too, so telescoping never reveals a shading seam.
    ripple = (.018*sin(3.4*x + 4*angle) + .013*sin(7.1*x - 7*angle) +
              .008*sin(12*x + 11*angle)) * min(1., r/.5) * smooth(abs(x-NECK)/.52)
    if x >= NECK:
        # Avoid axial corrugation when the leading section is foreshortened.
        ripple = .15*ripple + .033*sin(1.05*x+3*angle)*smooth((x-NECK)/1.8)*(r/BORE)
    return Vector((x, (r + lift + ripple)*cos(angle), (r + lift + ripple)*sin(angle)))


def flow_field(s, field, speed, column):
    coords = s.node('TexCoord', column, 'Shared head and shaft coordinates')
    coords.object = field
    offset = s.node('VectorMath', column+1, 'Advection toward the beam front')
    offset.operation = 'ADD'
    flow = s.feed(offset, coords.outputs['Object'])
    keys(offset.inputs[1], 'default_value', [(1, (0., 0., 0.)), (96, (-speed, 0., 0.))])
    stretch = s.node('VectorMath', column+2, 'Stretch eddies along the beam axis')
    stretch.operation = 'MULTIPLY'
    return s.feed(stretch, flow, (.56, 1., 1.))


def skin(fx, field, charge=False):
    s = Shader('LANCE · '+('Charged dark seed' if charge else 'Dark interior and living gold rim'), GOLD[1])
    flow = flow_field(s, field, 34., -10)
    cloud = s.noise(flow, 2.5, -7, 0, detail=5, warp=.45)
    flecks = s.noise(flow, 7.4, -7, detail=3, warp=.38)
    edge = s.node('LayerWeight', -7, 'View dependent corona')
    grazing = s.calc('POWER', edge.outputs['Facing'], 1.4, -6)
    heat = s.feed(s.node('MapRange', -6, 'Pockets of cooler corona'), cloud, .30, .70, .77, 1.12)
    rim = s.calc('MULTIPLY', grazing, heat, -5)
    grain = s.calc('ADD', s.calc('MULTIPLY', cloud, .176, -6),
                   s.calc('MULTIPLY', flecks, .105, -6), -5)
    factor = s.calc('ADD', rim, grain, -4)
    color = s.ramp(factor, [(0., (.00065, .0008, .0016)),
          (.34, (.001, .0014, .0029)), (.46, (.0038, .0040, .0048)),
          (.56, (.025, .019, .0019)), (.66, (.18, .115, .004)),
          (.77, (.55, .42, .018)), (.91, (1., .88, .12)),
          (1., (1., .95, .35))], -3, 'Black interior, amber penumbra, gold limb')
    nebula = s.ramp(cloud, [(0., (0., 0., 0.)), (.46, (.0002, .0004, .001)),
             (.59, (.0009, .0023, .006)), (.70, (.004, .008, .023)),
             (.86, (.013, .028, .060))], -3, 'Cold axially stretched eddies')
    mixed = s.node('MixRGB', -2, 'Nebula under the corona')
    mixed.blend_type = 'ADD'
    composite = s.feed(mixed, 1., color, nebula)
    gain = fx.energy*3.55
    mat = s.finish(composite, gain, -1)
    strength = next(n.inputs['Strength'] for n in s.tree.nodes if n.type == 'EMISSION')
    profile = ([(1, .25), (13, .67), (19, .94)] if charge else
               [(IGNITION, .75), (23, 1.), (DECAY, 1.), (85, .64), (89, .22), (93, .04)])
    keys(strength, 'default_value', [(f, gain*v) for f, v in profile])
    return mat


def shell(fx, name, parent, mat, rings, join, pole):
    """One pole, regular quad strips and one open ring at the rigid seam."""
    count = 96
    origin = Vector((NECK if pole > NECK else 0., 0., 0.))
    vertices = [Vector((pole, 0., 0.))-origin]
    faces = []
    for i, x in enumerate(rings):
        for j in range(count):
            vertices.append(surface(x, tau*j/count)-origin)
            if i:
                a, b = 1+(i-1)*count+j, 1+(i-1)*count+(j+1)%count
                faces.append((a, b, b+count, a+count))
    base = 1 if pole < NECK else 1+(len(rings)-1)*count
    for j in range(count):
        a, b = base+j, base+(j+1)%count
        faces.append((0, b, a) if pole < NECK else (a, b, 0))
    ob = fx.mesh(name, vertices, faces, mat, parent=parent)
    ob.data.polygons.foreach_set('use_smooth', [True]*len(faces))
    normals = [(0., 0., 0.)]*len(vertices)
    for j in range(count):
        a = tau*j/count
        normals[1+join*count+j] = (0., cos(a), sin(a))
    ob.data.normals_split_custom_set_from_vertices(normals)
    return ob


def atmosphere(fx, field, sources, charge=False):
    """Feather the limb in three dimensions with a thin additive outer surface."""
    s = Shader('LANCE · Feathered gold atmosphere', GOLD[1])
    p = flow_field(s, field, 16., -10)
    n = s.noise(p, 4.4, -7, .85, detail=3, warp=.58)
    facing = s.node('LayerWeight', -5).outputs['Facing']
    edge = s.calc('POWER', facing, 5.8, -4)
    # Fade before the outer silhouette, so the transparent shell adds a mist
    # fringe rather than drawing a second, sharp outline around the rim.
    feather = s.calc('MULTIPLY', s.calc('SUBTRACT', 1., facing, -5), 11., -4)
    edge = s.calc('MULTIPLY', edge, feather, -3)
    cloud = s.feed(s.node('MapRange', -4), n, .37, .71, .02, 1.05)
    density = s.calc('MULTIPLY', edge, cloud, -3)
    gain = s.calc('MULTIPLY', density, fx.energy*.53, -2)
    mat = s.finish((*GOLD[1], 1), gain, -1, True)
    if not charge:
        keys(gain.node.inputs[1], 'default_value', [(DECAY, fx.energy*.53),
             (87, fx.energy*.24), (92, 0.)])
    for source in sources:
        data = source.data.copy()
        data.materials.clear()
        data.materials.append(mat)
        for v in data.vertices:
            r = sqrt(v.co.y*v.co.y+v.co.z*v.co.z)
            factor = 1+.085/max(.20, r)
            v.co.y *= factor
            v.co.z *= factor
        data.update()
        fx.obj('Feathered '+source.name.split(' · ', 1)[1], data, parent=source.parent)


def ribbon(fx, parent, points, widths, color, power, label):
    """Feather a surface discharge. Animate about the patch, not the emitter."""
    verts, faces, weights = [], [], []
    cuts = 4
    pivot = surface(*points[len(points)//2], .024)
    for i, ((x, a), width) in enumerate(zip(points, widths)):
        t = i/(len(points)-1)
        for j in range(cuts+1):
            v = 2*j/cuts-1
            verts.append(surface(x, a + v*width/max(.1, radius(x)), .024)-pivot)
            weights.append(max(0., sin(pi*t))**.72 * (1-abs(v))**1.6)
            if i and j:
                k = len(verts)-1
                faces.append((k-cuts-2, k-cuts-1, k, k-1))
    return fx.mesh(label, verts, faces, fx.gas(color, power), at=pivot, parent=parent, mask=weights)


def discharge(fx, parent, x, a, f, duration, launch=False):
    rng = fx.rng
    span = rng.uniform(.27, .92)*(1.2 if launch else 1.)
    bend = rng.uniform(-.66, .66)
    phase = rng.uniform(0., tau)
    pts, widths = [], []
    for j in range(16):
        u = j/15
        xx = x + span*(u-.5) + rng.uniform(-.024, .024)
        aa = a + bend*u + .113*sin(5.9*u+phase) + .051*sin(19.7*u+phase) + rng.uniform(-.031, .031)
        pts.append((xx, aa))
        widths.append(.026 + .044*sin(pi*u)**.86 * (.64+.36*sin(9*u+phase)))
    patch = ribbon(fx, parent, pts, widths, 1, rng.choice((1.5, 2.25, 3.35)), 'Gold diffusion')
    end = f+duration
    life(patch, f, f+2, end-3, end)
    travel = 2.1 if x > NECK+.7 else 0.
    move(patch, [(f, patch.location.copy()), (end, patch.location + Vector((travel, 0., 0.)))])
    line = fx.line('Hot filament', [(*surface(xx, aa, .031), sin(pi*j/15)**.75)
                   for j, (xx, aa) in enumerate(pts)], .009, 0, 3.5, parent)
    width = rng.uniform(.0045, .0105)
    keys(line.data, 'bevel_depth', [(f, 0.), (f+2, width), (end-4, width*.66), (end, 0.)])
    keys(line.data, 'bevel_factor_end', [(f, .12), (f+3, 1.)])
    keys(line.data, 'bevel_factor_start', [(f, 0.), (end-4, 0.), (end, 1.)])
    if travel:
        move(line, [(f, (0., 0., 0.)), (end, (travel, 0., 0.))])
    if launch or rng.random() < .36:
        x0, a0 = pts[rng.randint(5, 10)]
        sign = rng.choice((-1, 1))
        fork = [(x0+.24*u, a0 + sign*.31*u + .034*sin(13*u+phase)*u)
                for u in (0., .14, .25, .36, .49, .62, .79, 1.)]
        tip = ribbon(fx, parent, fork, [.036-.020*i/7 for i in range(8)], 1, 2.25, 'Tapered fork')
        life(tip, f+2, f+3, end-3, end-1)
        if travel:
            p0 = tip.location.copy()
            d = Vector((travel/duration, 0., 0.))
            move(tip, [(f+2, p0+2*d), (end-1, p0+(duration-1)*d)])


def ignition_spray(fx, parent):
    """Broken, directional corona peeling away from the moving front."""
    rng = fx.rng
    for i in range(18):
        angle = tau*(i+rng.uniform(-.28, .28))/18
        radial = Vector((0., cos(angle), sin(angle)))
        reach = rng.uniform(.13, .58)
        points = [(-.85*u, radial.y*reach*u**1.5, radial.z*reach*u**1.5,
                   sin(pi*u)**.8) for u in (0., .10, .23, .4, .62, .82, 1.)]
        ob = fx.line('Ignition wake thread', points, rng.uniform(.008, .017),
                     0 if i%5 == 0 else 1, 4.0, parent)
        move(ob, [(f, Vector((NECK+(LENGTH-NECK)*extension*.82, 0., 0.)) +
                   radial*(.47+.22*smooth((f-IGNITION)/4))) for f, extension in TRAVEL if IGNITION <= f <= 25])
        life(ob, IGNITION-1, 22, 23, 25)


def last_infall(fx, parent):
    """Keep some trailing light outside the growing opaque sphere until ignition."""
    rng = fx.rng
    world_to_local = parent.rotation_euler.to_matrix().transposed()
    view = world_to_local @ fx.view
    up = world_to_local @ fx.up
    side = up.cross(view)
    for i in range(14):
        angle = rng.uniform(0., tau)
        turn = rng.uniform(.30, 1.12)
        radius_start, radius_end = rng.uniform(2.1, 2.46), rng.uniform(1.39, 1.61)
        depth = rng.uniform(-.28, .57)
        f, end = rng.randint(8, 14), rng.randint(18, 21)
        def path(u):
            a = angle+turn*u
            r = radius_start+(radius_end-radius_start)*u**1.32
            return (cos(a)*up + sin(a)*side)*r + depth*view
        axis = (path(.58)-path(.38)).normalized()
        ob = fx.line('Last falling spark', [(*(-.14*axis), 0.), (0., 0., 0., 1.),
                     (*(.037*axis), 0.)], rng.uniform(.006, .012), 1 if i%5 else 0, 3.25, parent)
        move(ob, [(f+(end-f)*u, path(u)) for u in (0., .2, .4, .6, .8, 1.)])
        life(ob, f, f+2, end-2, end)


def flowing_material(fx, index, gold=False):
    """An original packed RGBA wisp, carried by ordinary object motion."""
    import tempfile
    import struct
    import zlib
    from pathlib import Path
    import bpy
    import numpy as np
    w, h = 384, 128
    x, y = np.meshgrid(np.linspace(-1, 1, w), np.linspace(-1, 1, h))
    phase = index*1.791
    warp = y + .23*np.sin(4.3*x+phase) + .10*np.sin(10.2*x-2*y+phase)
    cloud = np.zeros_like(x)
    for k, (freq, gain) in enumerate(((2.1,.52), (4.7,.27), (10.9,.14), (23.7,.07))):
        cloud += gain*np.sin(freq*x*.55 + 1.4*np.sin(freq*warp+phase+k) + phase+k*.67)
    cloud = np.clip(.5+.5*cloud, 0, 1)
    edge = np.maximum(0, np.cos(pi*x/2))**1.7 * np.exp(-(warp/.60)**4)
    density = np.clip((cloud-.22)*1.7, 0, 1)
    rgba = np.ones((h,w,4),dtype=np.float32)
    if gold:
        rgba[:,:,0] = .82+.18*cloud
        rgba[:,:,1] = .38+.43*cloud
        rgba[:,:,2] = .018+.14*cloud**2
        rgba[:,:,3] = edge*density*.83
    else:
        rgba[:,:,0] = .0012+.023*cloud**2
        rgba[:,:,1] = .0035+.049*cloud**2
        rgba[:,:,2] = .011+.135*cloud**2
        rgba[:,:,3] = edge*density*.43
    # Encode straight alpha explicitly. Saving a generated floating image can
    # unpremultiply its dark RGB into bright strips along the transparent edge.
    rgb=rgba[:,:,:3]
    rgb[:]=np.where(rgb<=.0031308,12.92*rgb,1.055*np.maximum(rgb,0)**(1/2.4)-.055)
    encoded=np.rint(np.clip(rgba,0,1)*255).astype(np.uint8)
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    png=(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+
         chunk(b'IDAT',zlib.compress(b''.join(b'\x00'+row.tobytes() for row in encoded[::-1]),6))+chunk(b'IEND',b''))
    with tempfile.TemporaryDirectory(prefix='lance-flow-') as folder:
        path = Path(folder)/('flow-%d.png' % index)
        path.write_bytes(png)
        image = bpy.data.images.load(str(path),check_existing=False)
        image.name='LANCE flow texture %d' % index
        image.pack()
        image.filepath_raw = '//textures/flow-%d.png' % index
    mat = bpy.data.materials.new('LanceFlow_%02d' % index)
    mat.use_nodes = True
    mat.surface_render_method = 'BLENDED'
    mat.use_backface_culling = True
    mat['vfx_native_paint'] = True
    mat.diffuse_color = ((1.,.65,.045,1.) if gold else (.012,.028,.075,1.))
    tree = mat.node_tree
    tree.nodes.clear()
    shader = tree.nodes.new('ShaderNodeBsdfPrincipled')
    shader.inputs['Roughness'].default_value = 1
    shader.inputs['Specular IOR Level'].default_value = 0
    shader.inputs['Emission Strength'].default_value = fx.energy*(2.1 if gold else 1.65)
    tex = tree.nodes.new('ShaderNodeTexImage')
    tex.image = image
    coordinates=tree.nodes.new('ShaderNodeTexCoord')
    drift=tree.nodes.new('ShaderNodeVectorMath')
    drift.operation='ADD'
    drift.label='Transport inside each moving cloud sheet'
    tree.links.new(coordinates.outputs['UV'],drift.inputs[0])
    velocity=(-.38,0.) if gold else (-.24,.025)
    keys(drift.inputs[1],'default_value',[(1,(0.,0.,0.)),
         (96,(velocity[0]*95/24,velocity[1]*95/24,0.))])
    tree.links.new(drift.outputs[0],tex.inputs['Vector'])
    mat['vfx_uv_velocity']=velocity
    for output, target in (('Color','Base Color'),('Color','Emission Color'),('Alpha','Alpha')):
        tree.links.new(tex.outputs[output],shader.inputs[target])
    tree.links.new(shader.outputs[0],tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
    return mat


def streaming_bands(fx, root):
    """Advect textured cloud sheets and hot shears along the held beam.

    Motion is stored in object TRS, so it survives the native rigid-bone path.
    Each sheet stays on the straight section and has soft spatial end masks.
    """
    rng = fx.rng
    group = fx.group('Continuously transported energy',parent=root)
    size(group,[(1,0.),(24,0.),(27,1.),(81,1.),(84,.5),(87,0.)])
    view = root.rotation_euler.to_matrix().transposed() @ fx.view
    facing = atan2(view.z,view.y)
    materials = [flowing_material(fx,i,gold=i>=3) for i in range(6)]
    for lane in range(11):
        gold = lane>=7
        angle = (facing + (-1 if lane%2 else 1)*(pi/2-.10) + rng.uniform(-.055,.055) if gold
                 else facing + (lane-3)*.24 + rng.uniform(-.06,.06))
        length = rng.uniform(1.4,2.7) if gold else rng.uniform(2.8,4.1)
        width = rng.uniform(.12,.22) if gold else rng.uniform(.28,.42)
        duration = rng.randint(25,32) if gold else rng.randint(32,40)
        for serial, start in enumerate(range(-18+lane%4*4,82,17 if gold else 20)):
            end = start+duration
            vertices, faces, uv = [], [], []
            count, cuts = 20, 8
            r = BORE + (.065 if gold else .065) + lane*.0006
            for i in range(count+1):
                u = i/count
                for j in range(cuts+1):
                    v = j/cuts
                    a = angle+(2*v-1)*width*sin(pi*u)**.42 + .035*sin(5*u+lane)
                    vertices.append(((u-.5)*length,r*cos(a),r*sin(a)))
                    uv.append((u,v))
                    if i and j:
                        k=len(vertices)-1
                        faces.append((k-cuts-2,k-cuts-1,k,k-1))
            mat = materials[(3+serial%3) if gold else serial%3]
            ob = fx.mesh(('Advected gold shear' if gold else 'Advected blue cloud')+' %02d-%02d' % (lane,serial),
                         vertices,faces,mat,parent=group)
            layer=ob.data.uv_layers.new(name='FlowUV')
            for loop in ob.data.loops:
                layer.data[loop.index].uv=uv[loop.vertex_index]
            ob.data.polygons.foreach_set('use_smooth',[True]*len(faces))
            # Keep the leading end inside the untapered cylindrical surface.
            lo,hi=1.65,12.15-length*.5
            move(ob,[(start,(lo,0.,0.)),(end,(hi,0.,0.))])
            size(ob,[(start,(0.,1.,1.)),(start+4,(1.,1.,1.)),
                     (end-5,(1.,1.,1.)),(end,(0.,1.,1.))])
            ob['vfx_native_paint']=True
            ob['vfx_stream']=True
            ob['flow_speed_units_per_second']=(hi-lo)*24/duration
            ob['flow_interval']=(start,end)
    fx.scene['stream_direction']='Local +X, from head toward the distal beam'
    fx.scene['stream_transport']='Textured cloud and gold-shear geometry animated by ordinary TRS'
    axis = Vector((0.,-sin(facing),cos(facing)))
    for lane in range(3):
        for serial,start in enumerate(range(8+lane*5,82,16)):
            duration=22+lane*2
            vertices,faces,uv=[],[],[]
            a0=facing+(lane-1)*.38
            for i in range(17):
                u=i/16
                q=(u-.5)*.62
                for j in range(9):
                    v=j/8
                    a=a0+(2*v-1)*.39+.05*sin(6*u+lane)
                    r=HEAD+.065
                    vertices.append((r*sin(q),r*cos(q)*cos(a),r*cos(q)*sin(a)))
                    uv.append((u,v))
                    if i and j:
                        k=len(vertices)-1
                        faces.append((k-10,k-9,k,k-1))
            ob=fx.mesh('Advected head eddy %02d-%02d' % (lane,serial),vertices,faces,materials[serial%3],parent=group)
            layer=ob.data.uv_layers.new(name='FlowUV')
            for loop in ob.data.loops:
                layer.data[loop.index].uv=uv[loop.vertex_index]
            ob.data.polygons.foreach_set('use_smooth',[True]*len(faces))
            # Negative rotation carries the camera-facing patch toward +X.
            keys(ob,'rotation_euler',[(start,Quaternion(axis,.62).to_euler()),
                                      (start+duration,Quaternion(axis,-.12).to_euler())])
            life(ob,start,start+3,start+duration-3,start+duration)
            ob['vfx_native_paint']=True
            ob['vfx_stream']=True
            ob['flow_speed_units_per_second']=HEAD*.74*24/duration
            ob['flow_interval']=(start,start+duration)


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'LANCE', GOLD, span=13.2, tilt=44, focus=1.20)
    rng = fx.rng
    scene.eevee.taa_render_samples = 32
    scene.view_settings.exposure = -.18
    glare = next(n for n in scene.compositing_node_group.nodes if n.type == 'GLARE')
    glare.inputs['Threshold'].default_value = .62
    glare.inputs['Strength'].default_value = .84
    glare.inputs['Size'].default_value = .49
    fx.layer('01 • Continuous dark volume')
    root = fx.group('Charge and release', (-3.75, 1.30, 1.23), rot=(0., 0., -.49))
    size(root, [(1, 0.), (IGNITION-1, 0.), (IGNITION, (1., .96, .96)),
                (23, (1., 1.07, 1.07)), (28, 1.), (DECAY-1, 1.),
                (85, (1., .73, .73)), (89, (.72, .22, .22)), (93, 0.)])
    shaft = fx.group('Telescoping shaft', (NECK, 0., 0.), root)
    keys(shaft, 'scale', [(f, (u, 1., 1.)) for f, u in TRAVEL])
    field = fx.group('Shared flow field', parent=root)
    mat = skin(fx, field)
    limit = .5*pi + asin(.70/HEAD)
    front = [.70 + (NECK-.70)*i/22 for i in range(1, 23)]
    head_rings = [-HEAD*cos(limit*i/52) for i in range(1, 53)] + front
    shaft_rings = [NECK + (LENGTH-NECK)*i/112 for i in range(112)]
    head = shell(fx, 'Dark head and neck', root, mat, head_rings, len(head_rings)-1, -HEAD)
    tube = shell(fx, 'Dark axial sleeve', shaft, mat, shaft_rings, 0, LENGTH)
    atmosphere(fx, field, (head, tube))
    charge = fx.group('Spherical charge', root.location, rot=root.rotation_euler)
    # Charge has its own coordinate anchor; the release root is singular while off.
    charge_ball = fx.ball('Dark charge sphere', HEAD, skin(fx, charge, charge=True), charge, segments=80)
    atmosphere(fx, charge, (charge_ball,), charge=True)
    size(charge, [(1, 0.), (4, .08), (9, .42), (14, .74), (17, .89), (20, .98), (IGNITION, 0.)])

    fx.layer('02 • Crawling corona discharges')
    for i in range(112):
        x = rng.uniform(-.95, 1.95) if i < 37 else rng.uniform(2.3, 14.5)
        f = rng.randint(24 if x < NECK else 25, 75)
        discharge(fx, root, x, rng.uniform(0., tau), f, min(84-f, rng.randint(8, 14)))
    for i in range(9):
        # Denser branching at the shoulder is a short ignition event, not a
        # persistent white flash over the dark opening.
        discharge(fx, root, rng.uniform(.37, 1.85), tau*(i+rng.random())/9,
                  IGNITION+rng.randint(0, 3), rng.randint(8, 11), launch=True)

    fx.layer('03 • Unstable limb')
    ignition_spray(fx, root)
    for i in range(95):
        x = rng.uniform(-1.28, 14.6)
        angle = rng.uniform(0., tau)
        f = rng.randint(25, 76)
        d = min(84-f, rng.randint(6, 11))
        length = rng.uniform(.14, .53)
        height = rng.uniform(.045, .19)
        pts = []
        for j in range(11):
            u = j/10
            xx = max(-1.4, x + length*u)
            p = surface(xx, angle+.095*sin(8*u+i), .025+height*sin(pi*u))
            pts.append((*p, max(0., sin(pi*u))**.8))
        ob = fx.line('Lifted flame', pts, .009, 2 if i%3 == 0 else 1, 2.8, root)
        w = rng.uniform(.005, .012)
        keys(ob.data, 'bevel_depth', [(f, 0.), (f+2, w), (f+d-2, .45*w), (f+d, 0.)])
    fx.layer('04 • Continuous axial transport')
    streaming_bands(fx,root)
    fx.layer('05 • Infall and residual sparks')
    infall = fx.group('Charging field', root.location, rot=root.rotation_euler)
    fx.gather(infall, 1, IGNITION, 2.44, 23, 1)
    last_infall(fx, infall)
    for i in range(78):
        residual = i >= 60
        x = rng.uniform(-1.32, 1.5 if residual else 12.)
        a = rng.uniform(0., tau)
        p = surface(x, a, rng.uniform(.08, .21))
        if residual:
            p *= .83
        radial = rng.uniform(.15, .48)
        direction = Vector((rng.uniform(.49, 1.32), radial*cos(a), radial*sin(a)))
        length = rng.uniform(.052, .18)
        ob = fx.line('Shed ion', [(-length, 0, 0, 0), (-length*.18, 0, 0, .68),
                     (0, 0, 0, 1), (.024, 0, 0, 0)], rng.uniform(.004, .009),
                     0 if i%9 == 0 else 2 if i%3 == 0 else 1, 2.7, infall)
        f = rng.randint(82, 86) if residual else rng.randint(25, 78)
        d = rng.randint(6, 9)
        move(ob, [(f, p), (f+d, p+direction)])
        life(ob, f, f+2, f+4, f+d)
    scene['design_revision'] = REVISION
    scene['design_notes'] = 'Continuous forward cloud transport and traveling gold shears. Procedural advection and rigid streaming layers.'
