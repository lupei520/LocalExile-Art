"""Translate the gallery's declared linear UV drift to the native UV stage."""
import math

UV_GRAPH = 'Metadata/Effects/Graphs/General/ScaleMoveUV.fxgraph'


def settings(document):
    rows=[g for g in document.get('graphinstances',[])
          if g.get('parent','').replace(chr(92),'/').casefold()==UV_GRAPH.casefold()]
    if not rows:
        return {}
    if len(rows)!=1:
        raise ValueError('Expected one native UV motion stage')
    params={p['name']:p['parameters'][0]['value'] for p in rows[0]['custom_parameters']}
    result={}
    for name,key in (('UV_move','velocity'),('UV_tiling','tiling')):
        value=params.get(name)
        if (not isinstance(value,list) or len(value)!=2 or
                any(type(v) not in (int,float) or not math.isfinite(v) for v in value)):
            raise ValueError('Invalid native UV motion '+name)
        result[key]=value
    return result


def apply(document, velocity):
    if settings(document):
        raise ValueError('Native UV motion was already set')
    document['graphinstances'].append(dict(parent=UV_GRAPH,custom_parameters=[
        dict(name='UV_move',parameters=[dict(value=list(velocity))]),
        dict(name='UV_tiling',parameters=[dict(value=[1.,1.])])]))
    if settings(document)['velocity']!=list(velocity):
        raise ValueError('Native UV motion failed to roundtrip')


def capture(obj, folder, cache, first, last):
    """Verify the declared drift; export a static material plus native policy."""
    import bpy
    from . import motion_paint
    scene=bpy.context.scene
    source=obj.active_material
    if source.name not in cache:
        velocity=tuple(source.get('vfx_uv_velocity',()))
        if len(velocity)!=2 or not all(math.isfinite(v) for v in velocity):
            raise ValueError('Missing finite UV flow velocity '+source.name)
        textures=[n for n in source.node_tree.nodes if n.type=='TEX_IMAGE']
        if len(textures)!=1 or not textures[0].inputs['Vector'].is_linked:
            raise ValueError('UV flow requires one directly mapped PNG')
        texture=textures[0]
        drift=texture.inputs['Vector'].links[0].from_node
        if (drift.type!='VECT_MATH' or drift.operation!='ADD' or
                drift.inputs[1].is_linked or not drift.inputs[0].is_linked or
                drift.inputs[0].links[0].from_node.type!='TEX_COORD' or
                drift.inputs[0].links[0].from_socket.name!='UV'):
            raise ValueError('Unsupported UV flow node layout '+source.name)
        frame=scene.frame_current
        fps=scene.render.fps/scene.render.fps_base
        try:
            for f in (first,frame,last):
                scene.frame_set(f)
                expected=(velocity[0]*(f-first)/fps,velocity[1]*(f-first)/fps,0.)
                if max(abs(a-b) for a,b in zip(drift.inputs[1].default_value,expected))>1e-5:
                    raise ValueError('UV keys disagree with declared velocity '+source.name)
        finally:
            scene.frame_set(frame)
        copy=source.copy()
        copy.name=source.name+'_Native'
        copy.animation_data_clear()
        copy.node_tree.animation_data_clear()
        mapped=next(n for n in copy.node_tree.nodes if n.type=='TEX_IMAGE')
        for link in list(mapped.inputs['Vector'].links):
            copy.node_tree.links.remove(link)
        image=mapped.image
        path=folder/('flow-paint-%02d.png' % len(cache))
        if image.packed_file:
            path.write_bytes(bytes(image.packed_file.data))
        else:
            image.save(filepath=str(path))
        motion_paint._check_material(copy)
        cache[source.name]=dict(material=copy.name,file=path.name,size=list(image.size),
            channels=['Emissive_TEX','AlbedoTransparency_TEX'],uvVelocity=velocity)
    record=cache[source.name]
    obj.data.materials[0]=bpy.data.materials[record['material']]
    try:
        paint,_=motion_paint.capture(obj,obj.data,{})
    finally:
        obj.data.materials[0]=source
    return paint
