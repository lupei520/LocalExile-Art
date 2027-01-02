# LocalExile-Art · Blender 与 POE 1 美术互转

转换器是 [LocalExile-Art](../../README.md) 的内置工具。所有转换都在本机进行。导出不会安装 Mod、启动客户端或改动游戏目录。请只处理自己制作或获准使用的离线素材，确认工程、配方和本机工具来源可信后再打开。

## 从哪里开始

| 手里的文件或目标 | 入口 | 会得到什么 |
| --- | --- | --- |
| 初次体验，只有 Blender | [打开美术转换器](../打开美术转换器.cmd) → 多层同步预览 → 留空输入 → 生成双层示例 | 「潮汐星盘」的两份分层工程、同步预览和编辑工程包 |
| `project.zip` | 包检查与解压 → 解压编辑工程，或 Blender 侧栏 → 解压编辑工程 ZIP | 校验后解压，保留原分层、配方和预览的相对位置 |
| `native.zip`、B2P 清单或原生散件 | 原生资源 → Blender | 可编辑的 `.blend`、`recipe.json`、`report.json` 与解码记录 |
| `.blend`、`.glb` 或 `recipe.json` | Blender / GLB → 原生包 | 原生文件、清单和可导回的 `native.zip` |
| 只想检查下载是否完整 | 包检查与解压 → 检查完整性 | 对照清单、文件集、引用和 SHA-256，无需解压或运行 Blender |
| 编辑当前场景 | [启动 Blender 工作台](../启动Blender工作台.cmd)，在 3D 视图按 N 打开 POE 侧栏 | 导出当前场景副本，保留正在编辑的文件。面板只在本次启动中注册 |
| 查看库内已有作品 | [启动特效库](../../启动特效库.cmd)，选择带原生包的作品 | 切换原作、回读或同步双画面，暂停、逐帧对照和下载 |

**两种 ZIP 用途不同。** 编辑包保留分层 Blender 工程，可直接继续创作。原生包按 B2P v2 布局保留 `b2p-manifest.json` 和 `payload/`，导入需要重新解码。二者都不含可直接安装的游戏 Mod。另见[玩家作品与试放](../../PLAYER-MODS.md)。

## 安装与依赖

使用 Python 3.10 或更高版本。下面所有命令在**仓库根目录**的 PowerShell 执行。每次写入请指定新目录，连已有的空目录也会保留。命令行兼容 `python -m converter.vfxbridge` 和 `python bridge.py`。

~~~powershell
python -B -X utf8 bridge.py --help
python -B -X utf8 bridge.py check --require inspect
python -B -X utf8 bridge.py check --probe --require demo
~~~

`check` 列出每种操作缺少的依赖。仅 `--require` 指定的操作决定退出码，默认检查完整往返。`--probe` 会启动已配置的工具读取版本，仅用于可信程序。Python 依赖可装在本机虚拟环境中。

~~~powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r converter/requirements.txt
.venv/Scripts/python.exe -B -X utf8 bridge.py check --probe --require roundtrip
~~~

| 操作 | 除 Python 以外需要准备的组件 |
| --- | --- |
| `inspect`、`unpack-project` | 无 |
| `desktop` | Python 自带的 Tk 支持。具体转换另按下列操作检查 |
| `studio`、`demo`、`assemble`、`pack-project` | Blender，本机回归使用 5.2.3 LTS |
| `import` | Blender、LECE AssetPipeline、Pillow |
| `export`、`demo --native` | Blender、B2P、AssetPipeline。GLB 直出可省 Blender。复用 NormalGlossAO 另需 Pillow |
| `verify --input` | B2P、AssetPipeline |
| `compare` | 对比两个未改动的导入目录需要 Blender、NumPy。原生包还需要导入依赖 |
| `roundtrip` | Blender、B2P、AssetPipeline、Pillow、NumPy |
| 画廊构建与本机参考 | 按 `check --require gallery` 或 `check --require references` 查看，还会用到旧 Shaper 工具或 FFmpeg |

Blender、B2P、LECE、Shaper、FFmpeg 和游戏数据由使用者另行准备。它们不随本仓库的 MIT 代码分发。普通的原生包互转无需旧 `boss_tool.py`。旧工具用于 Boss 资源枚举、技能与动作映射、选帧和仿真渲染。画廊可关联这些参考图。能预览的粒子和后处理不一定能还原为可编辑的原生系统。

