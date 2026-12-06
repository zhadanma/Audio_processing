# 开发文档索引

Remee Music：音乐分轨处理桌面应用。导入歌曲 → AI 分离乐器分轨 → 逐轨调节音量/静音/独奏/5 段 EQ → 重新导出混音。全部本地离线运行。

## 项目级文档（仓库根目录）

| 文件 | 内容 |
|---|---|
| [README](../README.md) | 面向使用者的总说明：功能、系统/硬件要求、快速开始、使用流程、配置、FAQ、开发测试、贡献、许可声明 |
| [LICENSE](../LICENSE) | 项目许可（PolyForm Noncommercial 1.0.0）+ 用户内容版权与免责条款 |
| [THIRD-PARTY-NOTICES](../THIRD-PARTY-NOTICES.md) | 第三方组件清单、版本、许可与 LGPL 义务；许可全文在 [`licenses/`](../licenses/) |
| [CHANGELOG](../CHANGELOG.md) | 变更日志（Keep a Changelog 格式） |
| [CONTRIBUTING](../CONTRIBUTING.md) | 贡献指南：Issue/PR 流程、代码规范、测试要求、提交信息 |

## 设计与过程文档

| 文档 | 内容 | 状态 |
|---|---|---|
| [01 需求规格说明书](01-requirements.md) | 功能需求（FR）、非功能需求（NFR）、UI 与格式要求、优先级 | v0.1 待评审 |
| [02 架构设计](02-architecture.md) | 技术选型决策、模块划分、接口设计、线程模型、数据格式、风险 | v0.1 待评审 |
| [03 开发计划](03-development-plan.md) | 环境搭建、M0~M3 里程碑、QA 清单、依赖基线 | v0.1 待评审 |
| [04 M0 结论报告](04-m0-report.md) | 环境、模型选型、性能基线、质量结论、遗留问题 | **M0 已关闭** |
| [06 QA 报告](06-qa-report.md) | QA 清单执行结果、性能复测、发现的问题 | 2026-12-01 全 PASS |
| [quality-log](quality-log.md) | 模型版本、耗时、显存、听感与技术结论的追加记录 | 持续更新 |
| [model-manifest](model-manifest.md) | 模型来源、体积、SHA256、许可状态与重新获取方式 | 持续更新 |
| [05 内置运行时](05-runtime.md) | 项目内 Python 运行时、依赖、ffmpeg、模型与推理引擎的布局与重建 | 持续更新 |
| [07 前端接口文档](07-frontend-api.md) | UI 与应用层（`AppController`）的完整契约：信号、方法、数据结构、状态机、波形性能红线 | v1.2 2026-12-06 |
| [08 前端重设计](08-frontend-redesign-plan.md) | 参照 Unicorn Studio 的视觉语言、token、动效与文件改动清单 | v2.0 2026-12-04 |
| [09 分轨 EQ 方案](09-stem-eq-plan.md) | 5 段参量 EQ 的 DSP、数据模型、行内展开 UI、导出一致性与测试计划 | **v1.1 已实施** |

建议阅读顺序：需求 → 架构 → 开发计划 → [M0 结论](04-m0-report.md) → quality-log。

## 关键决策速览

- **形态**：Windows 11 桌面应用，Python 3.12 + PySide6（Qt6）
- **分离**：一级 **6 轨 BS-RoFormer**（人声/鼓/贝斯/吉他/钢琴/其他），六轨求和残差 -30.2 dB；
  M0 评估过的 htdemucs_6s 与 2 轨级联已于 2026-12-06 连同权重移除（省 ~660 MB）
- **细分**：DrumSep 拆鼓（4 轨，与 FR-204 的 6 轨不符）；Karaoke 未验证
- **播放**：sounddevice 实时多轨混音，逐轨增益/静音/独奏/5 段 EQ 零成本生效
- **存储**：FLAC stem 文件 + 自包含项目文件夹（`project.json`）
- **导出**：WAV/FLAC（MP3 视 ffmpeg 可用性），播放与导出共用同一混音数学
- **许可**：项目代码/文档按 PolyForm Noncommercial 1.0.0（非商业免费，商用需授权），
  详见根目录 [LICENSE](../LICENSE) 与 [THIRD-PARTY-NOTICES](../THIRD-PARTY-NOTICES.md)

