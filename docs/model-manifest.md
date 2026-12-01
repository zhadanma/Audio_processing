# 模型清单与校验和

分离能力依赖三份外部权重。此文件记录来源、体积、SHA256 与许可状态，用于：
复现环境（NFR-6）、权重下架后的替代采购（R-3）、发布前的许可复核（NFR-7）。

**权重一律不入版本库**（`.gitignore` 已排除 `models/`、`runtime/`、`.scratch/`）。校验和是唯一可信的身份标识。

## 清单

| 用途 | model_id | 架构 | 输出 | 本地路径 | 体积 | SHA256 |
|---|---|---|---|---|---|---|
| 一级（直接模式） | `htdemucs_6s` | Hybrid Transformer Demucs | vocals / drums / bass / guitar / piano / other | `models/htdemucs_6s.th` | 52.4 MB | `34c22ccb381c6f9fdbf324f04e1e2fe21aaaf293f5ded163a162697ff9a02ddd` |
| 一级（推荐） | `bs_roformer_sw6` | BS-RoFormer（6 轨） | bass / drums / other / vocals / guitar / piano | `models/roformer/sw6/` | 667 MB | `24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e` |
| 级联第一级 | `bs_roformer_ep317` | BS-RoFormer（2 轨） | Vocals / Instrumental | `models/roformer/bs_roformer_ep317/` | 609.7 MB | `5b84f37e8d444c8cb30c79d77f613a41c05868ff9c9ac6c7049c00aefae115aa` |
| 二级（鼓组细分） | `drumsep_htdemucs` | HDemucs | kick / snare / cymbals / toms | `models/drumsep/model_drumsep_htdemucs.th` | 159.6 MB | `aefaa8543c9b9c75e22f5f32b53ab86dfe416457849af1383ff1aef83401423f` |

## 来源与许可

| model_id | 来源 | 许可 | 状态 |
|---|---|---|---|
| `htdemucs_6s` | demucs 官方发布（dl.fbaipublicfiles.com），MSST `configs/config_htdemucs_6stems.yaml` | MIT（demucs 代码与权重） | 可分发，需在"关于"页署名 |
| `bs_roformer_sw6` | HF `FractalSurfer/BS-RoFormer-SW-6stem`，原始 `enerjazzer/BS-ROFO-SW-Fixed`（原作者 jarredou 账号已注销） | **unknown** | ⚠️ 发布前必须澄清；且来源依赖第三方镜像，需本地归档 |
| `bs_roformer_ep317` | HF `Acapellas/UVR-models-Instrumental` → `model_bs_roformer_ep_317_sdr_12.9755` | **未标注**（仓库无 license 字段） | ⚠️ **发布前必须澄清**，否则不可随包分发 |
| `drumsep_htdemucs` | ZFTurbo v1.0.5 Release，MSST `configs/config_drumsep.yaml` | 以权重页为准 | ⚠️ 待复核 |

## 重新获取

```powershell
# htdemucs_6s：MSST 官方清单或 demucs 包自带下载，落到 models/htdemucs_6s.th
# DrumSep
Invoke-WebRequest -Uri "<ZFTurbo release 链接>" -OutFile models\drumsep\model_drumsep_htdemucs.th

# BS-RoFormer（2 轨）
$dst = 'models\roformer\bs_roformer_ep317'
$base = 'https://huggingface.co/Acapellas/UVR-models-Instrumental/resolve/main/model_bs_roformer_ep_317_sdr_12.9755'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
curl.exe -L --fail -o "$dst\model.ckpt" "$base/model_bs_roformer_ep_317_sdr_12.9755.ckpt"
curl.exe -L --fail -o "$dst\config.yaml" "$base/model_bs_roformer_ep_317_sdr_12.9755.yaml"
```

下载后必须校验：

```powershell
(Get-FileHash models\roformer\bs_roformer_ep317\model.ckpt -Algorithm SHA256).Hash.ToLower()
# 期望 5b84f37e8d444c8cb30c79d77f613a41c05868ff9c9ac6c7049c00aefae115aa
```

## 推断依赖

`bs_roformer` 架构除 `torch` 外还需要 `beartype` 与 `rotary_embedding_torch`
（`vendor/msst/models/bs_roformer/bs_roformer.py` 直接 import），已装入项目内置运行时的
`runtime/python/Lib/site-packages`（见 [内置运行时](05-runtime.md)）。

## 已知偏差

- `bs_roformer_ep317` 标称 SDR 12.9755 是**人声**分离指标（2 轨），不是 4 轨总和；
  实测在本项目素材上人声质量与 `htdemucs_6s` 持平（相关系数 0.964），其价值体现在
  为级联提供干净的伴奏轨，详见 [quality-log](quality-log.md)。
- DrumSep 为 4 轨（kick/snare/cymbals/toms），与需求 FR-204 的 6 轨不符。
