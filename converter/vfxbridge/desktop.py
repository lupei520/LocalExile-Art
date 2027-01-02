"""Desktop front end for bridge.py. Keep all conversion work in the CLI process."""
from pathlib import Path
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .settings import child_environment
from .assembly import is_preview
from .common import LOCAL, CWD, STATE, SCRIPTS, GALLERY, load, works, workfile
from .native import build_root, current

BG, PANEL, FIELD = '#101216', '#1a1d23', '#101318'
TEXT, MUTED, LIME, ERROR = '#f2f5f7', '#b1b8c5', '#c1f878', '#ffa594'
FONT = 'Microsoft YaHei UI'
TABS = {'import': '原生资源 → Blender', 'export': 'Blender / GLB → 原生包',
        'assemble': '多层同步预览', 'packages': '包检查与解压', 'gallery': '画廊作品'}
KINDS = {'静态模型': 'static', '已有骨骼': 'rigged', '骨骼特效': 'effect', '自动绑定骨骼': 'auto-rig',
         '无骨骼动画': 'animated'}
MATERIALS = {'自动处理': 'auto', '纯色': 'solid', '保留材质': 'preserve'}
NATIVE = ('.ao', '.sm', '.smd', '.fmt')


def local_path(value):
    p = Path(value.strip().strip('"')).expanduser()
    return p.resolve()


def fresh_folder(parent, src, mode):
    name = src.parent.name if src.name.lower() in ('b2p-manifest.json', 'recipe.json', 'native.zip', 'project.zip') else src.stem
    base = 'preview' if mode == 'assemble' else (name or 'artwork') + ('-editable' if mode in ('import', 'packages') else '-native')
    if mode == 'assemble' and not src.name:
        base = 'TideDial'
    target = parent / base
    i = 1
    while target.exists():
        i += 1
        target = parent / f'{base}-{i:02}'
    return target


def effect_recipe(path):
    """Offer a shortcut for effect-only imports. The CLI checks exact timing."""
    try:
        data = load(path)
    except (OSError, ValueError):
        return False
    assets = data.get('assets') if isinstance(data, dict) else None
    return (isinstance(assets, list) and bool(assets) and
            all(isinstance(a, dict) and a.get('kind') == 'effect' for a in assets))


def recipe_path(source):
    return source if source.name.lower() == 'recipe.json' else source / 'recipe.json'


