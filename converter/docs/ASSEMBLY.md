# 在 Blender 中同步预览分层特效

需要同时查看多层效果时，用导入目录里的 `recipe.json` 生成一个 `preview.blend`。它按相对路径链接各个分层工程，共用一个场景、世界原点和播放时间轴。每层都保留自己的骨架、材质和动作，即使不同文件使用相同的骨骼名或动作名也可分别检查。

## 桌面转换器

1. 双击 [打开美术转换器.cmd](../打开美术转换器.cmd)，将自制或已获授权的原生 ZIP 导入 Blender。整包都是特效层时，点结果栏的**多层同步预览**。已有配方可直接切换到同名页，选择导入目录或其中的 `recipe.json`。
2. 点击**生成同步预览**。默认输出为导入目录下的 `preview` 子目录。已有同名目录会自动建议 `preview-02` 等新名称。选择自定义输出位置时，预览与分层工程须在同一磁盘。
3. 完成后点**打开同步预览**。在 Blender 的 3D 视图按空格播放，用方向键逐帧查看，在大纲视图里切换各层集合的可见性。默认实体视图便于播放，按 F12 可用预览相机渲染当前帧。
4. 要修改内容，请打开对应的原始分层 `.blend`，保存后重新打开预览。完成后点**用配方导出**，检查输入指向原导入目录的 `recipe.json`，再点**导出原生包**。在导出页选择特效配方也能切回多层预览。

## Blender 工作台

在 3D 视图按 N，进入 POE 侧栏。导入完成后会填入**分层配方**，也可直接选择磁盘上的配方。先保存各层的改动，再点**同步预览**。任务完成后选择 `preview` 在独立窗口查看。需要生成整包时选**配方导出**。同步预览里会禁用当前场景副本导出。

## 命令行

在仓库根目录执行，替换示例输入路径。导入、组装、导出各自要求新输出目录。

~~~powershell
python -B -X utf8 bridge.py import --input "D:/Art/native.zip" --out .local/edits/spark
python -B -X utf8 bridge.py assemble --input .local/edits/spark/recipe.json --out .local/edits/spark/preview
python -B -X utf8 bridge.py studio --input .local/edits/spark/preview/preview.blend
python -B -X utf8 bridge.py export --input .local/edits/spark/recipe.json --out .local/exports/spark-v2
python -B -X utf8 bridge.py verify --input .local/exports/spark-v2/native.zip
~~~

## 搬迁整个工程

没有现成配方时，可在桌面「多层同步预览」页留空输入并选择「生成双层示例」。有配方时选择「打包编辑工程」，会把各层、配方、同步预览、校验清单和说明一起写到 `project.zip`。要求各层与配方并列，文件名与资产名一致，贴图已嵌入。包里没有原始复合贴图留档，复用时请另存完整导入目录。

可在桌面「包检查与解压」页选择该 ZIP，也可使用 Blender 的 POE 侧栏「解压编辑工程 ZIP」。解压后的 `preview/preview.blend` 用于同步查看，根目录各层供单独编辑。预览打开前请确认工程可信。解压前核对 ZIP，写入后再核对临时目录的完整性，全部通过才移到指定的新目录。编辑操作会改变摘要，如需再次传递请重新打包。

~~~powershell
python -B -X utf8 bridge.py pack-project --input .local/edits/spark --out .local/portable/spark
python -B -X utf8 bridge.py inspect --input .local/portable/spark/project.zip --json
python -B -X utf8 bridge.py unpack-project --input .local/portable/spark/project.zip --out .local/edits/moved
~~~

## 兼容范围与排查

| 情况 | 处理方式 |
| --- | --- |
| 混合静态模型、角色或多动作包 | 各自打开分层工程。同步预览只接受同一特效的 `effect` 分层，每层一个动作，名称、帧率、起止帧及播放模式一致。 |
| 提示时间轴或原点不符 | 检查各层起始帧为 0，结束帧与动作匹配，帧步长为 1，保留导入时的单位、骨架对象变换和动作，停用额外的 NLA 叠加。原始场景名应与配方中的资产名一致。 |
| 预览中丢层、找不到库 | 复制或移动时带上整套导入目录，保持 `preview.blend` 与各层的相对位置。预览通过文件内的对象名链接。改名、增减对象、调整时间轴或改动镜头范围后应重新生成。 |
| 颜色、光晕和构图与原作不同 | 原生数据缺少原始摄影机和后期处理。工具用正交相机、暗色背景和轻量辉光辅助查看，采用导入工程的材质。对不超过 241 帧的动画逐帧估算取景，更长的片段等距采样 241 帧。初始帧参考网格面积选择，快速运动和程序透明仍需目视检查。 |
| 无法导出预览 | 预览仅用于检查。保留 `report.json` 和 `job.json` 供工具识别。整包导出请使用导入目录的原配方。 |

生成时会重开预览，核对实际库路径、场景时钟、绑定和几何数量，并检查构建期间各分层工程和配方是否发生变化。输出目录下的 `report.json` 包含相对路径、文件摘要、层数信息与动作范围，成功时 `ok` 为 `true`。若任务失败，请结合报告和 `blender.log` 排查，再选新目录重试。预览播放使用 Blender 自身的时间轴，原生事件和游戏触发逻辑不会执行。

## 回归验证

~~~powershell
python -B -X utf8 -m unittest discover -s converter/tests -t converter -p test_assembly.py
python -B -X utf8 converter/tests/smoke_assembly.py --render
python -B -X utf8 converter/tests/smoke_assembly.py --input .local/edits/spark --render
python -B -X utf8 converter/tests/smoke_desktop.py
~~~

`smoke_assembly.py` 默认从已构建的 ART-VFX-005 导入，也可传入现有的分层动画目录。脚本使用独立副本，检验移到中文路径后的相对链接、逐帧骨骼姿态、网格坐标、世界变换以及采样帧的相机覆盖范围。测试还会用仅一帧可渲染的副本检查初始帧选择，验证错帧率、原点偏移、结束帧不符和动作改名均会被拒绝。`--render` 另存一张预览图。桌面测试还需要完整 B2P 自测包和已构建的 ART-VFX-003、005。
