"""Build a LocalExile-Art source ZIP, never a client data or third-party tool bundle."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path, PurePosixPath
import stat
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'LocalExile-Art/'
REQUIRED = {'bridge.py', 'converter/vfxbridge/cli.py', 'converter/docs/guide.md', 'README.md',
            'LICENSE', 'tests/smoke_source.py', 'tools/source_archive.py'}
TEXT = {'.cmd', '.py', '.md', '.json', '.css', '.html', '.js', '.tsv', '.cs', '.csproj',
        '.in', '.txt', '.svg', '.yml', '.yaml'}


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def check_name(name):
    path = PurePosixPath(name)
    parts = {s.casefold() for s in path.parts}
    if (not name or name != path.as_posix() or path.is_absolute() or '\\' in name or ':' in name
            or parts & {'..', '.git', '.local', '__pycache__', '.venv', 'node_modules', 'handoff.md',
                        'bin', 'obj', 'previews', '.env', 'media'} or path.name.startswith('.env.')
            or name.startswith('public/art/spells/') or any(c in name for c in '\0\r\n')):
        raise ValueError(f'不可分发的路径 {name!r}')
    if name in ('LICENSE', '.gitattributes', '.gitignore') or path.name == '.gitignore':
        return
    if path.suffix.lower() in TEXT:
        return
    if name.startswith('public/art/') and path.suffix in ('.blend', '.png', '.jpg', '.webm'):
        return
    if name != '流放之路特效库合作开发协议.docx':
        raise ValueError(f'未审核的文件类型 {name}')


def check_names(names):
    seen = set()
    for name in names:
        check_name(name)
        if name.casefold() in seen:
            raise ValueError(f'重复文件 {name}')
        seen.add(name.casefold())
    missing = REQUIRED - set(names)
    if missing:
        raise ValueError(f'缺少源码 {sorted(missing)}')


def preview(archive, extra):
    """Use only known working tree files and an explicit list of untracked additions."""
    tracked = set(git('ls-files', '-z').decode('utf-8').strip('\0').split('\0'))
    additions = extra.read_text('utf-8-sig').splitlines()
    names = sorted([*tracked, *additions])
    check_names(names)
    with ZipFile(archive, 'x', ZIP_DEFLATED) as out:
        for name in names:
            path = ROOT / name
            if path.resolve(strict=True) != path or not path.is_file():
                raise ValueError(f'仅可打包仓库内的普通文件 {name}')
            if name not in tracked and path.suffix.lower() not in TEXT:
                raise ValueError(f'预览清单只允许新增源码和文档 {name}')
            data = path.read_bytes()
            if path.suffix.lower() in TEXT or path.name in ('LICENSE', '.gitattributes', '.gitignore'):
                data = data.replace(b'\r\n', b'\n')
                if path.suffix.lower() == '.cmd':
                    data = data.replace(b'\n', b'\r\n')
            item = ZipInfo(PREFIX + name)
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            out.writestr(item, data, compress_type=ZIP_DEFLATED)


def build(out, extra=None):
    out = out.expanduser().resolve()
    if out.exists():
        raise FileExistsError(f'请使用全新输出目录 {out}')
    out.parent.mkdir(parents=True, exist_ok=True)
    label = 'preview' if extra else git('rev-parse', '--short', 'HEAD').decode().strip()
    with TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp)/'source'
        stage.mkdir()
        archive = stage/f'LocalExile-Art-{label}.zip'
        if extra:
            preview(archive, extra)
        else:
            if git('status', '--porcelain', '--untracked-files=no'):
                raise ValueError('已跟踪文件有改动。正式源码包只从干净的 HEAD 生成')
            git('archive', '--format=zip', '--prefix='+PREFIX, '--output='+str(archive), 'HEAD')
        with ZipFile(archive) as zipped:
            names = []
            for info in zipped.infolist():
                if not info.filename.startswith(PREFIX) or stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError(f'路径或文件类型异常 {info.filename}')
                if not info.is_dir():
                    names.append(info.filename[len(PREFIX):])
            check_names(names)
            if zipped.testzip() is not None:
                raise ValueError('ZIP 内容校验失败')
        digest = sha256()
        with archive.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        row = f'{digest.hexdigest()}  {archive.name}'
        (stage/'SHA256SUMS.txt').write_text(row+'\n', encoding='ascii', newline='\n')
        if out.exists():
            raise FileExistsError(out)
        stage.rename(out)
    print(len(names), 'files', row)
    return out/archive.name


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path, help='全新目录，输出 ZIP 和 SHA256SUMS.txt')
    parser.add_argument('--preview-list', type=Path, help='仅限本地预演。改用工作树并逐行列出额外的未跟踪源码路径')
    args = parser.parse_args()
    build(args.out, args.preview_list)