### 指定本机路径

完整仓库默认尝试相邻的 `local exile/Vyraks-Arena/tools/blender_to_poe` 与 `LocalExile-RE-Database/Tools/re/out/shaper`。可用同名环境变量覆盖设置，也可在 `%USERPROFILE%/.exile-bridge/config.json` 中只填写需要的项。下面是路径示例，请替换为实际位置。

~~~json
{
  "BLENDER_EXE": "D:/Tools/Blender/blender.exe",
  "EXILE_B2P": "D:/Tools/blender_to_poe",
  "EXILE_PIPELINE": "D:/Tools/LECE/LocalExile.Client.AssetPipeline.exe",
  "EXILE_OOZ": "D:/Tools/ooz/ooz_worker.mjs",
  "EXILE_SHAPER": "D:/Tools/shaper",
  "FFMPEG_EXE": "D:/Tools/ffmpeg/bin/ffmpeg.exe",
  "EXILE_HOME": "D:/Artwork/LocalExile-Output"
}
~~~

`EXILE_CONFIG` 可指定另一份配置文件。配置文件中的相对路径从它所在的目录解析，环境变量中的相对路径从启动位置解析。`EXILE_ART_ROOT` 用于指定其他完整画廊根目录。默认工作目录在仓库的 `.local/`。指定 `EXILE_HOME` 后，新任务写到自己的工作目录，仍可读取原画廊已有工程及成功批次。

`EXILE_OOZ` 是可选的本机 Oodle worker，只在明确配置后使用，供 AST 的 Selkie/Leviathan 动画解码。也可在单次 `import` 中用 `--ooz <ooz_worker.mjs>` 覆盖。设置会以绝对路径传给子进程；不会从输入素材内自动寻找或执行解码脚本。缺少或失效的配置会明确失败，导入报告记录实际 worker 路径和 SHA-256。AMD v3/v5 的动作与事件可导入；v3 的 `loopnoint` 会记录原播放方式并提示按 `loop` 编辑，不能保留游戏运行时不可中断语义。

散件 AO 会保留原文到工程的 `Source.ao` 文本，并选中其默认动作。效果材质会读取本地 `.fxgraph`，按阶段编译 RGBA、目标分量写入、UV 动画、Fresnel、SmoothStep、Muddle/MuddleInput/Muddle3 与 LookUpTexture 的源公式，并合并主 `Append` 附加材质。LookUpTexture 的固定 LOD 在 Blender 使用其默认过滤，并在材质报告中留下 warning。普通对象的 `ModelTransform` 保留齐次 `w` 对平移项的影响；未变形网格的 LocalTransform 位置增量会转换到世界空间并保留 w 对平移的作用。包含修改器或形态键的网格若需要 LocalTransform 位移，因变形顺序未实现会明确拒绝编译。AlphaTest 使用材质记录的 `defaultgraph.alpha_cutoff` 或 `AlphaCutoff` 图实例参数，缺省时采用 0.5；冲突或非法阈值会拒绝编译。成功的材质图写入 `effectGraph`。未知节点明确记录到 `effectGraphError`，不以白色或任意直通值代替。

`effect` 预览缺少源 `.mat`、缺少明确声明的 `AlbedoTransparency_TEX` / `Emissive_TEX` / `NormalGlossAO_TEX` 文件，或材质图收集/编译报错时，将该材质的 Surface 接到透明着色器，并记录 `previewOmitted` 与 `previewOmissionReason`。源网格、原有节点和可用的 `.source.mat` 文本仍保留，缺少的材质或纹理不会补成 8×8 色块或其他替代纹理。这种省略是明确的视觉缺口；保存成功不代表该效果已完整还原。通用静态与骨骼模型的散件导入仍保留原有基础材质兼容行为；严格整包导入遇到缺少材质或纹理会直接失败。

场景检查的材质项包含 `sceneUsers` 和 `scenePolygonCount`，分别列出实际分配了该材质面片的场景网格及面数。PET 原型 GLB 可能留下没有场景用户的孤立材质数据；不能将这些条目的缺失编译结果当作可见表面的错误。上述字段统计场景链接与面片分配，不判断某帧的显隐、遮挡或实际像素贡献。

