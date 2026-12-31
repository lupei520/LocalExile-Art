# 法术图鉴 · Spell Atlas

本系列为 LocalExile-Art contributors 的原创 Blender 动画，使用 Codex 辅助制作。生成脚本、从这些脚本生成的场景和渲染作品沿用项目 MIT 许可，分发时保留根目录 LICENSE。技能名称和标识仅用于检索、讨论与候选对应，不对第三方名称和游戏内容授予许可。全套使用自建几何、材质、形态键和时间轴，不读取游戏美术、录屏、声音或联网资源。

## 查看与使用

**直接下载**：[v0.2.0 主题包](https://github.com/lupei520/LocalExile-Art/releases/tag/v0.2.0) 中的 01 到 08 合计 608 件。各包可独立打开 index.html，也可将 public 目录合并到仓库，通过 gallery.py 浏览。主题包每件只存一份媒体，下面的单件 ZIP 说明仅适用于自行重建的法术图鉴。

本机生成后打开项目根目录下的 `.local/spells/index.html`。便携包完整解压后直接打开顶层 index.html。图鉴按中英文名、技能 ID 和作品编号搜索，支持筛选、收藏、列表、逐帧、半速和双速。媒体链接在新标签页打开。单件 ZIP 包含 .blend、封面、VP9 视频、清单、校验记录和 LICENSE。收藏只保存在浏览器，移动目录后可能需要重新收藏。

单次效果均为 64 帧，24 fps，约 2.67 秒，1280 × 720，无音轨。首尾是暗场，连续播放会再次施放。技能持续时间经过压缩。1 Blender 单位按 1 米处理，地面为 XY，向上为 Z，摄影机采用斜俯视正交投影。工程默认停在封面帧，按 F12 查看最终发光与合成。实体视图只演示结构。对象分集合保存，形态键可编辑轨迹，材质的 Energy 节点控制发光，场景属性记录种子和来源。召唤物使用抽象符号、晶体与兵器表现，未制作角色骨骼或怪物模型。

## 记录口径

核对本机导出的 ActiveSkillType 与 ActiveSkills，按 Spell 类型筛出 1,201 行。由 SkillGems 经 GemEffects、GrantedEffects 追溯的非辅助宝石有 566 个变体标识，对应其中 462 行。另有装备、触发、怪物、试验和未命名记录。1,188 行关联到 608 个作品方案，共用 28 种生成器，图鉴合并为 26 种动作类别。13 个 empty_action_spell 开头的内部空动作保留在核对报告中，不制作占位视频。数据导出未确认补丁号，不能推断当前线上可获取的技能总数。标识、名称和动作只构成候选关联，未命名行尤其需要人工判断。每件作品仍待验收，已确认游戏效果关联为 0。

score.tsv 是人工编排的稳定作品编号、检索词、主动作、配色、动作参数、封面帧和候选 ID。g、x 是创建时的宝石或其他记录编号前缀，不随重建排序而改号。ledger.py 写出作品清单，audit.json 只在显式提供本机表时产生。需要私人别名时在本机运行核对，便携包不携带这些本机表及核对文件。共用工程按一个作品计数，变体需按阶段分别审查。

## 从干净目录复现

在仓库根目录使用 PowerShell，替换 Blender 可执行文件位置。Python 3.10 以上，Blender 5.2.3 LTS 自带 bpy 和 NumPy。创建工程无需 FFmpeg，生成视频需 PATH 中有带 libvpx-vp9 的 FFmpeg。测试使用 FFmpeg N-129046-g3a78197c4c-20261118。各工具单独安装，不随本项目分发。

~~~powershell
$blender = 'blender'
python -X utf8 art/spells/ledger.py
& $blender -b --factory-startup --python-exit-code 1 -P art/spells/render.py -- g0000 --film
python -X utf8 art/spells/deliver.py
~~~

省略 --film 仅保存工程。多个编号用空格分隔，或使用 motion 列的英文名，如 chain、nova。--proof --output .local/proofs 仅生成半尺寸封面。更改能量用 --energy 0.7 --output .local/test，建议范围 0.25 到 2。seed 由稳定编号确定。修改 ink 可换色，尺寸和速度分别在对应生成器的几何倍率和轨迹帧定义中调整。无模拟缓存。删除单个输出目录中的 ready.json 后可重建该作品，--force 强制重渲所选全部。渲染过程中不要并发写同一编号。完整重建可中断后重跑下列命令，按文件指纹跳过未变化的完整成片。

~~~powershell
& $blender -b --factory-startup --python-exit-code 1 -P art/spells/render.py -- all --film
python -X utf8 art/spells/deliver.py --zip .local/Spell-Atlas.zip
~~~

可选的本地核对与验收命令如下。仅核对目录才需要外部导出数据。重新核对后再运行 deliver.py 刷新搜索别名。check.py 需要 PyAV、Pillow 和 NumPy，浏览器测试需 Python Playwright 与本机 Chromium 内核浏览器。

~~~powershell
python -X utf8 art/spells/ledger.py --tables '../local exile/data/tables'
python -X utf8 art/spells/check.py
& $blender -b --factory-startup --python-exit-code 1 -P art/spells/verify_blends.py
python -X utf8 tests/smoke_spells.py --browser 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
~~~

## 交付边界与依赖

本机工程、帧序列、预览、报告和便携包位于 Git 忽略的 .local 下。源码清单可独立重建所有动画。渲染器使用 EEVEE 与雾光合成，显卡、Blender 或编解码版本不同可能造成轻微像素差异。check.json 包含逐片检查、边缘亮度、可见运动、封面对比和候选复核提示。reopen.json 记录独立重开工程和抽帧重渲。自动检查不代表逐技能人工验收。

Blender 来自 Blender Foundation，采用 GPL。FFmpeg 来自 FFmpeg 项目，许可随构建选项为 LGPL 或 GPL，libvpx 采用 BSD 类许可。验证环境使用 PyAV 19.1.0（BSD）、Pillow 13.0.0（MIT-CMU）、NumPy 2.5.4（BSD）和 Microsoft Playwright（Apache-2.0）。
