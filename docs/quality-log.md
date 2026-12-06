# 质量记录（quality-log）

模型版本、机器环境、耗时、显存与听感评分记录。每次模型升级或分离参数调整后追加记录，作为回归基线。

## 评分说明

听感按 1~5 分：1 = 不可用；3 = 明显串音但可用；5 = 几乎无串音。逐项记录人声残留、鼓组串音、低频浑浊、伪影。

## 记录

### 2026-11-24 · M0 环境与可行性验证

**环境**

| 项 | 值 |
|---|---|
| 机器 | RTX 4060 Laptop GPU 8 GB |
| Python | 3.12.15（`.scratch/m0-venv`，`--system-site-packages` 引用 crea3） |
| torch | 2.14.1+cu130（复用本机 crea3 环境，CUDA 验证通过） |
| 系统 | Windows 11 |
| ffmpeg | 7.1.0（conda `musep` 环境，conda-forge GPL 构建，仅开发期使用；分发换 LGPL） |

**环境处理记录（网络与依赖）**

- PyTorch CUDA 轮子下载（约 2.5 GB）因网络限速（约 150~220 KB/s，GitHub/阿里云/PyTorch CDN 均慢）放弃，改为复用本机 `crea3` 环境的 torch 2.14.1+cu130。
- torchaudio 上游实际止于 2.11（与 torch 2.14 无官方配对版本）；实测 **torchaudio 2.11.0+cu130 可在 torch 2.14.1 下 import**，但其音频 I/O 接口改为强制依赖 TorchCodec。本项目推理链全程使用 soundfile/librosa 做 I/O，不依赖 torchaudio I/O。
- demucs PyPI 版 4.0.1 缺少 `demucs.api` 模块。分离统一改用 MSST（Music-Source-Separation-Training）`inference.py` 推理，htdemucs_6s 与 DrumSep 均由其加载；demucs 包仅作为模型结构依赖。
- MSST 推理栈安装于 `.scratch/m0-venv`：librosa、soundfile、soxr、scipy、matplotlib、omegaconf、ml_collections、einops、julius、dora-search、lameenc、openunmix、demucs==4.0.1（--no-deps）。

**模型权重可用性**

| model_id | 计划来源 | 状态 | 处置 |
|---|---|---|---|
| `htdemucs_6s` | demucs 官方（dl.fbaipublicfiles.com） | **已下载并跑通** `demucs_6s.th`，MSST `config_htdemucs_6stems.yaml`，6 轨 | 2026-11-25 实测通过，见下文 |
| `drumsep_mdx23c`（6 轨，aufr33+jarredou v0.1） | `github.com/jarredou/models` Release | **失效**：账号 404，Release 链接不可用（风险 R-3 发生） | 改用 ZFTurbo v1.0.5 Release 的 `model_drumsep_htdemucs.th`（160 MB，HDemucs 架构，4 轨：kick/snare/cymbals/toms，`config_drumsep.yaml`）；**已跑通**，但 6 轨需求未满足 |
| karaoke（主唱/和声） | 候选 `becruily/mel-band-roformer-karaoke`（HF，34 likes） | **仍待下载验证** | MSST `model_type=mel_band_roformer` 推理 |

**测量结果**

> 2026-11-24 的合成音频计时计划已由 2026-11-25 的真实歌曲实测取代，见下一节。

| 日期 | 阶段 | 模型 | 素材 | 耗时 | 显存峰值 | 听感 | 备注 |
|---|---|---|---|---|---|---|---|
| 2026-11-24 | 一级 | htdemucs_6s | 合成 4 min | — | — | 不适用（合成音频） | 计划用，未执行 |
| 2026-11-24 | 二级-鼓 | DrumSep htdemucs（4 轨） | — | — | — | — | 计划用，未执行 |
| 2026-11-24 | 二级-人声 | Karaoke | — | — | — | — | 无权重 |

**备注**

- 合成音频用于计时和流水线验证，不用于质量评估；真实歌曲听感需用户提供测试曲目后补充。
- 应用端自动权限审核服务间歇性超时，M0 执行阶段被暂时阻塞（非项目问题）。

---

### 2026-11-25 · M0 实测（真实歌曲，流水线跑通）

**素材**：`BENI - 瞳をとじて.mp3`，340.5 s，44.1 kHz / 立体声（放在 `songs/`，不入版本库）

**环境**：RTX 4060 Laptop 8 GB / 驱动 610.74 / torch 2.14.1+cu130 / venv Python 3.12.15 / CUDA fp32

**测量结果**（`scripts/m0_check.py`；显存为 `nvidia-smi` 全卡占用峰值，含桌面与浏览器，非纯模型占用）

| 阶段 | 模型 | 推理配置 | 耗时 | 显存峰值 | 输出 |
|---|---|---|---|---|---|
| 一级 | htdemucs_6s | chunk 11 s / batch 8（上游默认） | 96.8 s | 7708 MB | 6 轨 16-bit WAV |
| 一级 | htdemucs_6s | chunk 11 s / **batch 1** | 52.3 s | 6726 MB | 6 轨 16-bit WAV |
| 一级 | htdemucs_6s | chunk 11 s / batch 1（空闲 GPU 复测） | 50.5 s | 2519 MB | 6 轨 16-bit WAV |
| 二级-鼓 | DrumSep htdemucs（4 轨） | chunk 40 s / batch 8（上游默认） | **>20 min 未完成，中止** | 7809 MB | — |
| 二级-鼓 | DrumSep htdemucs（4 轨） | chunk 40 s / **batch 1** | 68.7 s | 5165 MB | kick / snare / cymbals / toms |
| 二级-鼓 | DrumSep htdemucs（4 轨） | chunk 20 s / batch 1 | 69.9 s | 5443 MB | 同上（见下方勘误） |

> **勘误（2026-11-25 晚）**：第三行"chunk 20 s"当时用 `--drumsep-chunk` 覆盖的是配置里的 `audio.chunk_size`，但 MSST 的 `model_type=htdemucs` 分支实际读取 `training.segment`（见 `utils/model_utils.py:175`），覆盖**未生效**，该次实验与第二行等价（69.9 s vs 68.7 s 的接近即为佐证）。脚本已修复为同时覆盖 `training.segment` 与 `audio.chunk_size`，并在下文「推理参数对照实验」中验证生效。

**结论**

1. **性能达标**：5.7 分钟歌曲一级 52.3 s + 二级 68.7 s，全程 121.5 s；线性换算 4 分钟歌曲一级约 37 s，满足 NFR-1（≤90 s），且优于架构 §9.1 的 30~60 s 目标上界。
2. **`batch_size` 是 8 GB 显存的关键参数（新发现，涉及 R-4 / R-6 / FR-803）**：DrumSep 默认 chunk 40 s × batch 8 意味着单次前向 320 s 音频，打满显存后触发 WDDM 分页颠簸——GPU 利用率 100%、功耗却只有约 31 W，20 分钟没有任何输出；改成 batch 1 后 68.7 s 完成（差 17 倍以上）。一级 batch 8 虽能跑完，但显存峰值贴到 7.7 GB 且比 batch 1 慢近 2 倍。**产品在 8 GB 卡上应默认 batch=1，16 GB 以上再放开**，这也直接降低 FR-803 的 OOM 概率。
3. **输出格式偏差**：MSST 在峰值 >1.0 时写 16-bit WAV 而不是 FLAC（AD-4 要求 FLAC stem）。产品侧需显式转码：`--pcm_type FLOAT` 自行编码 FLAC，或统一归一化后写 FLAC。
4. **客观校验**（`scripts/m0_analyze.py`）：
   - 一级六轨求和 vs 原曲残差 **-15.9 dB**。已用 FFT 交叉相关复核对齐：最佳 lag = 0 样本（残差 -16.3 dB），**可排除 mp3 编码延迟导致的对齐偏差**；电平也无异常（原曲峰值 -0.4 / RMS -11.5 dBFS，六轨求和 0.0 / -12.0 dBFS）。故残差来自 6 源模型本身不保证能量守恒（配置 `min_mean_abs=0.001` 还会把极安静的源块置零）。**产品不能假设 sum(stems) == 原曲**，A/B 试听原曲与分轨时会有轻微电平差。
   - 二级四轨求和 vs 鼓轨残差 **-26.9 dB**，明显好于一级。
   - 所有 stem 无削波；vocals 峰值 0.0 dBFS；六轨求和有 2 个样本触及 1.0 → 导出必须默认峰值归一化（FR-501）。
   - toms 轨 RMS -42.2 dB（近乎空轨），此类素材下 DrumSep 的 toms 输出偏弱。
   - 频谱对照图 `docs/m0/2026-11-25-stems_spectrogram.png`：各轨频段分布符合预期（bass 低通、drums 宽带瞬态、vocals 中频），未见空轨或全频噪声等异常。
5. **需求/架构偏差**：DrumSep 实际只有 4 轨（kick/snare/cymbals/toms），**FR-204 要求的 hh/ride/crash 未实现**；架构 §8 的模型表仍写 `drumsep_mdx23c` 6 轨，需修订。
6. **Karaoke（主唱/和声）仍未验证**，权重未下载，是 M2 的最大未知项。