`If` 保留严格的大于、等于和小于分支；`RemapHue/RemapHueInput` 使用源 shader 的颜色向量旋转与原始常数，不改成 HSV，节点输出不自行裁切。缺少贴图路径时，因客户端缺省纹理尚未证实而明确拒绝编译，不再以纯白补齐。

`Noise31` 使用本地 shader 的 `hash33` 第一分量与平滑三线性格点插值，不替换成 Blender 默认 Noise；负坐标使用 floor/frac 的源语义。Python 数值验证和 Blender 着色器的浮点精度不同，渲染回归另行记录误差。静态网格与 PET 的原始位置写入绑定属性，表面着色从该属性重建位移前坐标，避免把 Cycles 已位移的位置再次送入顶点阶段。蒙皮和形态键路径的原有拒绝及限制仍适用。

原始法线另写入 `.poe_fx_bind_normal` 的 `CORNER` 向量属性，保留硬边与自定义分离法线；该操作不改动网格法线。`VertexInit` / `LocalTransform` 的法线输入读取原始局部绑定流，避免把已受对象旋转或非均匀缩放影响的世界法线再次当作局部法线使用。`WorldTransform` 仍沿用现有 Blender 世界着色法线路径。蒙皮与局部阶段的精确执行先后、原引擎 `TBN_SCALED_TRANSFORM` 分支选择尚未确认；这里没有实现新的蒙皮局部位移。

无光照乘色材质先按源 PixelOutputColor 计算 `1 - (1 - RGB) × Alpha`，其中 RGB 包含图输出的发光，再通过彩色透明透射乘到背景；Alpha 为 0 时不应压黑背景。`Addablend` 和 `PremultipliedAlphaBlend` 按本地解码混合记录的 `ONE / INV_SRC_ALPHA` 实现：保留图输出 RGB，背景乘 `1 - Alpha`，不再给 RGB 额外乘 Alpha。这两种混合的有光照路径因需单独光照结果而明确拒绝；深度排序和背面行为仍依赖 Blender 渲染器。

有光照 `Additive` / `AdditiveBlend` 使用 Cycles 的透明透射加上按源 Alpha 加权的完整 Principled closure，保留加色公式 `dst.rgb + src.a × litSource.rgb`。它沿用现有 Principled 光照近似，不只缩放 Base Color；镜面和发光也受相同 Alpha 权重。报告的 `blendPreview` 与 warnings 明确记录：原引擎 BRDF、间接光及帧缓冲绘制顺序未还原，透明背景的有限采样 film Alpha 可能有正偏差，不能作为严格 RGBA 或视觉还原通过的证据。

`DownScaledAlphaBlend` 根据本地原生混合记录保留 `SRC_ALPHA / INV_SRC_ALPHA` 的颜色公式，以全分辨率 Cycles 表面预览。原引擎的低分辨率中间渲染目标、过滤和后续合成尚未还原；`blendPreview.nativeDownscaledTarget=false` 和 warnings 明确记录这一限制。

`Lighting_Calc` 阶段的 `AddAmbientLighting` 按本地 shader 源码独立累加 `diffuse += ambient.rgb × in_albedo.rgb`，输出仍是原始 RGBA，参数 Alpha 不参与计算。不同节点和实例分别累加，同节点扇出只执行一次；后写覆盖 Albedo 不会删除该副作用。Cycles 有光照表面将该增量加入直接表面辐射，并记录原引擎 GI、雾和 BRDF 的限制；无光照 FullBright 路径依源码覆盖规则忽略 diffuse。其他阶段及跨阶段输出读取尚未证实，因此明确拒绝。

材质导入只将基础表面与 AlphaCutoff 参数合并为通用材质设置。`scale` 等效果参数保留在各自图实例中，避免不同节点图的同名局部参数被误判为冲突；局部贴图仍检查路径并保留为源依赖。基础表面参数的真实冲突仍会拒绝导入。

### 原生 PET 的本地播放预览

~~~powershell
python -B -X utf8 bridge.py import --input D:/Assets/Metadata/Effects/example.ao --root D:/Assets --out .local/example-preview --ooz D:/Tools/ooz/ooz_worker.mjs --particles
python -B -X utf8 bridge.py import --input D:/Assets/Metadata/Effects/example.ao --root D:/Assets --out .local/example-loop --ooz D:/Tools/ooz/ooz_worker.mjs --particles --action loop
python -B -X utf8 bridge.py import --input D:/Assets/Metadata/Effects/example.ao --root D:/Assets --out .local/example-13s --ooz D:/Tools/ooz/ooz_worker.mjs --particles --action loop --preview-seconds 13
~~~

