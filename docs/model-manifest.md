# 模型清单与校验和

分离能力依赖**两份**外部权重。此文件记录来源、体积、SHA256 与许可状态，用于：
复现环境（NFR-6）、权重下架后的替代采购（R-3）、发布前的许可复核（NFR-7）。

**权重一律不入版本库**（`.gitignore` 已排除 `models/`、`runtime/`、`.scratch/`）。校验和是唯一可信的身份标识。

## 清单

| 用途 | model_id | 架构 | 输出 | 本地路径 | 体积 | SHA256 |
|---|---|---|---|---|---|---|
| 一级分离 | `bs_roformer_sw6` | BS-RoFormer（6 轨） | vocals / drums / bass / guitar / piano / other | `models/roformer/sw6/` | 667 MB | `24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e` |
| 二级（鼓组细分） | `drumsep_htdemucs` | HDemucs | kick / snare / cymbals / toms | `models/drumsep/model_drumsep_htdemucs.th` | 159.6 MB | `aefaa8543c9b9c75e22f5f32b53ab86dfe416457849af1383ff1aef83401423f` |

## 来源与许可

| model_id | 来源 | 许可 | 状态 |
|---|---|---|---|
| `bs_roformer_sw6` | HF `FractalSurfer/BS-RoFormer-SW-6stem`，原始 `enerjazzer/BS-ROFO-SW-Fixed`（原作者 jarredou 账号已注销） | **unknown** | ⚠️ 发布前必须澄清；且来源依赖第三方镜像，需本地归档 |
| `drumsep_htdemucs` | ZFTurbo v1.0.5 Release，MSST `configs/config_drumsep.yaml` | 以权重页为准 | ⚠️ 待复核 |

> **权重许可与代码许可无关。** 本仓库的代码与文档按 [PolyForm Noncommercial 1.0.0](../LICENSE)
> 授权，但**不包含**这两个权重文件：它们不在版本库里，许可也尚未澄清。
> 你要自行使用/分发权重，需要单独取得权利人的许可。

## 重新获取

```powershell
# BS-RoFormer 6 轨：config.yaml 与 model.ckpt 放到 models/roformer/sw6/
# DrumSep
Invoke-WebRequest -Uri "<ZFTurbo release 链接>" -OutFile models\drumsep\model_drumsep_htdemucs.th
```

下载后必须校验：

```powershell
(Get-FileHash models\roformer\sw6\model.ckpt -Algorithm SHA256).Hash.ToLower()
# 期望 24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e
(Get-FileHash models\drumsep\model_drumsep_htdemucs.th -Algorithm SHA256).Hash.ToLower()
# 期望 aefaa8543c9b9c75e22f5f32b53ab86dfe416457849af1383ff1aef83401423f
```

界面里也能校验：「设置 → 模型状态」逐文件算 SHA256。

## 推断依赖

`bs_roformer` 架构除 `torch` 外还需要 `beartype` 与 `rotary_embedding_torch`
（`vendor/msst/models/bs_roformer/bs_roformer.py` 直接 import），已装入项目内置运行时的
`runtime/python/Lib/site-packages`（见 [内置运行时](05-runtime.md)）。

## 已知偏差

- DrumSep 为 4 轨（kick/snare/cymbals/toms），与需求 FR-204 的 6 轨不符。
- 历史备注：M0 阶段评估过 `htdemucs_6s`（6 轨传统模型，MIT）与 BS-RoFormer 2 轨
  （级联第一级，许可未标注）。两者从未接入应用适配器，已于 2026-12-06 连同权重一并移除，
  省下约 660 MB；评估结论保留在 [quality-log](quality-log.md) 里。
