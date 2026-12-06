# 变更日志（Changelog）

本项目的所有重要变更都记录在这里。格式参考
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。
日期为本地日期（Asia/Shanghai）。

## [0.8.0] - 2026-12-06

### 移除

- 删除两个从未接入应用的模型及其权重（约 660 MB）：
  `htdemucs_6s`（52.4 MB）与 `bs_roformer_ep317`（2 轨级联第一级，609.7 MB）。
  模型状态页现在只列真正参与分离的两个模型，不再出现「未接入」条目。
  M0 的评估结论仍保留在 [docs/quality-log.md](docs/quality-log.md) 与
  [docs/04-m0-report.md](docs/04-m0-report.md)。

### 新增

- **项目许可**：[LICENSE](LICENSE) 采用 PolyForm Noncommercial 1.0.0
  （非商业免费；商业使用需单独书面授权），并写明用户内容版权归用户、
  作者不承担侵权与数据损失责任。
- **第三方声明**：[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) 逐项列出组件、
  版本、许可与 LGPL 义务；[`licenses/`](licenses/) 收录 9 份许可全文
  （LGPL-3.0/GPL-3.0、LGPL-2.1、Apache-2.0、MIT、BSD-3、ISC、MPL-2.0、PSF-2.0、OFL-1.1）。
- **用户文档**：[README.md](README.md) 重写为完整使用说明（功能、系统与硬件要求、
  快速开始、使用流程、配置项、FAQ、开发测试、贡献、许可声明）。
- **贡献指南**：[CONTRIBUTING.md](CONTRIBUTING.md)（Issue/PR 流程、代码规范、测试要求、提交信息格式）。
- **关于页**：新增「许可与法律」页签，写明非商业许可、用户内容版权、风险提示与免责；
  组件表补全版本与许可（FFmpeg 修正为 LGPL-3.0-or-later，Qt 为 LGPL-3.0-only）。
- 依赖审查脚本产物：确认 `app/` 与 `scripts/` 中**没有未声明的第三方导入**；
  13 个依赖（beartype、demucs、einops 等）仅由内置 MSST 推理子进程使用，不是应用直接导入。

### 修复

- **ffmpeg 调用没有超时**：坏文件或异常环境会让 `ffprobe`/解码卡死，导入（同步调用）
  与 MP3 导出线程会永久挂起。现在 `probe` 120 s、解码 30 min、MP3 编码 30 min 超时，
  超时转成可读错误（"音频解码超时" / "MP3 编码超时"），导出会清理临时文件。
- **同名重新导入残留旧分轨**：`project.json` 重建后旧 `stems/` 文件无人引用，
  却继续占几百 MB 且不出现在节点列表里。现在 `ProjectStore.create(overwrite=True)`
  会清掉旧的 `stems/` 与 `cache/`（`original/`、`exports/` 是用户文件，不动）。
- **磁盘占用「其他」行的文件数**误显示为全项目文件总数，改为剩余文件数。
- `soundfile` 读取失败转 ffmpeg 时没有留下原因，排错困难（补 debug 日志）。

### 变更

- 版本号 0.7.0 → **0.8.0**。
- `ModelSpec.wired` 保留为预留字段（当前所有模型都已接入），文档同步。

## [0.7.0] - 2026-12-06

### 新增

- **品牌**：应用改名 **Remee Music**（应用名、窗口标题、关于页、启动窗、`pyproject.toml`）。
- **应用图标**：白 R + 空腔里三条靛蓝电平、深色圆角方块；`app/ui/brand.py` 为唯一源，
  `scripts/make_icon.py` 生成 9 档尺寸的 `app.ico`（16/20/24/32/40/48/64/128/256，
  16/24 px 自动用简化版）+ 512 PNG + SVG 母版。任务栏、窗口、启动窗、关于页均已接入，
  并设置 AppUserModelID 让任务栏视为独立应用。
- **启动窗重做**：标记淡入 → 三条电平依次点亮 → 字标浮现 → 波线与进度线；
  1.5 s，可点击/按键跳过。
- **动效开关**：`Settings.animations`（默认开）+ 设置页复选框；
  `motion.set_enabled()` 优先于 Windows「动画效果」。

