"""ART-VFX-006: layered gold orbs following the local projectile construction.

Four close spherical layers, a dark star field, a thin lemon-gold silhouette
and short electrical particles follow the supplied gameplay images. All packed
PNGs and meshes are authored here; no client
pixels or models are embedded in the work.
"""
from math import sin, cos, pi, tau, asin, atan2
from pathlib import Path
import struct
import tempfile
import zlib

import bpy
import numpy as np
from mathutils import Vector, noise

from common import keys
from .brushes import Shader, size, move, life
from .elements import FX

REVISION = '0.2.0'
RADIUS = .42
RIM_BOLTS = 72
GOLD = ((1., 1., .20), (1., .92, .012), (.52, .40, .008),
        (.12, .19, .34), (.012, .016, .035))
LAYERS = (40.272/41.93, 40.647/41.93, 41.598/41.93, 1.)


def smooth(a, b, value):
    t = np.clip((value-a)/(b-a), 0, 1)
    return t*t*(3-2*t)


def paint(kind):
    """Original low contrast clouds and feathered haze, straight alpha."""
    width, height = 512, 256
    u, v = np.meshgrid((np.arange(width)+.5)/width, (np.arange(height)+.5)/height)
    lon, lat = u*tau, (v-.5)*pi
    coords = np.stack((np.cos(lon)*np.cos(lat), np.sin(lon)*np.cos(lat), np.sin(lat)),axis=-1)
    def field(freq, offset):
        values = [noise.fractal(Vector(p)*freq+Vector(offset), .8, 2., 4)
                  for p in coords.reshape(-1,3)]
        return np.asarray(values,dtype=np.float32).reshape(height,width)*.5+.5
    broad = field(2.7, (1.7,-3.1,2.3))
    fine = field(7.1, (-2.4,1.3,4.9))
    if kind == 'haze':
        r=np.sqrt((2*u-1)**2+(2*v-1)**2)
        density=np.exp(-((np.maximum(0,r+.13*(broad-.5))/.58)**2.4))
        alpha=density*(1-smooth(.80,1.,r))*(.34+.10*fine)
        rgb=np.empty((height,width,3),dtype=np.float32);rgb[:]=(1.,.92,.012)
    else:
        density = smooth(.24,.78,broad)*(.50+.50*fine)
        rgb = np.zeros((height,width,3),dtype=np.float32)
        rgb[:] = (.0015,.0025,.002)
        rgb += density[...,None]*np.array((.008,.010,.007))
        cool = smooth(.48,.73,fine)*(1-smooth(.30,.59,broad))
        rgb += cool[...,None]*np.array((.001,.003,.009))
        alpha = .025+.07*density
    rgba = np.concatenate((np.clip(rgb,0,1),alpha[...,None]),axis=-1).astype(np.float32)
    rgb = rgba[:,:,:3]
    rgb[:] = np.where(rgb<=.0031308,12.92*rgb,1.055*np.maximum(rgb,0)**(1/2.4)-.055)
    encoded = np.rint(np.clip(rgba,0,1)*255).astype(np.uint8)
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    png=(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+
         chunk(b'IDAT',zlib.compress(b''.join(b'\x00'+row.tobytes() for row in encoded[::-1]),6))+chunk(b'IEND',b''))
    with tempfile.TemporaryDirectory(prefix='sunfall-paint-') as folder:
        path=Path(folder)/(kind+'.png');path.write_bytes(png)
        image=bpy.data.images.load(str(path),check_existing=False)
        image.name='Sunfall '+kind+' original';image.pack()
        image.filepath_raw='//textures/sunfall-'+kind+'.png'
    return image