`--particles` 读取所选动作的 AO 视觉事件、PET v1/v2/v3 曲线与原始网格粒子，将位置、缩放、旋转、RGBA 和图集帧烘焙为普通 Blender 关键帧。`number_of_frames` 与 `number_of_frames_y` 分别作为图集列数与行数；缺少 Y 字段时兼容旧方形网格。无独立皮肤网格的纯粒子 AO 也可生成 AST 骨架和预览。`--action` 选择动作及其对应事件，省略时使用 AO 默认动作。带蒙皮网格时仍保留所有原始动作。AST 的辅助透明度流保留在 `runtime.animationData`，用于所选动作的材质包络。

预览报告的 `particleBake` 分别记录成功对象、源网格、错误和限制。PET 图集宽高分别读取；图集 UV 原点、过滤和客户端动画时钟仍未验证。Muddle/MuddleInput/Muddle3 已按本地 shader 公式实现；mesh PET 的 face/lock/flip/offset 字段作用范围未由本地 PET shader 证明，当前烘焙使用 attachment 矩阵、scale/stretch 和 Z spin，不把 GPU mesh-emitter 公式套到它上面。Shimmer 屏幕扰动、地形高度、TRL、客户端随机序列、深度排序、部分朝向/锁定仍有缺口；深度相交淡出与源 spec/gloss 的 Blender 光照也有近似。Cycles 真位移与其他视口引擎可能不同。未通过游戏画面对照，不能将“导入完成”视为技能视觉还原完成。

粒子烘焙只绑定当前所选动作，场景及 `particleBake.frameRange` 使用该动作的实际帧范围，不再被工程中更长的其他动作延长。无限发射器从首帧开始模拟，尚未生成稳定状态的无缝循环。切换原始动作后必须重新导入相应动作的预览。此类配方标记 `runtimePreview`，常规 `export` 会拒绝直接无损导回，避免把粒子预览误当作已转换的原生 PET 系统。不加 `--particles` 时，未转换粒子/拖尾仍会明确提示。

AO 未声明默认动作时，粒子导入必须显式提供 `--action`，不会把空的粒子事件列表当作完整预览。纯粒子 AO 必须提供 `--particles` 和 Oodle worker。

需要查看持续阶段时，显式设置 `--preview-seconds`（大于 0、不超过 60 秒）。它只接受 loop 动作和全为无限发射器的 PET：骨骼姿态和 AST 透明度包络按源周期循环，粒子出生时钟持续推进，不重复短段已烘焙的粒子。原始 Action 保留，循环修饰器只加在预览副本上。有限事件的重复触发尚未实现，遇到有限发射器或 once 动作会拒绝。粒子从时间 0 开始，没有预热；此参数也不会生成无缝随机循环。报告记录 `runtime.previewSeconds`、`previewFrames` 和实际烘焙区间。

地形依赖材质可显式使用 `--terrain-plane 0`，数值为原生坐标的平面 Z 高度，须有限。`TerrainHeightMapSlopeFade` 按源公式计算高度与坡度淡出；平面高度固定、梯度为零。`MaskedContactFade` 以此平面为深度参照，按源法线角度及距离公式淡出并隐藏平面下方片元；不包含其他遮挡物，源公式未定义的零距离共面片元按隐藏处理。报告在 `runtime`、粒子及材质中记录 `terrainPlaneNativeHeight` 并标明假设。未指定时继续拒绝这两种依赖环境数据的节点，不自动选择零高度；此选项不导入实际高度图/场景深度，也不创建地面网格。

指定平面时，`DepthDistance` / `GetDepthDistance` 按观察射线与平面的交点计算有符号深度差；前者保留源片元丢弃，后者保留负值。平行于地面的观察射线及其他遮挡物尚未处理。顶点阶段写入的位置与法线会传入像素阶段的世界坐标输入；这些检查不证明原生网格粒子的专用变换已完整还原。

长时段烘焙预先计算出生时钟，并只为存活粒子及显隐边界写关键帧；粒子出生前一帧保留零缩放，死亡后保持隐藏，避免为每个未出生/已死亡对象在每帧重复插入零缩放。