### 修复

- 启动窗、主窗口入场、空态漂移在 Windows 关闭「动画效果」时全部静默消失——
  根因是系统 `SPI_GETCLIENTAREAANIMATION = 0`，旧逻辑据此跳过所有动画。现改为应用内开关优先。
- 运行中关闭动效时 `WaveBackdrop` 只画静态帧、未停止已在运行的计时器（会继续漂移）。

## [0.6.0] - 2026-12-06

### 新增

- **分轨 5 段参量 EQ**：每条叶子轨一个低架 + 3 峰值 + 高架，频率/增益/Q（架式段为斜率）
  全可调，可旁通/重置，参数随项目保存（`project.json` 升级兼容，旧项目自动为平直）。
- 行内展开编辑（手风琴）：行尾 `EQ` 芯片 → 自绘曲线（对数频率轴、5 个可拖节点）、
  段芯片、数值框、旁通/重置；滚轮改 Q、双击归零、方向键微调。
- 播放实时生效（50 ms 线性平滑、seek/静音恢复时清空滤波状态）；混音导出与单轨导出共用同一套 EQ。

### 修复

- `scipy.signal` 首次导入落在渲染线程，导致带 EQ 播放开头连续 38 次欠载；
  改为在 UI 线程提前导入 + 启动期后台预热。

### 性能

- 6 轨带 EQ `render(1024)` 0.24–0.26 ms/块；播放 0 欠载。

## [0.5.0] - 2026-12-06

### 新增

- 未分离时以「原始音频」预览轨播放：导入后即可看整首歌波形、直接试听；
  首次分离完成后自动消失；此时禁用导出，避免误导出未处理原曲。
- 状态栏独立百分比标签（`QLabel#progressPercent`），分离/导出共用。

### 修复

- 状态栏进度条把百分比文字裁掉一半（5 px 条 vs 10 px 字）→ 8 px 细条 + 独立标签。
- 空状态「导入音频…」按钮无反应（`EmptyState.importRequested` 未接线）。
- 波形时间轴出现「0, 0:01, 1, 0:02」重复标注 → 只输出一层刻度。

## [0.4.0] - 2026-12-04

### 变更

- **界面重设计 v2**：中性近黑 `#101010`、1px 发丝边框、衬线大标题（内置 Noto Serif SC）、
  白底主按钮、靛蓝只用于选中；启动窗 + 主窗口分层入场；空状态改为原生 QPainter 动画，
  **移除 QtWebEngine / three.js**。只改外观，信号接线与波形管线不变。
- 内置 Inter / Noto Serif SC 字体（OFL-1.1）。

## [0.3.0] - 2026-12-01

### 新增

- 鼓组细分（DrumSep）：`drums` 变组，4 条子轨替换参与混音，组增益/静音/独奏向下生效。
- 单轨/选中轨导出（可选是否应用当前处理）。
- 磁盘占用管理：按级查看体积、删除某一级分离结果。
- A/B 循环、波形缓存、长音频保护、模型状态与 SHA256 校验、首次运行自检、关于页。

## [0.2.0] - 2026-12-01

### 新增

- M1 闭环：导入 → 6 轨分离 → 多轨波形 → 逐轨调音（音量/静音/独奏/主音量）→ 混音导出。
- 播放与导出共用同一个 `Mixer`（试听 = 导出）；预渲染线程 + 有界队列避免爆音。
- 导出 WAV 16/24-bit、FLAC、MP3（内置 ffmpeg），带峰值防削波、进度与取消。

## [0.1.0] - 2026-12-01

### 新增

- M0 结论落地：一级分离采用 **6 轨 BS-RoFormer**（六轨求和残差 -30.2 dB），
  内置 CPython 3.12 + PySide6 运行时，项目自包含文件夹与 `project.json`。

[0.8.0]: https://github.com/zhadanma/Audio_processing/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/zhadanma/Audio_processing/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/zhadanma/Audio_processing/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/zhadanma/Audio_processing/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/zhadanma/Audio_processing/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/zhadanma/Audio_processing/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/zhadanma/Audio_processing/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/zhadanma/Audio_processing/releases/tag/v0.1.0