## 运行方式

全部依赖与运行环境都在项目文件夹内（`runtime/`、`vendor/`、`models/`），不依赖机器上的 conda/pip。

**日常启动（三选一）**

| 方式 | 操作 |
|---|---|
| 双击 | 资源管理器里双击项目根目录的 **`start.cmd`** |
| PowerShell | `.\run.ps1` |
| 手动 | `.\runtime\python\python.exe -m app.main` |

首次启动会弹一次「首次运行自检」（模型 / ffmpeg / 音频输出 / 计算设备 / 数据目录），之后不再自动弹，可从「设置 → 运行自检」手动再跑。

如果双击 `run.ps1` 被 PowerShell 执行策略拦住，改用 `start.cmd`，或用：

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

**跑测试 / 验证**

```powershell
.\runtime\python\python.exe -m pytest -q                       # 283 个单元测试
$env:QT_QPA_PLATFORM='offscreen'
.\runtime\python\python.exe -u scripts\qa_check.py             # QA 清单（约 5 分钟）
.\runtime\python\python.exe -u scripts\audio_device_check.py   # 声卡自检
```

构建/重建方式见 [内置运行时](05-runtime.md)。

## 当前状态

- **M0 已关闭**（2026-12-01）：一级分离 72.0 s / 4.9 GB，鼓组细分 57.2 s，试听通过，依赖已锁定（`pyproject.toml`）
- **M1 主体完成**（2026-12-01）：导入 → 6 轨分离 → 多轨波形 → 播放调音（音量/静音/独奏/主音量）→ 混音导出 全链路可跑
  - 播放与导出共用 `app/core/mixer.py`，同一份混音数学（试听 = 导出）
  - 导出支持 WAV 16/24-bit、FLAC、MP3（用内置 ffmpeg），带峰值防削波、进度与取消
  - 单元测试、离屏端到端冒烟、真实声卡自检均通过（当前全量 199 个单测）
- **界面重设计 v2**（2026-12-04）：参照 Unicorn Studio 线上版——中性近黑 `#101010`、
  1px 发丝边框、衬线大标题（内置 Noto Serif SC）、白底主按钮、靛蓝只用于选中；
  新增启动窗与主窗口分层入场；空状态改为原生 QPainter 动画并**移除 WebEngine/three.js**；
  只改外观，信号接线与波形管线不变（详见 [08](08-frontend-redesign-plan.md)）
- **分轨 5 段参量 EQ**（2026-12-06）：每条叶子轨一个低架 + 3 峰 + 高架，
  行尾 `EQ` 芯片点开即在行下方展开（手风琴），曲线可直接拖节点；
  参数随项目保存，播放实时生效（50 ms 平滑），混音与单轨导出带同一套 EQ；
  6 轨带 EQ 渲染 0.25 ms/块，播放 0 欠载（详见 [09](09-stem-eq-plan.md)）
- **Remee Music 品牌**（2026-12-06）：改名 + 新应用图标（白 R + 亮靛蓝三条电平，
  深色圆角方块），启动窗改为品牌开场（标记淡入、三条电平依次点亮、字标浮现）；
  动效改为**应用内开关**（默认开，不再被 Windows「动画效果」静默关掉）；
  图标由 `scripts/make_icon.py` 从 `app/ui/brand.py` 生成 16–256 多尺寸 .ico
- **尚未完成**：PyInstaller 打包 spike（M1 任务 10）、多首歌曲的人工听感验收

## 版本

当前 **v0.7.0**（M1 + M2 完成，M3 收尾，前端重设计 v2 + 未分离预览轨 + 5 段 EQ + Remee Music 品牌）。

## 2026-12-06 Remee Music 品牌与启动动效