散件效果 AO 的皮肤若经 AssetPipeline 检查确认顶点、三角面和 shape 均为 0，且有 AST 和 PET 引用，`--particles` 会保留骨架及粒子并记录 `runtime.emptySkinMesh` 和检查日志。原始 SM/SMD 及其 header 仍计入输入摘要。该路径不适用于严格清单、直接网格输入、部分空网格或导出错误；不会把丢面转换当作成功。

## 图库光束的材质烘焙

图库 ART-VFX-005 的 `nativeSurfaceBake` 使用记录帧和原机位烘焙暗芯与金边，将完整 UV 贴图转换为未压缩 RGBA8 原生 DDS，并逐像素校验、重新原生回读。球形蓄力会选择它实际可见的帧。此选项只用于图库的径向发光表面，不改变普通导出方式。

0.4.0 的流动层保留原始 RGBA 透明度和几何的逐帧输送，并将声明、核对过的线性 UV 偏移写入原生 `ScaleMoveUV` 材质阶段。回读从实际 `.mat` 读取速度，按原生 UV = 输入 UV × 平铺 + 速度 × 时间重建动画。此路径仅支持图库明确标记的直连 PNG、固定平铺和线性 UV 偏移，其他程序材质不据此推断动画。

基础径向表面的暗云和视角金边、表面发光强度仍有静态近似，透明雾光仍简化。`bake.json` 的 `flowPaints` 记录流动材质及速度；`surfaceBakes` 记录基础表面的烘焙帧号，`b2p-manifest.json` 的 `surfacePrecision` 记录实际写入的贴图及摘要。原生回读不能代替 Blender 原作或游戏实机验收。

## 先试一次完整流程

以下三条命令只需要 Blender 和 Python。解压后打开 `edit/preview/preview.blend`，空格播放 3 秒循环。修改 `edit/TideHeart.blend` 并保存，重开预览即可看到变化。

~~~powershell
python -B -X utf8 bridge.py demo --out .local/tutorial/dial
python -B -X utf8 bridge.py inspect --input .local/tutorial/dial/project/project.zip --json
python -B -X utf8 bridge.py unpack-project --input .local/tutorial/dial/project/project.zip --out .local/tutorial/edit
~~~

准备好 B2P、AssetPipeline 和 Python 依赖后，可继续按保存的配方导出、复检及回读。也可将第一步改为 `demo --native` 同时生成原生包。示例源码见 [tide_dial.py](../examples/tide_dial.py)。

~~~powershell
python -B -X utf8 bridge.py export --input .local/tutorial/edit/recipe.json --out .local/tutorial/bundle
python -B -X utf8 bridge.py verify --input .local/tutorial/bundle/native.zip
python -B -X utf8 bridge.py import --input .local/tutorial/bundle/native.zip --out .local/tutorial/readback
python -B -X utf8 bridge.py assemble --input .local/tutorial/readback --out .local/tutorial/review
python -B -X utf8 bridge.py pack-project --input .local/tutorial/readback --out .local/tutorial/portable
~~~

`inspect` 检查包内一致性，无法证明作者身份或工程可信，也不会解码网格。`verify` 实际调用原生工具。`roundtrip` 还会从第一次导入的工程重新编译、复检和二次导入。`compare` 可比较两份原生包，或复用未编辑的导入结果。结果写入 `report.json` 和 `对照报告.md`。适用于查找非预期的差异，主动修改过的作品通常会有差异。

~~~powershell
python -B -X utf8 bridge.py roundtrip --input .local/tutorial/bundle/native.zip --out .local/tutorial/test
python -B -X utf8 bridge.py compare --before .local/tutorial/readback --after .local/tutorial/test/second --out .local/tutorial/comparison
~~~

默认对照每个整帧、半帧和末端，`--frames-only` 可减少采样。对照检查三角形角点、法线、UV、权重、骨架、动作时序、事件、世界坐标、包围盒及材质文件。注意查看旧报告未核对的 DDS 头数量。数值通过仍可能存在量化和二进制差异。客户端画面、触发和粒子需另行验证。

## 选择导出类型

