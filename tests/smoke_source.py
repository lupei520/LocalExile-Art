"""Check the unpacked LocalExile-Art source, without reading a user's library or game content."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_layout():
    for name in ('LICENSE', 'bridge.py', 'gallery.py', 'converter/requirements.txt',
                 'converter/启动Blender工作台.cmd', 'converter/打开美术转换器.cmd',
                 'converter/vfxbridge/__main__.py', 'converter/examples/tide_dial.py',
                 'converter/docs/guide.md', 'converter/tests/test_workflows.py'):
        require((ROOT/name).is_file(), f'源码缺少 {name}')
    for doc in [ROOT/'README.md', *sorted((ROOT/'converter/docs').glob('*.md'))]:
        for link in re.findall(r'\]\(([^)]+)\)', doc.read_text('utf-8-sig')):
            url = urlsplit(link.strip('<>'))
            if not url.scheme and url.path:
                path = (doc.parent/unquote(url.path)).resolve()
                require(path.is_relative_to(ROOT) and path.exists(), f'{doc.name} 链接异常 {link}')


def smoke(folder, demo=False, native=False):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('EXILE_', 'PYTHONPATH', 'PYTHONHOME')) and key != 'LOCAL_EXILE_ROOT'}
    missing = str(folder/'absent')
    config = {key: missing for key in ('EXILE_B2P', 'EXILE_SHAPER', 'EXILE_PIPELINE', 'BLENDER_EXE', 'FFMPEG_EXE')}
    config['EXILE_HOME'] = './临时输出'
    config_file = folder/'本机测试.json'
    env.update(EXILE_CONFIG=str(config_file), PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1')

    def run(*args, bare=False, capture=False, cwd=ROOT):
        cmd = [sys.executable, '-B', '-X', 'utf8', *(['-S'] if bare else []), *map(str, args)]
        return subprocess.run(cmd, cwd=cwd, env=env, check=True, timeout=900,
                              stdout=subprocess.PIPE if capture else None, encoding='utf-8').stdout

    def bridge(*args, **kwargs):
        return run(ROOT/'bridge.py', *args, cwd=folder, **kwargs)

    config_file.write_text(json.dumps(config), encoding='utf-8')
    print('标准库测试，外部工具路径均已隔离', flush=True)
    for suite in (['-s', 'tests'], ['-s', 'converter/tests', '-t', 'converter']):
        run('-m', 'unittest', 'discover', *suite, '-q', bare=True)
    run('-m', 'converter.vfxbridge', '--version', bare=True)
    # Even a missing gallery or a change of working directory must not prevent inspection.
    config['EXILE_ART_ROOT'] = missing
    if demo or native:
        sys.path.insert(0, str(ROOT))
        from converter.vfxbridge import settings
        config.update(BLENDER_EXE=str(settings.BLENDER))
        if native:
            config.update(EXILE_B2P=str(settings.B2P), EXILE_PIPELINE=str(settings.PIPELINE))
    config_file.write_text(json.dumps(config), encoding='utf-8')
    env['EXILE_CONFIG'] = config_file.name
    info = json.loads(bridge('check', '--require', 'inspect', '--json', capture=True, bare=True))
    require(info['ok'] and not info['dependencies']['EXILE_ART_ROOT']['ok'], '未隔离画廊')
    require(Path(info['workspace']) == folder/'临时输出', '配置文件相对路径解析错误')
    if not demo and not native:
        return
    bridge('demo', '--out', '双层 示例', bare=True)
    archive = '双层 示例/project/project.zip'
    info = json.loads(bridge('inspect', '--input', archive, '--json', capture=True, bare=True))
    require(info['kind'] == 'project' and info['assets'] == 2, '示例工程包异常')
    bridge('unpack-project', '--input', archive, '--out', '移动后', bare=True)
    bridge('studio', '--input', '移动后/preview/preview.blend', '--check-ui', bare=True)
    if native:
        bridge('export', '--input', '移动后/recipe.json', '--out', '导出')
        bridge('verify', '--input', '导出/native.zip')
        bridge('roundtrip', '--input', '导出/native.zip', '--out', '回读')
        report = json.loads((folder/'回读/report.json').read_text('utf-8'))
        summary = report['summary']
        require(report['ok'] and summary['passed'] == 2 and summary['samples'] == 290
                and not summary['materialChanges'] and not summary['uncheckedHeaders'], '示例往返核查异常')
        print(json.dumps(summary, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--demo', action='store_true', help='另用本机 Blender 测试双层示例、工程包和重开预览')
    parser.add_argument('--native', action='store_true', help='包含示例，再用本机 B2P 和 AssetPipeline 完成真实往返')
    args = parser.parse_args()
    check_layout()
    with TemporaryDirectory(prefix='美术源码 ') as tmp:
        smoke(Path(tmp).resolve(), args.demo, args.native)
    print('源码检查通过')


if __name__ == '__main__':
    main()