- ✅ **改名**：应用名/窗口标题/关于页/启动窗统一为 **Remee Music**；数据目录仍沿用
  `%LOCALAPPDATA%\AudioProcessing`，已有项目与设置不用迁移
- ✅ **应用图标**：白 R + 字母空腔里的三条靛蓝电平，深色圆角方块底；
  16/24 px 自动换成简化版（去细电平、笔画加粗），其余 32–256 px 保留完整标记
- ✅ **启动窗**：品牌标记淡入 → 三条电平依次点亮 → 字标「Remee Music」浮现 →
  两条漂移波线 + 进度线；点击/按键可跳过
- ✅ **启动动效"消失"的根因**：Windows `SPI_GETCLIENTAREAANIMATION = 0`（系统
  「动画效果」关着），旧逻辑据此跳过启动窗、入场动画和空态漂移。现在改为
  应用内开关（默认开）优先，系统设置只作兜底；设置页可关
- ✅ **顺手修**：运行中关掉动效时空态计时器没停（`set_running` 只 start 不 stop）

## 2026-12-06 分轨 5 段 EQ

- ✅ **DSP**：`app/core/eq.py`——RBJ 双二阶固定"低架 + 3 峰 + 高架"，频率/增益/Q（架式为斜率）
  全可调；参数越界自动夹好；全 0 dB 或旁通时整链跳过
- ✅ **播放**：滤波在预渲染线程里做，50 ms 线性平滑改参；seek / 从静音恢复时清空滤波器状态；
  实测 6 轨带 EQ 0.24–0.26 ms/块，播放 0 欠载
- ✅ **导出**：混音导出与单轨导出（"应用当前处理"）都带 EQ，与离线渲染逐样本一致
- ✅ **界面**：轨道行尾 `EQ` 芯片（生效/旁通/展开三态）→ 行内展开曲线 + 5 个段芯片 +
  频率/增益/Q 数值框 + 旁通/重置；拖动节点改频率增益、滚轮改 Q、双击归零、方向键微调
- ✅ **兼容**：`project.json` 不升版本，旧项目加载后自动得到平直 EQ
- ✅ **启动**：后台线程预热 `scipy.signal`（0.9 s），不拖慢首帧；不在渲染线程里首次导入

## 2026-12-06 修复与增强

- ✅ **状态栏进度条**：5px 细条装不下百分比文字（只露出半个数字）→ 改为 8px 细条 +
  独立等宽百分比标签（`QLabel#progressPercent`），分离/导出共用
- ✅ **空状态「导入音频…」无反应**：`EmptyState.importRequested` 没有接到
  `TrackPanel.importRequested`，补上连接并加回归测试
- ✅ **未分离时预览原始音频**：`resolve_mix()` 在没有任何 stem 时返回一条
  `source:original` 预览轨（指向 `original/normalized.wav`）；导入后立刻能看整首歌波形、
  直接播放，左侧显示「原始音频」行；首次分离完成后自动消失；
  此时 `can_export()` 为 `False`，不会误导出未处理的原曲

## 2026-12-04 前端重设计 v2

- ✅ **视觉语言**：近黑底 `#101010` + 发丝边框 `#262626` + 衬线标题 + 白底黑字主按钮；
  去掉 v1 的渐变底、玻璃模糊与发光光斑（参考站本身就是纯平色块 + 1px 线）
- ✅ **字体**：内置 Inter（西文/数字）与 Noto Serif SC（标题），OFL-1.1，随包分发
- ✅ **启动动效**：无边框启动窗（1.5 s，可点击/按键跳过）→ 主窗口整窗淡入 + 四块错峰入场；
  系统关闭「显示动画」时自动跳过
- ✅ **空状态**：原生点阵 + 漂移波线（30 fps，仅在空态运行）；删除 `visual_view.py`、
  `three.min.js`、`visual.html` 与 `main.py` 里的 WebEngine 预导入
- ✅ **对话框**：统一新 token；加载 Qt 中文翻译（OK/Cancel → 确定/取消）；复选框对勾、
  下拉箭头改为内置 SVG；最近项目路径中间省略、磁盘占用操作列不再被裁切