| 类型 | 输入及设置 |
| --- | --- |
| `static` 静态模型 | 固定网格，支持 Blender 工程或 GLB |
| `rigged` 骨骼动画、`effect` 骨骼特效 | 已有骨架、权重和动作的工程或 GLB。在 Blender 工程上可指定骨架及多个逗号分隔的动作 |
| `auto-rig` 自动绑定 | 为 Blender 网格创建单骨骼占位。需要关节变形时请先编辑权重与动作 |
| `animated` 无骨骼动画 | 采样 Blender 场景内物体、父级变换、固定拓扑形变及能生成面的曲线、曲面和文字，输出同步骨骼层。无需指定骨架、动作或 span |

~~~powershell
python -B -X utf8 bridge.py export --input .local/hero.blend --kind rigged --armature Rig --actions idle,attack --name MyHero --out .local/hero-bundle
python -B -X utf8 bridge.py export --input .local/rings.blend --kind animated --material-mode preserve --name Rings --out .local/rings-bundle
~~~

资产名与模块名使用英文字母、数字和下划线。工作台的「动作姿态标记转事件」将动作中的 Pose Markers 转成毫秒事件，动作第 0 帧为 0 毫秒。未移动的原始事件保留毫秒值和位置。关闭选项可沿用原始事件。桌面配方导出读取已保存的 `recipe.json`。

### 无骨骼动画的贴图与限制

- `preserve` 携带渲染用 UV、按面材质、首个可见样本的角点法线及静态材质。支持本地 Principled BSDF 直连 PNG 底色和发光贴图。连续透明或固定阈值裁切使用底色贴图的 Alpha。请保持默认 UV 输入，不要连接映射节点。严格模式遇到不支持的输入会报错。
- `auto` 检测到已连接的图片时尝试保留。材质不支持、UV 或面材质分配随时间变化时，**整个场景**回退到纯色发光，原因记录在 `baked/bake.json` 的 `materialFallback`，桌面和工作台会显示降级提示。`preserve` 遇到这些情况会失败，输出目录保留 `bake.log`。`solid` 主动选用纯色近似。保留成功时查看 `paintedMaterials`。保留源工程和原始贴图以继续编辑。
- 无骨骼动画按渲染可见性采样，隐藏的父集合会排除其整个分支。同一物体通过另一条可见集合路径链接时仍会保留。物体隐藏关键帧控制轨道显隐，网格和静态贴图从它的首个可见样本采集。
- 帧率留空按场景速率取整采样。变化的拓扑不支持，形变网格可能需要逐顶点骨骼，剪切变换、动态材质和透明度存在近似。带 `ART-VFX-` 或 `ART-SP-` 编号的原创工程使用专门采样器，沿用原帧率，选择自动处理或纯色。另见[原创法术烘焙](SPELLS.md)。
- 原生散件 `.ao`、`.sm`、`.smd`、`.fmt` 可用 `import --root` 指定包含 Art 和 Metadata 的资源根。详见[导入和复合贴图复用](IMPORT.md)、[顶点法线](NORMALS.md)。
- [同步预览与打包](ASSEMBLY.md) 适用于同一时钟、单个动作的特效层。组合预览链接各层，整包导出请选源目录的配方。编辑 ZIP 不含 `work/` 中的原始 NormalGlossAO 留档，需回填时请保留完整导入目录和原始配方。

## 画廊与本机参考

~~~powershell
python -B -X utf8 bridge.py prepare shaper
python -B -X utf8 bridge.py build ART-VFX-005
python -B -X utf8 bridge.py verify ART-VFX-005
python -B -X utf8 bridge.py references --render-missing
~~~

`prepare` 仅补齐缺少的原创输出。`build` 和 `verify` 接受多个作品编号或 `shaper` 组。构建批次位于 `.local/bridge/builds/作品编号/批次`，成功后更新 `current.json`。`native.zip` 可导回，`roundtrip.blend` 用于查看组合效果。`references` 从本机已有索引和旧目录关联静态参考。个人参考不进入原生包或原创覆盖率。

## 开发验证

材质图只在输出依赖均为已知无副作用的简单运算/纹理采样、后续同阶段图完整写入目标分量，且没有中间快照读取旧通道时，省略被覆盖的材质输出；报告以 `elidedWrites` 记录依据。未知节点和带片元丢弃的节点不会据此省略。仍会拒绝实际参与最终输出的缺省纹理，不为它们猜测颜色。接触淡出的片元丢弃单独保留，后续颜色写入不能使其重新出现。

