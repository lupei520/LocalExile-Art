# 从本机渲染生成公开作品包

此流程面向维护者。只浏览作品请使用[发布页](https://github.com/lupei520/LocalExile-Art/releases)。

## 仓库源码与转换器

转换器随 LocalExile-Art 源码维护，共用根目录 MIT 许可。只分发已有授权的仓库文件。Blender、LECE AssetPipeline、B2P、Shaper、FFmpeg、游戏资源、本机参考和玩家导入目录均需另行准备。源码包和下文的画廊媒体包分别验收。

在干净检出中运行以下命令。正式包从当前提交生成，未跟踪文件不参与。解压后运行测试，以便发现检出目录之外的隐式依赖。请保证输出使用新目录。

~~~powershell
python -B -X utf8 tools/source_archive.py --out .local/source
$zip = Get-ChildItem -Path .local/source/*.zip
$expected = (Get-Content .local/source/SHA256SUMS.txt).Split(' ')[0]
if ((Get-FileHash $zip.FullName -Algorithm SHA256).Hash -ne $expected) { throw 'ZIP checksum mismatch' }
Expand-Archive -LiteralPath $zip.FullName -DestinationPath .local/check
Push-Location .local/check/LocalExile-Art
python -B -X utf8 tests/smoke_source.py
python -B -X utf8 -m unittest discover -s tests -q
python -B -X utf8 -m unittest discover -s converter/tests -t converter -q
Pop-Location
~~~

标准库测试指定不存在的外部工具路径，显式跳过依赖外部程序或第三方包的测试。完整单测先安装 [Python 依赖](../converter/requirements.txt)。本机另用 `tests/smoke_source.py --demo` 检验 Blender，在配置 B2P、AssetPipeline 后用 `--native` 验证整条往返链。外部工具位置请通过环境变量或用户配置设置，参见[转换指南](../converter/docs/guide.md)。CI 验证标准库、安装依赖后的单测与桌面初始化，真实原生往返需要在已配置的本机运行。

开发中可用 `--preview-list .local/additions.txt` 代替正式打包。预演使用已跟踪文件的工作副本，额外源码只读取清单中明确列出的未跟踪路径。清单每行一个仓库相对路径，使用正斜杠。请人工审阅新增文件、已有工作区改动、输出文件集和授权。预演包没有正式版本标识，请勿直接上传为正式发行版。

## 画廊媒体

先按 [法术](../art/spells/README.md)、[基础动作](../art/vfx/README.md) 和 [首领](../art/vfx/BOSSES.md) 说明，备齐清单指定的本机渲染结果。正式目录须有对应的 .blend、cover.png、preview.webm；法术还需 ready.json。基础动作从完整帧序列生成视频与封面时，可以复用 art/vfx/boss_pack.py 的 encode 函数。发布前先审查清单中的来源与授权，保持待验收作品和候选关联标记。

以下命令在仓库根目录执行。Python 环境需安装 zstandard、Pillow、PyAV，浏览器验证另需 Playwright。本版使用 Blender 5.2.3 LTS、Python 3.13、zstandard 0.25.0（BSD-3-Clause）、Pillow 13.0、PyAV 19.1。无需导出游戏数据。目标使用新的空目录。

~~~powershell
python -X utf8 tools/release.py .local/stage blender
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/verify_release.py -- .local/stage
python -X utf8 tools/pack_gallery.py .local/stage .local/downloads
python -X utf8 tests/smoke_release.py --browser 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' .local/downloads
~~~

1. release.py 逐件核对文件和法术校验记录，重建四项初代工程，清除当前导出模板中的用户目录、PNG 文本和 EXIF。它只处理本项目 Blender 5.2 的压缩结构，不能代替对任意外来文件的人工审查。保留原始渲染目录和校验记录。
2. verify_release.py 禁用脚本，独立打开清理后的每个工程，检查标识、帧范围、相机、动作、阶段和外部资源。失败时先检查日志，不要上传半成品。
3. pack_gallery.py 以清单为准，每件只打包一个工程、封面和视频。每包内置可离线使用的 index.html、许可和逐文件 SHA-256。smoke_release.py 在隔离目录逐包解压，并用断网浏览器核验播放、帧步进、工程下载和媒体链接。
4. 将清理后的第 00 包素材和清单同步到仓库 public/art，首领页使用 art/vfx/player.html 与 005–023 的清单生成。其余包只发布到 Releases。核对新增文件、主页链接和许可，再上传 ZIP、精选视频和全包校验表。对比 GitHub 返回的附件大小和 SHA-256 后再发布。勿提交本地压缩包、私人索引、渲染帧、参考图或客户端文件。
