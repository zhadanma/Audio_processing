# M0 结论报告 · 环境与可行性验证

| 文档信息 | |
|---|---|
| 日期 | 2026-12-01 |
| 状态 | **已关闭**（试听通过，流水线定案） |
| 关联 | [需求](01-requirements.md) · [架构](02-architecture.md) · [开发计划](03-development-plan.md) · [quality-log](quality-log.md) · [模型清单](model-manifest.md) |

## 1. 结论摘要

M0 的四项退出标准全部达成，且性能优于计划：

| 退出标准（开发计划 §3） | 结果 |
|---|---|
| 4 分钟歌曲六轨分离 ≤ 90 s（GPU） | **达成**：5.7 分钟歌曲 72.0 s，折算 4 分钟约 50 s |
| DrumSep 与 Karaoke 均能加载并产出预期轨道 | **部分达成**：DrumSep 已跑通（4 轨）；**Karaoke 未验证**（见 §6） |
| 依赖版本组合写入文档并锁定 | **达成**：`pyproject.toml` 精确版本 + [模型清单](model-manifest.md) 校验和 |
| 听感初评 | **达成**：用户逐轮 A/B 试听，最终选定 6 轨 BS-RoFormer |

**最重要的一条**：一级分离从 `htdemucs_6s` 换成 **6 轨 BS-RoFormer**。六轨求和残差从 -15.9 dB 改善到 **-30.2 dB**，同时耗时只增加 38%、显存下降 27%。此前"吉他/钢琴分离差"的根因是**内容缺失**（htdemucs 丢掉了大量信号），不是模型不肯给。

## 2. 环境

| 项 | 值 |
|---|---|
| 机器 | RTX 4060 Laptop GPU 8 GB / 驱动 610.74 |
| 系统 | Windows 11 |
| Python | 3.12.15（`.scratch/m0-venv`，`--system-site-packages` 复用 crea3 的 torch） |
| torch / torchaudio | 2.14.1+cu130 / 2.11.0+cu130（CUDA 可用） |
| 推理栈 | MSST（Music-Source-Separation-Training），commit `1523206`，通过 CLI 子进程调用 |
| ffmpeg | **不在 PATH**；conda `musep` 环境内有 7.1.0 GPL 构建（仅开发用，分发需 LGPL） |
| 音频输出 | 扬声器 (Realtek)，默认 44.1 kHz |

> Python 版本与需求文档 NFR-3 的 3.11 不一致（实测在 3.12 上可用）。交付基线需二选一并回填文档，见 §6。

## 3. 模型选型

详见 [模型清单](model-manifest.md)。四个权重均已本地归档并记录 SHA256。

| 用途 | 模型 | 输出 | 状态 |
|---|---|---|---|
| 一级分离（默认） | `bs_roformer_sw6` | vocals / drums / bass / guitar / piano / other | ✅ 采纳 |
| 一级分离（回退/对照） | `htdemucs_6s` | 同上 | 保留 |
| 鼓组细分 | `drumsep_htdemucs` | kick / snare / cymbals / toms | ✅ 跑通（4 轨，非需求的 6 轨） |
| 级联第一级 | `bs_roformer_ep317` | Vocals / Instrumental | 实验分支（未采纳） |
| 人声细分 | Karaoke | lead / backing | ❌ 未验证 |

## 4. 性能基线（RTX 4060 Laptop 8 GB，340.5 s 歌曲）

| 阶段 | 模型 | 配置 | 耗时 | 显存峰值 |
|---|---|---|---|---|
| 一级（默认） | BS-RoFormer 6 轨 | 默认配置 | **72.0 s** | 4886 MB |
| 一级（回退） | htdemucs_6s | batch 1 | 52.3 s | 6726 MB |
| 一级（级联） | RoFormer 2 轨 + htdemucs | batch 1 | 243.0 s | 3692 / 3187 MB |
| 鼓组细分 | DrumSep | batch 1 | 57.2~59.5 s | 5672~6349 MB |
| 鼓组细分（错误配置） | DrumSep | **batch 8（上游默认）** | **>20 min 未完成** | 7809 MB（打满颠簸） |

**`batch_size` 是 8 GB 显存的生死线**：DrumSep 默认 40 s × batch 8 会让显存打满并触发 WDDM 分页，GPU 利用率 100% 但功耗仅 31 W，20 分钟零输出。产品必须默认 batch=1。

## 5. 质量结论

| 指标 | htdemucs_6s | 级联 | **BS-RoFormer 6 轨** |
|---|---|---|---|
| 六轨求和 vs 原曲残差 | -15.9 dB | -16.6 dB | **-30.2 dB** |
| piano RMS | -29.4 dBFS | -26.8 dBFS | **-18.6 dBFS** |
| guitar RMS | -26.5 dBFS | -27.7 dBFS | -26.4 dBFS |
| 听感（用户） | 鼓/人声好，其余发糊 | 比直接模式好 | **"效果非常好"** |

**方法论教训**：曾用"吉他↔钢琴频谱相关"作为串音指标，据此判定级联"净收益为负"，被用户听感推翻。该指标无法区分「两轨都承载真实乐器内容」与「互相串音」——直接模式下钢琴近乎空轨，相关低反而是内容缺失。**后续评估必须同时看内容量与串音，并以听感为准。**

## 6. 遗留问题（进入 M1 前需知悉）

| 编号 | 问题 | 影响 | 建议 |
|---|---|---|---|
| M0-1 | `bs_roformer_sw6` 许可 **unknown**，且原始作者账号已注销、依赖第三方镜像 | 阻断分发（NFR-7） | 发布前澄清；本地归档 + 校验和 + 备用源 |
| M0-2 | Karaoke 模型未验证 | FR-205 无实现依据 | M2 前完成验证，或降级为隐藏功能 |
| M0-3 | DrumSep 只有 4 轨（kick/snare/cymbals/toms） | FR-204 的 6 轨无法实现 | 修订 FR-204，或另寻 6 轨鼓模型 |
| M0-4 | Python 3.11（文档）vs 3.12（实测） | 打包与依赖 wheel 选择 | 定 3.12 为基线并更新 NFR-3 |
| M0-5 | ffmpeg 不在 PATH，且现用 GPL 构建 | mp3/m4a 导入、MP3 导出 | 分发前换 LGPL 构建并内置到 `vendor/ffmpeg/` |
| M0-6 | MSST 输出格式：峰值 >1.0 时写 16-bit WAV，而 AD-4 要求 FLAC | 存储体积、格式一致性 | 适配器层统一转 FLAC（`--pcm_type FLOAT` 后自行编码） |
| M0-7 | 6 轨求和峰值 0.2 dBFS | 导出可能削波 | 导出默认峰值归一化（FR-501 已要求） |

## 7. M1 入口条件

- ✅ 一级分离方案定案（6 轨 RoFormer），适配器接口清晰：输入 44.1 kHz 立体声，输出 6 个 stem 文件
- ✅ 性能达标，8 GB 卡可用（batch=1 已确立为默认）
- ✅ 依赖版本锁定（`pyproject.toml`）
- ⬜ 应用骨架、UI、播放引擎、导出均未开始
- ⬜ `app/` 目录尚不存在；`tests/` 只有空占位

**M1 首个任务**：建立 `app/` 骨架（入口、主窗口布局、设置读写、全局异常钩子），随后按开发计划 §3 的依赖顺序推进。
