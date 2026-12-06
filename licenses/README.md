# 第三方许可全文

本目录存放随包分发或直接依赖的组件的**许可原文**（逐字下载，勿手改）。
组件清单、版本与义务说明见上级目录的 [`THIRD-PARTY-NOTICES.md`](../THIRD-PARTY-NOTICES.md)。

| 文件 | 许可 | 用到的组件 |
|---|---|---|
| [`LGPL-3.0-or-later.txt`](LGPL-3.0-or-later.txt) | GNU LGPL v3.0 or later（内含 GPL v3 全文） | Qt / PySide6、FFmpeg（LGPL 构建）、lameenc |
| [`LGPL-2.1-or-later.txt`](LGPL-2.1-or-later.txt) | GNU LGPL v2.1 or later | libsndfile（经 soundfile 调用）、soxr |
| [`Apache-2.0.txt`](Apache-2.0.txt) | Apache License 2.0 | PyTorch 内部若干第三方组件、ml_collections、opencv-python |
| [`MIT.txt`](MIT.txt) | MIT | pyqtgraph、sounddevice/PortAudio、demucs、MSST（vendor/msst）、beartype、einops、julius、openunmix、dora-search、pydantic、PyYAML、rotary-embedding-torch |
| [`BSD-3-Clause.txt`](BSD-3-Clause.txt) | BSD 3-Clause | numpy、scipy、torch、soundfile（Python 包装）、omegaconf |
| [`ISC.txt`](ISC.txt) | ISC | librosa |
| [`MPL-2.0.txt`](MPL-2.0.txt) | Mozilla Public License 2.0 | tqdm |
| [`PSF-2.0.txt`](PSF-2.0.txt) | Python Software Foundation License 2.0 | 内置 CPython 运行时 |
| [`OFL-1.1.txt`](OFL-1.1.txt) | SIL Open Font License 1.1 | Inter、Noto Serif SC |

字体随包分发时还附带了字体自己的版权声明：
`app/ui/assets/fonts/OFL-Inter.txt`、`app/ui/assets/fonts/OFL-NotoSerifSC.txt`。

## 这些文件是怎么来的

```powershell
.\runtime\python\python.exe scripts\fetch_licenses.py
```

脚本从 [SPDX license-list-data](https://github.com/spdx/license-list-data) 拉取
逐字文本并写到本目录；更新依赖后重跑一次即可。网络不可用时脚本会跳过并保留旧文件。
