# 原创 VFX 首批 · 制作规格

目标：从零制作四件无声、可编辑的动作特效；不读取游戏资源，不临摹官方效果。各自为独立场景，不装配，不计已验收覆盖率。
坐标：1 BU = 1 m（艺术比例），+Z 向上，XY 为地面。默认用正交镜头。每件只写自己的脚本与对象前缀。
交付：生成器 + `.blend` + 同源 1280 × 720 / 24 fps WebM 与 PNG 封面，无外部素材。单次播放。
技术验收：干净启动可重建；关键帧能读出激发、主体运动、消散；特效留在安全画幅；抽查首尾与封面；核对 WebM 尺寸、帧率、时长和无音轨。

| 作品 ID | 脚本 / 对象前缀 | 帧（封面） | 规格 |
| --- | --- | --- | --- |
| ART-VFX-001 碎光弧 / Shatterlight Arc | `shatterlight.py` / `ARC` | 1–48（19） | 青白三段不对称切光，暖金碎片；左下扫向右上，约 4 × 2.5 BU；1–8 蓄势，9–24 划过，25–40 碎片，41–48 消散。 |
| ART-VFX-002 绒焰信标 / Cinder Beacon | `cinder.py` / `CINDER` | 1–72（53） | 薄荷白至橘红、少量紫；空心弯月核心从左到右飞行约 6 BU；1–12 收束，13–20 成形，21–52 飞行，53–64 散焰，65–72 余烬。 |
| ART-VFX-003 折返雨脉 / Returning Rainline | `rainline.py` / `RAIN` | 1–60（32） | 冷紫与奶白折线纵向下落约 5 BU；三段不连续环弧及少量抛飞碎片，最大半径约 2 BU；1–10 预闪，11–20 下落，21–32 命中，33–48 扩散，49–60 熄灭。 |
| ART-VFX-004 潮汐刻环 / Tidal Glyph Ring | `tidal.py` / `TIDAL` | 1–96（58） | 砂金、海蓝、珊瑚断弧与几何刻度；直径约 4.5 BU，反向旋转并抬升不超过 1.5 BU；1–20 描绘，21–42 点亮，43–68 充能，69–86 解体，87–96 淡出。 |

各脚本只定义 `build(scene, seed, energy)`，由统一入口执行。可使用 `from common import ...` 提供的函数，也可定义特有曲线与动画。入口负责创建空场景、帧范围、世界、泛光与输出；效果脚本在 build 中调用 `common.camera(scene, location, target, ortho_scale)`，不自行保存、不执行渲染。颜色用线性 RGB。`energy` 缩放发光强度。特效元素使用对应前缀。无装配接口；开放曲线、碎粒与叠加发光是设计行为，不使用实体装配门。

辅助接口：`camera(scene, location, target, ortho_scale)`、`glow(name, color, strength)`、`curve(name, points, radius, material, cyclic=False)`、`keys(target, property_name, pairs, linear=True)`。曲线点可为 `(x,y,z)` 或 `(x,y,z,radius_multiplier)`；`keys` 传 `(frame, value)` 列表。`glow` 写着色器的自发光；强度可用 `keys(mat.node_tree.nodes['Emission'].inputs['Strength'], 'default_value', ...)` 编辑。
