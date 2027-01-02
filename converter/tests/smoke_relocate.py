"""Move an unedited project ZIP and rebuild it without using the original .blend paths.

Run from the converter directory with a trusted project.zip and its original
import directory or native.zip. Requires Blender, B2P, AssetPipeline and Pillow.

    python -B -X utf8 tests/smoke_relocate.py --project project.zip --before first --out moved-test

The new output tree contains the relocated project, native package, CLI logs
and compare/report.json. Neither input is altered.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.bundles import resource_path
from vfxbridge.common import digest, dump, inside, load, run


def unpack(project: Path, folder: Path) -> None:
    """Copy files from a previously inspected ZIP to a fresh, self-contained tree."""
    folder.mkdir()
    with ZipFile(project) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            path = inside(folder, resource_path(entry.orig_filename))
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as src, path.open('xb') as dst:
                shutil.copyfileobj(src, dst)


def relocate(project: Path, before: Path, out: Path) -> None:
    def command(label, *args):
        print(label, flush=True)
        log = out / (label + '.log')
        run([sys.executable, '-B', '-X', 'utf8', '-m', 'vfxbridge', *args], log, cwd=ROOT, timeout=5400)
        return log

    def inspect(label, path, kind):
        result = load(command(label, 'inspect', '--input', path, '--json'))
        if not result['ok'] or result['kind'] != kind:
            raise ValueError(f'{path} 需要 {kind} 格式的完整包')
        return result

    if not project.is_file() or project.suffix.lower() != '.zip':
        raise ValueError('请指定 pack-project 生成的 project.zip')
    if before.is_dir() and out.is_relative_to(before):
        raise ValueError('输出目录不能位于原始输入目录内')
    out.mkdir(parents=True, exist_ok=False)
    print('Relocation test output', out, flush=True)
    moved = out / '移动 工程'
    rebuilt = out / 'rebuilt'
    native = rebuilt / 'native.zip'
    comparison = out / 'compare'
    source_hash = digest(project)
    info = inspect('inspect-project', project, 'project')
    unpack(project, moved)
    if inspect('inspect-moved', moved, 'project') != info:
        raise ValueError('搬迁后的工程清单与原包不一致')
    command('export', 'export', '--input', moved / 'recipe.json', '--out', rebuilt)
    packed = inspect('inspect-native', native, 'native')
    command('verify', 'verify', '--input', native)
    command('compare', 'compare', '--before', before, '--after', native, '--out', comparison)
    report = load(comparison / 'report.json')
    summary = report['summary']
    if (not report['ok'] or summary['passed'] != summary['assets'] or report['substeps'] != 2
            or packed['assets'] != info['assets'] or summary['passed'] != info['assets']):
        raise ValueError('工程层数、导出资产数或逐帧对照不一致')
    if digest(project) != source_hash or inspect('inspect-retained', moved, 'project') != info:
        raise ValueError('测试期间原工程包或搬迁后的文件发生了变化')
    dump(out / 'report.json', dict(ok=True, projectSha256=source_hash, project=info,
                                  nativeSha256=digest(native), native=packed, summary=summary))
    if summary.get('uncheckedHeaders'):
        print('旧报告有未覆盖的 DDS 头文件。请将 --before 改为原始 native.zip 重跑以核对。')
    print('Relocation OK', summary, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', required=True, type=Path, help='可信的编辑工程 ZIP')
    parser.add_argument('--before', required=True, type=Path, help='原始导入目录或原生 ZIP')
    parser.add_argument('--out', required=True, type=Path, help='必须是全新目录')
    args = parser.parse_args()
    relocate(args.project.expanduser().resolve(strict=True), args.before.expanduser().resolve(strict=True),
             args.out.expanduser().resolve())


if __name__ == '__main__':
    main()