- ✅ **回归**：197 个单测、e2e 冒烟、QA 清单全部通过；波形重建仍只在换轨/缩放/resize 时发生

## 2026-12-02 修复与增强

- ✅ **MP3 导出**：根因是控制器只把 `settings.ffmpeg_path`（用户手动指定值）传给导出任务，
  内置 `vendor/ffmpeg` 被误判为缺失；现在统一走 `controller.export_ffmpeg()`（内置 → 手动 → PATH）。
  四种格式 + 逐轨导出全部实测通过（codec / 采样率 / 时长 / 码率）
- ✅ **最近项目管理**：文件 ▸ 最近打开 ▸「管理最近项目…」——列占用、打开、从列表移除、
  彻底删除项目文件夹（原始音频 + 全部分离结果 + 缓存 + 导出）；删当前项目后界面回到空状态
- ✅ **代码清理**：删除未使用导入/函数（`ExportResult`、`find_binary`、`open_stem`、`touch_updated` 等），
  合并重复的时间格式化与文件名清洗逻辑
- ✅ **WebEngine 生命周期**：页面改为"显示时才创建 + 关闭时显式释放"，
  消除退出时 `profile still not deleted` 警告；`AA_ShareOpenGLContexts` 改到 QApplication 创建前设置


## M2 进展（2026-12-01）

- ✅ 鼓组细分：DrumSep 接入，`drums` 变组、4 条子轨替换它参与混音，组增益/静音/独奏符合需求 §3.3.2
- ✅ 单轨/选中轨导出（FR-503）：可勾选任意叶子轨逐条导出，选“应用当前增益”或原始内容
- ✅ 磁盘占用管理（FR-604）：按级查看体积、可删除某一级分离结果（删掉鼓组细分会恢复原鼓轨）
- ✅ A/B 循环（FR-306）：传输条设 A/B 点，波形高亮区间，快捷键 L 开关
- ✅ 波形缓存（FR-404）：包络存项目 `cache/`，二次打开约 10 倍加速
- ✅ 长音频保护（FR-105）：>15 分钟提示预计耗时，>2 小时解码前拒绝
- ✅ 模型管理（FR-207 离线形态）：状态列表 + SHA256 校验 + 打开目录
- ❌ Karaoke 细分（FR-205）按用户决定不做

## M3 进展（2026-12-01）

- ✅ 关于页（FR-704）：组件与模型许可、质量声明、隐私、日志入口
- ✅ 错误提示（FR-801）：ffmpeg 缺失 / 显存不足 / 磁盘不足 / 文件问题 / 解码失败 都有原因与建议
- ✅ 首次运行自检：模型、ffmpeg、音频输出、计算设备、数据目录
- ✅ QA 清单 + 性能复测（[报告](06-qa-report.md)）：13 项全 PASS，3/6/10 分钟分离 45/81/128 s
- ⬜ 打包（PyInstaller onedir）、许可复核（`bs_roformer_sw6` unknown）

## 下一步
1. 打包 spike：PyInstaller `--onedir` 打一次包，确认 torch/模型路径可用（风险 R-2）
2. 用 3 首不同风格歌曲走完整流程并人工验收导出结果
3. 进入 M2：级联细分接入轨道树、模型管理 UI、混音自动保存完善

## 待决定事项

- 需求文档 §9：Q-1 ~ Q-5
- 架构文档 §14：O-1 ~ O-5
- M0 遗留（详见 [04-m0-report §6](04-m0-report.md)）：
  - `bs_roformer_sw6` 许可 unknown，且依赖第三方镜像 → 发布阻断项
  - Karaoke 模型未验证（FR-205）
  - DrumSep 只有 4 轨，FR-204 的 6 轨鼓组需改写
  - Python 基线定 3.12（文档原写 3.11，需回填 NFR-3）
  - ffmpeg 不在 PATH 且为 GPL 构建，分发需换 LGPL 并内置
  - MSST 输出 16-bit WAV，需统一转 FLAC（AD-4）
