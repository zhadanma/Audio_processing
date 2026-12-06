<p align="center">
  <img src="docs/images/app-icon.png" width="120" alt="Remee Music">
</p>

<h1 align="center">Remee Music</h1>

<p align="center">
  本地离线的音乐分轨处理桌面应用：<b>导入 → AI 分离 → 逐轨调音 / 5 段 EQ → 导出</b><br>
  Windows 桌面 · 全程离线 · 不需要联网，不上传任何音频
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-6E6BFF" alt="License"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-101010" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.12%20(bundled)-101010" alt="Python">
  <img src="https://img.shields.io/badge/status-hobby%20project-8C8C8C" alt="Status">
</p>

> **先读这段**：这是**个人业余作品**，源码公开但**不是** OSI 定义的开源软件——
> 非商业用途免费，**商业使用需单独授权**；不提供商业保障、不保证稳定。
> 你导入的音频版权始终归你，本项目不上传、不收集，也不对你使用它处理他人作品的行为负责。
> 完整条款见 [LICENSE](LICENSE)，第三方组件见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

---

## 目录

- [它是什么](#它是什么)
- [功能](#功能)
- [系统与硬件要求](#系统与硬件要求)
- [快速开始](#快速开始)
- [使用流程](#使用流程)
- [配置说明](#配置说明)
- [常见问题（FAQ）](#常见问题faq)
- [开发与测试](#开发与测试)
- [贡献指南](#贡献指南)
- [变更日志](#变更日志)
- [许可与法律声明](#许可与法律声明)

---

## 它是什么

![主界面](docs/images/screenshot-window.png)

把一个混音成品拆成 6 条可以单独调节的轨（人声 / 鼓 / 贝斯 / 吉他 / 钢琴 / 其他），
再把鼓细分到底鼓 / 军鼓 / 嗵鼓 / 镲片；每条轨都能调音量、静音、独奏和 **5 段参量 EQ**，
最后把混音或单轨导出。全部在你的电脑上完成，推理用 [MSST](https://github.com/ZFTurbo/Music-Source-Separation-Training)
加载 **BS-RoFormer 6 轨**模型。

技术上它是 **Python 3.12 + PySide6（Qt 6）** 的桌面程序，运行时不依赖系统 Python / conda / PATH：
解释器、依赖、ffmpeg、模型都放在项目文件夹里（见 [docs/05-runtime.md](docs/05-runtime.md)）。

## 功能

| 模块 | 说明 |
|---|---|
| 导入 | MP3 / WAV / FLAC / M4A / AAC / OGG / AIFF，统一重采样为 44.1 kHz 立体声；导入后**立刻能看波形、能试听整首歌** |
| 分离 | 一级 6 轨 BS-RoFormer（GPU 优先，CPU 可跑但慢）；支持取消、进度、显存/内存不足提示 |
| 鼓组细分 | DrumSep 把鼓拆成 4 轨（底鼓/军鼓/嗵鼓/镲片），可随时删除恢复原鼓轨 |
| 调音 | 逐轨音量（-60 ~ +12 dB，50 ms 平滑）、静音、独奏（组规则向下生效） |
| 分轨 EQ | 每条轨一个低架 + 3 峰值 + 高架；曲线拖节点改频率/增益，滚轮改 Q，可旁通/重置，参数随项目保存 |
| 播放 | 预渲染线程 + 有界队列，UI 卡顿不炸音；A/B 循环、主音量、播放头跟随 |
| 导出 | 混音或选中轨逐条导出；WAV 16/24-bit、FLAC、MP3（320 kbps，需 ffmpeg）；带峰值防削波、进度与取消 |
| 项目 | 一个项目 = 一个自包含文件夹（原始音频 + 分轨 + 混音状态 + 缓存 + 导出），可整体搬走；磁盘占用可视化、按级删除 |
| 其它 | 启动自检、模型 SHA256 校验、最近项目管理、深浅色标题栏、动效开关 |

![EQ 编辑器](docs/images/screenshot-eq.png)

## 系统与硬件要求

### 支持的系统

| 项目 | 要求 |
|---|---|
| 操作系统 | **Windows 10 1809+ / Windows 11，x64**（唯一支持目标；macOS / Linux 未适配，理论可移植但不提供支持） |
| 显示 | 1280×720 起，推荐 1440×900 以上（窗口最小 1180×720） |
| 磁盘 | 程序 + 运行时 + 模型约 **6 GB**；每个项目另占 **数百 MB ~ 2 GB**（16-bit/24-bit FLAC 分轨） |
| 依赖 | 无需安装 Python / conda / ffmpeg；摄像头、麦克风、网络都不需要 |

### 硬件基线（实测）

开发与测试机：**Windows 11 x64 / AMD Ryzen 9 7940HX（16 核）/ RTX 4060 Laptop 8 GB / 16 GB RAM**。

| 阶段 | 模型 | 耗时（340 s 歌曲） | 显存峰值 |
|---|---|---|---|
| 一级 6 轨分离 | BS-RoFormer | **72 s** | 4.9 GB |
| 鼓组细分 | DrumSep | **57–60 s** | 5.7–6.4 GB |

- **显卡**：NVIDIA（CUDA 12+ 驱动），**建议 8 GB 显存**；6 GB 可跑一级分离，鼓组细分可能不足。
  没有 NVIDIA 显卡也能用（CPU 推理约 **9 倍实时**，5 分钟的歌约 50 分钟）。
- **内存**：16 GB 起；处理 >10 分钟的长素材建议 32 GB。播放态常驻约 300–700 MB。
- **注意**：DrumSep 的 batch size 必须为 1，上游默认的 batch 8 会把 8 GB 显存打满并卡死
  （已在本项目代码里固定，见 [docs/quality-log.md](docs/quality-log.md)）。

> 以上是**实测环境**，不是最低保证。硬件差异很大，慢一些、显存紧一些都属正常。

## 快速开始

三种启动方式，任选其一（都需要项目文件夹完整，含 `runtime/`、`vendor/`、`models/`）：

| 方式 | 操作 |
|---|---|
| 双击 | 资源管理器里双击 **`start.cmd`** |
| PowerShell | `.\run.ps1` |
| 手动 | `.\runtime\python\python.exe -m app.main` |

首次启动会弹一次「自检」（模型 / ffmpeg / 音频输出 / 计算设备 / 数据目录），
之后不再自动弹，可从「设置 → 运行自检」手动再跑。

**如果模型或 ffmpeg 缺失**：程序仍能启动，但无法分离 / 无法解码 m4a、导出 MP3。
模型放置方式见 [docs/model-manifest.md](docs/model-manifest.md)，
ffmpeg 放 `vendor/ffmpeg/ffmpeg.exe`（或在设置里指定路径）。

## 使用流程

1. **导入**：工具栏「导入…」或 `Ctrl+O`。导入完成后右侧显示整首歌波形，可以直接按空格试听。
2. **分离**：点「分离」（`Ctrl+R`）。默认 6 轨，GPU 上 4 分钟的歌约 1 分钟。
   鼓需要更细时点「鼓组细分」（`Ctrl+D`）。
3. **调音**：左侧每条轨有 M / S / 音量；点行尾 **EQ** 在行下方展开 5 段 EQ：
   - 拖节点：横向改频率、纵向改增益（`Shift` 只改增益、`Ctrl` 只改频率）
   - 滚轮悬停节点：改 Q（架式段是斜率）
   - 双击节点：该段归零；方向键：微调
   - 「旁通」保留参数但不生效，「重置」把 5 段归零
4. **试听**：传输条播放/暂停、点波形定位、`A`/`B` 设循环点、`L` 开关循环。
5. **导出**：`Ctrl+E`。可以导出整体混音，也可以勾选任意几条轨逐条导出
   （单轨导出可勾选「应用当前处理（增益 + EQ）」）。
6. **保存**：混音改动 2 秒后自动保存；`Ctrl+S` 立即保存。

快捷键：`Space` 播放/暂停 · `←/→` ±5 s · `M` 静音选中轨 · `L` A/B 循环 ·
`Ctrl+O` 导入 · `Ctrl+R` 分离 · `Ctrl+D` 鼓组细分 · `Ctrl+E` 导出 · `Ctrl+S` 保存。

## 配置说明

### 数据目录

默认 `%LOCALAPPDATA%\AudioProcessing\`（应用已改名 Remee Music，但目录名沿用旧版，
**已有项目不用迁移**）。目录不可写时自动退到 `%TEMP%\AudioProcessing\`。

```
AudioProcessing\
├─ settings.json      # 全局设置（原子写）
├─ logs\app.log       # 滚动日志，排错先看这里
├─ models\            # 模型目录（可在设置里改）
└─ projects\<项目名>\  # 一个项目 = 一个自包含文件夹
   ├─ project.json  project.json.bak
   ├─ original\      # 原始文件 + normalized.wav（44.1k/立体声/float）
   ├─ stems\         # 各级分离结果（FLAC）
   ├─ cache\         # 波形包络缓存（可删，会自动重建）
   └─ exports\       # 默认导出目录
```

### 设置项（设置对话框 / `settings.json`）

| 字段 | 默认 | 说明 |
|---|---|---|
| `device` | `"auto"` | 分离设备：`auto`（有 GPU 用 CUDA）/ `cuda` / `cpu` |
| `output_device` | `null` | 音频输出设备名，空 = 系统默认 |
| `models_dir` | `null` | 模型目录；空 = 数据目录下 `models/` |
| `ffmpeg_path` | `null` | 手动指定 ffmpeg；空 = 内置 → PATH 自动查找 |
| `master_volume_db` | `0.0` | 主音量（-60 ~ +12 dB），保存后下次启动沿用 |
| `peak_normalize` | `true` | 导出默认开启「防止削波」 |
| `follow_playhead` | `true` | 波形跟随播放头滚动 |
| `animations` | `true` | 启动窗 / 入场 / 空态漂移。**应用内开关优先于 Windows「动画效果」** |
| `recent_projects` | `[]` | 最近打开（最多 10 个，缺失的会自动过滤） |
| `selfcheck_done` | `false` | 是否已做首次自检 |

### 环境变量

| 变量 | 作用 |
|---|---|
| `QT_QPA_PLATFORM=offscreen` | 无头运行（测试/截图用），不会弹窗口 |
| `PYQTGRAPH_QT_LIB=PySide6` | 程序内部已设置；若你混装其它 Qt 绑定可显式指定 |
| `LOCALAPPDATA` / `TEMP` | 决定数据目录与兜底目录 |

### 换机器 / 重装

`runtime/`、`vendor/`、`models/` 都不进版本库，重建方式见
[docs/05-runtime.md](docs/05-runtime.md)；模型清单与校验和见
[docs/model-manifest.md](docs/model-manifest.md)。

## 常见问题（FAQ）

**Q：双击启动后一闪而过 / 提示 App exited with code 1？**
先看日志 `%LOCALAPPDATA%\AudioProcessing\logs\app.log`（或兜底的 `%TEMP%\AudioProcessing\logs\app.log`）。
最常见原因是 `runtime\python` 被删/被杀软隔离，或 `models\` 目录不完整。

**Q：分离按钮点了没反应 / 报"分离模型不完整"？**
「设置 → 模型状态」看缺哪个文件；模型必须放在 `models/roformer/sw6/` 下（含 `config.yaml` 与
`model.ckpt`）。SHA256 与体积要和清单一致，下载中断是最常见原因。

**Q：导入 m4a/aac 报"找不到 ffmpeg"？**
把 `ffmpeg.exe` 放到 `vendor/ffmpeg/`，或在「设置 → ffmpeg」里指定。

**Q：导出 MP3 选项是灰的 / 看不到？**
同上，MP3 依赖 ffmpeg；没有 ffmpeg 时仍可导出 WAV/FLAC。

**Q：分离特别慢？**
没在用 GPU。自检里确认"计算设备"是 CUDA；笔记本要接电源（电池模式会限制功耗），
并确保是独显而不是集显在跑。CPU 模式约 9 倍实时，属正常。

**Q：分离到一半报显存/内存不足？**
关掉其它占显存的程序；把「分离设备」改成 CPU 再试（慢但不会 OOM）；
鼓组细分比一级更吃显存。

**Q：为什么吉他/钢琴轨听起来很糊或几乎没声音？**
6 轨模型对音色接近的乐器（吉他/钢琴）能力有限，且很多歌里这两件乐器本来就少。
这是模型上限，不是参数问题。

**Q：启动动画没了 / 界面不动了？**
本机 Windows「动画效果」关闭时，旧版本会把动画一起跳过。现在改为应用内开关
（设置里「启动与界面动效」，默认开），不受系统开关影响。想关掉开场就在设置里取消勾选。

**Q：项目打不开了，提示 project.json 损坏？**
程序会用 `project.json.bak` 自动恢复；两个都坏时会提示。原始音频与分轨文件仍在
`original/`、`stems/` 下，可手工抢救。

**Q：改动混音后没保存就崩了？**
混音改动有 2 秒自动保存，最多丢 2 秒内的改动；分离与导出都是原子落盘，不会留半个文件。

**Q：能处理多长的歌？**
>15 分钟会提示耗时与内存风险，>2 小时直接拒绝。建议先裁剪再分离。

**Q：支持 macOS / Linux 吗？**
没有适配。技术上 Qt 与 Python 是跨平台的，但模型推理、端口与打包都只在 Windows 验证过，
不提供支持。

## 开发与测试

```powershell
# 全量单元测试（约 10 秒）
$env:QT_QPA_PLATFORM='offscreen'
.\runtime\python\python.exe -m pytest -q

# 端到端冒烟：导入 → 分离 → 混音 → 导出（需要一首歌或生成的测试音频）
.\runtime\python\python.exe -u scripts\e2e_smoke.py "songs\你的歌.mp3"

# QA 清单（导入格式、取消、真值表、导出校验……）
.\runtime\python\python.exe -u scripts\qa_check.py --skip-perf

# 重新生成应用图标 / 第三方许可全文
.\runtime\python\python.exe scripts\make_icon.py
.\runtime\python\python.exe scripts\fetch_licenses.py
```

代码结构（详见 [docs/07-frontend-api.md](docs/07-frontend-api.md)）：

```
app/
├─ core/          # 混音、EQ、播放引擎、波形包络、峰值——纯计算，不依赖 UI
├─ separation/    # MSST 适配器、模型清单、分离任务
├─ project/       # project.json 数据模型与原子存储
├─ export/        # 导出任务
├─ io/            # 导入解码、ffmpeg 查找
├─ ui/            # Qt 界面（主题、主窗口、轨道面板、EQ、波形、启动窗、各对话框）
└─ controller.py  # 应用层：把领域模块与 UI 接起来（唯一契约）
```

## 贡献指南

欢迎 Issue 与 PR，但请先读 [CONTRIBUTING.md](CONTRIBUTING.md)。几条硬要求：

1. **先开 Issue 对齐**（尤其是新功能 / 大重构），避免白写。
2. **一个 PR 只做一件事**，描述里写清动机、行为变化、验证方式。
3. **必须带测试**：`pytest` 全绿；涉及界面的改动附离屏截图；涉及音频的改动说明听感验证方式。
4. **代码风格**：PEP 8、四空格缩进、公开函数带类型标注、注释用中文说明"为什么"；
   UI 文本用中文；不要引入新的重量级依赖（Qt/音频/DSP 相关请先讨论）。
5. **提交信息**：`feat|fix|docs|test|refactor(scope): 一句话`，正文写清"原问题 → 现在怎么做"。
6. 不要在 PR 里提交模型权重、`runtime/`、`vendor/`、`.scratch/`（已在 `.gitignore`）。

## 变更日志

见 [CHANGELOG.md](CHANGELOG.md)。当前版本 **v0.7.0**。

## 许可与法律声明

**1）本项目是个人业余作品，不是商业产品。**

- 源码公开（source-available），按 **[PolyForm Noncommercial 1.0.0](LICENSE)** 授权。
- **非商业用途免费**；**商业使用（含公司内部生产经营）需单独书面授权**。
  "免费"不等于"可以随便商用"；它也不是 OSI 定义的开源许可，请勿混用这两个概念。
- **不提供商业保障**：没有 SLA、没有商业支持、不承诺修复时限；按"现状"提供，
  不保证稳定、不保证不丢数据。**请务必备份原始音频。**

**2）你导入的内容，版权是你的。**

- 你导入、分离、试听、导出的音频及其分离结果，**版权归你（或原权利人）所有**；
  本项目不主张任何权利，**不上传、不收集、不转存**任何音频——所有处理都在本机完成。
- 你应确保自己**有权处理这些音频**（拥有版权、获得授权，或属于合理使用）。
  用本软件处理他人作品产生的侵权责任由**你**承担；作者不参与、也不知悉你的使用场景，
  **不承担相关责任**。

**3）使用风险。**

- 分离结果是统计模型的估计，不保证质量；导出前请自行判断是否可用。
- 提升 EQ 或叠加多轨可能削波；导出时的"防止削波"只是兜底。
- 磁盘故障、断电、程序缺陷都可能造成文件损坏或丢失，作者不承担数据损失责任。
- 在法律允许的最大范围内，作者不对使用或无法使用本软件造成的任何直接/间接损失负责。

**4）第三方组件。**

Qt/PySide6、FFmpeg、PyTorch、numpy、libsndfile 等按各自许可分发，
清单与义务见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)，许可全文在 [`licenses/`](licenses/)。
**模型权重不在本仓库、也不在本许可范围内**，其许可状态见
[docs/model-manifest.md](docs/model-manifest.md)（一级权重目前为 `unknown`，
对外分发前必须澄清）。

> 以上内容不构成法律意见。用于商业场景前请咨询律师。

---

<p align="center">
  <sub>Remee Music · 个人爱好项目 · 用 PySide6 与 BS-RoFormer 搭起来的小工具</sub>
</p>