def conversion_args(mode, src, out, root='', kind='', name='', material='自动处理', armature='', actions='', fps=''):
    if mode == 'assemble' and not src.strip():
        if not out.strip() or local_path(out).exists():
            raise ValueError('请为示例选择一个尚未创建的输出目录。')
        target = local_path(out)
        return ['demo', '--out', str(target)], target
    if not src.strip():
        raise ValueError('请先选择输入文件或目录。')
    source = local_path(src)
    if not source.exists():
        raise ValueError(f'找不到输入文件或目录\n{source}')
    if mode == 'inspect':
        return ['inspect', '--input', str(source)], None
    if mode in ('verify','roundtrip'):
        if not ((source.is_dir() and (source/'b2p-manifest.json').is_file()) or
                (source.is_file() and (source.suffix.lower() == '.zip' or source.name.lower() == 'b2p-manifest.json'))):
            raise ValueError('复检请选择 ZIP、原生包目录或 b2p-manifest.json。')
        if mode == 'verify':
            return ['verify', '--input', str(source)], None
    if not out.strip():
        raise ValueError('请填写新建的输出目录。')
    target = local_path(out)
    if target.exists():
        raise ValueError('输出路径已存在。请更换目录名，或用「选择位置」自动生成新名称。')
    args = [mode, '--input', str(source), '--out', str(target)]
    ext = source.suffix.lower()
    if mode == 'roundtrip':
        return args, target
    if mode == 'unpack-project':
        if not source.is_file() or ext != '.zip':
            raise ValueError('解压请选择编辑工程 ZIP，原生包请用导入功能。')
    elif mode == 'import':
        if source.is_dir():
            if not (source / 'b2p-manifest.json').is_file():
                raise ValueError('请选择含 b2p-manifest.json 的原生包目录。')
        elif ext in NATIVE:
            if root.strip():
                folder = local_path(root)
                if not folder.is_dir() or not source.is_relative_to(folder):
                    raise ValueError('资源根目录必须包含所选文件，请检查路径或留空自动推断。')
                args.extend(['--root', str(folder)])
        elif ext != '.zip' and source.name.lower() != 'b2p-manifest.json':
            raise ValueError('请选择原生文件、画廊 ZIP 包或 b2p-manifest.json。')
    elif mode == 'assemble':
        if not recipe_path(source).is_file() or not effect_recipe(recipe_path(source)):
            raise ValueError('同步预览需要全为 effect 的导入目录或 recipe.json。混合包请分别打开工程。')
        if source.drive.casefold() != target.drive.casefold():
            raise ValueError('预览使用相对链接。请选择与导入工程同盘的新目录。')
    elif mode == 'export':
        if not source.is_file() or ext not in ('.blend', '.glb', '.json'):
            raise ValueError('请选择 .blend、.glb 或配方 JSON。')
        if source.name.lower() == 'b2p-manifest.json':
            raise ValueError('这是原生包清单。请切换到导入，或选择 recipe.json 配方。')
        if is_preview(source):
            raise ValueError('这是链接预览。请编辑并保存各层工程，再选择导入目录的 recipe.json 导出完整原生包。')
        if ext != '.json':
            if ext == '.glb' and KINDS[kind] in ('auto-rig','animated'):
                raise ValueError('GLB 不支持自动绑定和无骨骼动画，请选择其他类型。')
            if not re.fullmatch('[a-zA-Z0-9_]+', name):
                raise ValueError('请填写资产名，只能使用英文字母、数字和下划线。')
            args.extend(['--kind', KINDS[kind], '--name', name, '--material-mode', MATERIALS[material]])
            if KINDS[kind] != 'static' and ext == '.blend':
                if KINDS[kind] in ('rigged','effect'):
                    if armature:
                        args.extend(['--armature', armature])
                    if actions:
                        args.extend(['--actions', actions.replace('，', ',')])
                if fps and KINDS[kind] in ('rigged','effect','animated'):
                    if not fps.isdecimal() or not 1 <= int(fps) <= 255:
                        raise ValueError('采样帧率应为 1 至 255 的整数。')
                    args.extend(['--fps', fps])
    else:
        raise ValueError('未识别的转换方向。')
    return args, target


