# 原生美术导入 Blender

在仓库根目录运行以下命令。仅处理自己制作或已获授权的离线文件。每条命令的输出目录必须尚未创建，已有目录即使为空也不会覆盖。

~~~powershell
python -X utf8 bridge.py import --input "D:/Art/native.zip" --out ".local/edits/spark"
python -X utf8 bridge.py export --input ".local/edits/spark/recipe.json" --out ".local/exports/spark-v2"
~~~

第一步完成后，在 Blender 中打开输出目录里的 .blend，编辑并保存，再运行第二步。保留动作、骨架和文件名即可沿用原配方。重命名动作或调整时长后，请同步修改 recipe.json 的 actions、animations 和事件毫秒数。动作标记用于在 Blender 里定位事件，再导出使用配方中的事件数据。

## 输入

- 图库的 native.zip 直接传入 --input，无需解压。仅接受根目录下有 b2p-manifest.json 和 payload 的 B2P v2 格式。先检查条目路径、重复项、链接、文件列表和大小，临时解包后逐文件核对 SHA-256，结束时清理临时目录。
- 解包的 B2P 目录和其中的 b2p-manifest.json 均可作为输入。只需要清单和 payload，无需源工程、原始 GLB 或 work 目录。
- 单文件支持 .ao、.sm、.smd、.fmt。保留原生描述文件、贴图、.header 和同名 .ast、.amd。沿输入路径推断含 Art 或 Metadata 的资源根，也可手动传入 --root。单个 .ao 需指向一个网格。多网格可逐项传入 .sm 或 .fmt。

~~~powershell
python -X utf8 bridge.py import --input "D:/ArtSource/Metadata/Effects/Spark.ao" --root "D:/ArtSource" --out ".local/edits/spark-ao"
~~~

## 输出和验收

- 每个资产单独保存可编辑的 .blend。背景进程重新打开工程，核查三角面、骨骼、绑定到骨骼的蒙皮权重、动作通道与时长、循环方式、事件帧和贴图打包情况。
- recipe.json 是 B2P v2 配方，通过相对路径指向各个 .blend。整包输入沿用清单的目录和 mod。单文件按 localart 生成，缺少效果描述时有骨骼的 .smd 默认按 rigged 处理，需要时可将配方的 kind 改成 effect。
- report.json 记录输入文件摘要、原生 GLB 统计、工程重开结果、警告及工程和配方摘要。打开 ok 为 true 的结果。失败时查看 error 和 work 中对应的日志，并为重试指定新目录。
- work 保存本次 AssetPipeline 从原生文件重新生成的 GLB、解码的 PNG、原始复合贴图副本和日志。能解码的贴图已嵌入工程，拷贝 .blend 和配方即可继续编辑及再导出。归档时请一并保留 work 和 report.json。

## 保真范围

保留原生单位和动作采样，使用 .amd v5 恢复播放模式及事件。动作自定义属性 poe_events 保留毫秒数和事件位置，时间线标记取最近整帧。各动作帧率不同时，配方使用最高帧率并记录警告。

从 .mat 恢复基础色、自发光贴图及强度、金属度和粗糙度。各通道发光倍率不同的贴图使用 RGBA 乘法节点，配方自动选用 preserve。请保留该节点和材质模式，否则再导出时可能丢失颜色倍率。

### 透明度和贴图颜色

- 原生回读 GLB 可能把渐变透明和裁切都标为默认阈值 0.5。导入器以 .mat 为准。ForceAlpha 对应连续透明，基础色贴图的 Alpha 直接接入 Principled BSDF。ForceAlphaTestWithShadow 和 AlphaTest 对应裁切，保留 alpha_cutoff 或 AlphaCutoff 阈值。报告的 assets[].materials[] 记录识别出的 alphaMode 和适用的 alphaCutoff。若两个阈值冲突，请先核对输入材质。
- 原生工具可能为双面连续透明材质生成反向三角面。回读得到的网格已包含这些背面，继续编辑时请保留背面剔除设置，避免再次生成重复的面。其他着色图的混合规则仍需人工核对。
- 对宽、高均不超过 16 像素的 BC1 底色和发光贴图，LECE v3 的 .dds.header 可能包含压缩前的完整 RGBA8 像素。导入器用它重新编码，主 DDS 和配套头逐字节吻合时才使用这份颜色。assets[].materials[].sourceColors 记录采用的头文件路径，assets[].inputs 记录其摘要。只含缩略图、缺少配套头或无法确认配对时，继续使用主 DDS 的解码结果。大图仍可能受到二次压缩影响。