`smoke_effect_graph.py` 自建 If 的三个分支、RemapHue 的缺省值/旋转/时间输入以及被完整覆盖的缺省纹理场景，并确认实际需要但缺少贴图的编译会原子失败；在独立 Blender 进程重开后渲染并对线性 EXR 抽样，不需要游戏资源。

`smoke_effect_blend.py` 用 12 个自制平面场景验证乘色的透明度、发光、HDR、多层叠加和时间驱动，以及 Addablend 的源 RGB 权重和原有 AlphaBlend。测试在独立禁自动执行进程重开并逐项抽样线性 EXR，也确认未实现的有光照混合路径原子失败。

无光照的 `Subtractive` 使用有符号 Cycles emission 与透明传输实现原生 `dst.rgb - src.rgb * src.a`，保留目标透明度。`smoke_effect_subtractive.py` 独立重开验证 12 组 RGBA、负结果、HDR、叠层和时间驱动；有光照减色仍明确拒绝。引擎绘制顺序、雾和帧缓冲截断不由这项公式回归确认。

向量节点保留源接口和公式：`Length3` 读取 `vec`，`Luminance` 使用 `.299/.587/.114`，`Normalize3` 的分母为长度加 `1e-7`。`ModelOrigin` 的 `model_origin` 与 `scale` 为独立命名输出；普通对象路径从与 `ModelTransform` 相同的世界变换测量原生 X 轴长度，平移不影响缩放，非均匀缩放和剪切均保留。该实现不确认 legacy PET 的 facing、stretch 或 lock 约定。

静态渐隐依赖分析保留同图输入快照与原始写入顺序，省略被同图后写完整覆盖的前写；无 swizzle 的标量位置写入按源通道赋值规则广播，覆盖全部位置分量。尚未实现逐通道回溯的部分动态依赖仍保守拒绝，不将它们冻结为静态值。

顶点阶段将输入位置原样写回的图无需额外位移变换，蒙皮和形态键网格可保留这类写入；表面阶段仍读取实际变形后的位置。`smoke_effect_identity.py` 独立重开后检查两种网格在三帧的形变与着色，共六项采样。真正改变局部位置、需要穿过修改器或形态键重建变形顺序的 `LocalTransform` 位移仍明确拒绝。

`smoke_effect_bind_normals.py` 验证未变换、旋转、非均匀缩放及硬边网格的原始角点法线。独立重开后对 `VertexInit`、`LocalTransform` 与现有 `WorldTransform` 路径共抽样 15 项，并确认源角点法线未被改写。世界阶段的回归只确认已有 Blender 行为未变，不证明原引擎的非均匀法线变换已匹配。

`OutputVertexFade` 按源 shader 写入顶点 varying，像素阶段的 `FromVertexFade` 读取插值结果。实际被像素消费的静态 `VertexInit` 绑定位置算术闭包会逐顶点烘焙为每材质独立的 `POINT` 属性，避免在片元重算非线性公式。同网格多材质使用不同的表达式与参数哈希属性；已有属性来源冲突会明确失败。时间、纹理、世界/骨姿及未覆盖语义依赖不会冻结成缺省值。未消费的渐隐输出不触发烘焙。原生网格在材质编译时烘焙；PET 显式延后到几何创建后。`smoke_effect_varying.py` 用同网格两材质与 PET 独立重开验证实际插值像素，并检查动态依赖、缺绑定及属性冲突的错误路径。此项不表示 Die Beam 黑边或整体视觉已通过。

`LookUpTexture` 名为 `rgb` 的源输出实际为四通道，只有显式 swizzle 才裁剪通道；源片段没有给独立 `a` 输出赋值，使用该输出会明确失败。`MuddleTex` 按源序列读取频率、滚动与强度，不将序列化的空参数擅自换成编辑器默认值。`smoke_effect_vectors.py`、`smoke_effect_model_scale.py` 和 `smoke_effect_texture_outputs.py` 用动态对象输入及自造纹理，在独立 Blender 重开后验证这些行为，并抽样线性 EXR。

`smoke_effect_uniform_defaults.py` 区分明确序列化的空值和真正缺失的参数。`MuddleTexFlipbook` 支持显式正整数帧数与源水平帧格扰动公式；缺失、零或无效帧数会明确失败，未据编辑器 UI 默认值补成四帧。`smoke_effect_flipbook.py` 用自制纹理验证有效分支。