def execute(args, events):
    # pythonw has no console streams. Use its sibling interpreter for a UTF-8 pipe.
    python = Path(sys.executable)
    if python.name.lower() == 'pythonw.exe':
        python = python.with_name('python.exe')
    cmd = [str(python), '-B', '-u', '-X', 'utf8', str(SCRIPTS / '__main__.py'), *args]
    try:
        with subprocess.Popen(cmd, cwd=CWD, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding='utf-8', errors='replace',
                              env=dict({**os.environ, **child_environment()}, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1'),
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
            for line in proc.stdout:
                events.put(line.rstrip())
            events.put(proc.wait())
    except OSError as exc:
        events.put(str(exc))
        events.put(-1)


class Converter:
    def __init__(self, window):
        self.window = window
        window.title('LocalExile-Art  ·  美术转换器')
        window.configure(bg=BG)
        window.option_add('*Font', (FONT, 10))
        window.option_add('*TCombobox*Listbox.font', (FONT, 10))
        style = ttk.Style(window)
        style.theme_use('clam')
        style.configure('TCombobox', padding=6, fieldbackground=FIELD, foreground=TEXT,
                        bordercolor='#393e47', arrowcolor=TEXT, background=PANEL)
        style.map('TCombobox', fieldbackground=[('readonly', FIELD)],
                  selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', TEXT)])
        style.configure('Horizontal.TProgressbar', background=LIME, troughcolor='#363b44',
                        borderwidth=0, lightcolor=LIME, darkcolor=LIME, thickness=4)
        self.events = queue.Queue()
        self.running = False
        self.result = None
        self.preview_file = None
        self.mode = ''
        self.state = {m: {} for m in TABS}
        self.parent = LOCAL / 'conversions'
        self.inputs = {key: tk.StringVar(window) for key in ('src','out','root','kind','name','material','work','op','armature','actions','fps')}
        self.inputs['kind'].set('静态模型')
        self.inputs['material'].set('自动处理')
        self.inputs['op'].set('构建并回读')
        self.lockables = []
        self.tabs = {}
        self.work_ids = {}
        self.tasks = {'构建并回读':'build', '复检当前包':'verify'}
        body = tk.Frame(window, bg=BG, padx=25, pady=20)
        body.pack(fill='both', expand=True)
        head = tk.Frame(body, bg=BG)
        head.pack(fill='x')
        self.label(head, 'LocalExile-Art', LIME, 15, True).pack(side='left')
        self.label(head, '   美术转换器', TEXT, 15, True).pack(side='left')
        self.button(head, '检查工具环境', lambda: self.start('check')).pack(side='right')
        self.button(head, 'Blender 工作台', self.open_studio).pack(side='right', padx=8)
        self.verify = self.button(head, '仅复检原生包', lambda: self.start('verify'))
        tabs = tk.Frame(body, bg=BG)
        tabs.pack(fill='x', pady=(18, 10))
        for i, (mode, title) in enumerate(TABS.items()):
            if mode == 'gallery' and not GALLERY:
                continue
            tab = self.button(tabs, title, lambda m=mode: self.switch(m))
            tab.grid(row=0, column=i, sticky='ew', padx=(0, 5 if i < len(TABS) - 1 else 0))
            tabs.columnconfigure(i, weight=1)
            self.tabs[mode] = tab
        self.form = tk.Frame(body, bg=PANEL, padx=15, pady=10)
        self.form.pack(fill='x')
        self.form.columnconfigure(1, weight=1)
        self.note = self.label(self.form, '', MUTED)
        self.note.grid(row=0, column=0, columnspan=4, sticky='w', pady=(0, 7))
        self.source = self.entry_row(1, '输入文件', 'src')
        self.pick = self.button(self.form, '选择文件', self.choose_source)
        self.pick.grid(row=1, column=2, padx=(7, 0))
        self.folder = self.button(self.form, '原生包目录', lambda: self.choose_source(True))
        self.folder.grid(row=1, column=3, padx=(7, 0))
        self.root = self.entry_row(2, '资源根目录', 'root')
        self.root_button = self.button(self.form, '选择目录', self.choose_root)
        self.root_button.grid(row=2, column=2, padx=(7, 0))
        self.options = tk.Frame(self.form, bg=PANEL)
        self.options.grid(row=2, column=0, columnspan=4, sticky='ew', pady=5)
        self.label(self.options, '资产类型', width=10).pack(side='left')
        self.kinds = self.combo(self.options, 'kind', KINDS, 13)
        self.kinds.pack(side='left')
        self.label(self.options, '  资产名  ').pack(side='left')
        self.entry(self.options, 'name').pack(side='left', fill='x', expand=True, ipady=6)
        self.label(self.options, '  材质  ').pack(side='left')
        self.combo(self.options, 'material', MATERIALS, 10).pack(side='left')
        self.rig = tk.Frame(self.form, bg=PANEL)
        self.rig.grid(row=5, column=0, columnspan=4, sticky='ew', pady=(6,0))
        self.bones = tk.Frame(self.rig, bg=PANEL)
        self.bones.pack(side='left', fill='x', expand=True)
        for key, text in [('armature','骨架名'), ('actions','动作名（逗号分隔）'), ('fps','采样帧率')]:
            group = self.bones if key != 'fps' else self.rig
            self.label(group, text).pack(side='left', padx=(0,5))
            self.entry(group, key).pack(side='left', fill='x', expand=True, padx=(0,10), ipady=5)
        self.recipe = tk.Frame(self.form, bg=PANEL)
        self.recipe.grid(row=2, column=0, columnspan=4, sticky='w', pady=9)
        self.label(self.recipe, '按 JSON 配方导出。', LIME).pack(side='left')
        self.restore_maps = tk.BooleanVar(window, False)
        self.reuse = tk.Checkbutton(self.recipe, text='复用原始 NormalGlossAO 贴图（需要导入留档）',
                    variable=self.restore_maps, bg=PANEL, fg=TEXT, selectcolor=FIELD,
                    activebackground=PANEL, activeforeground=LIME, bd=0)
        self.reuse.pack(side='left')
        self.lockables.append(self.reuse)
        self.recipe_preview = self.button(self.recipe, '多层同步预览', self.preview_setup)
        self.output = self.entry_row(3, '输出目录', 'out')
        self.dest = self.button(self.form, '选择位置', self.choose_parent)
        self.dest.grid(row=3, column=2, padx=(7, 0))
        self.roundtrip = self.button(self.form, '完整往返检查', lambda: self.start('roundtrip'))
        self.roundtrip.grid(row=3, column=3, padx=(7, 0))
        self.pack_project = self.button(self.form, '打包编辑工程', lambda: self.start('pack-project'))
        self.pack_project.grid(row=3, column=3, padx=(7, 0))
        self.unpack = self.button(self.form, '解压编辑工程', lambda: self.start('unpack-project'))
        self.unpack.grid(row=3, column=3, padx=(7, 0))
        self.gallery = tk.Frame(self.form, bg=PANEL)
        self.gallery.grid(row=1, column=0, rowspan=3, columnspan=4, sticky='ew', pady=10)
        self.label(self.gallery, '画廊作品', width=10).pack(side='left')
        self.work = self.combo(self.gallery, 'work', [], 30)
        self.work.pack(side='left', fill='x', expand=True)
        self.combo(self.gallery, 'op', self.tasks, 14).pack(side='left', padx=8)
        self.button(self.gallery, '刷新', self.load_works).pack(side='left')
        self.hint = self.label(self.form, '', MUTED, 9)
        self.hint.grid(row=4, column=0, columnspan=4, sticky='w', pady=(6,0))
        actions = tk.Frame(body, bg=BG)
        actions.pack(fill='x', pady=(14,12))
        self.go = self.button(actions, '开始转换', self.start)
        self.go.configure(bg=LIME, fg=BG, activebackground='#deffb0', activeforeground=BG)
        self.go.pack(side='right')
        self.open = self.button(actions, '打开目录', self.open_result, lock=False)
        self.open.pack(side='right', padx=8)
        self.open.configure(state='disabled')
        self.follow = self.button(actions, '用配方导出', self.follow_up)
        self.preview = self.button(actions, '多层同步预览', self.preview_setup)
        self.status = self.label(actions, '就绪', MUTED)
        self.status.pack(side='left')
        self.progress = ttk.Progressbar(body, mode='indeterminate')
        self.progress.pack(fill='x')
        self.label(body, '任务日志', TEXT, 10, True).pack(anchor='w', pady=(12,6))
        logs = tk.Frame(body, bg=FIELD)
        logs.pack(fill='both', expand=True)
        self.log = tk.Text(logs, bg=FIELD, fg='#d6dde8', selectbackground='#3b5263', height=9, width=75,
                           font=('Consolas', 10), spacing1=2, wrap='char', bd=0, padx=12, pady=8, state='disabled')
        scroll = ttk.Scrollbar(logs, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.log.pack(fill='both', expand=True)
        self.inputs['src'].trace_add('write', self.source_changed)
        self.inputs['kind'].trace_add('write', self.update_rig)
        self.switch('import')
        self.write('选择转换方向和素材。所有任务在本机离线执行，转换结果写入新目录。')
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.update_idletasks()
        window.minsize(max(760,window.winfo_reqwidth()), window.winfo_reqheight()-65)
        window.geometry(f'{max(850,window.winfo_reqwidth())}x{max(610,window.winfo_reqheight())}')

    def label(self, parent, text, color=TEXT, size=10, bold=False, **kw):
        return tk.Label(parent, text=text, bg=parent['bg'], fg=color, anchor='w',
                        font=(FONT,size,'bold' if bold else 'normal'), **kw)

    def button(self, parent, text, command, lock=True):
        b = tk.Button(parent, text=text, command=command, bg='#2c313a', fg=TEXT, bd=0,
                      activebackground='#424b58', activeforeground=TEXT, padx=14, pady=7, cursor='hand2')
        if lock:
            self.lockables.append(b)
        return b

    def entry(self, parent, key):
        w = tk.Entry(parent, textvariable=self.inputs[key], width=14, bg=FIELD, fg=TEXT,
                     disabledbackground=FIELD, insertbackground=TEXT, relief='flat', highlightthickness=1,
                     highlightbackground='#343a44', highlightcolor=LIME)
        self.lockables.append(w)
        return w

    def entry_row(self, row, text, key):
        label = self.label(self.form, text, width=10)
        label.grid(row=row, column=0, sticky='w')
        w = self.entry(self.form, key)
        w.grid(row=row, column=1, sticky='ew', ipady=6, pady=5)
        return label, w

    def combo(self, parent, key, choices, width):
        w = ttk.Combobox(parent, textvariable=self.inputs[key], state='readonly', width=width, values=list(choices))
        self.lockables.append(w)
        return w

    def get(self, key):
        return self.inputs[key].get().strip()

    def switch(self, mode):
        if self.mode == mode:
            return
        if self.mode:
            self.state[self.mode] = {key:self.get(key) for key in ('src','out','root','name')}
        self.mode = mode
        for m, b in self.tabs.items():
            b.configure(bg='#2d3b24' if m == mode else PANEL, fg=LIME if m == mode else MUTED)
        self.note.configure(text={
            'import':'导入原生文件、画廊 ZIP 或 B2P 清单，近似还原为可编辑工程。',
            'export':'选择 .blend、.glb 或 recipe.json。单文件请按工程中的实际绑定方式选择类型。',
            'assemble':'选择同一特效的导入目录或 recipe.json。各层须共用帧率、单个动作和时间范围。',
            'packages':'核对原生包或编辑工程包的清单、文件和 SHA-256。只检查时无需填写输出目录。',
            'gallery':'从已有原创工程构建原生包和回读预览，或校验已构建的文件。',
        }[mode])
        self.go.configure(text={'import':'导入 Blender', 'export':'导出原生包', 'assemble':'生成同步预览',
                                'packages':'检查完整性', 'gallery':'执行任务'}[mode])
        for w in (*self.source, self.pick, *self.output, self.dest):
            w.grid_remove() if mode == 'gallery' else w.grid()
        self.folder.configure(text={'assemble':'导入目录', 'packages':'包目录'}.get(mode, '原生包目录'))
        self.folder.grid() if mode in ('import', 'assemble', 'packages') else self.folder.grid_remove()
        self.unpack.grid() if mode == 'packages' else self.unpack.grid_remove()
        self.verify.pack(side='right', padx=8) if mode == 'import' else self.verify.pack_forget()
        self.roundtrip.grid() if mode == 'import' else self.roundtrip.grid_remove()
        self.pack_project.grid() if mode == 'assemble' else self.pack_project.grid_remove()
        self.gallery.grid() if mode == 'gallery' else self.gallery.grid_remove()
        for key in ('src', 'out', 'root', 'name'):
            if key != 'out' or key in self.state[mode]:
                self.inputs[key].set(self.state[mode].get(key, ''))
        if mode == 'gallery':
            self.load_works()
        self.follow.pack_forget()
        self.preview.pack_forget()

    def update_rig(self, *_):
        ext = Path(self.get('src').strip('"')).suffix.lower()
        kind = KINDS.get(self.get('kind'))
        if self.mode == 'export' and ext == '.blend' and kind in ('rigged','effect','animated'):
            self.rig.grid()
            if kind == 'animated':
                self.bones.pack_forget()
            elif not self.bones.winfo_manager():
                self.bones.pack(side='left', fill='x', expand=True, before=self.rig.pack_slaves()[0])
        else:
            self.rig.grid_remove()
        if self.mode == 'export' and ext == '.blend':
            self.hint.configure(text=self.export_hint())

    def export_hint(self):
        if KINDS.get(self.get('kind')) == 'animated':
            return '帧率留空沿用场景。保留材质支持直连 PNG 与固定 UV。自动处理不支持时将整场转为纯色。'
        return '新目录包含 native.zip、payload 与清单。骨架和动作可留空，默认按 30 帧采样。'

    def source_changed(self, *_):
        self.update_rig()
        self.restore_maps.set(False)
        self.recipe_preview.pack_forget()
        self.preview.pack_forget()
        self.follow.pack_forget()
        self.preview_file = None
        raw = self.get('src').strip('"')
        src = Path(raw)
        ext = src.suffix.lower()
        for w in (*self.root, self.root_button, self.options, self.recipe):
            w.grid_remove()
        if self.mode == 'gallery':
            self.hint.configure(text='输出按作品 ID 分开保存到 .local/bridge/builds/，复检只读取当前版本。')
            return
        parent = self.parent
        if self.mode == 'import':
            if not raw or ext in NATIVE:
                for w in (*self.root, self.root_button):
                    w.grid()
                hint = '根目录可留空自动推断，或指定包含 Art 和 Metadata 的目录。输出至新目录。'
            else:
                hint = '导入可直接编辑。完整往返检查会重新导出、回读并逐帧对照，耗时较长。'
        elif self.mode == 'assemble':
            self.go.configure(text='生成同步预览' if raw else '生成双层示例')
            if raw:
                self.pack_project.grid()
                parent = recipe_path(src).parent
                hint = '同步预览链接各层。打包编辑工程会将分层副本、预览与配方一起写入 project.zip。'
            else:
                self.pack_project.grid_remove()
                hint = '初次使用可留空输入，生成「潮汐星盘」双层工程、同步预览和编辑包。只需要 Blender。'
        elif self.mode == 'packages':
            hint = 'project.zip 可解压为可编辑工程。native.zip 请从「原生资源 → Blender」导入。只打开可信工程。'
        else:
            if ext == '.json':
                self.recipe.grid()
                if src.name.lower() == 'recipe.json' and effect_recipe(src):
                    self.recipe_preview.pack(side='left', padx=8)
            else:
                self.options.grid()
                self.kinds.configure(values=list(KINDS)[:3] if ext == '.glb' else list(KINDS))
                if ext == '.glb' and KINDS.get(self.get('kind')) in ('auto-rig','animated'):
                    self.inputs['kind'].set('静态模型')
                self.inputs['name'].set(re.sub('[^A-Za-z0-9_]+', '_', src.stem).strip('_') or ('artwork' if raw else ''))
            hint = self.export_hint()
        self.hint.configure(text=hint)
        self.inputs['out'].set(str(fresh_folder(parent, src, self.mode)) if raw or self.mode == 'assemble' else '')
        self.window.after_idle(lambda: self.output[1].xview_moveto(1))

    def choose_source(self, directory=False):
        if directory:
            filename = {'assemble':'recipe.json', 'packages':'project.json 或 b2p-manifest.json'}.get(self.mode, 'b2p-manifest.json')
            path = filedialog.askdirectory(parent=self.window, title=f'选择含 {filename} 的目录', mustexist=True)
        else:
            patterns = {'import': ('原生资源', '*.zip *.ao *.sm *.smd *.fmt b2p-manifest.json'),
                        'packages': ('资源包或清单', '*.zip project.json b2p-manifest.json'),
                        'export': ('工程与配方', '*.blend *.glb *.json'),
                        'assemble': ('导入配方', 'recipe.json')}[self.mode]
            path = filedialog.askopenfilename(parent=self.window, title='选择输入文件', filetypes=[patterns, ('所有文件','*.*')])
        if path:
            self.inputs['root'].set('')
            self.inputs['src'].set(str(Path(path)))
            self.source[1].xview_moveto(1)

    def choose_root(self):
        path = filedialog.askdirectory(parent=self.window, title='选择资源根目录', mustexist=True)
        if path:
            self.inputs['root'].set(str(Path(path)))

    def choose_parent(self):
        path = filedialog.askdirectory(parent=self.window, title='选择保存位置，转换时会在此新建子目录')
        if path:
            if self.mode != 'assemble':
                self.parent = Path(path)
            self.inputs['out'].set(str(fresh_folder(Path(path), Path(self.get('src')), self.mode)))
            self.output[1].xview_moveto(1)

    def load_works(self):
        self.work_ids.clear()
        try:
            for uid, work in works().items():
                if workfile(work).is_file():
                    built = (build_root(uid)/'current.json').is_file()
                    title = uid + '  ·  ' + work['titleZh'] + ('  ·  已构建' if built else '')
                    self.work_ids[title] = uid
        except Exception as exc:
            self.write(f'无法读取作品列表  {exc}')
        self.work.configure(values=list(self.work_ids))
        if self.get('work') not in self.work_ids:
            self.inputs['work'].set(next(iter(self.work_ids), '暂无已有工程'))

    def write(self, message):
        self.log.configure(state='normal')
        self.log.insert('end', message + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def start(self, op=None):
        if self.running:
            return
        try:
            if op == 'check':
                args, dest = ['check'], None
            elif self.mode == 'packages':
                args, dest = conversion_args(op or 'inspect', self.get('src'), self.get('out'))
            elif op in ('verify', 'roundtrip'):
                args, dest = conversion_args(op, self.get('src'), self.get('out'))
            elif op == 'pack-project':
                if not self.get('src'):
                    raise ValueError('请先选择分层工程目录或配方。')
                args, dest = conversion_args('assemble', self.get('src'), self.get('out'))
                args[0] = 'pack-project'
            elif self.mode == 'gallery':
                uid = self.work_ids.get(self.get('work'))
                if not uid:
                    raise ValueError('尚未找到可用的画廊工程。')
                args = [self.tasks[self.get('op')], uid]
                dest = build_root(uid) if args[0] == 'verify' else STATE / 'builds' / uid
                if args[0] == 'verify' and not (dest/'current.json').exists():
                    raise ValueError('请先构建这件作品，再执行复检。')
            else:
                args, dest = conversion_args(self.mode, **{k:self.get(k) for k in ('src','out','root','kind','name','material','armature','actions','fps')})
                if self.mode == 'export' and self.restore_maps.get():
                    args.append('--restore-normal-maps')
        except (OSError, ValueError) as exc:
            messagebox.showwarning('请检查输入', str(exc), parent=self.window)
            return
        self.args = args
        self.result = dest
        self.preview_file = None
        self.running = True
        self.started = time.monotonic()
        self.follow.pack_forget()
        self.preview.pack_forget()
        self.open.configure(state='disabled')
        for widget in self.lockables:
            widget.configure(state='disabled')
        self.progress.start(15)
        self.write('\n' + time.strftime('%H:%M:%S') + '   ' + subprocess.list2cmdline(['python', 'bridge.py', *args]))
        threading.Thread(target=execute, args=(args,self.events), daemon=True).start()
        self.poll()

    def poll(self):
        elapsed = int(time.monotonic() - self.started)
        label = {'check':'检查工具环境', 'import':'还原工程', 'export':'导出原生包', 'assemble':'生成同步预览',
                 'demo':'生成双层示例',
                 'build':'构建并回读', 'verify':'复检原生包', 'roundtrip':'完整往返检查',
                 'inspect':'检查完整性', 'unpack-project':'解压编辑工程', 'pack-project':'打包编辑工程'}[self.args[0]]
        self.status.configure(text=f'{label}中  ·  {elapsed} 秒', fg=LIME)
        for _ in range(100):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if isinstance(event, int):
                self.finished(event, elapsed)
                return
            self.write(event)
        self.window.after(150, self.poll)

    def finished(self, code, elapsed):
        self.running = False
        self.progress.stop()
        for w in self.lockables:
            w.configure(state='readonly' if isinstance(w, ttk.Combobox) else 'normal')
        action = self.args[0]
        if action in ('build', 'verify') and '--input' not in self.args and not code:
            try:
                self.result = current(self.args[1])
            except (OSError, KeyError, ValueError):
                pass
            self.load_works()
            selected = next((key for key, uid in self.work_ids.items() if uid == self.args[1]), '')
            self.inputs['work'].set(selected)
        if self.result and self.result.is_dir():
            self.open.configure(state='normal')
            self.write(f'任务目录  {self.result}')
        if action == 'pack-project' and not code:
            self.write('编辑工程包已生成。可以检查并解压到新目录。')
            self.follow.configure(text='检查与解压此包')
            self.follow.pack(side='right')
        if action == 'roundtrip' and (self.result/'report.json').is_file():
            summary = load(self.result/'report.json')['summary']
            self.write(f"通过 {summary['passed']} / {summary['assets']} 项，检查 {summary['corners']:,} 个角点、"
                       f"{summary['samples']:,} 个分层采样时刻。详见输出目录中的 对照报告.md。")
            if (self.result/'first/recipe.json').is_file():
                self.follow.configure(text='使用首次导入的配方')
                self.follow.pack(side='right')
        if not code and action in ('import','export','assemble','unpack-project','demo'):
            self.follow.configure(text='回读此包' if action == 'export' else '用配方导出')
            self.follow.pack(side='right')
            if action in ('assemble','unpack-project','demo') or (action == 'import' and effect_recipe(self.result / 'recipe.json')):
                if action == 'assemble':
                    self.preview_file = self.result / 'preview.blend'
                elif action in ('unpack-project', 'demo'):
                    self.preview_file = self.result / 'preview/preview.blend'
                self.preview.configure(text='打开同步预览' if self.preview_file else '多层同步预览')
                self.preview.pack(side='right', padx=8)
        result = f'失败 · 退出码 {code}，请查看日志' if code else '任务完成'
        fallback = self.result / 'baked/bake.json' if self.result and action == 'export' and not code else None
        degraded = fallback and fallback.is_file() and load(fallback).get('materialFallback')
        if degraded:
            result = '任务完成，材质已转为纯色'
            self.write(str(degraded))
        self.status.configure(text=f'{result}  ·  {elapsed} 秒', fg=ERROR if code or degraded else LIME)
        self.write(result)
        self.window.bell()

    def follow_up(self):
        action = self.args[0]
        if action == 'pack-project':
            self.switch('packages')
            self.inputs['src'].set(str(self.result / 'project.zip'))
            self.source[1].xview_moveto(1)
            return
        if action == 'roundtrip':
            source = self.result/'first/recipe.json'
        elif action == 'demo':
            source = self.result/'source/recipe.json'
        elif action == 'assemble':
            source = recipe_path(Path(self.args[2]))
        else:
            source = self.result / ('native.zip' if action == 'export' else 'recipe.json')
        self.switch('import' if action == 'export' else 'export')
        self.inputs['src'].set(str(source))
        self.source[1].xview_moveto(1)

    def preview_setup(self):
        if self.mode in ('assemble', 'packages'):
            self.open_studio()
            return
        source = self.result / 'recipe.json' if self.mode == 'import' else local_path(self.get('src'))
        self.switch('assemble')
        self.inputs['src'].set(str(source))
        self.source[1].xview_moveto(1)

    def open_result(self):
        try:
            if not self.result.is_dir():
                raise FileNotFoundError(f'未找到目录 {self.result}')
            if os.name == 'nt':
                os.startfile(self.result)
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(self.result)])
        except OSError as exc:
            messagebox.showwarning('无法打开目录', str(exc), parent=self.window)

    def open_studio(self):
        from .studio_launch import launch
        try:
            source = None
            if self.mode == 'export' and self.get('src').strip('"').lower().endswith('.blend'):
                source = local_path(self.get('src'))
            elif self.mode in ('assemble', 'packages') and self.preview_file:
                source = self.preview_file
            elif self.mode == 'import' and self.result and (self.result/'recipe.json').is_file():
                sources = list(self.result.glob('*.blend'))
                if len(sources) == 1:
                    source = sources[0]
                elif sources:
                    source = filedialog.askopenfilename(parent=self.window, initialdir=self.result,
                                title='选择要编辑的工程', filetypes=[('Blender','*.blend')])
                    if not source:
                        return
            launch(source, detached=True)
        except (OSError, ValueError) as exc:
            messagebox.showwarning('工作台启动失败', str(exc), parent=self.window)

    def close(self):
        if self.running:
            messagebox.showinfo('任务仍在执行', '请等任务完成后再关闭，避免中断写入。', parent=self.window)
        else:
            self.window.destroy()


def main(check=False):
    window = tk.Tk()
    if check:
        window.withdraw()
    try:
        app = Converter(window)
        if check:
            for tab in app.tabs:
                app.switch(tab)
                window.update_idletasks()
            print('Converter ready', len(app.work_ids))
            window.destroy()
            return
    except Exception as exc:
        if check:
            raise
        messagebox.showerror('美术转换器启动失败', str(exc), parent=window)
        window.destroy()
        raise
    window.mainloop()


if __name__ == '__main__':
    main('--check-ui' in sys.argv)
