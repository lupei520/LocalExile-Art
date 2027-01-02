"""Run Tk controls and both conversion directions in a hidden, isolated window."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL
from vfxbridge import desktop as ui
from vfxbridge.common import load, digest
from vfxbridge import studio_launch


def main():
    for script in ('打开美术转换器.cmd','启动Blender工作台.cmd'):
        subprocess.run([str(ROOT/script),'--check-ui'], cwd=ROOT.parent, timeout=60, check=True)
    fixture = Path(os.environ.get('EXILE_IMPORT_FIXTURE', LOCAL/'bridge-lab/bundle')).resolve()
    window = ui.tk.Tk()
    window.withdraw()
    app = ui.Converter(window)

    def run(action=None):
        with patch.object(ui.messagebox, 'showwarning', side_effect=AssertionError('dialog')):
            app.start(action)
        until = time.monotonic()+450
        while app.running and time.monotonic() < until:
            window.update()
            time.sleep(.05)
        if app.running or '任务完成' not in app.status.cget('text'):
            raise RuntimeError(app.log.get('1.0','end')[-1600:])
        print(app.args[0], app.status.cget('text'),flush=True)
        return app.result

    try:
        with tempfile.TemporaryDirectory(prefix='工作台 ') as temp:
            app.parent = Path(temp)
            run('check')
            app.switch('assemble')
            assert not app.get('src') and Path(app.get('out')) == app.parent/'TideDial'
            assert not app.pack_project.grid_info() and app.go.cget('text') == '生成双层示例'
            demo = run()
            assert (demo/'project/project.zip').is_file() and app.preview_file == demo/'preview/preview.blend'
            app.follow.invoke()
            assert app.mode == 'export' and Path(app.get('src')) == demo/'source/recipe.json'
            app.switch('import')
            app.inputs['src'].set(str(fixture))
            run('verify')
            assert app.roundtrip.grid_info()
            checked = run('roundtrip')
            summary = load(checked/'report.json')['summary']
            assert summary['passed'] == 3 and summary['samples'] > 60 and (checked/'对照报告.md').is_file()
            app.follow.invoke()
            assert app.mode == 'export' and Path(app.get('src')) == checked/'first/recipe.json'
            assert not app.roundtrip.grid_info()
            app.switch('import')
            app.inputs['src'].set(str(fixture))
            folder = run()
            manifest = load(folder/'report.json')
            assert manifest['ok'] and len(manifest['assets']) == 3
            assert not app.preview.winfo_manager()
            app.follow_up()
            assert app.mode == 'export' and Path(app.get('src')) == folder/'recipe.json'
            bundle = run()
            assert (bundle/'native.zip').is_file()
            before = digest(bundle/'native.zip')
            app.follow_up()
            assert app.mode == 'import' and Path(app.get('src')) == bundle/'native.zip'
            run('verify')
            second = run()
            assert load(second/'report.json')['ok'] and digest(bundle/'native.zip') == before
            app.switch('export')
            app.inputs['src'].set(str(folder/'B2PProbeRig.blend'))
            for field, text in [('kind','已有骨骼'),('armature',manifest['assets'][0]['scene']['armature']),
                                ('actions','attack'), ('fps','30')]:
                app.inputs[field].set(text)
            assert app.rig.grid_info()
            third = run()
            assert (third/'native.zip').is_file()
            # A complete layered effect, from ZIP to preview, then back to the
            # original editable recipe. Exercise both button entry points.
            app.switch('import')
            app.inputs['src'].set(str(ui.current('ART-VFX-005')/'native.zip'))
            effect = run()
            recipe = effect/'recipe.json'
            original = digest(recipe)
            assert app.preview.winfo_manager() and app.follow.winfo_manager()
            app.preview.invoke()
            assert app.mode == 'assemble' and Path(app.get('src')) == recipe
            assert Path(app.get('out')) == effect/'preview'
            result = run()
            preview = result/'preview.blend'
            assert load(result/'report.json')['ok'] and preview.is_file()
            assert app.preview.cget('text') == '打开同步预览'
            with patch.object(studio_launch, 'launch') as launch:
                app.preview.invoke()
                launch.assert_called_once_with(preview, detached=True)
            studio_launch.launch(preview, check=True)
            app.follow.invoke()
            assert app.mode == 'export' and Path(app.get('src')) == recipe
            assert app.recipe_preview.winfo_manager()
            rebuilt = run()
            assert len(load(rebuilt/'b2p-manifest.json')['assets']) == len(load(recipe)['assets']) > 1
            assert digest(recipe) == original
            app.inputs['src'].set(str(preview))
            with patch.object(ui.messagebox, 'showwarning') as warn:
                app.start()
                assert warn.called and 'recipe.json' in warn.call_args.args[1] and not app.running
            app.inputs['src'].set(str(recipe))
            app.recipe_preview.invoke()
            assert Path(app.get('out')) == effect/'preview-02'
            app.inputs['src'].set(str(effect))
            assert not app.preview.winfo_manager()
            assert run() == effect/'preview-02'
            app.follow.invoke()
            assert Path(app.get('src')) == recipe and digest(recipe) == original
            app.recipe_preview.invoke()
            assert app.pack_project.grid_info() and not app.roundtrip.grid_info()
            packed = run('pack-project')
            assert (packed/'project.zip').is_file() and load(packed/'report.json')['layers'] == 3
            app.follow.invoke()
            assert app.mode == 'packages' and Path(app.get('src')) == packed/'project.zip'
            assert app.unpack.grid_info() and not app.pack_project.grid_info()
            assert run() is None and app.args[0] == 'inspect'
            unpacked = run('unpack-project')
            assert digest(unpacked/'recipe.json') == original
            with patch.object(studio_launch, 'launch') as launch:
                app.preview.invoke()
                launch.assert_called_once_with(unpacked/'preview/preview.blend', detached=True)
            app.follow.invoke()
            assert app.mode == 'export' and Path(app.get('src')) == unpacked/'recipe.json'
            assert (run()/'native.zip').is_file()
            app.switch('gallery')
            key = next(title for title,uid in app.work_ids.items() if uid == 'ART-VFX-003')
            app.inputs['work'].set(key)
            app.inputs['op'].set('复检当前包')
            assert (run()/'native.zip').is_file()
            print('Desktop OK')
    finally:
        window.destroy()


if __name__ == '__main__':
    main()