没有可渲染网格时，导入记录 `previewGeometry.status=empty` 与空 bounds，不凭空生成几何；`smoke_empty_effect.py` 验证空场景及带粒子错误的空场景均可保存和独立重开。

`smoke_effect_missing_material.py` 使用自建网格，验证缺少源材质和未知图节点均形成透明省略，正常表面仍可见；独立重开后检查 Alpha、源节点、源材质文本、网格计数及场景材质用户。

PET 烘焙同时记录零缩放与恒定插值的 `hide_render`、`hide_viewport` 生死关键帧。仅缩放到零不能可靠隐藏带世界空间位移的网格；材质仍可能把休眠网格展开。`smoke_particle_visibility.py` 检查未出生、活动和死亡三阶段的标记、关键帧与独立重开图像；真实地涌的分层隔离渲染另用于复现零缩放休眠网格形成黑竖条的问题。

~~~powershell
python -B -X utf8 -m unittest discover -s tests -q
python -B -X utf8 -m unittest discover -s converter/tests -t converter -q
python -B -X utf8 bridge.py desktop --check-ui
python -B -X utf8 bridge.py studio --check-ui
python -B -X utf8 converter/tests/smoke_effect_graph.py --out .local/shader-smoke
python -B -X utf8 converter/tests/smoke_effect_noise.py --out .local/noise-smoke
python -B -X utf8 converter/tests/smoke_effect_vertex.py --out .local/vertex-smoke
python -B -X utf8 converter/tests/smoke_effect_identity.py --out .local/identity-smoke
python -B -X utf8 converter/tests/smoke_effect_bind_normals.py --out .local/bind-normal-smoke
python -B -X utf8 converter/tests/smoke_effect_varying.py --out .local/varying-smoke
python -B -X utf8 converter/tests/smoke_effect_vectors.py --out .local/vector-smoke
python -B -X utf8 converter/tests/smoke_effect_model_scale.py --out .local/model-scale-smoke
python -B -X utf8 converter/tests/smoke_effect_texture_outputs.py --out .local/texture-output-smoke
python -B -X utf8 converter/tests/smoke_effect_blend.py --out .local/blend-smoke
python -B -X utf8 converter/tests/smoke_effect_lit_additive.py --out .local/lit-additive-smoke
python -B -X utf8 converter/tests/smoke_effect_ambient.py --out .local/ambient-smoke
python -B -X utf8 converter/tests/smoke_effect_subtractive.py --out .local/subtractive-smoke
python -B -X utf8 converter/tests/smoke_effect_uniform_defaults.py --out .local/uniform-defaults-smoke
python -B -X utf8 converter/tests/smoke_effect_flipbook.py --out .local/flipbook-smoke
python -B -X utf8 converter/tests/smoke_empty_effect.py --out .local/empty-effect-smoke
python -B -X utf8 converter/tests/smoke_effect_missing_material.py --out .local/missing-material-smoke
python -B -X utf8 converter/tests/smoke_particle_window.py --out .local/particle-window-smoke
python -B -X utf8 converter/tests/smoke_particle_visibility.py --out .local/particle-visibility-smoke
python -B -X utf8 converter/tests/smoke_animated.py
python -B -X utf8 converter/tests/smoke_painted.py
python -B -X utf8 converter/tests/smoke_motion_surfaces.py --desktop --studio --native
~~~

无外部工具时会明确跳过相应测试。`EXILE_IMPORT_FIXTURE` 可设为自制完整 B2P 自测包的绝对路径，开启真实 Blender 回归。`converter/tests/smoke_desktop.py`、`smoke_studio.py`、`smoke_motion.py` 还依赖本地自测包或已构建作品。图库可用 `python -B -X utf8 tests/smoke_builds.py --report .local/bridge-audit.json` 检查已构建批次，报告路径须为新文件。

`smoke_motion_surfaces.py` 自建嵌套集合和带法线接缝、两套 UV 的网格，检查渲染可见性、跨层角点、动态 UV 与材质的严格拒绝和自动回退。默认只需要 Blender；`--desktop` 另用 Tk 和本机转换工具实测降级提示与失败日志，`--studio` 检查 Blender 侧栏的对应状态，`--native` 另核对原生往返的法线、UV、权重和逐帧结果。
