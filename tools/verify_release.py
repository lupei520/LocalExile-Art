"""Run with Blender -b --factory-startup --disable-autoexec -P tools/verify_release.py -- ROOT."""
from pathlib import Path
import json
import sys
import bpy

if not bpy.app.background:
    raise RuntimeError('Use a fresh Blender in background mode')
root = Path(sys.argv[sys.argv.index('--')+1]).resolve()
art = root/'public/art'
seen = set()
frames = 0
for path in sorted(art.rglob('works.json')):
    works = json.loads(path.read_text('utf-8'))['works']
    for w in works:
        uid = w['id']
        p = (root/w['blendFile']).resolve()
        assert p.parent == path.parent and p.name == uid+'.blend' and uid not in seen
        bpy.ops.wm.open_mainfile(filepath=str(p), load_ui=False, use_scripts=False)
        sc = bpy.context.scene
        assert (sc.get('id') or sc.get('work_id')) == uid, uid
        assert sc.camera and [sc.frame_start, sc.frame_end] == w['frames'], uid
        assert sc.frame_current == w['coverFrame'] and sc.render.fps == 24, uid
        assert (sc.render.resolution_x, sc.render.resolution_y) == (1280, 720), uid
        assert not list(bpy.utils.blend_paths(absolute=False, packed=False)), uid
        assert not bpy.data.sounds and not bpy.data.movieclips and not bpy.data.libraries, uid
        assert bpy.data.actions and len(sc.timeline_markers) == len(w['stages']), uid
        assert all(not text.use_module for text in bpy.data.texts), uid
        seen.add(uid)
        frames += sc.frame_end
    print('Verified', path.parent.name, len(works), flush=True)
assert seen
print('Opened', len(seen), 'independent projects;', frames, 'frames', flush=True)