**待办**：人耳听感评分（1~5 分：人声残留 / 鼓组串音 / 低频浑浊 / 伪影）尚未进行。试听素材在 `.scratch/m0/stage1_htdemucs_6s/stems/` 与 `.scratch/m0/stage2_drumsep/stems/`。

**证据归档**：`docs/m0/2026-11-25-report.json`（脚本原始报告）、`docs/m0/2026-11-25-metrics.json`（客观指标）、`docs/m0/2026-11-25-stems_spectrogram.png`（频谱对照）。

---

### 2026-11-25 · 推理参数对照实验（弱源"时大时小"归因）

**背景**：用户试听反馈——鼓与人声分离很好，但吉他/钢琴/其他**音量时大时小、彼此混在一起**。需要判断这是推理参数问题还是模型能力问题。

**方法**：取歌曲 60~150 s（90 s）片段，固定模型与权重，只改推理参数；量化三个指标：

- **包络粗糙度**：20 ms 包络减去 2 s 滑动趋势后的标准差（dB），越低越稳
- **传递增益离散度**：在原曲 200~4000 Hz 有内容的帧上，计算 `stem 电平 / 原曲电平`（dB）的标准差，越低说明模型对该源的增益越稳定
- **吉他↔钢琴串音相关**：两轨 STFT log 幅度相关系数，越高表示互相串得越重

| 变体 | 参数 | 90 s 耗时 | 弱源包络粗糙度 | 传递增益 std（吉他/钢琴） | 吉他↔钢琴串音 |
|---|---|---|---|---|---|
| base | 11 s 分块 / 重叠 4 / 无 TTA（当前默认） | 30.0 s | 5.08 dB | 5.92 / 16.82 dB | 0.290 |
| ov8 | 重叠 8 | 34.8 s | 4.77 dB | 5.87 / 17.91 dB | 0.320 |
| tta | TTA（时间平移平均） | 40.0 s | 5.06 dB | 5.96 / 17.01 dB | 0.285 |
| ov8tta | 重叠 8 + TTA | 53.9 s | 4.78 dB | 6.01 / 18.08 dB | 0.314 |
| c25 | 25 s 分块 / 重叠 4 | 31.6 s | 4.48 dB | 5.09 / 9.10 dB | 0.294 |
| c25tta | 25 s + TTA | 42.0 s | 4.47 dB | 5.15 / 9.26 dB | 0.293 |

**结论**

1. **调参救不了串音**：重叠加倍 / TTA / 加长分块，对弱源包络稳定性只有 6~12% 的改善，而串音相关几乎不动（0.285~0.320）。包络调制的主频在所有变体都停在 **0.6 Hz**，并不落在分块拼接频率上（重叠 4 → 0.36 Hz，重叠 8 → 0.73 Hz），**说明"时大时小"来自模型自身对弱源的增益不稳定，不是拼缝伪影**。
2. **加长分块是假收益**：25 s 分块把钢琴的传递增益 std 从 16.8 dB 压到 9.1 dB，但同时把钢琴整体压低约 16 dB（有内容帧增益 -28.5 → -44.4 dB）——是"更安静"而不是"更准"，属于用丢失内容换干净，不可取。
3. **结论**：htdemucs_6s 的吉他/钢琴能力已到上限，**要改善必须换模型或换流程**，不是调参数。

**A/B 试听素材**（15 s，吉他/钢琴/其他 × base 与 c25 两组）：`.scratch/m0/exp/ab/`。

**候选改进方案（待决策，按预期收益排序）**

| 方案 | 做法 | 预期收益 | 成本/风险 |
|---|---|---|---|
| A. 一级换 RoFormer 系 | `bs_roformer` / `mel_band_roformer` 4 轨（人声/鼓/贝斯/其他） | 最大：RoFormer 在 MUSDB 的 SDR 普遍高于 htdemucs，"其他"轨明显更干净，吉他与钢琴不再从全曲被硬切 | 需下权重（数百 MB）、重测全套指标；显存/耗时上升 |
| B. 吉他/钢琴改级联专用模型 | 先出 4 轨，再在"其他"轨上跑 guitar / piano 专用权重 | 高：专用模型比 6 源通用模型准得多 | 权重可获得性仍是 R-3 风险，需先找到稳定源并本地归档校验和 |
| C. 产品预期管理 | 默认"4 轨高质量"，"6 轨（吉他/钢琴）"标注实验性并默认折叠 | 中：用户预期与能力对齐 | 几乎零成本，需改 UI 与需求 §2.3 措辞 |
| D. 多模型集成平均 | 多个模型/TTA 加权平均 | 低：约 +0.3~0.5 dB SDR | 耗时成倍，优先级最低 |

---

### 2026-12-01 · BS-RoFormer 权重验证（方案 A 的实测，结论：不采纳）

**动机**：上文结论为"参数已探底、需换模型"。按方案 A 引入 RoFormer 系权重验证。