### 复合贴图和其他限制

NormalGlossAO 复合贴图按独立 Alpha 和非颜色数据打包，保留在未连接的图像节点，标准纯色平法线占位图跳过。非平面 DDS 和存在的 .dds.header 会原样复制到 work/资产名。报告的 assets[].materials[].normalGlossArchive 记录来源、相对输出目录的路径、字节数和 SHA-256。无法解码时仅保留原始文件。留档不验证头文件是否匹配，原始通道需手动拆分，默认再导出不自动替换新生成的平法线。

程序材质、粒子系统、原始建模修改器、拍摄相机和控制器无法从烘焙数据重建。再导出可能因法线、顶点拆分和纹理压缩而产生数值差异。

## 可选复用原始复合贴图

若只编辑模型或动作，希望保留原来的 NormalGlossAO，请使用导入生成的配方，并保留同目录的 report.json 和 work 子目录。导出时加上以下选项。

~~~powershell
python -X utf8 bridge.py export --input ".local/edits/spark/recipe.json" --out ".local/exports/spark-preserved" --restore-normal-maps
~~~

此选项只会复制原始归档，不会烘焙在 Blender 中改过的复合贴图。请保持配方文件、资产名、材质名称和对应关系不变。若曾修改 UV 或拓扑，请自行确认该贴图仍适合当前网格。无需复用时省略选项。

- 当前支持能由本机 LECE 逐字节复现的非平面 RGBA8 DDS 及配套 .dds.header。程序核对导入报告、归档大小和 SHA-256，再临时编码一份以检查图像、各级 mip 和头文件是否成对。实际回填使用原始文件。
- 每个匹配的材质独立绑定贴图。若其他材质仍引用公共平法线，会保留它。工具重新生成文件清单并执行 B2P 原生复检，检查新贴图实际绑定。导出目录中的 b2p-manifest.json 的 normalGlossRestored 列出回填结果，work/normal-maps-verify.json 留存复检报告。
- 没有归档、配方已变、重复材质、贴图缺损或头文件不匹配时会报错，不生成可用 ZIP。查看提示和导出清单的 normalGlossError，修复后改用新的输出目录。导入目录不会被改写。

## 散件缺失时的处理

独立 .ao、.sm、.smd 和 .fmt 允许依赖不齐全。请先检查 report.json 中的 warnings，再决定是否补齐原件重新导入。

| 缺失内容 | 导入结果 |
| --- | --- |
| 网格数据或 AO 指定的网格描述 | 停止导入，检查资源根和对应引用 |
| AST 骨架 | 仅保留静态几何和可用材质 |
| AMD 动作元数据 | 保留 AST 的播放方式和动作，事件缺失 |
| 底色贴图 | 使用 GLB 基础色生成纯色贴图，保留可用发光图 |
| 发光贴图 | 停用该项发光，避免整个网格发亮 |
| 复合贴图 | 使用网格法线 |
| 材质文件 | 使用原生 GLB 的基础材质 |

整包目录、清单及 ZIP 仍会核对文件集和哈希。缺失明确引用的动作文件、材质或贴图会报错。请勿移除清单项掩盖丢失的文件。

## 回归测试

不设置 EXILE_IMPORT_FIXTURE 时，仅运行本地单元测试。指定自制完整 B2P 样例或图库压缩包后，会额外执行真实 Blender 导入和 B2P 再导出测试。B2P selftest 的完整样本还会检查彩色发光、复合贴图和多动作。此测试需要本机工具链就绪。

~~~powershell
$env:EXILE_IMPORT_FIXTURE = '.local/bridge-lab/bundle'
python -B -X utf8 -m unittest discover -s converter/tests -t converter -p test_bridge_import.py -v
~~~

独立的材质测试会现场创建一份原创 Blender 工程，经过两次原生导出和一次 Blender 导入后，对比渐变透明、0.27 裁切阈值、彩色底图及 HDR 发光对应的 .mat、DDS 和头文件。加 --double 检查双面透明的背面数量，加 --edit 将 .blend 与配方复制到独立目录，替换发光贴图、调整 HDR 强度及裁切阈值后再验证原生输出。结果保留在 .local/bridge-lab/material-check 的新目录中。

~~~powershell
python -B -X utf8 -m unittest discover -s converter/tests -t converter -p test_material_roundtrip.py -v
python -B -X utf8 converter/tests/smoke_material_roundtrip.py --double --edit
python -B -X utf8 converter/tests/smoke_material_roundtrip.py --kind auto-rig --edit
~~~
