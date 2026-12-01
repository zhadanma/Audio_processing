# 开发文档索引

音乐分轨处理桌面应用：导入歌曲 → AI 分离乐器分轨 → 逐轨调节音量/静音/独奏 → 重新导出混音。全部本地离线运行。

## 文档

| 文档 | 内容 | 状态 |
|---|---|---|
| [01 需求规格说明书](01-requirements.md) | 功能需求（FR）、非功能需求（NFR）、UI 与格式要求、优先级 | v0.1 待评审 |
| [02 架构设计](02-architecture.md) | 技术选型决策、模块划分、接口设计、线程模型、数据格式、风险 | v0.1 待评审 |
| [03 开发计划](03-development-plan.md) | 环境搭建、M0~M3 里程碑、QA 清单、依赖基线 | v0.1 待评审 |
| [04 M0 结论报告](04-m0-report.md) | 环境、模型选型、性能基线、质量结论、遗留问题 | **M0 已关闭** |
| [quality-log](quality-log.md) | 模型版本、耗时、显存、听感与技术结论的追加记录 | 持续更新 |
| [model-manifest](model-manifest.md) | 模型来源、体积、SHA256、许可状态与重新获取方式 | 持续更新 |
| [05 内置运行时](05-runtime.md) | 项目内 Python 运行时、依赖、ffmpeg、模型与推理引擎的布局与重建 | 持续更新 |

建议阅读顺序：需求 → 架构 → 开发计划 → [M0 结论](04-m0-report.md) → quality-log。

## 关键决策速览

- **形态**：Windows 11 桌面应用，Python 3.12 + PySide6（Qt6）
- **分离**：一级 **6 轨 BS-RoFormer**（人声/鼓/贝斯/吉他/钢琴/其他），六轨求和残差 -30.2 dB；`htdemucs_6s` 与 2 轨级联作为回退/实验分支
- **细分**：DrumSep 拆鼓（4 轨，与 FR-204 的 6 轨不符）；Karaoke 未验证
- **播放**：sounddevice 实时多轨混音，逐轨增益/静音/独奏零成本生效
- **存储**：FLAC stem 文件 + 自包含项目文件夹（`project.json`）
- **导出**：WAV/FLAC（MP3 视 ffmpeg 可用性），播放与导出共用同一混音数学

## 运行方式

全部依赖与运行环境都在项目文件夹内（`runtime/`、`vendor/`、`models/`），不依赖机器上的 conda/pip：

```powershell
.\run.ps1                                  # 启动应用
.\runtime\python\python.exe -m pytest -q    # 跑测试
```

构建/重建方式见 [内置运行时](05-runtime.md)。

## 当前状态

- **M0 已关闭**（2026-12-01）：一级分离 72.0 s / 4.9 GB，鼓组细分 57.2 s，试听通过，依赖已锁定（`pyproject.toml`）
- **M1 主体完成**（2026-12-01）：导入 → 6 轨分离 → 多轨波形 → 播放调音（音量/静音/独奏/主音量）→ 混音导出 全链路可跑
  - 播放与导出共用 `app/core/mixer.py`，同一份混音数学（试听 = 导出）
  - 导出支持 WAV 16/24-bit、FLAC、MP3（用内置 ffmpeg），带峰值防削波、进度与取消
  - 74 个单元测试 + 离屏端到端冒烟 + 真实声卡自检均通过
- **尚未完成**：PyInstaller 打包 spike（M1 任务 10）、多首歌曲的人工听感验收、单轨导出（FR-503，P1）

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
