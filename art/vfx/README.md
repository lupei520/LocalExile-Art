# 本地原创特效研究包

## 首领特效集 01

[双击打开离线播放器](../../public/art/bosses.html) · [作品表、许可与重建方法](BOSSES.md)

ART-VFX-005 至 023 为塑界者 8 项、希鲁斯 11 项。下列四件习作和首领系列共 23 件，均由 LocalExile-Art contributors 使用 AI 在 Blender 中原创制作。生成器、工程、封面和预览按 [MIT](../../LICENSE) 许可开放，发布副本在 `public/art/`。技能对应关系待人工验收。

## 初代四件习作（仅 ART-VFX-001 至 004）

这里的生成器从零创建原创动画场景，不导入 Path of Exile 客户端文件、模型、纹理或录像。四件作品只借用了“挥斩、飞行焰核、落雷、环形能量”的运动类别；不是任何官方技能，不能据此给真实游戏效果 ID 归档。

### 作品

见 [works.json](works.json)：稳定作品 ID、名字、类别、帧范围、种子、阶段和本地渲染相对路径。公开副本见 [发布清单](../../public/art/works.json)。作品保持 **待人工验收**，不计入已验收覆盖率。

| ID | 原创作品 | 动画 |
| --- | --- | --- |
| ART-VFX-001 | 碎光弧 · Shatterlight Arc | 48 帧 / 2 秒：收聚、三重折射切光、碎片逸散、消散 |
| ART-VFX-002 | 绒焰信标 · Cinder Beacon | 72 帧 / 3 秒：聚拢、空心弯月成形、弧线飞行、散焰、余烬 |
| ART-VFX-003 | 折返雨脉 · Returning Rainline | 60 帧 / 2.5 秒：预闪、折线下落、不连续环弧命中、碎片扩散、熄灭 |
| ART-VFX-004 | 潮汐刻环 · Tidal Glyph Ring | 96 帧 / 4 秒：断弧描绘、点亮、双层反向旋转、抬升解体、淡出 |

### 重建

使用 Blender 5.2.3 LTS（当前验证版本），无需第三方 Python 包。生成器共享 `common.py`；在项目根目录运行，例如：

```powershell
blender -b --factory-startup --python-exit-code 1 -P art/vfx/render.py -- shatterlight ".local/vfx/ART-VFX-001-shatterlight" --frames all
```

把 `shatterlight` 与输出目录替换为 `cinder`、`rainline` 或 `tidal` 对应项。`--frames all` 会保存完整 1280 × 720 PNG 序列和自包含 `.blend`；省略 `--frames` 只保存可编辑工程。`--draft` 渲染半尺寸帧到 `draft/`，不写工程；改过强度或种子时用新输出目录，避免混合不同参数的帧。

本机渲染目录 .local/vfx/ART-VFX-* 被 Git 忽略。发布版每件作品含 .blend、24 fps 的无声 VP9 WebM 和 PNG 封面，四件的时长分别为 2、3、2.5、4 秒。发布前需按[打包流程](../../tools/RELEASE.md)清理导出文件并复核，勿直接提交本地渲染目录。

参数：`seed` 控制可复现碎片形状/时序，`energy` 允许 0.25–2 倍发光强度。渲染器、分辨率、帧率和作品 ID 都保存在工程 / `works.json` 中；素材无外部贴图、模型、录音或付费依赖。
