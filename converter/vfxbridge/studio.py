"""Session-only Blender panel for the offline bridge. Run with bridge.py studio."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vfxbridge.settings import child_environment
from vfxbridge.common import LOCAL, CWD, SCRIPTS, dump, load, inside
from vfxbridge.studio_recipe import defaults, snapshot_recipe

PYTHON = os.environ.get('EXILE_BRIDGE_PYTHON')
DEFAULT_OUT = LOCAL/'conversions'


class Job:
    def __init__(self):
        self.proc = None
        self.folder = self.result = self.log = None
        self.projects = []
        self.status = '就绪'
        self.failed = False
        self.warning = False
        self.operation = ''

    def start(self, op, folder, args, result=None):
        if self.proc:
            raise RuntimeError('上一次转换仍在运行')
        if not PYTHON or not Path(PYTHON).is_file():
            raise RuntimeError('请从工作台启动器打开 Blender')
        self.folder, self.result = folder, result
        self.log = folder/'bridge.log'
        self.operation = op
        self.failed = False
        self.warning = False
        self.projects = []
        self.started = time.monotonic()
        self.status = '启动中'
        cmd = [PYTHON, '-B', '-u', '-X', 'utf8', str(SCRIPTS/'__main__.py'), op, *map(str,args)]
        with self.log.open('xb') as stream:
            self.proc = subprocess.Popen(cmd, cwd=CWD, stdout=stream, stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
                        env=dict({**os.environ, **child_environment()}, BLENDER_EXE=bpy.app.binary_path, PYTHONUTF8='1'))
        if not bpy.app.background:
            bpy.app.timers.register(poll, first_interval=.25, persistent=True)

    def step(self):
        if self.proc is None:
            return None
        code = self.proc.poll()
        if code is None:
            verb = {'import':'还原工程', 'export':'导出原生包', 'verify':'复检原生包',
                    'assemble':'生成同步预览', 'pack-project':'打包编辑工程', 'unpack-project':'解压编辑工程'}[self.operation]
            self.status = f'{verb}中   {int(time.monotonic()-self.started)} 秒'
            return .5
        self.proc = None
        try:
            if code:
                lines = self.log.read_text('utf-8', errors='replace').strip().splitlines()
                raise RuntimeError(lines[-1] if lines else f'退出码 {code}')
            if self.operation == 'import':
                doc = load(self.result/'report.json')
                if not doc.get('ok'):
                    raise ValueError('工程重开验证未通过')
                for row in doc['assets']:
                    path = inside(self.result, row['blend'])
                    if path.suffix.lower() != '.blend' or not path.is_file():
                        raise ValueError('未找到导入工程')
                    self.projects.append(path)
                self.status = f'已导入 {len(self.projects)} 个工程'
                bpy.context.window_manager.poe_bridge.recipe = str(self.result/'recipe.json')
            elif self.operation == 'unpack-project':
                recipe = self.result / 'recipe.json'
                layers = [inside(self.result, row['source']) for row in load(recipe)['assets']]
                preview = self.result / 'preview/preview.blend'
                if not all(p.is_file() and p.suffix == '.blend' for p in [preview, *layers]):
                    raise ValueError('解压后缺少预览或分层工程')
                self.projects = [preview, *layers]
                cfg = bpy.context.window_manager.poe_bridge
                cfg.recipe = str(recipe)
                cfg.restore_maps = False
                self.status = f'已解压并复核  ·  {len(layers)} 层'
            elif self.operation == 'assemble':
                doc = load(self.result/'report.json')
                preview = self.result/'preview.blend'
                if not doc.get('ok') or not preview.is_file():
                    raise ValueError('同步预览未通过重开验证')
                self.projects = [preview]
                self.status = f'预览已就绪  ·  {len(doc["layers"])} 层'
            elif self.operation == 'pack-project':
                if not (self.result/'project.zip').is_file():
                    raise ValueError('未生成编辑工程包')
                self.status = '工程已打包  ·  project.zip'
            elif self.operation == 'export':
                if not (self.result/'native.zip').is_file():
                    raise ValueError('未生成原生 ZIP')
                self.status = '导出完成  ·  native.zip'
                bake_report = self.result / 'baked/bake.json'
                if bake_report.is_file() and load(bake_report).get('materialFallback'):
                    self.warning = True
                    self.status = '导出完成，材质已退回纯色。详见任务日志'
            else:
                self.status = '复检通过'
        except Exception as exc:
            self.failed = True
            self.projects = []
            self.status = str(exc)
        return None


JOB = Job()


def poll():
    delay = JOB.step()
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    return delay


def new_folder(settings, label):
    parent = Path(bpy.path.abspath(settings.output)).expanduser().resolve() if settings.output else DEFAULT_OUT
    parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=label+'-'+time.strftime('%Y%m%d-%H%M%S-'), dir=parent))


def begin_import(filepath, settings, verify=False):
    source = Path(bpy.path.abspath(filepath)).expanduser().resolve(strict=True)
    args = ['--input', source]
    if verify:
        JOB.start('verify', new_folder(settings, 'verify'), args)
        return
    if settings.root and source.suffix.lower() in ('.ao','.sm','.smd','.fmt'):
        args += ['--root', bpy.path.abspath(settings.root)]
    folder = new_folder(settings, 'import')
    JOB.start('import', folder, [*args, '--out', folder/'edit'], folder/'edit')


def begin_recipe(context, mode):
    settings = context.window_manager.poe_bridge
    if not settings.recipe:
        raise ValueError('请先选择分层目录的 recipe.json')
    source = Path(bpy.path.abspath(settings.recipe)).expanduser().resolve(strict=True)
    if source.is_dir():
        source = inside(source, 'recipe.json')
    if source.name.casefold() != 'recipe.json' or not source.is_file():
        raise ValueError('请指定分层工程的 recipe.json')
    if mode == 'assemble':
        folder = Path(tempfile.mkdtemp(prefix='preview-', dir=source.parent))
        dest = folder/'linked'
        args = []
    elif mode == 'export':
        folder = new_folder(settings, 'recipe')
        dest = folder/'bundle'
        args = ['--restore-normal-maps'] if settings.restore_maps else []
    elif mode == 'pack-project':
        folder = new_folder(settings, 'project')
        dest = folder/'archive'
        args = []
    else:
        raise ValueError('未知配方操作')
    JOB.start(mode, folder, ['--input', source, '--out', dest, *args], dest)


def begin_export(context):
    settings = context.window_manager.poe_bridge
    scene = context.scene
    if scene.get('poe_assembly'):
        raise ValueError('请保存各层工程，再用配方导出整套特效')
    if context.mode != 'OBJECT':
        raise ValueError('请先切换到物体模式再导出')
    if settings.kind == 'animated':
        if not any(o.type in ('MESH', 'CURVE', 'SURFACE', 'FONT') for o in scene.objects):
            raise ValueError('当前场景没有可采样的网格、曲线、曲面或文字')
    elif not any(o.type == 'MESH' for o in scene.objects):
        raise ValueError('当前场景没有网格')
    actions = []
    if settings.kind in ('rigged','effect'):
        rigs = [o.name for o in scene.objects if o.type == 'ARMATURE']
        if settings.armature not in rigs and (settings.armature or len(rigs) != 1):
            raise ValueError('请指定当前场景的骨架名称')
        names = [s.strip() for s in settings.actions.replace('，', ',').split(',') if s.strip()]
        if not names:
            rig = scene.objects[settings.armature or rigs[0]]
            current = rig.animation_data and rig.animation_data.action
            if not current:
                raise ValueError('请填写要导出的动作名，或先给骨架指定当前动作')
            names = [current.name]
        if len(set(names)) != len(names):
            raise ValueError('动作列表有重名')
        for name in names:
            if name not in bpy.data.actions:
                raise ValueError(f'找不到动作 {name}')
            actions.append(bpy.data.actions[name])
    recipe = snapshot_recipe(settings, actions, scene.render.fps / scene.render.fps_base)
    folder = new_folder(settings, settings.asset)
    # Write this scene plus requested clips only. The working file, Undo stack and user path are unchanged.
    bpy.data.libraries.write(str(folder/'source.blend'), {scene, *actions}, path_remap='ABSOLUTE',
                             fake_user=True, compress=True)
    if settings.kind == 'animated':
        args = ['--input', folder/'source.blend', '--kind', 'animated', '--name', settings.asset,
                '--mod', settings.mod, '--material-mode', settings.material, '--fps', settings.fps]
    else:
        dump(folder/'recipe.json', recipe)
        args = ['--input', folder/'recipe.json']
    JOB.start('export', folder, [*args, '--out', folder/'bundle'], folder/'bundle')


class POE_PG_settings(bpy.types.PropertyGroup):
    recipe: StringProperty(name='分层配方', subtype='FILE_PATH', description='选择导入目录中的 recipe.json')
    restore_maps: BoolProperty(name='复用已留档的 NormalGlossAO', default=False)
    output: StringProperty(name='任务根目录', subtype='DIR_PATH', default=str(DEFAULT_OUT))
    root: StringProperty(name='散件资源根', subtype='DIR_PATH', description='可留空，或选择含 Art 与 Metadata 的目录')
    asset: StringProperty(name='资产名', default='Artwork')
    mod: StringProperty(name='模块名', default='localart')
    kind: EnumProperty(name='类型', items=[('static','静态模型',''),('rigged','骨骼动画',''),
                      ('effect','骨骼特效',''),('auto-rig','自动绑定','单骨骼占位'),
                      ('animated','无骨骼动画','烘焙物体变换与固定拓扑形变，可保留直连 PNG 与固定 UV')])
    material: EnumProperty(name='材质', items=[('auto','自动',''),('preserve','保留贴图',''),('solid','纯色','')])
    armature: StringProperty(name='骨架')
    actions: StringProperty(name='动作', description='多个动作名用逗号分隔，留空仅导出当前动作')
    fps: IntProperty(name='采样帧率', min=1, max=255, default=30)
    markers: BoolProperty(name='动作姿态标记转事件', default=True, description='从每个动作的 Pose Markers 读取事件，关闭则保留原始事件设置')
    art: StringProperty(name='Art 目录')
    meta: StringProperty(name='Metadata 目录')
    advanced: BoolProperty(name='资源路径', default=False)


@persistent
def load_settings(_):
    scene = bpy.context.scene
    wm = bpy.context.window_manager
    if not scene or not wm:
        return
    cfg = wm.poe_bridge
    rigs = [o.name for o in scene.objects if o.type=='ARMATURE']
    try:
        data = defaults(bpy.data.filepath, scene.name, rigs, scene.render.fps/scene.render.fps_base)
        uid = str(scene.get('work_id') or scene.get('id') or '')
        if uid.startswith(('ART-VFX-', 'ART-SP-')) and not rigs:
            data.update(kind='animated', name=uid.replace('-', '_'))
        cfg.asset = data.pop('name')
        if bpy.data.filepath:
            source = Path(bpy.data.filepath).resolve()
            recipe = (source.parent / scene.get('poe_assembly', 'recipe.json')).resolve()
            if recipe.name.lower() == 'recipe.json' and recipe.is_file():
                cfg.recipe = str(recipe)
            else:
                cfg.recipe = ''
            cfg.restore_maps = False
        for key, value in data.items():
            setattr(cfg, key, value)
    except Exception as exc:
        JOB.status = '配方读取失败 ' + str(exc)
        JOB.failed = True
    for area in bpy.context.screen.areas if bpy.context.screen else ():
        if area.type == 'VIEW_3D':
            area.spaces.active.show_region_ui = True


class POE_OT_import(bpy.types.Operator, ImportHelper):
    bl_idname = 'poe_bridge.read'
    bl_label = '选择原生资源'
    filename_ext = ''
    filter_glob: StringProperty(default='*.zip;*.ao;*.sm;*.smd;*.fmt;b2p-manifest.json', options={'HIDDEN'})
    verify: BoolProperty(name='仅复检包', default=False)

    @classmethod
    def poll(cls, context):
        return JOB.proc is None

    def execute(self, context):
        try:
            begin_import(self.filepath, context.window_manager.poe_bridge, self.verify)
            self.report({'INFO'}, '转换已启动，请在侧栏 POE 查看进度')
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}


class POE_OT_unpack(bpy.types.Operator, ImportHelper):
    bl_idname = 'poe_bridge.unpack'
    bl_label = '解压编辑工程'
    bl_description = '核对并解压 project.zip，在新目录中准备预览和分层配方。只打开可信工程'
    filename_ext = '.zip'
    filter_glob: StringProperty(default='*.zip', options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return JOB.proc is None

    def execute(self, context):
        try:
            source = Path(bpy.path.abspath(self.filepath)).expanduser().resolve(strict=True)
            folder = new_folder(context.window_manager.poe_bridge, 'unpack')
            dest = folder / 'edit'
            JOB.start('unpack-project', folder, ['--input', source, '--out', dest], dest)
            return {'FINISHED'}
        except (OSError, ValueError, RuntimeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}


class POE_OT_recipe(bpy.types.Operator):
    bl_idname = 'poe_bridge.recipe'
    bl_label = '按配方处理分层工程'
    bl_description = '读取磁盘上已保存的各层工程与配方，不会写入当前场景'
    mode: EnumProperty(items=[('assemble','同步预览',''), ('export','导出配方',''), ('pack-project','打包编辑工程','')])

    @classmethod
    def poll(cls, context):
        return JOB.proc is None and bool(context.window_manager.poe_bridge.recipe)

    def execute(self, context):
        try:
            begin_recipe(context, self.mode)
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}


class POE_OT_export(bpy.types.Operator):
    bl_idname = 'poe_bridge.write'
    bl_label = '导出当前场景'
    bl_description = '使用侧栏中的设置导出场景副本，原工程不变'

    @classmethod
    def poll(cls, context):
        return JOB.proc is None and not context.scene.get('poe_assembly')

    def execute(self, context):
        try:
            begin_export(context)
            self.report({'INFO'}, '导出已启动，请在侧栏 POE 查看进度')
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}


class POE_OT_open(bpy.types.Operator):
    bl_idname = 'poe_bridge.open_result'
    bl_label = '在新窗口中编辑'
    bl_description = '在独立 Blender 窗口打开此工程，保留当前工作'
    index: IntProperty(min=0)

    def execute(self, context):
        try:
            path = JOB.projects[self.index]
            if not path.is_file():
                raise FileNotFoundError(path)
            subprocess.Popen([bpy.app.binary_path, '--disable-autoexec', str(path), '--python',
                              str(Path(__file__).resolve())], cwd=CWD, env={**os.environ, **child_environment()},
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            return {'FINISHED'}
        except (OSError, IndexError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}


class POE_PT_panel(bpy.types.Panel):
    bl_label = 'POE 1  ·  美术互转'
    bl_idname = 'POE_PT_panel'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'POE'

    def draw(self, context):
        cfg = context.window_manager.poe_bridge
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(cfg, 'output')
        row = layout.row(align=True)
        row.operator('poe_bridge.read', text='导入原生资源', icon='IMPORT').verify = False
        row.operator('poe_bridge.read', text='复检包', icon='CHECKMARK').verify = True
        layout.separator()
        group = layout.box()
        group.operator('poe_bridge.unpack', text='解压编辑工程 ZIP', icon='FILE_FOLDER')
        group.prop(cfg, 'recipe')
        if cfg.recipe:
            group.label(text='读取磁盘副本，先保存各层的修改')
            group.prop(cfg, 'restore_maps')
            row = group.row(align=True)
            row.operator('poe_bridge.recipe', text='同步预览', icon='PLAY').mode = 'assemble'
            row.operator('poe_bridge.recipe', text='配方导出', icon='EXPORT').mode = 'export'
            group.operator('poe_bridge.recipe', text='打包编辑工程').mode = 'pack-project'
        box = layout.box()
        box.enabled = not context.scene.get('poe_assembly')
        box.label(text='导出当前场景副本')
        for key in ('asset', 'mod', 'kind', 'material'):
            box.prop(cfg, key)
        if cfg.kind in ('rigged','effect'):
            box.prop_search(cfg, 'armature', bpy.data, 'objects')
            box.prop(cfg, 'actions')
            box.label(text='留空使用当前动作，多个动作以逗号分隔')
            box.prop(cfg, 'markers')
        if cfg.kind != 'static':
            box.prop(cfg, 'fps')
        if cfg.kind == 'animated':
            box.label(text={'auto':'不支持的材质会让整场退回纯色', 'preserve':'静态 PNG 直连，保留固定 UV',
                            'solid':'近似为纯色发光'}[cfg.material])
        box.operator('poe_bridge.write', text='导出原生 ZIP', icon='EXPORT')
        layout.prop(cfg, 'advanced', icon='TRIA_DOWN' if cfg.advanced else 'TRIA_RIGHT', emboss=False)
        if cfg.advanced:
            for key in (('root',) if cfg.kind=='animated' else ('root', 'art', 'meta')):
                layout.prop(cfg, key)
        layout.separator()
        status = layout.column()
        status.alert = JOB.failed or JOB.warning
        status.label(text=JOB.status[:80], icon='ERROR' if status.alert else ('TIME' if JOB.proc else 'INFO'))
        if JOB.folder:
            row = layout.row(align=True)
            folder = JOB.result if JOB.result and JOB.result.is_dir() else JOB.folder
            row.operator('wm.path_open', text='输出目录', icon='FILE_FOLDER').filepath = str(folder)
            row.operator('wm.path_open', text='任务日志', icon='TEXT').filepath = str(JOB.log)
        if JOB.projects:
            layout.label(text='在新窗口中预览' if JOB.operation == 'assemble' else '在新窗口中编辑')
            for i, path in enumerate(JOB.projects):
                layout.operator('poe_bridge.open_result', text=path.stem, icon='FILE_BLEND').index = i


def menu_import(self, context):
    self.layout.operator('poe_bridge.read', text='POE 1  ·  原生资源 / ZIP').verify = False
    self.layout.operator('poe_bridge.unpack', text='POE 1  ·  编辑工程 ZIP')


def menu_export(self, context):
    self.layout.operator('poe_bridge.write', text='POE 1  ·  按侧栏设置导出 ZIP')


CLASSES = (POE_PG_settings, POE_OT_import, POE_OT_unpack, POE_OT_recipe, POE_OT_export, POE_OT_open, POE_PT_panel)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.poe_bridge = PointerProperty(type=POE_PG_settings)
    bpy.types.TOPBAR_MT_file_import.append(menu_import)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)
    bpy.app.handlers.load_post.append(load_settings)
    load_settings(None)
    print('POE Studio ready', bpy.context.window_manager.poe_bridge.asset, flush=True)


def unregister():
    bpy.app.handlers.load_post.remove(load_settings)
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    del bpy.types.WindowManager.poe_bridge
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == '__main__':
    register()
