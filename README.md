# LocalExile-Art · 流放之路特效库

用 Blender 从零制作的 **631 件原创动效**。可按中英文名称、动作类别和作品编号查找，按阶段慢放、逐帧查看、收藏，或打开工程编辑。所有画廊都可以在没有游戏文件的电脑上使用。

[![火球、星髓贯流、冰霜新星、四极焚轮、星涡裂隙、电弧、赤蚀风眼和战旗的 Blender 渲染画面](public/art/showcase.jpg)](https://github.com/lupei520/LocalExile-Art/releases/tag/v0.2.0)

**[下载动效包](https://github.com/lupei520/LocalExile-Art/releases/tag/v0.2.0)**　·　[法术精选 MP4 · 32 秒](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Spell-Atlas-12.mp4)　·　[首领合集 MP4 · 83 秒](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Shaper-Sirus.mp4)

## 先看一件动效

下载任一主题 ZIP，**完整解压，双击 index.html**。建议先试第 01 包，搜索“火球”或 Fireball，点击卡片，在时间轴下选择“飞行”或“引爆”，用左右方向键逐帧查看。原作工程、WebM、PNG 和作品清单都在包内的 public/art 目录。播放器不需要联网、安装 Python 或 Blender。

| 主题包 | 件数 | 下载大小 |
| --- | ---: | ---: |
| [00 · 首领与初代 · 塑界者 8、希鲁斯 11、基础动作 4](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-00-Studies.zip) | 23 | 90.1 MB |
| [01 · 投射、连锁、新星、法球与光束](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-01-Projectiles.zip) | 94 | 266.0 MB |
| [02 · 落雷、降落、地形、旋涡、波前与喷发](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-02-Elements.zip) | 67 | 208.1 MB |
| [03 · 爆破与连锁引爆](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-03-Blasts.zip) | 59 | 176.2 MB |
| [04 · 光环](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-04-Auras.zip) | 84 | 316.7 MB |
| [05 · 护盾、诅咒、连接与烙印](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-05-Wards.zip) | 61 | 194.8 MB |
| [06 · 召唤](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-06-Summons.zip) | 109 | 324.2 MB |
| [07 · 陷阱与图腾](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-07-Devices.zip) | 52 | 166.8 MB |
| [08 · 传送、位移、刀光、触须、奉献、战旗与符阵](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/Exile-VFX-08-Rituals.zip) | 82 | 257.2 MB |

[SHA-256 校验表](https://github.com/lupei520/LocalExile-Art/releases/download/v0.2.0/SHA256SUMS.txt) · 每个 ZIP 内另附逐文件校验表。

## 在同一个画廊里浏览

1. [下载项目源码](https://github.com/lupei520/LocalExile-Art/archive/refs/heads/main.zip)并解压，或使用 Git 克隆仓库。仓库自带第 00 包的 23 件作品，其中 19 件首领动效也可以直接打开 [public/art/bosses.html](public/art/bosses.html) 离线观看。
2. 从第 01 至 08 包中任选，将每包的 **public** 文件夹合并到仓库根目录的同名文件夹，保留子目录结构。不必复制各包顶层的 index.html。装齐八包后，统一画廊显示 631 件。
3. 使用 Python 3.10 或更高版本，在 Windows 双击 [启动特效库.cmd](启动特效库.cmd)，或在项目根目录运行以下命令。仅使用标准库。

~~~powershell
python -X utf8 gallery.py --open
~~~

收藏保存在当前浏览器，可以导出 JSON。更新作品后点击页脚“刷新作品”。若数量不变，检查文件是否位于 public/art/spells/主题目录/works.json，避免多套一层目录。

## 原创制作与项目进度

项目贡献者使用 AI 在 Blender 中创建几何、材质、关键帧与镜头。预览均来自对应工程，1280 × 720、24 fps、无音轨。打开 .blend 后按 F12 查看带发光合成的画面。重建方法见 [基础动作](art/vfx/README.md)、[首领动效](art/vfx/BOSSES.md) 和 [法术图鉴](art/spells/README.md)。

608 件法术作品覆盖 26 类动作，另有 19 件首领作品、4 件基础习作，共 41,184 帧。1,188 条法术记录存在候选关联。**技能关联仍待人工验收**，作品数不代表 POE 1 的独立效果总数或覆盖率。

[合作开发协议](CONTRIBUTING.md)列出 F01 至 F08 的功能、验收方法和 Blender 交付清单。可通过 [Issue 认领任务](https://github.com/lupei520/LocalExile-Art/issues/new/choose)，提交时使用 [PR 模板](.github/pull_request_template.md)。

## 生成本地索引

使用 Python 3.10 或更高版本，无需安装第三方 Python 包。准备 LocalExile 导出的数据目录，包含 `game-files.zip` 或 `tables/MiscAnimated.json`。以下命令在仓库根目录运行，示例假设两个项目位于相邻目录。

```powershell
python -X utf8 catalog.py "../local exile/data"
python -X utf8 -c "import catalog; print(catalog.stats()['types'])"
```

如需核对客户端目录，可在执行上述命令前运行以下可选步骤。它只枚举文件名，依赖本地已编译的 LocalExile PoEDataExtractor、.NET 10 SDK 和该项目的 Node 解码工具。将第一个参数改为自己的客户端路径。使用其他构建目录时，设置 MSBuild 属性 `DataTools` 指向对应的 DLL 目录。

```powershell
dotnet run --project tools/PathList -- "../local exile/Client" ".local/client-paths.txt" "../local exile/Tools/ooz/ooz_worker.mjs"
```

索引脚本把 `.local/client-paths.txt` 与导出数据合并，生成 `.local/catalog.sqlite`。切换客户端版本时，使用同一版本的清单和数据重新构建；重建后可在浏览器点「本次变化」查看与上次成功索引相比新增、移除的路径（仅保留最近一次差异，不代表效果已确认）。没有文件名清单时只能统计导出数据中的路径。中文名称和分类规则用于辅助搜索，仍需人工核对。

## 开放范围

本版代码及 631 件原创工程、预览和封面由 LocalExile-Art contributors 按 [MIT 许可](LICENSE) 开放，分发时保留版权和许可声明。技能名称只用于检索和讨论。本地数据、游戏文件和个人预览不随仓库发布。原创作品须单独注明作者与许可。项目由社区独立维护。

## 测试

```powershell
python -m unittest discover -s tests -v
python tests/smoke_browser.py --browser "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
```

浏览器冒烟测试会在临时目录生成小型索引，不读取、覆盖或依赖你的真实游戏数据。安装 Playwright Python 包，并指定本机 Chromium、Chrome 或 Edge 可执行文件即可运行。