def moving_paint(fx,kind,image,strength,velocity,tiling):
    """Bake repeat into mesh UVs and preserve linear drift in native ScaleMoveUV."""
    material=bpy.data.materials.new('Sunfall'+kind+'Original')
    material.use_nodes=True;material.diffuse_color=(*GOLD[1],1)
    tree=material.node_tree;tree.nodes.clear()
    uv=tree.nodes.new('ShaderNodeTexCoord')
    offset=tree.nodes.new('ShaderNodeVectorMath');offset.operation='ADD'
    tree.links.new(uv.outputs['UV'],offset.inputs[0])
    keys(offset.inputs[1],'default_value',[(1,(0.,0.,0.)),
        (96,(velocity[0]*95/24,velocity[1]*95/24,0.))])
    tex=tree.nodes.new('ShaderNodeTexImage');tex.image=image;tex.extension='REPEAT'
    tree.links.new(offset.outputs[0],tex.inputs['Vector'])
    shader=tree.nodes.new('ShaderNodeBsdfPrincipled')
    shader.inputs['Roughness'].default_value=1
    shader.inputs['Specular IOR Level'].default_value=0
    shader.inputs['Emission Strength'].default_value=strength*fx.energy
    for output,target in [('Color','Base Color'),('Color','Emission Color'),('Alpha','Alpha')]:
        tree.links.new(tex.outputs[output],shader.inputs[target])
    tree.links.new(shader.outputs[0],tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
    material.surface_render_method='BLENDED';material.use_backface_culling=True
    material['vfx_native_paint']=True;material['vfx_uv_velocity']=list(velocity)
    material['sunfall_uv_repeat']=list(tiling)
    return material


def sky(fx):
    s=Shader('SUN · Deep star field and gold limb',GOLD[1])
    xyz=s.node('TexCoord',-7).outputs['Generated']
    broad=s.noise(xyz,4.,-6,detail=5,warp=.48)
    field=s.ramp(broad,[(0.,(.006,.009,.009)),(.40,(.013,.020,.018)),
        (.60,(.024,.035,.030)),(.77,(.038,.048,.045)),(1.,(.050,.060,.058))],-4,'Dark star field from the supplied gameplay reference')
    cell=s.node('TexVoronoi',-6,'Small isolated stars');cell.inputs['Scale'].default_value=46.
    s.tree.links.new(xyz,cell.inputs['Vector'])
    stars=s.calc('MULTIPLY',s.calc('LESS_THAN',cell.outputs['Distance'],.072,-4),.20,-3)
    specks=s.node('MixRGB',-2);specks.blend_type='ADD'
    starfield=s.feed(specks,1.,field,stars)
    facing=s.node('LayerWeight',-5,'Golden skin at grazing angles').outputs['Facing']
    edge=s.calc('POWER',facing,8.5,-4)
    rim=s.ramp(edge,[(0.,(0,0,0)),(.26,(.004,.002,.0001)),(.55,(.12,.062,.002)),
          (.80,(.66,.56,.008)),(1.,(1.,.97,.09))],-2,'Thin gold boundary')
    mixed=s.node('MixRGB',-1);mixed.blend_type='ADD'
    return s.finish(s.feed(mixed,1.,starfield,rim),1.15*fx.energy,0)


def charged_skin(fx):
    s=Shader('SUN · Lemon gold charged silhouette',GOLD[1])
    xyz=s.node('TexCoord',-6).outputs['Generated']
    flowing=s.noise(xyz,8.,-5,.7,detail=4,warp=.65)
    facing=s.node('LayerWeight',-4).outputs['Facing']
    edge=s.calc('POWER',facing,7.2,-3)
    flicker=s.feed(s.node('MapRange',-3),flowing,.30,.73,.36,1.35)
    gain=s.calc('MULTIPLY',s.calc('MULTIPLY',edge,flicker,-2),5.8*fx.energy,-1)
    return s.finish((*GOLD[1],1),gain,0,True)


def corona(fx):
    s=Shader('SUN · Soft charged gold boundary',GOLD[1])
    xyz=s.node('TexCoord',-6).outputs['Generated']
    cloudy=s.noise(xyz,6.4,-5,.38,detail=3,warp=.45)
    facing=s.node('LayerWeight',-4).outputs['Facing']
    limb=s.calc('POWER',facing,11.,-3)
    feather=s.calc('MULTIPLY',s.calc('SUBTRACT',1.,facing,-4),8.,-3)
    limb=s.calc('MULTIPLY',limb,feather,-2)
    turbulence=s.feed(s.node('MapRange',-3),cloudy,.25,.77,.28,1.)
    alpha=s.calc('MULTIPLY',limb,turbulence,-1)
    return s.finish((*GOLD[1],1),s.calc('MULTIPLY',alpha,2.2*fx.energy,0),1,True)


def sphere(fx,name,radius,mat,parent):
    ob=fx.ball(name,radius,mat,parent,segments=64)
    uv=ob.data.uv_layers.new(name='OrbUV');uv.active_render=True
    tiling=mat.get('sunfall_uv_repeat',(1.,1.))
    for poly in ob.data.polygons:
        coords=[]
        for loop in poly.loop_indices:
            p=ob.data.vertices[ob.data.loops[loop].vertex_index].co
            coords.append([(atan2(p.y,p.x)/tau)%1,asin(max(-1,min(1,p.z/max(p.length,1e-8))))/pi+.5])
        if max(p[0] for p in coords)-min(p[0] for p in coords)>.5:
            for p in coords:
                if p[0]<.5:p[0]+=1
        for loop,p in zip(poly.loop_indices,coords):
            point=ob.data.vertices[ob.data.loops[loop].vertex_index].co
            if abs(point.z/radius)>.99999:
                other=[q[0] for j,q in enumerate(coords) if abs(ob.data.vertices[ob.data.loops[poly.loop_indices[j]].vertex_index].co.z/radius)<.99999]
                p[0]=sum(other)/len(other)
            uv.data[loop].uv=(p[0]*tiling[0],p[1]*tiling[1])
    ob['vfx_gold_layer']=name
    if mat.get('vfx_native_paint'):ob['vfx_native_paint']=True
    return ob


def discharge(fx,parent,radius,phase,index,start,end):
    rng=fx.rng
    normal=Vector((rng.uniform(-1,1),rng.uniform(-1,1),rng.uniform(-1,1))).normalized()
    tangent=normal.cross(Vector((0,0,1)))
    if tangent.length<.1:tangent=normal.cross(Vector((0,1,0)))
    tangent.normalize();across=normal.cross(tangent).normalized()
    length=rng.uniform(.18,.54);points=[]
    for k in range(17):
        u=k/16;angle=(u-.5)*length*2
        p=(normal*cos(angle)+tangent*sin(angle)+across*(.035*sin(22*u+phase)+.018*sin(51*u+phase))).normalized()*radius
        points.append(p)
    pivot=points[8]
    pts=[tuple(p-pivot)+(max(0,sin(pi*k/16))**.7,) for k,p in enumerate(points)]
    ob=fx.line('Surface lightning',pts,radius*rng.uniform(.007,.014),0,2.4,parent,at=pivot)
    values={1:0.,96:0.}
    for f in range(start+(index*3)%9,end,11+(index%4)):
        values.update({f:0.,f+1:1.,f+3:.65,f+6:0.})
    size(ob,sorted(values.items()))


def haze(fx,parent,material,radii,at=(0,0,0)):
    rx,ry=radii
    ob=fx.mesh('Soft gold haze',[(-rx,-ry,0),(rx,-ry,0),(rx,ry,0),(-rx,ry,0)],
               [(0,1,2,3)],material,at,parent,fx.face)
    uv=ob.data.uv_layers.new(name='HazeUV');uv.active_render=True
    for loop,coord in zip(uv.data,((0,0),(1,0),(1,1),(0,1))):loop.uv=coord
    ob['vfx_native_paint']=True
    return ob


def orb(fx,parent,materials,haze_material,start,end):
    for label,relative,mat in zip(('Star interior','Moving cloudy skin','Moving gold plasma','Soft outer corona'),LAYERS,materials):
        sphere(fx,label,RADIUS*relative,mat,parent)
    haze(fx,parent,haze_material,(RADIUS*3.7,RADIUS*3.15))
    haze(fx,parent,haze_material,(RADIUS*2.5,RADIUS*1.2),(-RADIUS*.9,0,0))
    for j in range(6):discharge(fx,parent,RADIUS*1.006,j*2.17,j,start,end)
    # Short broken bolts skirt the silhouette. The user reference shows these
    # outside a dark face, rather than bright meridians covering the whole orb.
    view=parent.parent.rotation_euler.to_matrix().transposed()@fx.view
    right=Vector((1.,0.,0.));right=(right-view*right.dot(view)).normalized()
    up=view.cross(right).normalized()
    for j in range(RIM_BOLTS):
        phase=tau*j/RIM_BOLTS+fx.rng.uniform(-.019,.019)
        span=fx.rng.uniform(.10,.31) if j%4 else fx.rng.uniform(.25,.51)
        lift=fx.rng.uniform(.035,.075) if j%4 else fx.rng.uniform(.09,.16)
        pts=[]
        for k in range(18):
            t=k/17;a=phase+(t-.5)*span+fx.rng.uniform(-.006,.006)
            r=RADIUS*(1.003+lift*sin(pi*t)**.7+fx.rng.uniform(-.023,.023))
            p=(right*cos(a)+up*sin(a))*r+view*RADIUS*.018*sin(21*t+j)
            pts.append(p)
        pivot=pts[9]
        bolt=fx.line('Corona lightning',[(tuple(p-pivot)+(sin(pi*k/17)**.45,)) for k,p in enumerate(pts)],
                     fx.rng.uniform(.0021,.0033),1,6.2,parent,at=pivot)
        values={1:0.,96:0.}
        first=start-fx.rng.randrange(0,8)
        period=fx.rng.randrange(8,13)
        for f in range(first,end,period):values.update({f:0.,f+1:1.,f+3:.8,f+5:.45,f+7:0.})
        size(bolt,sorted(values.items()))
        if j%2==0:
            tip=(right*cos(phase+.09)+up*sin(phase+.09))*RADIUS*fx.rng.uniform(1.12,1.28)
            branch=[pts[7],(pts[7]+tip)*.5+right*RADIUS*.022,tip]
            twig=fx.line('Corona fork',[tuple(p-pts[7])+(w,) for p,w in zip(branch,(1.,.7,0.))],
                         .0022,1,5.8,parent,at=pts[7])
            size(twig,sorted(values.items()))


def burst(fx,parent,frame):
    group=fx.group('Gold impact',parent=parent)
    flash=fx.disk('Impact flash',RADIUS*2.7,0,1.3,group,rot=fx.face,exponent=4.5)
    life(flash,frame-1,frame,frame+1,frame+5)
    mist=fx.disk('Dispersing gold',RADIUS*3.1,1,.75,group,rot=fx.face,turbulence=3.4,exponent=2.2)
    size(mist,[(frame-1,0),(frame+2,.6),(frame+8,1),(frame+16,1.16),(frame+18,0)])
    fx.fade(mist,[(frame-1,0),(frame+1,1),(frame+7,.42),(frame+18,0)])
    fx.scatter(group,frame,16,RADIUS*1.8,16,1)
    return group


def build(scene,seed,energy):
    fx=FX(scene,seed,energy,'SUN',GOLD,span=11.7,tilt=35,focus=.97)
    scene['sunfall_revision']=REVISION
    scene['sunfall_rim_bolts_per_orb']=RIM_BOLTS
    scene['sunfall_rim_forks_per_orb']=RIM_BOLTS//2
    scene['sunfall_design']='Gameplay reference: dark star core, thin lemon-gold rim, broken outer lightning, short gold haze'
    scene.view_settings.exposure=-.20
    glare=next(n for n in scene.compositing_node_group.nodes if n.type=='GLARE')
    glare.inputs['Strength'].default_value=.74;glare.inputs['Size'].default_value=.42
    glare.inputs['Threshold'].default_value=.88
    cloud=paint('cloud')
    halo=moving_paint(fx,'Haze',paint('haze'),.70,(0.,0.),(1.,1.))
    materials=(sky(fx),moving_paint(fx,'Cloud',cloud,.9,(-.5,2.),(3.,1.)),
        charged_skin(fx),corona(fx))
    path=fx.group('Volley axis',(-3.75,-1.14,1.05),rot=(0,0,.31))
    for i in range(3):
        fx.layer(f'0{i+2} • Projectile {i+1}')
        start=13+i*12;hit=start+36
        body=fx.group('Projectile',parent=path);body['sunfall_projectile']=i+1
        orb(fx,body,materials,halo,start,hit)
        size(body,[(1,0),(start-3,0),(start,1),(hit-1,1),(hit+2,0),(96,0)])
        move(body,[(start+36*u,(7.72*(.44*u+.56*u*u),0.,.08*sin(u*pi))) for u in (j/24 for j in range(25))])
        for j in range(22):
            u=(j+.5)/22;frame=start+round(36*u)
            center=Vector((7.72*(.44*u+.56*u*u),0.,.08*sin(u*pi)))
            theta=fx.rng.uniform(0,tau);rad=fx.rng.uniform(.48,.95)*RADIUS
            at=center+Vector((-.18*RADIUS,cos(theta)*rad,sin(theta)*rad))
            mote=fx.line('Short electrical mote',[(-.055,0,0,0),(0,0,0,1),(.022,0,0,0)],.007,0,2.3,path)
            move(mote,[(frame,at),(frame+7,at+Vector((-.28,cos(theta)*.08,sin(theta)*.08)))])
            life(mote,frame,frame+1,frame+3,frame+7)
        impact=burst(fx,path,hit);impact.location=(7.72,0,0)
