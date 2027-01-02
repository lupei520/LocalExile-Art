# 顶点法线往返

用 `bridge.py import` 导入，再用 `bridge.py export` 导出配方或单个工程，工具会自动检查并保留绑定姿态的原生顶点法线。这个功能独立于 `--restore-normal-maps`，后者只负责 NormalGlossAO 贴图。已有工程如果缺少法线备份，可以把原包重新导入新目录，原工程上的编辑需要保留在原目录。

## 查看结果

- 导入目录的 `report.json` 中，`assets[].scene.bindNormals.cached` 列出成功保存并重开核验的网格，`skipped` 列出未备份的网格。`isolatedFaces` 表示绑定姿态下面积为零的面数。工具保留它们的几何和索引，设为平面着色，避免影响相邻有效面的平滑法线。
- 导出目录的 `work/<资产名>/<资产名>.blender-report.json` 中，`bindNormals.restored` 列出恢复了原法线的网格，`skipped` 列出含备份标记但不满足条件的网格。没有备份标记的常规工程仍按 Blender 当前的网格导出。

## 编辑保护

工具在独立 Blender 后台进程内读取 glTF 导入器完成坐标系和绑定姿态转换后的法线，存入网格上的隐藏顶点属性 `.b2p_bind_normal`。可编辑工程保留 Blender 自身的分离法线，以便在骨骼运动时更新着色。只在导出临时进程里启用浮点顶点法线，不会将这个改动写回工程。

修改坐标、拓扑、锐边、平滑状态、分离法线或隐藏备份会改变校验摘要，工具随即使用当前编辑结果。链接网格、含形态键的网格和带骨架以外修改器的网格跳过备份恢复。修改材质、UV 或动画通常可继续使用备份。若需手动停用，可以移除网格数据中的自定义属性 `b2p_bind_normal_sha256`。

当前实测环境为 Blender 5.2.3 LTS。后台导入器仅在已识别的 glTF 接口上临时读取数据，出现异常也会恢复原函数。Blender 低于 5.2、接口不匹配或配套 B2P 缺少支持时，仍可按原流程导入，报告会显示 `available=false`。原生编码存在法线量化，重新打包后仍可能出现小的向量偏差。零面积面本身没有稳定的几何法线。如果动画会将重合顶点拉开，需要人工检查展开后的着色。

## 回归

在本仓根目录运行以下命令，需要本机 Blender、B2P 和 AssetPipeline。

~~~powershell
python -B -X utf8 converter/tests/smoke_normals.py
~~~

脚本自建带退化极点和相邻不同着色面的网格，验证静态与单骨动作的原生再导出、编辑预览、骨骼带动法线变化、仅选 attack 动作、编辑保护及源文件摘要。输出存于 `.local/bridge-lab/normal-analysis/` 下独立新目录。