**权重**：HuggingFace [Acapellas/UVR-models-Instrumental](https://huggingface.co/Acapellas/UVR-models-Instrumental) → `model_bs_roformer_ep_317_sdr_12.9755`，609.7 MB。

- 本地路径 `.scratch/tools/roformer/bs_roformer_ep317/`（不入库）
- SHA256 校验通过：`5b84f37e8d444c8cb30c79d77f613a41c05868ff9c9ac6c7049c00aefae115aa`
- 依赖补充：`beartype`、`rotary_embedding_torch`（bs_roformer 架构需要）

**⚠️ 重要更正**：该权重实际是 **2 轨模型（Vocals / Instrumental）**，`instruments: [Vocals, Instrumental]`；SDR 12.9755 指**人声分离**指标，不是 4 轨总和。此前"换 4 轨 RoFormer 可跳档"的预期在这个源上不成立——该仓库内其余权重（Mel-Band RoFormer、MDX23C-8KFFT）同样是 Inst/Voc 2 轨，另有 Karaoke 与 DrumSep 专用权重。

**实测**（90 s 片段，RTX 4060 Laptop 8 GB，CUDA）

| 项 | 数值 |
|---|---|
| 单次推理耗时 | 54.9 s（约为 htdemucs_6s 30 s 的 1.8 倍） |
| 人声轨与 htdemucs 人声的相关性 | 0.964（两者高度一致，无质量跳档） |
| 伴奏中人声残留（150–3500 Hz 与 RoFormer 人声的相关） | htdemucs 0.178 / RoFormer 0.186 → **无实质差别** |

**级联实验**：RoFormer 出 Instrumental → 再跑 htdemucs_6s 拆 6 轨（对比直接 6 轨）

| 指标 | 直接 6 轨 | 级联 | 判定 |
|---|---|---|---|
| guitar 有内容帧增益 / 对比度 | -15.4 / 1.2 dB | -17.1 / 0.7 dB | 略差 |
| piano 有内容帧增益 / 对比度 | -28.5 / -12.4 dB | -21.4 / -8.1 dB | 内容 +7 dB，改善 |
| other 对比度 | -6.0 dB | -5.4 dB | 略好 |
| 吉他↔钢琴互串相关 | 0.290 | 0.375 | **变差** |

**结论**：级联把此前"近乎空轨"的钢琴内容找回约 7 dB，但吉他↔钢琴的互相串音反而升高，人声/伴奏质量与现有流程持平，代价是 1.8 倍耗时。**对该素材没有净收益，不采纳为默认流水线**；权重与路径保留，作为可选实验分支（`--model_type bs_roformer`）。

**A/B 试听**（15 s，30–45 s 区间）：`.scratch/m0/exp/ab2/`（base_* / cascade_* / roformer_instrumental）。

**修正后的判断**：吉他/钢琴的瓶颈是**缺少专用模型**，既不是推理参数，也不是 2 轨 RoFormer 能解决的。下一步二选一：

1. 继续找专用权重（UVR / audio-separator 生态），并解决 R-3（权重下架、校验和、本地归档）；
2. 接受现状，按需求 §2.3 把 6 轨定位为实验性，默认交付 4 轨，先进 M1。

---

### 2026-12-01 · 级联模式采纳（人工试听优先于客观指标）

**决策**：用户试听 A/B 后判定**级联听感更好**，决定保留级联作为高质量流水线。客观指标此前判定"净收益为负"，但该判断被推翻——以下是记录与反思。

**流水线**

```
原曲 → BS-RoFormer（2 轨）→ Vocals / Instrumental
                                 └→ htdemucs_6s 在 Instrumental 上拆 → drums / bass / guitar / piano / other
成品 6 轨 = RoFormer 的 vocals + htdemucs 的 5 轨
（可选三级：DrumSep 再拆鼓轨为 kick / snare / cymbals / toms）
```

`scripts/m0_check.py --cascade` 已实现该模式，成品输出到 `<out>/stems/`。

**全曲实测**（BENI - 瞳をとじて，340.5 s，RTX 4060 Laptop 8 GB）

| 阶段 | 模型 | 耗时 | 显存峰值 |
|---|---|---|---|
| 级联阶段0 | BS-RoFormer（2 轨） | 196.1 s | 3692 MB |
| 级联阶段1 | htdemucs_6s（输入=Instrumental） | 46.9 s | 3187 MB |
| 级联阶段2（可选） | DrumSep（4 轨） | 59.5 s | 6349 MB |
| **合计** | | **302.5 s** | 6349 MB |

对比直接 6 轨：一级 52.3 s、加 DrumSep 共 121.5 s。**级联约为直接模式的 2.5 倍耗时**。

**客观指标对比（全曲）**

| 指标 | 直接 6 轨 | 级联 | 备注 |
|---|---|---|---|
| 六轨求和 vs 原曲残差 | -15.9 dB | **-16.6 dB** | 级联略好 |
| 求和峰值 | 0.0 dBFS | 0.4 dBFS | 均需导出归一化 |
| piano RMS | -29.4 dBFS | **-26.8 dBFS** | 内容 +2.6 dB |
| guitar RMS | -26.5 dBFS | -27.7 dBFS | 略降 |
| vocals 峰值 | 0.0 dBFS | 0.9 dBFS | RoFormer 输出偏热 |
| 吉他↔钢琴 互串相关 | 0.225 | 0.412 | 指标判"变差" |

**反思（重要）**：唯一"变差"的指标是吉他↔钢琴互串相关。但该指标把「两轨都承载了真实乐器内容」误判为「互相串音」——直接模式下钢琴轨近乎空轨，相关性低并不是分离好，而是**内容缺失**。**听感与内容完整度优先于这类代理指标**；后续评估模型时，必须同时看"内容量"与"串音"，不能只看相关系数。

**性能影响与产品决策**

- 级联 5.7 min 歌曲需 302 s，线性换算 4 min 歌曲约 213 s，**突破 NFR-1 的 ≤90 s 目标**。
- 因此建议**双档位**，而不是全局替换：
  - **标准模式**（直接 6 轨）≈ 37 s / 4 min，满足 NFR-1，作为默认；
  - **高质量模式**（级联 6 轨 + 可选鼓组细分）≈ 213 s / 4 min，用户显式选择，界面标注耗时。
- 需求 NFR-1 需修订为"标准模式 ≤90 s；高质量模式 ≤240 s"。

**产物与试听**

- 成品 6 轨：`.scratch/m0/cascade_full/stems/`（不入库）
- 报告：`.scratch/m0/cascade_full/report.json`
- 模型来源与校验和见 [model-manifest](model-manifest.md)

**待办**

1. 需求 NFR-1 与 FR-204 按上述结论修订；
2. 级联的 `bs_roformer_ep317` **许可未标注**，发布前必须澄清（NFR-7），否则该模式不能随包分发；
3. `--cascade` 需接入应用层适配器（M1 之后），当前仅为验证脚本。

---

### 2026-12-01 · 6 轨 BS-RoFormer 验证（重大发现，推荐采纳）

**动机**：用户要求先解决"吉他/钢琴分离差"，并选择"优先找专用权重"。检索中发现 HF 上存在**6 轨 BS-RoFormer 镜像**，一次前向直接输出 bass/drums/other/vocals/guitar/piano，与项目需要的 6 轨完全对应。

**权重**：`FractalSurfer/BS-RoFormer-SW-6stem` → `BS-Rofo-SW-Fixed.ckpt`（667 MB）

- 原始来源 `enerjazzer/BS-ROFO-SW-Fixed`，**原作者 jarredou 的 HF 账号已注销**（R-3 又一次发生），此仓库是为了固定版本而做的字节级镜像
- SHA256 `24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e`，与仓库 `SHA256SUMS` 一致
- 配置 `BS-Rofo-SW-Fixed.yaml`，`instruments: [bass, drums, other, vocals, guitar, piano]`，MSST `--model_type bs_roformer` 可直接加载
- 许可 **unknown**

**全曲实测（340.5 s，RTX 4060 Laptop 8 GB）**

| 项 | htdemucs_6s | 级联（2 轨 RoFormer + htdemucs） | **6 轨 RoFormer** |
|---|---|---|---|
| 一级耗时 | 52.3 s | 196.1 + 46.9 s | **72.0 s** |
| 显存峰值 | 6726 MB | 3692 / 3187 MB | **4886 MB** |
| 六轨求和 vs 原曲残差 | -15.9 dB | -16.6 dB | **-30.2 dB** |
| 求和峰值 | 0.0 dBFS | 0.4 dBFS | 0.2 dBFS |
| vocals RMS | -16.6 dBFS | -16.0 dBFS | -16.1 dBFS |
| drums RMS | -21.4 dBFS | — | -20.6 dBFS |
| bass RMS | -21.5 dBFS | — | -20.9 dBFS |
| guitar RMS | -26.5 dBFS | -27.7 dBFS | -26.4 dBFS |
| piano RMS | -29.4 dBFS | -26.8 dBFS | **-18.6 dBFS** |
| other RMS | -21.3 dBFS | — | -22.5 dBFS |
| 吉他↔钢琴相关 | 0.225 | 0.412 | 0.508 |

**结论**

1. **重建残差好 14 dB**（-30.2 vs -15.9）：六轨几乎完整还原原曲，说明 htdemucs 此前把大量内容"丢"掉了。钢琴 RMS 提升 10.8 dB 不是模型硬塞内容，而是此前的内容缺失被补回来了。
2. **速度反而更快**：72 s，比级联的 243 s 快 3.4 倍，仅比 htdemucs 慢 38%，且显存更低（4.9 GB vs 6.7 GB）。
3. 吉他电平基本不变（-26.4 vs -26.5 dBFS），**吉他是否变好必须试听判定**；唯一"变差"的指标仍是吉他↔钢琴相关（0.508），但该指标已被证明会误判"两轨都承载真实内容"。
4. 若试听通过，建议以 `--roformer6` 为默认一级分离，htdemucs_6s 退为兼容/回退方案；此时级联模式（2 轨）价值下降，可降级为实验分支。

**A/B 试听**：`.scratch/m0/exp/ab3/`（`base_*` = htdemucs，`sw6_*` = 6 轨 RoFormer，吉他/钢琴/其他，30–45 s）。
**全曲成品**：`.scratch/m0/sw6_pipeline/stage1_roformer6/stems/`。

**待办**

1. 试听确认后，把 `--roformer6` 设为默认并重测性能基线（NFR-1 需重新校准）；
2. 许可 unknown，发布前必须澄清（NFR-7）；
3. 模型来源脆弱（原作者账号已注销，当前依赖第三方镜像），需本地归档并锁定校验和，同时准备备用源。

---

### 2026-12-01 · M0 定案（6 轨 BS-RoFormer 通过试听）

**试听结论**：用户确认"这次的效果非常好"，6 轨 BS-RoFormer 通过。

**已落实的变更**

1. `scripts/m0_check.py` 的默认一级分离改为 **6 轨 BS-RoFormer**；`htdemucs_6s` 退为 `--demucs6`（兼容 / CPU 回退 / 对照）；`--cascade`（2 轨版）保留为实验分支。
2. 依赖锁定：新增 `pyproject.toml`，按 `.scratch/m0-venv` 实测版本精确固定（torch 2.14.1、torchaudio 2.11.0、demucs 4.0.1、beartype 0.23.1、rotary-embedding-torch 0.9.2、numpy 2.5.2 等）。
3. M0 结论汇总为 [04-m0-report](04-m0-report.md)，M0 阶段关闭。

**最终性能基线（340.5 s 歌曲，RTX 4060 Laptop 8 GB）**

| 阶段 | 耗时 | 显存峰值 |
|---|---|---|
| 一级 BS-RoFormer 6 轨 | 72.0 s | 4886 MB |
| 鼓组细分 DrumSep（batch 1） | 57.2 s | 5672 MB |
| **合计** | **129.2 s** | 5672 MB |

折算 4 分钟歌曲：一级约 50 s（满足 NFR-1 的 ≤90 s），加鼓组细分约 91 s。

**遗留**：许可 unknown（M0-1）、Karaoke 未验证（M0-2）、DrumSep 只有 4 轨（M0-3）、Python 版本基线待定（M0-4）、ffmpeg 许可与路径（M0-5）、输出格式需统一转 FLAC（M0-6）。详见 [04-m0-report §6](04-m0-report.md)。

## 2026-12-01 磁盘清理（记录，非实验）

M0 期间在 C 盘堆积了 12.06 GB 中间产物，已全部删除：

| 位置 | 释放 | 内容 |
|---|---|---|
| `.scratch/` | 10.72 GB | 历次分离输出（sw6/cascade/demucs 全套分轨 WAV）、`m0-venv` 废弃虚拟环境、诊断日志 |
| `%TEMP%\pip-unpack-*` | 1.33 GB | 一次中止的 pip 安装残留的 torch wheel |
| `%TEMP%\ffmpeg-lgpl.zip`、`py312-embed.zip` | 0.18 GB | 下载中间包（已解压至 `vendor/`、`runtime/`） |
| `%LOCALAPPDATA%\pip\Cache` | 0.12 GB | HTTP 缓存 |

项目占用从 16.73 GB 降到 6.26 GB（`runtime` 4.52 + `models` 1.45 + `vendor` 0.26 + 源码）。

清理后，本文档中指向 `.scratch/m0/...` 的试听素材路径已失效；**结论与客观指标保留在 [docs/m0/](m0/)**（report/metrics/频谱图）。需要复现时按 [05-runtime](05-runtime.md) 重跑 `scripts/m0_check.py`，依赖版本已冻结在 `pyproject.toml` 与 `requirements.lock.txt`（原 `m0-venv` 已不存）。`.scratch/` 是纯临时目录，已加入 `.gitignore`。

## 2026-12-01 M1 混音/播放/导出链路

**实现**

- `app/core/mix_params.py`：项目树 → 叶子轨有效参数。增益 = 自身 × 祖组 × 1/peak_scale；静音向下继承；独奏是全局开关且静音优先（§3.3.1/§3.3.2）。组规则已按树实现，M2 接入级联细分不需要改混音数学。
- `app/core/mixer.py`：唯一一份混音实现，播放与导出共用。所有轨从同一 `position` 读取（采样级对齐、无漂移）；增益按块**线性**过渡，满量程变化恒为 50 ms；完全静音的轨跳过读盘。
- `app/core/audio_engine.py`：sounddevice 回调线程只做数值计算，位置由 30 Hz 定时器上报；采样率优先 44.1 kHz，设备不支持时退默认采样率并一次性重采样素材。
- `app/core/peaks.py` + `app/ui/waveform.py`：120 桶/秒的流式 min/max 包络（340 s 歌曲约 4 万点/轨），后台线程计算，绘制用 max/min 双曲线 + FillBetween。
- `app/core/mixdown.py` + `app/export/job.py`：渲染到临时 float WAV → 峰值衰减 → 转目标格式 → 原子替换；取消/失败清空临时文件。

**实测（90 s 片段，RTX 4060 Laptop 8 GB，`scripts/e2e_smoke.py`）**

| 项 | 结果 |
|---|---|
| 导入 | 0.2 s |
| 6 轨分离 | 27.2 s（同基准折算整首约 72 s） |
| 波形包络 | 6 轨，< 2 s |
| 离线混音 2 s | RMS 0.146，峰值 0.652 |
| 静音 5 轨后可听 | 仅 vocals |
| 导出 WAV 24-bit | 23.8 MB，峰值 -0.4 dBFS，未触发衰减（scale 1.0） |
| MP3 320 kbps | 单测外一次性验证通过（内置 ffmpeg） |

**声卡自检（`scripts/audio_device_check.py`）**

- 设备：耳机 (Realtek(R) Audio)，44.1 kHz
- 播放 1.2 s 后位置 1.21 s（无 underrun、无报错）
- 播放中改逐轨增益、主音量、seek 均不中断

**结论**

- 峰值超过 0 dBFS 时整数格式必然削顶（float 素材 1.2 → PCM_24 写回 1.0），因此"防止削波"默认开启，且**只在超限时做等比例衰减**，不改正常混音的响度。
- 单测 74 个全绿；离屏冒烟与真实声卡自检的手工脚本都留在 `scripts/`，可重复执行。

**待办**

- PyInstaller 打包 spike（M1 任务 10，风险 R-2）
- 3 首不同风格歌曲的人工验收
- 单轨导出（FR-503）、波形缓存到项目（FR-404）、循环区间（FR-306）

## 2026-12-01 M2 鼓组细分（DrumSep 接入轨道树）

**实现**

- `adapters/msst.py`：把一级/二级分离的共同流程（子进程、tqdm 进度、取消、FLAC 原子落盘）抽成 `MSSTAdapter` 基类；`roformer6.py` 与新增的 `drumsep.py` 只声明模型身份与路径。
- `schema.py` 升级到 v2：`StemNode.parent_stem` 表示"只替换父节点的一条 stem"。DrumSep 的结果因此只顶掉 `drums`，人声/贝斯/吉他/钢琴/其他 5 轨不受影响（旧的整节点替换语义仍保留）。
- `mix_params`：被替换的 stem 变成**组**（如 `bs_roformer_sw6:drums`），组增益/静音/独奏按 §3.3.2 向下作用于子轨；兄弟轨不受影响。
- 控制器新增 `start_drum_separation()` / `expandable_drum_parent()`；UI 增加「鼓组细分」动作与组行（缩进、加粗、带 ▾），波形只剩 9 条叶子轨且顺序与面板一致。

**关键配置**

DrumSep 的 `config_drumsep.yaml` 默认 `inference.batch_size: 8`、`training.segment: 40`，即单次前向 320 s 音频。8 GB 卡上会让显存打满并触发分页颠簸。适配器在启动前自动生成配置副本把 `batch_size` 降到 1（其余字段原样保留），这是产品默认值。

**实测（同一首 90 s 片段）**

| 项 | 结果 |
|---|---|
| 鼓组细分耗时 | 44.3 s（含模型加载；M0 整首 340 s 的鼓轨为 57.2 s） |
| 输出 | kick / snare / toms / cymbals 四轨 FLAC，peak_scale 1.000（未触发衰减） |
| 混音树 | 10 行 = 人声 + 鼓（组）+ 4 子轨 + 贝斯/吉他/钢琴/其他；`drums` 叶子轨消失 |
| 波形 | 9 条叶子轨，顺序与面板一致 |

**听感提示**：DrumSep 只有 4 轨（kick/snare/toms/cymbals），与需求 FR-204 的 6 轨（含 hh/ride/crash）不符——这是模型能力上限，已在 M0-3 记录。镲片轨把踩镲与吊镲混在一起。

**测试**

- 新增 `tests/test_adapters.py`（路径、命令行、batch 变体、就绪检查）
- `tests/test_mix_params.py` 增加 parent_stem 语义与"组规则只作用于被替换的 stem"
- `tests/test_controller.py` 增加细分后子节点入库、重开项目仍存在
- 全量 93 个单测通过

## 2026-12-01 M2 单轨/选中轨导出（FR-503）

**实现**

- `mixdown.export_stem()`：单条叶子轨导出。`apply_gain=True` 时按当前逐轨增益渲染（含祖组增益与 `peak_scale` 还原），`False` 时原样导出文件内容（不做任何增益，也没有 peak_scale 补偿）。
- `mixdown.export_stems()`：逐条导出选中轨，文件名 `<项目名>_<轨名>_<时间戳>.<ext>`，进度按轨数均分，任一条取消则整体中止且不留半成品。
- 导出对话框新增「混音 / 选中轨」模式：选中轨模式列出全部叶子轨（默认全选、可从面板当前选中项预选），目录选择 + “应用当前增益”开关；混音模式仍是文件选择。
- `ExportJob` 支持两种模式，信号统一回传 `ExportResult` 或 `list[ExportResult]`。

**顺带修的默认值**

导出对话框此前默认停在 WAV 16-bit（字典第一项），而默认文件名按 24-bit 生成。现在按 `wav24` 初始化下拉框。

**测试**

- `export_stem` 三组（应用增益 / 原始内容 / peak_scale 还原）
- `export_stems` 命名、进度单调、空选择报错、取消后目录为空
- 导出对话框：模式切换、路径语义（文件 ↔ 目录）、预选、无 ffmpeg 时隐藏 MP3
- **Qt 夹具统一到 `tests/conftest.py`**：此前某个测试先建 `QCoreApplication`，另一个再建 `QApplication` 会让进程直接崩（0xC0000409）。现在整个会话共用一个 offscreen `QApplication`。全量 **104 个单测**通过。

## 2026-12-01 M2 磁盘占用管理与分级删除（FR-604）

**实现**

- `core/disk_usage.py`：只读扫描项目目录，按「各级分离结果 / 原始音频 / 导出文件 / 其他」列出体积与文件数，按体积降序。节点的体积只统计它自己的目录，标签里的轨数是该节点直接产出的轨数。
- 控制器 `remove_separation_node(key)`：从树里摘掉该节点（连同子节点），删除对应目录，并清理这些节点的混音状态键；**删除鼓组细分后，一级分离里的原 `drums` 轨会自动回到混音树**（原文件一直保留着）。
- `clear_exports()`：清空 `exports/` 但保留目录。
- UI：项目菜单 →「磁盘占用…」，每级分离结果带「删除」按钮、导出目录带「清空」，二次确认后刷新列表。
- 删除路径有三道保护：解析后必须位于项目目录内、不能是项目根、不能是公共的 `stems/` 或 `original/` 目录；仍被其它节点引用的目录不删。

**实测（90 s 片段 + 鼓组细分）**

| 项 | 体积 | 文件 |
|---|---|---|
| 原始音频（源 + 归一化 wav） | 60.6 MB | 2 |
| bs_roformer_sw6（6 轨 FLAC） | 55.3 MB | 6 |
| drumsep_htdemucs（4 轨 FLAC） | 34.4 MB | 4 |
| 其他（project.json / .bak 等） | 5.8 KB | 14 |
| **合计** | **150.3 MB** | 26 |

顺带修了 `AudioEngine.shutdown()` 没有清空 `self.mix` 的问题：删完所有分离结果后引擎还挂着旧的解析结果，`duration_s` 会残留。

**测试**：`test_disk_usage.py` 3 个（目录统计、分类、排序）+ 控制器 5 个（报告、删子节点恢复父轨、删顶级节点清空混音、未知节点报错、清空导出）；全量 **112 个单测**通过。

## 2026-12-01 A/B 循环区间（FR-306）

**实现**

- `AudioEngine` 增加 `loop_start_s / loop_end_s / loop_enabled`：在 PortAudio 回调里判断"到达 B 点就 `seek(A)`"，不用 UI 定时器驱动，避免回跳时刻抖动；循环开启时不会因为播到结尾而停止。
- 区间校验：B−A < 50 ms 视为无效并自动关闭循环；B 超过总时长自动夹到结尾；`play()` 在循环开启且已播到结尾时从 A 点起播。
- 传输条新增 `A` / `B` / `循环` 三个控件与 `A 00:30 – B 00:45` 标签；快捷键 `L` 开关循环。
- 波形上用半透明蓝色区域标出 A/B 区间，切换项目时自动清除。

**测试**：`test_loop.py` 6 个——越过 B 点回跳、关闭循环后到结尾仍会停、过短区间被拒、B 点夹到时长、清除状态、传输条按钮启用条件与标签文本；全量 **118 个单测**通过。

## 2026-12-01 波形缓存（FR-404）与长音频保护（FR-105）

**波形缓存**

- 包络缓存到 `<项目>/cache/<stem>-<字节数>-<mtime_ns>-<桶/秒>.v1.npz`：缓存键里带文件大小与 mtime，素材被重新分离后自然失效，不需要额外校验。
- 读取侧容错：npz 损坏、字段缺失、目录不可写一律静默回退到实时计算，不影响打开项目。
- 写入用 `np.savez` + `os.replace` 原子替换，避免半截文件。

实测（90 s 片段，10 条 FLAC 共 94 MB）：

| 场景 | 耗时 |
|---|---|
| 冷启动（重新扫描解码） | 0.89 s |
| 命中缓存 | 86 ms |
| 缓存体积 | 876 KB |

折算整首 340 s 歌曲收益更明显（冷启动约 3 s → 缓存后约 0.3 s）。磁盘占用对话框里新增「波形缓存」一行，可一键清空。

**长音频保护（FR-105）**

- 解码后整段音频是 float32 双声道常驻内存（1 小时约 1.3 GB）。因此：
  - **超过 15 分钟**：导入成功后弹提示，说明预计分离耗时（按 M0 实测 0.21 倍时长估算）与"播放/导出是流式的，不受时长影响"，并建议先用 A/B 循环处理片段。
  - **超过 2 小时**：在 `probe()` 之后、解码之前直接拒绝，报错文案给出内存估算与"先裁剪"的建议。
- 拒绝路径不产生任何项目文件（测试覆盖）。

**测试**：`test_peaks.py` 增加 4 个缓存用例（命中、损坏回退、文件变更失效、无缓存目录）、`test_importer.py` 增加 2 个（解码前拒绝、阈值文案）、控制器 1 个（缓存行与清空）；全量 **125 个单测**通过。

## 2026-12-01 模型管理界面（FR-207 的离线形态）+ 范围变更

**范围变更（用户决定）**

- **FR-205 人声主唱/和声细分（Karaoke）不做**：当前需求不需要，省掉 913 MB 权重与一条未验证的模型链路。已同步到 [01-requirements Q-6](01-requirements.md) 与开发计划的 M2 进度表。

**模型管理**

- `app/separation/models.py`：模型清单 + 状态检查。每个模型记录文件、期望字节数与 SHA256（与 [model-manifest](model-manifest.md) 一致），并标注是否已接入界面。
- 状态判定：文件齐全且大小与清单一致才算「就绪」；否则列出缺哪个文件 / 大小不符；未接入的模型显示「未接入」。
- 界面（设置 → 模型状态）：表格展示模型/用途/状态/体积，选中行显示许可说明与完整路径；「校验完整性（SHA256）」在后台线程逐文件校验（1.4 GB 全程约 10 s 量级），「打开模型目录」直接定位。
- 本版本权重随项目分发，安装后全程离线，所以 FR-207 的"下载"部分在本项目里落地为"随包分发 + 校验"。

**实测**

| 模型 | 状态 | 体积 |
|---|---|---|
| BS-RoFormer 6 轨 | 就绪 | 667.0 MB |
| DrumSep | 就绪 | 159.6 MB |
| htdemucs_6s | 未接入 | 52.4 MB |
| BS-RoFormer 2 轨 | 未接入 | 609.7 MB |

单个 667 MB 权重的 SHA256 校验耗时约 0.5 s（NVMe），结果与清单一致。

**测试**：`test_models.py` 7 个（路径、就绪/缺失/大小不符、SHA256 大小写与失败、控制器报告、对话框构建）；全量 **132 个单测**通过。

## 2026-12-01 M3：关于页、错误提示、首次运行自检（v0.2.0）

**关于页（FR-704）**

- 版本号进 `app/__init__.py`（**v0.2.0**，M2 结束）；关于页含四个页签：开源组件与许可、分离模型许可、分离质量声明、隐私。
- 模型页把 `bs_roformer_sw6` 的 **许可 unknown** 用醒目颜色标出，并写明"不可随安装包对外分发，发布前必须澄清"。
- 底部提供「打开日志目录」「打开数据目录」。

**错误提示（FR-801）**

`app/user_errors.py` 把异常翻译成"原因 + 建议动作"：

| 场景 | 提示要点 |
|---|---|
| ffmpeg 缺失 | 放 `vendor/ffmpeg/` 或设置里指定；否则只能导入 wav/flac/ogg |
| 显存/内存不足 | 关掉占用显卡的程序，或「分离设备」切 CPU |
| 磁盘空间不足 | 指向「项目 → 磁盘占用」清理 |
| 文件不存在/无权限 | 检查移动、占用与目录权限 |
| 解码失败 | 先确认播放器能放，必要时转 wav |
| 子进程失败（分离/导出） | 同样按 OOM/磁盘/缺文件分类，不直接抛英文栈 |

**首次运行自检（FR-105 之外的另一层）**

- 五项检查：分离模型（一级必须就绪、鼓组细分给"注意"）、ffmpeg 可执行性、音频输出设备与 44.1 kHz 支持、计算设备（`nvidia-smi`，不 import torch）、数据目录可写。
- 首次启动自动弹一次（`settings.selfcheck_done` 记忆），之后可从「设置 → 运行自检」手动跑。
- 全部耗时约 1 s 量级（GPU 检测走 `nvidia-smi`，避免 torch 的 3~5 s 导入）。

**修掉的两个真 bug**

1. **内置 ffmpeg 一直没被找到**：`find_binary("ffmpeg")` 拿到的文件名不带 `.exe`，在 Windows 上永远匹配不到 `vendor/ffmpeg/ffmpeg.exe`。后果是导出对话框里 MP3 选项被隐藏、自检报"找不到 ffmpeg"（而实际上内置的就在那里）。现在 `find_binary` 统一补 `.exe`。导入没出问题是因为 `probe()` 用的是 `PROBE_EXE`（本来就带扩展名）。
2. **退出时进程崩溃（0xC0000409）**：PortAudio 若在 Qt 之后销毁会崩。现在 `AppController.shutdown()` 里主动 `sd._terminate()`，测试侧也加了 PortAudio 与顶层窗口的收尾夹具；此前测试偶尔在全部通过后以非零码退出，现在连续多次全量运行都是干净退出。

**测试**：`test_selfcheck.py`（13 个：错误文案 7、自检 4、对话框 2）、`test_ffmpeg_paths.py`（5 个，覆盖 `.exe` 补全与手动路径优先级）；全量 **150 个单测**通过。

## 2026-12-01 M3 QA 清单执行 + 性能复测

完整报告见 [06-qa-report](06-qa-report.md)，脚本 `scripts/qa_check.py`（全自动，约 5 分钟）。

**结果**：13 项全部 PASS（其中 2 项按设计替代：模型自动下载 → 明确报错；真实断网 → 静态扫描无网络调用）。

**性能复测（同基准曲目，3/6/10 分钟截取）**

| 时长 | 耗时 | 耗时/时长 | 显存峰值 |
|---|---|---|---|
| 3 min | 45 s | 0.25× | 4268 MB |
| 6 min | 81 s | 0.23× | 5138 MB |
| 10 min | 128 s | 0.21× | 6134 MB |

与 M0 基线（0.21×）一致，未回归；10 分钟素材显存 6.1 GB，8 GB 卡仍有余量。

**QA 发现并修复**

1. `peak_scale` 补偿未生效（真 bug）：播放与混音导出用逐轨 `gain_db`，漏乘 `1/peak_scale`（本曲 0.954，差 0.4 dB）。修复后"静音其余轨导出"与"单轨导出"样本差 **0.00e+00**；e2e 混音 RMS 0.146→0.153（×1.048，正好是补偿量）。
2. 细分组无法收起：补上展开/收起，收起只影响显示、不影响混音。
3. 离屏 e2e 被首次运行自检模态框卡死：脚本预置 `selfcheck_done`。
4. QA 脚本自身污染项目：拖动滑块用例的随机静音状态被自动保存，改为测试后复位 + 用项目副本做"只留贝斯"对比。

**未自动化**：听感评分（需人耳）、第三方播放器兼容抽查、打包产物。

## 2026-12-01 启动方式与数据目录兜底

- 新增 **`start.cmd`**（纯 ASCII 批处理）：双击即用内置运行时启动，不依赖系统 Python，也不受 PowerShell 执行策略影响；缺少模型时给出提示而不是直接失败。
- `settings.resolve_app_dir()`：启动前实际写一次探针文件；`%LOCALAPPDATA%\AudioProcessing` 不可写时退到临时目录 `AudioProcessing`，并在状态栏提示，避免"启动即崩"。
- 说明：批处理最初写成 UTF-8 含中文，cmd.exe 按 OEM 代码页解析会拆坏命令行（实测报 `'exe" -m app.main' 不是内部或外部命令`），因此改写为纯 ASCII + CRLF。

## 2026-12-01 播放开头"一卡一卡"的定位与修复（音频线程重构）

**用户现象**：分离后播放，开头一段断断续续，后面恢复正常。

**定位**

- 原实现的 PortAudio 回调里直接 `Mixer.render()`，也就是**在实时线程里做 FLAC 解码与读盘**。
- 分离刚结束时，几百 MB 分轨还在系统写缓存里、同时波形包络线程在扫同一批文件、杀毒软件还会扫描新写出的文件——开头几个块的单次读取一旦超过一个块时长（1024 帧 ≈ 23 ms），回调就来不及供数据，听感就是"卡一下"。
- 缓存预热后（文件进 page cache、波形扫完）读取变成内存命中，所以后半段正常。

**修复**：把 I/O 移出实时线程。

- 新增 `AudioRenderAhead` 线程：按块渲染并放入有界队列（默认 8 块 ≈ 186 ms 提前量）。
- 回调只做 `get_nowait()` + 拷贝；队列空则补静音、累加 `underruns` 并记日志，**绝不阻塞设备**。
- 播放位置改由"回调实际取走的帧数"决定，预渲染跑在前面不会让进度条跳。
- 顺带：输出流 `latency="high"`；回调块与渲染块长度不一致时用余量缓冲拼接（此前后者不匹配会丢样本）。

**实测**

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 回调内最长耗时 | 1.40 ms（做 I/O） | 0.27 ms（取队列） |
| 波形扫描并行时 underflow | 0（本机缓存热） | 0 |
| 真实声卡自检 | 播放/seek/改增益 | 追加暂停续播、A/B 循环，underflow 0 |

注：本机 SSD 缓存热时原实现也能跑满，所以复现依赖冷盘/杀毒这类外部抖动；重构的意义是把这类抖动从"爆音断音"降级为"最多静音一小段并计数"。

**回归**：单元测试 157 通过（新增 5 个预渲染/回调协作用例）；QA 13 项全 PASS（`--skip-perf`）；e2e 冒烟 PASS；`scripts/audio_device_check.py` 增加暂停续播与循环检查。

## 2026-12-01 修正：预渲染线程"队列满即退出"的回归（整首断音）

**现象**：上一版（`973d8cf`）上线后，用户反馈"整首歌都非常卡顿"，比修复前更严重。

**定位**：带主窗口复现（`MainWindow` 显示 + 波形绘制 + 播放），采样 12 秒：

```
t=5.0s pos=0.19 mixer=0.21 queue=0 renderer_alive=False underruns=196
t=6.0s pos=0.19 mixer=0.21 queue=0 renderer_alive=False underruns=240
...
```

位置卡在 0.19 s 不再前进、`underruns` 单调增长、预渲染线程已经死亡。

**根因**：`_RenderAhead._put()` 给"队列满"设了 200 ms 超时，超时就把块丢掉并让线程退出。但队列满是**稳态**（渲染线程本来就该跑在播放前面），只有消费者变慢时才会长时间满。UI 线程重绘抢 GIL 时，消费者一慢，渲染线程就误判为失败并永久退出——之后回调只能取到空队列，于是整首歌反复断音。

无窗口的探针没复现，是因为没有 UI 抢占；带窗口一跑就必现。

**修复**

- `_put()` 改为"阻塞直到有空间或收到停止信号"，队列满不再视为失败；`stop()` 通过排空队列解除阻塞。
- 增加自愈：`_tick` 里检测到渲染线程意外退出（非正常结束）时，从当前播放位置重启一条，并计数 `restarts`、写 error 日志。
- 回归测试 `test_renderer_survives_full_queue`：故意 0.5 s 不消费让队列塞满，断言线程仍存活、恢复消费后 underruns 为 0。

**复测**（带主窗口、9 条波形、12 秒）

| 指标 | 回归时 | 修复后 |
|---|---|---|
| 播放位置 | 卡在 0.19 s | 正常推进到 11.98 s |
| underruns | 500+（持续增长） | 0 |
| 渲染线程 | 已退出 | 存活、队列保持 8 块 |

单元测试 158 通过；真实声卡自检（播放/seek/暂停续播/循环）PASS；QA 13 项 PASS。

## 2026-12-01 修正（二）：波形填充是卡顿主因，改为位图缓存

**现象延续**：上一版修掉"渲染线程退出"后，用户反馈**整首歌仍然很卡**。

**量化定位**：分别测量"播放头移动一次"的 UI 线程开销（整首 340 s、6 轨）：

| 画法 | 单次更新 CPU | 结论 |
|---|---|---|
| `FillBetweenItem`（原实现） | **258~336 ms** | 30 Hz 更新需要 9 个核才跟得上，UI 线程长期占满 |
| 双曲线不填充 | 31~36 ms | 轻，但没有填充不好看 |
| `fillLevel` 填充 | 42 ms | 仍偏重 |
| `fillLevel` + 抽稀 | 17 ms | 可用但仍占用明显 |
| **位图缓存（现实现）** | **2~5 ms** | 播放头移动只重画一张图 |

原因：`FillBetweenItem` 每次重绘都会把两条数万点的包络重新拼成多边形。整首歌 6 轨约 24 万个点，每帧重建一次，UI 线程被占满，音频回调抢不到 GIL → 掉块、听感卡顿。这也解释了为什么 90 秒片段尚可、整首歌明显。

**实现**

- 波形一次性栅格化成 `QImage` → `QGraphicsPixmapItem`，按当前视野像素宽度逐列取包络的 min/max 画多边形；像素坐标 → 数据坐标用一个 `QTransform`（y 方向负缩放）。
- 只在**换轨 / 缩放 / 改变窗口尺寸**时重建（40 ms 防抖合并连续缩放），播放头移动不再触碰波形。
- 位图按视野像素尺寸生成，缩放后依然清晰；不再依赖 pyqtgraph 的抽样，长歌短歌一致。

**验证**

- 整首歌（340 s、6 轨）带窗口播放：`pos` 正常推进、`underruns=0`、`restarts=0`；从 0 s 与 200 s 起播都正常。
- 波形重绘：340 s 素材 4.5 ms/次，600 s 素材 5.2 ms/次（原 336/592 ms）。
- 单元测试 162 通过（新增 `test_waveform.py` 4 个，其中一个以 60 ms 上限守住回归）；QA 13 项 PASS；e2e 冒烟 PASS。

## 2026-12-02 · 无 NVIDIA 显卡的可用性实测（纯 CPU 分离）

**问题**：文档与自检只说"无 GPU 可用但慢"，从未实测 CPU 路径能否跑通、到底慢多少。

**代码路径**（`app/separation/adapters/msst.py`）：`device=cpu` → 追加 `--force_cpu`；`auto` / `cuda` → 追加 `--device_ids 0`，实际设备由 `vendor/msst/inference.py:198-206` 决定：`--force_cpu` → cpu，`torch.cuda.is_available()` → cuda，`torch.backends.mps.is_available()` → mps，否则 cpu。推理本身没有 CUDA 硬编码（`torch.cuda.amp.autocast(enabled=use_amp)` 在无 CUDA 时自动关闭并告警），所以纯 CPU 机器**不需要改代码或改设置**。

**实测**（Ryzen 9 7940HX / 16 核 32 线程 / 15 GB RAM；同机 RTX 4060 Laptop 作对照，单曲 6 轨 BS-RoFormer）

| 场景 | 素材 | 耗时 | 实时倍数 | 峰值内存 |
|---|---|---|---|---|
| 强制 CPU（`--force_cpu`） | 30 s | 272.6 s | **9.1×** | 3534 MB |
| `auto` + `CUDA_VISIBLE_DEVICES=-1`（模拟无 N 卡） | 10 s | 81.8 s | 8.2× | 3290 MB |
| CUDA（M0 基线） | 340 s | 72.0 s | 0.21× | 4886 MB |

结论：CPU 比这块移动卡慢约 40 倍；5.7 分钟的歌在 CPU 上约 51 分钟，4 分钟的歌约 36 分钟。峰值内存 3.3~3.5 GB（短素材），整首歌还要再加约 1.2 GB 整曲累加器，8 GB 内存的机器能跑但偏紧。

**已改动**：自检的 CPU 提示由"约为 GPU 的 10 倍以上"改为实测口径（9 倍实时、5 分钟约 50 分钟、AMD/Intel 卡无法加速）；`docs/05-runtime.md` 补测点与限制说明。

**未验证**：真正没有 NVIDIA 驱动的机器（本次用 `CUDA_VISIBLE_DEVICES=-1` 模拟，驱动仍在）；DrumSep 二级细分的 CPU 耗时（htdemucs 比 RoFormer 轻，未测）。

## 2026-12-02 · MP3 导出修复、项目删除、代码清理

**MP3 导出失败（用户反馈）**

- 根因在控制器接线，不在编码器：`start_export()` 只把 `settings.ffmpeg_path` 传给导出任务，
  而这个字段仅记录"用户在设置里手动指定"的路径；内置 `vendor/ffmpeg/ffmpeg.exe` 不在其中，
  于是 `_render_to_file()` 看到 `ffmpeg=None`，直接抛"未找到 ffmpeg，无法导出 MP3"。
  导出对话框却是用 `find_binary()` 判断的（能找到内置 ffmpeg），所以"选项在、点了失败"。
- 修复：新增 `AppController.export_ffmpeg()`（内置 → 手动 → PATH），控制器与导出对话框共用；
  `mixdown` 层在 `ffmpeg=None` 时也自行解析一次，避免直接调用 API 时踩同样的坑。
- 实测（20 s 素材，控制器真实链路 + 逐轨导出）：wav16 / wav24 / flac / mp3 全部通过，
  ffprobe 校验 codec、44.1 kHz、双声道、时长一致；MP3 文件 0.77 MB / 20 s ≈ 320 kbps。
- 回归测试：`tests/test_export_formats.py`（4 种格式 + 无 ffmpeg 的明确报错 + 控制器解析内置 ffmpeg）。

**最近项目删除**

- `controller.delete_project(path)`：整目录删除（原始音频/分离结果/缓存/导出），
  安全约束 = 必须有 `project.json`、不能是数据目录或根目录；删当前项目时先停播放、
  `engine.shutdown()` 释放 FLAC 句柄（Windows 占用会删不掉），再发 `projectChanged(None)` /
  `mixChanged(None)` 让界面回空状态。
- `controller.forget_recent(path)`：只移出菜单，不动文件。
- UI：文件 ▸ 最近打开 ▸「管理最近项目…」对话框（`app/ui/recent_dialog.py`），
  支持多选删除、显示占用与丢失状态、二次确认。

**代码清理（逐项验证后再删）**

- 未使用导入：`ExportResult`（controller / export.job）、`find_binary`（main_window）、
  `Qt`（selfcheck_dialog）、`numpy`/`QRectF`（waveform）、`socket`/`AudioEngine`（qa_check）。
- 未使用函数：`open_stem`、`default_models_dir`、`MediaInfo.is_stereo_44k`、
  `ProjectStore.touch_updated`、`icons.has_icon`、`user_errors.log_path_hint`。
- 去重：`TransportBar` 的时间格式化统一走 `_fmt_time`；`default_export_path` 复用 `_safe_name`；
  `controller._node_dir` 复用 `disk_usage.node_dir`。
- 顺带修：主音量数值标签缺 " dB" 后缀；`AA_ShareOpenGLContexts` 在 QApplication 之后设置（无效）→ 改到之前。

**WebEngine 生命周期**

- 空态 three.js 页面原先在构造时就创建 `QWebEngineView`，退出时报
  "Release of profile requested but WebEnginePage still not deleted"。
- 改为按需创建（离屏测试环境不建）+ 关闭时 `stop()/deleteLater()`，测试与退出均无警告。

**验证**

- 单元测试 183 通过；e2e 冒烟 PASS；导出四格式实测 PASS。

---

## 2026-12-04 前端重设计 v2（参照 Unicorn Studio）

**参考研究（实测，非估算）**

- 用 Chrome CDP 取 computed style：H1 衬线 63.36/68.43、字距 −1.27；H2 44/51.92；
  lede Inter 18/24.3、色 #8C8C8C、宽 600；CTA 白底 #FCFEFF、圆角 3px、高 44；
  容器 1380 + 32 内边距；页面底 #101010。
- 动效取自 CSS 规则：场景入场 opacity+blur 600ms cubic-bezier(.22,1,.36,1)；
  描边 dashoffset 480ms；菜单错峰 delay .12s + i×.05s；播放头/轮播 8s linear 循环。
- 线上版与参考视频是两代设计（白 CTA/靛紫选中 vs 紫色烟雾/紫 CTA），已与用户确认以线上版为准。

**实现**

- 新 token：中性近黑、1px 发丝边框、3px 按钮圆角、白底主按钮、靛蓝仅选中/焦点。
- 字体：内置 Inter-VF（0.84 MB）与 Noto Serif SC-VF（23.96 MB），OFL-1.1；
  Qt 6.12 可变字体能取到 400/600 命名实例（实测 advance 343 vs 347）。
- 启动窗：无边框 + QPainter 点阵/衬线标题/三条漂移波线/进度线；1.5s 停留 + 220ms 淡出，可跳过。
- 入场：整窗 opacity 260ms OutCubic，四块错峰 55ms；结束即摘 `QGraphicsOpacityEffect`。
- 空态：原生 `WaveBackdrop`（30fps）+ 衬线标题；删除 WebEngine 三件套，启动不再起渲染子进程。
- 无障碍：`motion.animations_enabled()` 读 `SPI_GETCLIENTAREAANIMATION`，关闭时跳过启动窗/入场/漂移。

**顺带修**

- QSS 自绘复选框原先只有白底没有对勾 → 加 `check.svg`；下拉框无箭头 → 加 `chevron-down.svg`。
- 加载 Qt 中文翻译：QDialogButtonBox 的 OK/Cancel 变「确定/取消」。
- 最近项目路径列改中间省略；磁盘占用"操作"列固定 92px，按钮不再被裁切。
- 3 个源文件带 UTF-8 BOM（user_errors.py / m0_check.py / qa_check.py）→ 去掉。

**验证**

- 199 个单测通过（新增 theme/splash/empty_state/layout 15 个）；e2e 冒烟 PASS；QA 清单 PASS。
- 启动烟测抓到并修复：`_fade_in` 是 staticmethod，finished 回调里却引用了 `self` → NameError；
  同时 `install_exception_hook` 用 `logger.handlers[0]`（handler 实际挂在 root 上）→ 异常钩子自己报 IndexError。
  两处都已修，重跑真实启动路径无任何 stderr 异常。
- 离屏截图核对：空态、6 轨项目、启动窗、导出/设置/关于/占用/最近项目/模型 6 个对话框、两级菜单。

---

## 2026-12-06 进度条 / 导入按钮 / 未分离预览

**状态栏进度条只露出半个数字**

- 根因：QSS 把 QProgressBar 压到 `max-height: 5px`，而 `%p%` 文字是 10px，被裁掉一半。
- 修复：8px 细条 + 独立 `QLabel#progressPercent`（等宽 11px），`setTextVisible(False)`；
  `_on_busy` / `_on_progress` / `_on_export_started` / `_on_export_finished` 同步显隐与数值。

**空状态「导入音频…」点了没反应**

- 根因：`TrackPanel` 定义了 `importRequested` 信号，但从未 emit；`EmptyState.importRequested`
  没有接到它。
- 修复：`self.empty_state.importRequested.connect(self.importRequested.emit)`，加单测。

**未分离时预览原始音频（新增）**

- `resolve_mix()` 在没有任何 stem 时返回一条 `source:original` 预览轨，
  指向 `original/normalized.wav`（导入时统一过的 44.1 kHz 立体声，缺失时退回源文件）。
- 引擎、波形、轨道面板、传输条全部复用现有链路，无新播放路径；首次分离完成时
  `project.mix` 被重置，预览轨自动消失。
- `can_export()` 增加 `project.stems` 条件：只剩预览轨时禁用导出，避免误导出未处理的原曲。
- 状态栏在包络算完后提示「原始音频已就绪 —— 可直接播放试听；点「分离」拆成 6 条轨」。

**验证**

- 全量 206 个单测通过（新增 7 个：预览解析、导出禁用、窗口行、空状态按钮、进度标签、源缺失、时间轴刻度）。
- 冒烟脚本实测：导入 5 s 测试音频 → 面板 1 行「原始音频」→ 波形 1 轨 → 静音播放 0.6 s 位置到 0.56 s、
  0 underrun；e2e 全链路见当日报告。
- 踩坑记录：新测试里构建 `MainWindow(controller)` 会触发 1.6 s 后的首次自检模态框，
  整套测试挂起；测试内先 `controller.mark_selfcheck_done()`。
- 顺带修：`TimeAxis` 以前交给 pyqtgraph 三层刻度，短音频（几秒）会出现「0, 0:01, 1, 0:02」这种重复标注；
  改为只返回一层"约每 110 px 一个刻度"，短线显示 0:01/0:02，长曲显示 1:00/2:00。
- 环境观察：本机 Windows「显示动画」当前是关闭的（SPI_GETCLIENTAREAANIMATION=0），
  所以启动窗与入场动画会按设计跳过；想看到动画需在 设置 → 辅助功能 → 视觉效果 → 动画效果 打开。

---

## 2026-12-06 分轨 5 段参量 EQ（v0.6.0）

**范围**

- 每条叶子轨一个「低架 + 3 峰值 + 高架」5 段参量 EQ：频率 / 增益 / Q（架式段为斜率 S）全可调，
  旁通与重置、参数随项目保存。
- UI 为行内展开（手风琴，同时一条）：行尾 `EQ` 芯片 → 曲线 + 段芯片 + 数值框 + 旁通/重置。
- 混音导出与单轨导出（"应用当前处理"）都带 EQ。

**DSP 与线程**

- RBJ Cookbook 双二阶 5 段级联成 `sos`，`scipy.signal.sosfilt` 带 `zi` 跨块处理；
  分块与整段处理逐样本一致（实测 max diff < 1e-6）。
- 参数平滑：从斜坡起点按 50 ms 线性推进，一次调参 2~3 块（≈50~70 ms）精确到位；
  连续拖动时每块走剩余量的一部分。全 0 dB / 旁通时整链跳过。
- `seek()` 与"从静音恢复"清空 `zi`，避免把旧位置的滤波状态带到新位置。

**踩坑：scipy 首次导入落在渲染线程**

- 第一版把 `import scipy.signal` 放在 `process()` 里，首次带 EQ 播放时渲染线程卡 ~0.9 s，
  实测**开头连续 38 次欠载**（位置照走，但听到的是断续静音）。
- 修复：`EqChain.__init__` / `set_params()`（都在 UI 线程）里提前导入；启动期后台线程预热只是
  把这 0.9 s 挪出首帧。修复后同样场景欠载 0、预渲染线程重启 0。

**性能（6 轨 / 44.1 kHz / 1024 帧）**

| 项 | 结果 |
|---|---|
| `render(1024)` 带 EQ | 0.24–0.26 ms/块（预算 23.2 ms） |
| 播放 3 s + 播放中改参数 30 次 | 位置正常，欠载 0 / 重启 0 |
| seek 到 6 s 后继续播放 | 正常，欠载 0 |

**界面**

- 行尾 26×20 的 `EQ` 芯片三态：默认灰、生效中靛蓝描边、展开时靛蓝填充、旁通变暗。
- 展开区 150 px：5 个段芯片 + 频率/增益/Q 数值框（回车或失焦提交）+ 旁通/重置；
  曲线 220 点由与音频同一套系数算频响，拖动节点改频率/增益（Shift 只改增益、Ctrl 只改频率），
  滚轮悬停节点改 Q，双击归零，方向键微调。
- 组行与"原始音频"预览轨不显示 EQ 芯片；组被收起时展开区跟着收起。
- 左栏默认宽度 380 → 420（EQ 头行需要），窗口最小 1180 时波形仍有 ≥520 px。

**兼容**

- `project.json` 不升版本：`TrackMix.eq` 带默认值，旧项目加载后为平直 EQ；旧程序读新项目只忽略该字段。
- 导出对话框复选框文案改为「应用当前处理（增益 + EQ）」。

**验证**

- 全量 **256 个单测通过**（新增 50 个：DSP/一致性/数据/导出 32 + 界面/接线 18）。
- 截图核对：展开态、收起态、窄面板、单独曲线大图（`.scratch/eq_window.png` 等）。

---

## 2026-12-06 Remee Music 品牌、图标与"启动动效消失"排查

**现象**

1. 启动时看不到启动窗动画；
2. 主界面右侧空态的漂移波线也不动了（只剩静态一帧）；
3. 主窗口入场（分层淡入）没有。

**根因（不是代码回归）**

`motion.animations_enabled()` 读 Windows 的 `SPI_GETCLIENTAREAANIMATION`，本机实测
`ok=1, value=0` —— 系统「辅助功能 → 视觉效果 → 动画效果」是关的。这一个开关同时控制三处：

| 位置 | 关闭时的行为 |
|---|---|
| `app/main.py` | 不显示启动窗，直接构建主窗口 |
| `MainWindow.play_entrance()` | 直接 `setWindowOpacity(1.0)` 并返回 |
| `WaveBackdrop.set_running()` | 只画静态一帧，不启动 30 fps 计时器 |

**修复：应用内开关优先**

- 新增 `Settings.animations`（默认 **True**）与「设置 → 启动与界面动效」复选框；
- `app/ui/motion.py` 增加 `set_enabled()` 覆盖层：有应用内设置就只看它，
  没有（或显式设为 `None`）才回落到系统值；
- `main.py` 在显示启动窗之前 `motion.set_enabled(settings.animations)`；
  改设置后 `MainWindow` 立即调用 `motion.set_enabled()` + `waveform.refresh_motion()`。
- 顺带修一个真 bug：运行中把动效关掉时，`WaveBackdrop.set_running(True)` 只更新静态帧、
  **没有停掉已经在跑的计时器**，动画会继续飘。现在会先 `stop()`。

**品牌与图标**

- 图标：白 R（笔画 82、圆头）+ R 空腔里三条靛蓝电平，深色圆角方块（半径 112）+
  8% 白发丝边，与界面同一套配色。16/24 px 用简化版（去细电平、笔画 94/88），
  避免小尺寸糊成一团。
- 单一源：几何写在 `app/ui/brand.py`，`scripts/make_icon.py` 从同一份 SVG 生成
  `app.ico`（16/20/24/32/40/48/64/128/256，PNG-in-ICO）与 `app.png`(512)、`app_mark.svg`。
  启动窗/关于页用 `brand.mark_pixmap()` / `brand.draw_bars()`，不会和任务栏图标走样。
- 启动窗（520×320）：标记淡入 200 ms → 三条电平自下而上依次点亮（300 ms 起，
  间隔 110 ms，单条 420 ms）→ 字标「Remee Music」+ 副题在 140–620 ms 淡入 →
  两条漂移波线 + 底部进度线；点击/按键跳过、1.5 s 后淡出交棒。

**验证**

- 启动窗按 0.10 / 0.35 / 0.75 / 1.30 s 四帧截图核对，电平条与字标的时序正确；
- 关于页显示标记 + 「Remee Music v0.7.0」；
- 真实启动（含预热线程）连跑 9 s 无异常，日志出现 `Remee Music v0.7.0 启动`；
- 全量 **272 个单测通过**（新增 16 个：品牌/图标 6、动效开关 5、启动窗品牌 3、
  设置与对话框 2）；`.ico` 在 Qt 里能读出 9 个尺寸。
- 环境观察：本机 `%LOCALAPPDATA%` 不可写，应用按设计退到
  `<工作区>\AudioProcessing`（日志与项目都在这里），不影响功能。

---

## 2026-12-06 依赖审查 / 代码复审 / 许可整理（v0.8.0）

**模型清单瘦身**

- 删除两个从未接入适配器的模型：`htdemucs_6s`（52.4 MB，MIT）与
  `bs_roformer_ep317`（609.7 MB，许可未标注），省 **662 MB**。
- `build_registry()` 只保留真正参与分离的两个模型；模型状态页不再出现「未接入」条目。
- 历史评估结论保留在 04/quality-log，不篡改。

**依赖审查（自动 + 人工）**

- 脚本扫描 `app/` 与 `scripts/` 的全部 import，与 `pyproject.toml` 比对：
  **没有未声明的第三方导入**；13 个声明依赖（beartype、demucs、einops、julius、
  openunmix、dora-search、ml_collections、PyYAML、tqdm、lameenc、torchaudio、
  rotary-embedding-torch）只被内置 MSST 推理**子进程**使用，不是应用直接导入——
  这正是它们在 `app/` 里"看起来没用到"的原因。
- 版本锁定核对：`requirements.lock.txt` 与实际安装一致（torch/torchaudio 仅带
  `+cu130` 本地版本后缀）。
- 许可信息按 `importlib.metadata` 的 `License-Expression` 逐个核对，
  修正了两处原先不准确的声明：
  - FFmpeg 内置构建是 **`--enable-version3` + 未启用 `--enable-gpl`** → LGPL-3.0-or-later
    （原文档写 LGPL-2.1-or-later）；
  - Qt/PySide6 是 **LGPL-3.0-only**（三选一里本项目按 LGPL 使用）。
  - 另核实：soxr / lameenc = LGPL；libsndfile = LGPL-2.1；torch = BSD-3 + 若干第三方。

**代码复审发现并修复**

| 问题 | 影响 | 修复 |
|---|---|---|
| `subprocess.run` 无 `timeout`（ffprobe / 解码 / MP3 编码） | 坏文件或异常环境下 ffmpeg 卡住，导入（同步）和导出线程会**永久挂起**，取消按钮也无效 | probe 120 s、解码 30 min、编码 30 min 超时，转为可读错误并清理临时文件 |
| 同名项目重新导入 | 新 `project.json` 不含旧节点，旧 `stems/` 文件无人引用却继续占几百 MB | `create(overwrite=True)` 清 `stems/`、`cache/`（保留 `original/`、`exports/`） |
| 磁盘占用「其他」行 | 文件数显示成全项目总数 | 改为 `总数 - 已统计` |
| soundfile 失败转 ffmpeg | 真正的失败原因被吞掉，只剩"缺 ffmpeg" | 补 `log.debug(..., exc_info=True)` |

**许可与文档**

- 新增 `LICENSE`（PolyForm Noncommercial 1.0.0，含用户内容版权与免责条款）、
  `THIRD-PARTY-NOTICES.md`、`licenses/`（9 份许可全文，由 `scripts/fetch_licenses.py`
  从 SPDX 逐字拉取）、`README.md`、`CHANGELOG.md`、`CONTRIBUTING.md`。
- 关于页新增「许可与法律」页签（非商业许可、用户内容归用户、风险与免责）。
- 明确写入：个人业余作品、不提供商业保障、不保证稳定、免费不等于可商用；
  模型权重不在代码许可范围内且 `sw6` 许可仍为 `unknown`。

**验证**

- **283 个单测通过**（新增 11 个：许可文件/README 结构/关于页法律页签 6、
  ffmpeg 超时 2、重新导入清理 1、磁盘占用文件数 1、MP3 编码超时 1）。
- e2e 冒烟 PASS（导入 → 6 轨分离 → 混音 → 导出）；QA 清单 12 PASS + 1 N-A。
- 依赖审查脚本与结果已固化（`.scratch/dep_audit.py`，仅在开发期使用）。


