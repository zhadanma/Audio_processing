# 第三方组件与许可声明（THIRD-PARTY NOTICES）

本文件列出 Remee Music 依赖与随包分发的第三方组件、版本、许可与义务。
**本仓库自己的代码与文档**按 [PolyForm Noncommercial 1.0.0](LICENSE) 授权；
第三方组件仍归其各自作者所有，按其各自许可使用。

> 版本号来自 `requirements.lock.txt` 与内置运行时的实际安装（2026-12-06 核对）。
> 许可全文见 [`licenses/`](licenses/)；未收录全文的组件标注了上游地址。

## 1. 随包分发的运行时（`runtime/python/`）

Python 3.12.10 embeddable（PSF-2.0），`Lib/site-packages` 内含下列组件。

| 组件 | 版本 | 许可 | 用途 |
|---|---|---|---|
| PySide6 / Qt（Essentials、Addons） | 6.12.0 | **LGPL-3.0-only**（本项目按 LGPL 使用，未启用 GPL 条款） | 界面框架 |
| shiboken6 | 6.12.0 | LGPL-3.0-only | PySide6 绑定层 |
| pyqtgraph | 0.14.0 | MIT | 波形绘制 |
| numpy | 2.5.2 | BSD-3-Clause | 数值运算 |
| scipy | 1.18.1 | BSD-3-Clause | 数字滤波（5 段 EQ） |
| librosa | 1.0.1 | ISC | 音频分析（分离链路） |
| soundfile | 0.14.0 | BSD-3-Clause（Python 包装） | WAV/FLAC 读写 |
| **libsndfile**（soundfile 内置） | 1.2.2 | **LGPL-2.1-or-later** | 底层编解码库 |
| sounddevice | 0.5.6 | MIT | 音频输出 |
| **PortAudio**（sounddevice 内置） | 19.7.0 | MIT | 底层音频 I/O |
| **soxr** | 1.1.0 | **LGPL-2.1-or-later** | 重采样 |
| torch | 2.14.1+cu130 | BSD-3-Clause（含若干 Apache/MIT 第三方组件，见其 `LICENSE`） | 模型推理 |
| torchaudio | 2.11.0+cu130 | BSD 系（上游 [pytorch/audio](https://github.com/pytorch/audio) LICENSE；本包未附文本） | 音频张量工具 |
| demucs | 4.0.1 | MIT | HDemucs 模型结构 |
| beartype | 0.23.1 | MIT | bs_roformer 类型检查依赖 |
| rotary-embedding-torch | 0.9.2 | MIT | bs_roformer 位置编码 |
| einops / julius / openunmix / dora-search | 0.8.2 / 0.2.8 / 1.3.0 / 0.1.13 | MIT | MSST 推理栈依赖 |
| omegaconf / ml_collections | 2.4.0 / 1.1.0 | BSD-3-Clause / Apache-2.0 | MSST 配置 |
| PyYAML | 6.0.3 | MIT | YAML 解析 |
| pydantic / pydantic-core | 2.14.4 / 2.50.5 | MIT | 项目数据模型 |
| matplotlib | 3.11.2 | PSF-based（matplotlib license） | MSST 可视化依赖 |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | MSST 进度 |
| lameenc | 1.9.0 | LGPL-3.0-or-later | MP3 编码（备用路径） |
| numba / llvmlite | 0.68.1 / 0.50.0 | BSD-2-Clause | librosa 依赖 |
| 其它传递依赖 | 见 `pip list` | 各自许可 | — |

完整清单以 `requirements.lock.txt` 与实际安装目录里的 `*.dist-info/METADATA` 为准；
每个包的 `dist-info` 里带自己的许可文本。

**LGPL 义务（Qt / libsndfile / soxr / FFmpeg）**

- 这些都是**动态链接**或**独立进程**使用，本项目代码不静态链接它们；
- 用户可以替换这些库（`runtime/python/Lib/site-packages/PySide6/Qt/bin` 下的 DLL、
  `vendor/ffmpeg/ffmpeg.exe`）以使用修改版，前提是接口兼容；
- 我们**未修改**这些库；
- 完整许可文本见 [`licenses/`](licenses/)；源码获取：
  Qt <https://download.qt.io/official_releases/qt/> ·
  libsndfile <https://github.com/libsndfile/libsndfile> ·
  soxr <https://github.com/chirlu/soxr> ·
  FFmpeg <https://ffmpeg.org/download.html>。

## 2. 随包分发的可执行文件与源码

| 组件 | 版本 / 来源 | 许可 | 用法 |
|---|---|---|---|
| FFmpeg / ffprobe（`vendor/ffmpeg/`） | N-129410-g7deb6639f9（2026-11-30），**LGPL 构建**：配置里没有 `--enable-gpl`，启用了 `--enable-version3` | **LGPL-3.0-or-later** | 以独立进程调用（`subprocess`），用于解码 m4a/aac 与 MP3 编码；不链接进本程序 |
| MSST（`vendor/msst/`） | Music-Source-Separation-Training（ZFTurbo），git 克隆 | MIT | 分离推理脚本，以独立进程运行 |

FFmpeg 是独立可执行文件，不属于本程序的衍生作品；其源码与构建脚本可从
<https://ffmpeg.org> 获取，本仓库未做修改。

## 3. 字体（`app/ui/assets/fonts/`）

| 字体 | 许可 | 说明 |
|---|---|---|
| Inter（Inter-VF.ttf） | SIL OFL 1.1 | 界面西文/数字，可随包分发 |
| Noto Serif SC（NotoSerifSC-VF.ttf） | SIL OFL 1.1 | 衬线标题，可随包分发 |

OFL 要求保留字体名称与版权声明，不得单独售卖字体；本项目只做嵌入使用。
字体自带的版权文件：`OFL-Inter.txt`、`OFL-NotoSerifSC.txt`。

## 4. 模型权重（不在本仓库）

| 模型 | 许可 | 状态 |
|---|---|---|
| `bs_roformer_sw6`（一级 6 轨） | **unknown** | ⚠️ 发布/分发前必须澄清；权重不随代码许可分发 |
| `drumsep_htdemucs`（鼓组细分） | 待复核（以权重发布页为准） | ⚠️ 同上 |

模型权重体积大、许可未明，**不进入版本库、也不在 PolyForm 许可范围内**。
详见 [docs/model-manifest.md](docs/model-manifest.md)。

## 5. 本项目自己的部分

| 内容 | 许可 |
|---|---|
| 源代码、脚本、构建配置（`app/`、`scripts/`、`tests/`、`pyproject.toml` 等） | PolyForm Noncommercial 1.0.0 |
| 文档（`docs/`、`README.md`、`CHANGELOG.md` 等） | PolyForm Noncommercial 1.0.0 |
| 应用图标、界面设计（`app/ui/assets/app.*`、`brand.py`） | PolyForm Noncommercial 1.0.0 |

完整条款与用户内容版权说明见根目录 [LICENSE](LICENSE)。

## 6. 变更记录

- 2026-12-06：首次系统梳理；同步移除 `htdemucs_6s`（MIT）与 BS-RoFormer 2 轨
  （许可未标注）两个未接入模型及其权重；补全 FFmpeg 构建许可判定（LGPL-3.0-or-later）；
  修正 Qt 许可声明为 LGPL-3.0-only。
