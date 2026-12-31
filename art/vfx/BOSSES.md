# LocalExile-Art · 首领特效集 01

19 件原创特效，合计 1,996 帧，单次播放约 83.17 秒。塑界者 8 件，希鲁斯 11 件。**LocalExile-Art contributors** 以 [MIT](../../LICENSE) 许可提供这一组的生成代码、Blender 工程、同源预览与封面。再分发时保留许可和版权声明。此包不含官方模型、动画、贴图、声音、录像、数据库或角色。项目独立维护。

## 观看与编辑

完整解压后，在包根目录双击 `public/art/bosses.html` 即可离线浏览。桌面版 Edge 或 Chrome 可播放 WebM。选择作品会开始播放，点击阶段名跳转到该段首帧。暂停时可用方向键检查相邻帧，底部有播放速度、循环、连播和全屏控制。部分镜头含高亮脉冲和快速闪光，初始页面只展示静态封面。

`public/art/ART-VFX-005.blend` 至 `ART-VFX-023.blend` 可单独打开。工程默认停在封面帧，时间线上有英文阶段标记。按 F12 检查成片，切到渲染视图查看发光材质。普通实体视图只展示几何外形。编号 00 的集合为预览地面，需要单独合成时可以关闭它的渲染可见性。工程自带合成器泛光与程序材质，场景内的 COPYING.txt 保留许可。所有工程都使用相对的 `//frames/frame-` 输出前缀，批量渲染时请为每项指定独立目录。

## 作品与阶段

各作品 ID 均以 `ART-VFX-` 开头。表中阶段数字为 24 fps 下的起始帧，帧号从 1 开始。光束、轨迹、破片、法阵和时序由生成器自行设计，播放节奏便于审片。希鲁斯的幻影和塑界者的双影用抽象光源代替人物，传送门展示通道与穿越迹线，不含召唤物。

| 编号 | 首领与候选技能 | 作品 | 生成器 | 总帧 / 封面 | 阶段起点 |
| --- | --- | --- | --- | --- | --- |
| 005 | Shaper · 天界光束 | 星髓贯流 · Astral Lance | `astral_lance` | 96 / 47 | 1 聚星 → 21 放束 → 28 持续贯流 → 82 熄束 |
| 006 | Shaper · 三连球 | 烁金连星 · Sunfall Triplet | `sunfall` | 96 / 42 | 1 聚能 → 13 三次发射 → 27 加速飞行 → 49 连续命中 → 80 残星 |
| 007 | Shaper · 传送重击 | 折天坠 · Vault Break | `vault_break` | 84 / 49 | 1 隐没 → 16 落点预警 → 34 再现下坠 → 44 砸地 → 61 碎屑沉降 |
| 008 | Shaper · 弹幕阶段 | 天幕漏星 · Star Sieve | `star_sieve` | 120 / 57 | 1 护罩升起 → 15 多向弹幕 → 31 撞击护罩 → 85 尾波 → 109 护罩退场 |
| 009 | Shaper · 追踪异象与冰地 | 蓝蚀寒井 · Cold Well | `cold_well` | 120 / 68 | 1 异象成形 → 12 弯道追踪 → 45 触地 → 55 冰涡驻留 → 97 消融 |
| 010 | Shaper · 召唤传送门 | 星涡裂隙 · Rift Gate | `rift_gate` | 108 / 56 | 1 撕开 → 12 裂隙展开 → 33 通道维持 → 84 闭合 → 96 爆散 |
| 011 | Shaper · 放逐脉冲 | 远界逐潮 · Exile Pulse | `exile_pulse` | 84 / 38 | 1 聚场 → 21 向外脉冲 → 37 空间扭转 → 62 余波 |
| 020 | Shaper · 瞬移与双影协击 | 双星错位 · Stellar Parallax | `parallax` | 108 / 58 | 1 收拢 → 14 错位显形 → 30 双影交替 → 54 交叉命中 → 86 回收 |
| 012 | Sirus · 死亡连射 | 绯红裁决 · Crimson Verdict | `red_verdict` | 96 / 68 | 1 预瞄 → 21 密集连射 → 45 转向追击 → 66 终击 → 78 灼痕 |
| 013 | Sirus · 旋转四束 | 四极焚轮 · Cardinal Pyre | `crossfire` | 120 / 67 | 1 四向汇聚 → 18 熔芯点燃 → 28 四束展开 → 37 旋扫 → 105 收束 |
| 014 | Sirus · 三环陨石迷宫 | 烬城天坠 · Caldera | `caldera` | 120 / 74 | 1 传入 → 9 三环筑墙 → 31 出口引导 → 65 陨石下落 → 79 落地爆破 → 103 熄灭 |
| 015 | Sirus · 移动风暴 | 赤蚀风眼 · Black Gale | `black_gale` | 124 / 64 | 1 风眼生长 → 17 云墙聚合 → 37 移动侵蚀 → 101 风眼瓦解 |
| 016 | Sirus · 双墙走廊 | 断狱长廊 · Fault Lane | `fault_lane` | 112 / 60 | 1 双墙竖起 → 22 左右交替 → 42 弹道穿越 → 93 墙体崩散 |
| 017 | Sirus · 陨星雨 | 烙星雨 · Ember Rain | `ember_rain` | 112 / 49 | 1 落点预警 → 14 错峰坠落 → 26 多次撞击 → 76 灼地 → 95 冷却 |
| 018 | Sirus · 分身环与齐射 | 伪日列阵 · False Suns | `false_suns` | 96 / 59 | 1 环形布阵 → 23 幻象聚能 → 43 真源指向 → 54 穿心射击 → 76 幻象消隐 |
| 019 | Sirus · 地面喷发 | 逆涌地脉 · Fissure Choir | `fissures` | 104 / 62 | 1 裂地 → 15 不稳定喷口 → 41 爆破波 → 49 依次喷发 → 84 冷却 |
| 021 | Sirus · 瞬移点射 | 暗步断闪 · Afterimage | `afterimage` | 76 / 46 | 1 原地蓄势 → 13 瞬移 → 26 现身瞄准 → 43 单束命中 → 56 烟迹 |
| 022 | Sirus · 幻影蓄能轰击 | 熔界长痕 · Ruin Rail | `ruin_rail` | 108 / 60 | 1 高空汇流 → 22 目标锁定 → 39 能量下击 → 46 地面贯穿 → 76 熔痕冷却 |
| 023 | Sirus · 地毯轰炸与连锁爆破 | 逐烬引爆 · Cinder Chain | `fuse_field` | 112 / 70 | 1 播撒 → 16 布雷 → 34 游走 → 53 触发波 → 59 连锁爆破 → 94 熄火 |

