# 玩家自制动效 · 接入 Local Exile

**可以从特效库把原创动效安装到自己的 Local Exile 开发环境。** WebM 用于画廊预览；Blender 工程经转换后才有游戏能读取的模型、动作、材质和 .ao 入口。双端试放 Mod 在角色脚下播放一次，便于调试。它不替换已有技能，也不连接官方服务器。

## 第一次使用

1. 运行源码版的「启动特效库.cmd」。先搜 ART-VFX-001「碎光弧」试用。导入自己的动画时，点「导入作品」，选 WebM，填昵称和渲染帧率，在视频上暂停选封面。工程可选；之后可在试放面板补一次 .blend。视频最长 10 分钟，连同封面、工程共限 64 MiB。
2. 在详情展开「Local Exile · 游戏内试放」。有本地原生包时点「检查并生成 Mod」。没有时，确认工程可信再点「转换并检查」。等待 Blender、原生转换和脚本编译完成。检查时只在本机工作区生成文件。
3. 核对显示的目标目录和试放命令。可以仅下载「双端 Mod ZIP」。要在这台电脑试用，先关闭游戏与 Gateway，再点「安装到 Local Exile」。等待双端文件校验通过。不要把原生 ZIP、双端 ZIP 或 .blend 直接丢进游戏目录。
4. 按 Local Exile 项目自己的启动流程重启 Gateway 和本地客户端。该项目使用 scripts/dev/live.ps1。进入独处的地图，在聊天栏粘贴命令，例如 `/vfx001`。可选末尾加缩放，如 `/vfx001 20`，范围 0.1–100，默认 10。一次结束后再试。脚本调用 Game.PlayEffect，区域里的其他玩家也可能看到，故要求触发时独处。不要在联机共享场景试放。
5. 用完关闭游戏和 Gateway，回到同一件作品的试放面板，点「移除试放 Mod → 确认移除」，然后重启。工具只移除由这里安装且仍与记录匹配的文件。若已手改、增添文件或用其他工具更新，先保留修改，再用 Waypoint 核对。

**授权与隐私。** 社区免费、非营利维护。导入只保存到 .local/player/MOD-…/，不联网投稿，不改变作者许可。公开贡献前请注明作者、原创来源、依赖与许可并保留适用的 [MIT 声明](LICENSE)。请只转换自己制作或获授权、信任的工程。不要分发游戏文件、个人路径或尚未授权的玩家素材。

## 需要哪些本机工具

画廊只需 Python 3.10+。游戏接入另外需要完整的 converter 目录、.NET 10 SDK、Local Exile 已编译的 Gateway 和 Game 模块，以及 Client/nativemods-host 下的 LECE 和 Waypoint。转换需要 Blender、B2P 和 LECE AssetPipeline。示例环境使用 LECE 1.9.0，包声明的客户端构建为 3.29.3c / 3.29.3d。未在其他构建或零售客户端验证。

默认查找相邻的 local exile 目录。如果位置不同，在启动画廊前设置根目录（并非 Client 子目录）：

~~~powershell
$env:LOCAL_EXILE_ROOT = 'D:/Projects/local exile'
python -X utf8 gallery.py --open
~~~

B2P 默认位于游戏项目 Vyraks-Arena/tools/blender_to_poe。可用 EXILE_B2P、EXILE_PIPELINE、BLENDER_EXE 分别指定工具目录和可执行文件。工程中曲线、粒子、程序材质和光晕可能有差异。时长或帧率不符时，请用同一时间轴重新输出 WebM。多层播放使用相同的原点、首段动作和持续时间，实际同步、落点和尺寸须在游戏里核对。

## 给 Mod 作者

在仓库根目录运行。以下示例中只有 install 和 remove 会通过 Waypoint 修改所选 Local Exile 的安装状态。路径可用 --game 指定。不附 --convert 时只使用已转换的原生包。

~~~powershell
python -X utf8 localexile.py trial ART-VFX-001 --convert
python -X utf8 localexile.py export MOD-FLARE --convert
python -X utf8 localexile.py check MOD-FLARE
python -X utf8 localexile.py install MOD-FLARE
python -X utf8 localexile.py remove MOD-FLARE
~~~

- trial 在临时目录执行真实安装、逐文件校验、卸载和残留检查；export 在隔离目标预检并打包；check 在所选环境检查冲突并打包。生成物在 .local/localexile/exports/作品ID.zip。每次安装重新组装和校验，不执行下载 ZIP 内的脚本。
- 包含 mod.json、Server/Preview.cs 和 client/ 下仅限该作品的原创资源。对 DDS 和头文件均相同的贴图合并引用。试放脚本使用 Gateway 的 ModScripts 编译器和本机 game.dll 验证。安装交给 WaypointModInstaller，部署到 Mods/Binaries/ 和 Client/Mods/，由它维护清单和启用状态；工具不请求原始文件访问、不覆盖同名 Mod、不重建合并缓存。
- 预检输出包含 mod、command、layers（各层 .ao 路径）、durationMs。自制玩法可把各层传给 Game.PlayEffect，坐标使用地图格，持续时间单位是秒，示例见 [Preview.cs.in](tools/LocalExileMod/Preview.cs.in)。候选技能只供检索。MAN006 提示未声明发行版范围，表示还不能作为已验收版本发布。

## 接入自己的工具

稳定 ID 默认来自作者和作品名。自定义 key 可用 1–44 位英文字母、数字、下划线和短横线，首位为字母或数字。系统自动加 MOD-，重复返回 409，保留原作。不要把画廊作品 ID 当成原生资源路径。以下示例使用仓库自带的原创作品，写入本机玩家库。

~~~python
from pathlib import Path
import creator

root = Path.cwd()
art = root / 'public/art'
info = dict(title='流光练习', author='我的昵称', key='FLARE', category='刀光',
            fps=24, frames=48, cover=24, skill='')
uid = creator.install(root, info,
    (art/'ART-VFX-001.webm').read_bytes(), (art/'ART-VFX-001.png').read_bytes())
creator.attach(root, uid, (art/'ART-VFX-001.blend').read_bytes())
~~~

HTTP 仅限本机。POST 使用 application/json、同源 Origin 和固定 Content-Length；所有文件字段为标准 Base64，不含 data: 前缀。假设 id 是 MOD-FLARE：

| 方法与路径 | 参数 / 返回 |
| --- | --- |
| POST /api/v1/player-works | info 同上，video、cover、可选 blend。成功 201，含 id 和 url |
| GET /api/v1/player-works/{id} | schemaVersion、item（含 media、author、fps、frames）和 url |
| POST /api/v1/player-works/{id}/blend | blend，仅补缺失工程 |
| GET /api/v1/local-exile/{id}/status | 本机可用性、目标、安装状态和操作凭据 |
| POST /api/v1/local-exile/{id}/check | 上步 token；仅信任工程才传 convert: true。返回预检结果和安装 token |
| GET /api/v1/local-exile/{id}/download | 下载最近生成的双端 ZIP |
| POST /api/v1/local-exile/{id}/install 或 remove | 安装使用 check 返回的 token；移除使用已安装状态的 token。凭据限本次操作，10 分钟内单次有效 |

## 验收

~~~powershell
python -X utf8 -m unittest discover -s tests
python -X utf8 tests/smoke_player.py --game
~~~

第二条需安装 Playwright 与 Edge，使用本机转换器、Gateway 编译器和 Waypoint，所有安装都指向临时目录。通过这些测试只能说明包可生成、安装与卸载。实机请另外记录：构建版本、是否看到每层、位置、朝向、大小、时长，结束后是否消失。聊天回执只表示请求已发出。
