"""Local portable editing archive for synchronous effect recipes."""
from argparse import Namespace
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED
import zlib

from .assembly import _plan, assemble
from .common import digest, dump, inside, load
from .inspect_bundle import PREVIEW, PROJECT, RECIPE, inspect_archive, inspect_bundle


GUIDE = """在美术转换器的「包检查与解压」中选择 project.zip，解压到新目录，保留子目录结构。

1. 打开 preview/preview.blend，按空格播放。可以用大纲视图按层切换显示。
2. 打开根目录的单层 .blend，编辑后保存。重新打开同步预览即可读取修改。
3. 在“打开美术转换器”中选择 Blender / GLB → 原生包，输入根目录的 recipe.json。
   也可从 Blender 工作台的 POE 侧栏选择配方导出。配方读取已保存的各层。

这是 Blender 编辑工程包。它不含游戏客户端数据目录、外部程序、原始复合贴图留档或原生 ZIP。
仅保存当前工程中的已打包资源。请另外保留原始导入目录，用于复合贴图复用或往返检查。
请只打开可信的本地工程。转交前应另行检查素材授权、Blender 内嵌路径和自定义数据。
"""


def add_parser(sub):
    p = sub.add_parser('pack-project', help='将同步预览、分层工程和配方打成可解压编辑的工程 ZIP')
    p.add_argument('--input', required=True, type=Path, help='导入目录或 recipe.json，支持同步特效层')
    p.add_argument('--out', required=True, type=Path, help='新目录，输出 project.zip 与 report.json')
    p.set_defaults(handler=pack)
    p = sub.add_parser('unpack-project', help='检查编辑工程 ZIP 并解压到新目录，无需 Blender')
    p.add_argument('--input', required=True, type=Path, help='pack-project 生成的工程 ZIP')
    p.add_argument('--out', required=True, type=Path, help='全新目录，已有目录不会覆盖')
    p.add_argument('--json', action='store_true', help='输出 JSON，包含配方和预览的相对路径')
    p.set_defaults(handler=unpack)


def unpack_project(source, target):
    """Verify and copy from the same archive handle, then check the staged tree before publishing."""
    src = Path(source).expanduser().resolve(strict=True)
    out = Path(target).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f'输出路径已存在，请指定新目录 {out}')
    if src.suffix.lower() != '.zip' or not src.is_file():
        raise ValueError('请选择编辑工程 ZIP 文件')
    try:
        with ZipFile(src) as archive:
            if PROJECT not in archive.namelist():
                raise ValueError('缺少 project.json。原生包请用「原生资源 → Blender」导入')
            info = inspect_archive(archive)
            out.parent.mkdir(parents=True, exist_ok=True)
            if info['bytes'] + archive.getinfo(PROJECT).file_size > shutil.disk_usage(out.parent).free:
                raise ValueError('磁盘可用空间不足，无法解压编辑工程')
            with tempfile.TemporaryDirectory(dir=out.parent, prefix='.unpack-') as tmp:
                stage = Path(tmp) / 'edit'
                stage.mkdir()
                for entry in archive.infolist():
                    if entry.is_dir():
                        continue
                    dest = inside(stage, entry.filename)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source_file, dest.open('xb') as output:
                        shutil.copyfileobj(source_file, output, length=1024 * 1024)
                if inspect_bundle(stage) != info:
                    raise ValueError('解压后的工程与 ZIP 不一致')
                if out.exists() or out.is_symlink():
                    raise FileExistsError(f'输出路径已存在，请指定新目录 {out}')
                stage.rename(out)
    except (BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        raise ValueError(f'无法读取工程 ZIP {src.name}，{exc}') from exc
    return dict(info, recipe=RECIPE, preview=PREVIEW)


def unpack(args):
    result = unpack_project(args.input, args.out)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print('编辑工程已解压并复核', args.out, result['assets'], '层')
        print('同步预览', args.out / PREVIEW)
        print('导出配方', args.out / RECIPE)


def _write_checked(stage, files, dest):
    hashes = {f.relative_to(stage).as_posix(): digest(f) for f in files}
    dump(stage/'project.json', dict(schema='vfxbridge.project/1', files=hashes, preview='preview/preview.blend',
                                   recipe='recipe.json'))
    with ZipFile(dest, 'x', ZIP_DEFLATED, compresslevel=1) as archive:
        for name in [*hashes, 'project.json']:
            archive.write(stage/name, name)
    with ZipFile(dest) as archive:
        if archive.namelist() != [*hashes, 'project.json'] or archive.read('project.json') != (stage/'project.json').read_bytes():
            raise ValueError('工程包清单写入异常')
        for name, expected in hashes.items():
            h = hashlib.sha256()
            with archive.open(name) as f:
                for chunk in iter(lambda: f.read(1024*1024), b''):
                    h.update(chunk)
            if h.hexdigest() != expected:
                raise ValueError(f'工程包内容不符 {name}')
    return hashes


def pack(args):
    src = args.input.expanduser().resolve(strict=True)
    out = args.out.expanduser().resolve()
    if out.exists():
        raise FileExistsError(f'请指定新目录 {out}')
    if src.is_dir():
        src = inside(src, 'recipe.json')
    plan = _plan(src, src.parent)
    for row in plan['layers']:
        if row['source'] != row['name']+'.blend':
            raise ValueError('仅支持原始导入布局。各层须与 recipe.json 并列且文件名与资产名一致')
    out.mkdir(parents=True)
    report = dict(schema='vfxbridge.pack/1', ok=False, layers=len(plan['layers']))
    try:
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            temp = Path(tmp)
            stage = temp/'project'
            stage.mkdir()
            recipe = stage/'recipe.json'
            shutil.copyfile(src, recipe)
            files = [recipe]
            for row in plan['layers']:
                path = inside(stage, row['source'])
                shutil.copyfile(inside(src.parent, row['source']), path)
                if digest(path) != row['sha256']:
                    raise ValueError(f'复制时分层工程变化 {path.name}')
                files.append(path)
            preview = stage/'preview'
            try:
                assemble(Namespace(input=recipe, out=preview, require_packed=True))
            finally:
                if (preview/'blender.log').is_file():
                    shutil.copyfile(preview/'blender.log', out/'blender.log')
            info = load(preview/'report.json')
            if not info['ok'] or info['recipeSha256'] != plan['recipeSha256'] or _plan(src, src.parent) != plan:
                raise ValueError('打包期间配方或工程发生变化')
            guide = stage/'使用说明.txt'
            guide.write_text(GUIDE, 'utf-8-sig')
            files.extend([preview/'preview.blend', preview/'report.json', guide])
            archive = temp/'project.zip'
            report['files'] = _write_checked(stage, files, archive)
            inspect_bundle(archive)
            report['sha256'] = digest(archive)
            report['bytes'] = archive.stat().st_size
            archive.rename(out/'project.zip')
            report['ok'] = True
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        dump(out/'report.json', report)
    print('可编辑工程包', out/'project.zip', report['layers'], '层，解压整个目录后打开 preview/preview.blend')