## 对应关系与限制

本地核对时，19 条主路径均存在，16 条另有表行别名。离线目录按首领分组，组内按作品 ID 排序。双击网页仅展示静态封面，首次播放后默认连续浏览。使用工程链接可以另存文件，本地网页上的视频和封面链接会在新标签页打开。

`art/vfx/works.json` 中的 `candidate` 记录首领、技能检索词、相对目录线索和设计理由。可在自己的索引中将 `lookup` 拼到 `metadata/effects/spells/monsters_effects/` 下的 `atlasofworldsbosses/theshaper/` 或 `atlasexiles/orion/`。商城变体和剧情对象不在本包范围内。目录名、表行别名只用于定位，不足以确认实际覆盖。

- 010、011、015 只有路径线索。009 的地面效果与其他技能可能共用资源，020 的路径只佐证瞬移。012 采用终局连射作为候选，021 展示基础点射，022 单列高空蓄能与焦痕。
- 008 只表现多向弹幕和护罩交互，014 展示三环，018 用环形光源演示威胁和主束。未独立制作各难度变体、人物演出和完整首领战。时间、距离、弹数均为创作参数。
- 客户端补丁号与全量清单未核定。全部关联保留待人工验收状态，`relatedEffectIds` 为空。不要把作品数当作官方技能总数或已验收数。

## 从源码重建

在包根目录或仓库根目录运行。以下 PowerShell 示例假定 Blender、FFmpeg、ffprobe、Python 已在 PATH 中，也可将 blender 替换为可执行文件绝对路径。生成单项只用 Blender 内置 Python，完整打包脚本用 Python 3.10 以上版本的标准库。

```powershell
blender -b --factory-startup --python-exit-code 1 -P art/vfx/render.py -- astral_lance .local/vfx/test-lance --frames 1,47,96 --energy 0.65
python -X utf8 art/vfx/boss_pack.py --blender blender --only caldera --encode
python -X utf8 art/vfx/boss_pack.py --blender blender --force --encode --pack .local/vfx/boss-vfx-mit.zip
blender -b --factory-startup --python-exit-code 1 -P art/vfx/verify_bosses.py -- .local/vfx/verify --public
```

第一行把调整亮度的试片放在独立目录。第二行构建单项工程与 WebM。第三行仅供本机预览，会重新渲染并覆盖本集合的本地正式序列、公开副本和离线页，先备份手动修订。对外发布请按 tools/RELEASE.md 另建清理副本，勿直接提交本地重渲的媒体。第四行把打包工程分别复制到空目录，关闭脚本自动执行，检查许可、路径、时间轴和素材依赖，再从工程渲染首帧、封面和末帧。解压后可直接执行第四行。ZIP 根目录的 SHA256SUMS 用于核验文件完整性。

调整 `--energy`（0.25–2，默认 1）可以改变发光强度。清单中的 seed 控制随机碎片与轨迹，需使用新目录或全帧强制重建。改变配色可编辑 `art/vfx/bosses/brushes.py` 内的 DAY、NIGHT、ASH，尺寸和运动关键帧位于对应生成器的 build 中。直接在工程中编辑时请改材质与关键帧，场景的 seed 和 energy 自定义属性仅记录生成设置。没有外部贴图或模拟缓存。不同 GPU 和色彩管理版本可能引起细小像素差异，VP9 有损预览与 PNG 在细线和暗部会有差别。

## 工具

本批使用 Blender Foundation 的 Blender 5.2.3 LTS（EEVEE、AgX，GPL-3.0-or-later）和 FFmpeg 项目的 FFmpeg / ffprobe N-129046-g3a78197c4c-20261118（本机 GPL v3+ 构建，使用 libvpx-vp9 编码）。工具及其二进制依赖不随包分发。预览均为 1280 × 720、24 fps、VP9 WebM，无音轨，默认单次，尾帧回到静态背景。
