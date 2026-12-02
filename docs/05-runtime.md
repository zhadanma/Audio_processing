# 内置运行时与随包资源

本项目要求**所有依赖与运行环境都在项目文件夹内**，不依赖机器上的 conda / pip / 系统 PATH。
本文档说明目录布局、构建方式与校验方法。

> 这些目录体积大（合计约 5 GB），**不入版本库**（见 `.gitignore`）。换机器时按 §3 重建。

## 1. 目录布局

```
Audio_processing/
├── runtime/python/            # 独立的 CPython 运行时（官方 embeddable 3.12.10）
│   ├── python.exe             # 本项目的唯一解释器
│   ├── python312._pth         # 已改写：注入 Lib\site-packages 并 import site
│   └── Lib/site-packages/     # 全部第三方依赖（torch / Qt / librosa …）
├── vendor/
│   ├── msst/                  # 推理引擎 Music-Source-Separation-Training（git 克隆）
│   └── ffmpeg/                # ffmpeg.exe / ffprobe.exe（静态 LGPL 构建）
├── models/                    # 模型权重（带 SHA256 清单，见 model-manifest.md）
│   ├── htdemucs_6s.th
│   ├── drumsep/model_drumsep_htdemucs.th
│   └── roformer/
│       ├── sw6/               # 一级分离（默认）
│       └── bs_roformer_ep317/ # 2 轨级联（实验）
└── app/                       # 应用代码
```

运行任何脚本都用内置解释器：

```powershell
.\runtime\python\python.exe scripts\m0_check.py --input "songs\xxx.mp3"
.\runtime\python\python.exe -m app.main
```

## 2. 为什么用 embeddable 而不是 venv

原方案 `.scratch/m0-venv` 是 `--system-site-packages` 的 venv，`torch` 实际来自
`D:\APP\.Anaconda\envs\crea3`——**离开那台机器/那个 conda 环境就跑不起来**，不满足
"环境在项目内"的要求。官方 embeddable 包是完整的 CPython（含 stdlib zip 与
`python312.dll`），解压即用、无需安装器、不写注册表，最适合做随包运行时。

改写的 `python312._pth`（关键一步，否则找不到 site-packages）：

```
python312.zip
.
Lib\site-packages
import site
```

## 3. 重建步骤

### 3.1 Python 运行时

```powershell
$rt = 'runtime\python'
New-Item -ItemType Directory -Force -Path $rt | Out-Null
curl.exe -L -o "$env:TEMP\py.zip" https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip
Expand-Archive "$env:TEMP\py.zip" $rt -Force
# 用仓库里的 python312._pth 覆盖（含 site-packages 与 import site）
```

### 3.2 依赖

依赖的精确版本见 `pyproject.toml`。两个来源二选一：

**A. 联网安装（干净机器）**

```powershell
# embeddable 无 pip，先引导
curl.exe -L -o "$env:TEMP\get-pip.py" https://bootstrap.pypa.io/get-pip.py
.\runtime\python\python.exe "$env:TEMP\get-pip.py"
.\runtime\python\python.exe -m pip install -r requirements.lock.txt
```

**B. 从现有环境本地复制（离线、最快）**

```powershell
$dst = 'runtime\python\Lib\site-packages'
# 先复制较旧的基线环境，再复制较新/已固定的包覆盖
robocopy '<旧环境>\Lib\site-packages' $dst /E
robocopy '<m0-venv>\Lib\site-packages' $dst /E
```

注意顺序：**后复制的覆盖先复制的**，必须让 `pyproject.toml` 里锁定的版本最后落地。

### 3.3 ffmpeg

必须是**静态**构建（conda 的动态构建在别的机器上会 `STATUS_DLL_NOT_FOUND`）：

```powershell
$zip = "$env:TEMP\ff.zip"
curl.exe -L -o $zip https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-lgpl.zip
Expand-Archive $zip "$env:TEMP\ff" -Force
Copy-Item "$env:TEMP\ff\ffmpeg-*\bin\ffmpeg.exe"  vendor\ffmpeg\ -Force
Copy-Item "$env:TEMP\ff\ffmpeg-*\bin\ffprobe.exe" vendor\ffmpeg\ -Force
```

选 LGPL 版本是为了满足 NFR-7 的分发许可要求（GPL 构建会传染）。

### 3.4 推理引擎与模型

```powershell
git clone https://github.com/ZFTurbo/Music-Source-Separation-Training.git vendor\msst
```

模型按 [model-manifest](model-manifest.md) 下载并**校验 SHA256**。`bs_roformer` 架构还需要
`beartype` 与 `rotary-embedding-torch`，已包含在 `pyproject.toml` 中。

## 4. 校验

```powershell
.\runtime\python\python.exe -c "import torch, PySide6, librosa; print(torch.__version__, torch.cuda.is_available())"
.\vendor\ffmpeg\ffmpeg.exe -version
.\runtime\python\python.exe scripts\m0_check.py --input "songs\某首.mp3" --drumsep --drumsep-batch 1
```

最后一条应产出 6 轨 + 4 轨鼓，且报告写入 `--out` 指定的目录。

## 5. 当前实测

| 项 | 值 |
|---|---|
| 运行时 | CPython 3.12.10（embeddable，路径 `runtime/python`） |
| site-packages | 4.5 GB |
| 内置 torch | 2.14.1+cu130，CUDA 可用（RTX 4060 Laptop 8 GB） |
| Qt | PySide6 6.12.0 / pyqtgraph 0.14.0 |
| ffmpeg | 静态 LGPL 构建，`vendor/ffmpeg/`（见 §3.3） |
| 端到端验证 | 90 s 片段：6 轨分离 27.5 s / 峰值 3523 MB，全程未使用项目外文件 |
| 无 GPU（纯 CPU） | 30 s 片段 272.6 s（**9.1× 实时**）/ 峰值 3534 MB（Ryzen 9 7940HX 16 核，`--force_cpu`）；`device=auto` 在无 CUDA 的设备上自动落到 CPU 已验证 |

## 6. 已知限制

- embeddable 包不含 `tkinter`、`venv`、`pip`（pip 需按 §3.2A 引导）。
- 体积约 5 GB，其中 torch 占 2.9 GB；若只需 CPU 推理可换 CPU wheel 大幅瘦身。
- **无 NVIDIA 显卡时只有 CPU 一条路**：实测约 9 倍实时（5.7 分钟的歌约 50 分钟），比 RTX 4060 慢约 40 倍；AMD / Intel 显卡与 Apple MPS 都不在这套栈的加速路径内（MSST 只认 CUDA / MPS，DirectML 不可用）。内置 torch 是 cu130 版，纯 CPU 机器上 `import torch` 与推理均正常，只是这 2.9 GB CUDA 库全部闲置（CUDA 库为惰性加载，不依赖显卡驱动）。
- `vendor/msst` 是第三方 git 克隆，升级前需重跑质量基线（见 quality-log）。
