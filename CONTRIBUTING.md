# 贡献指南（Contributing）

先谢谢你有兴趣参与。Remee Music 是个人业余项目，维护时间有限，
所以流程尽量简单，但有几条底线请务必遵守。

## 1. 先开 Issue，再写代码

- **Bug**：描述复现步骤、期望行为、实际行为，附日志
  （`%LOCALAPPDATA%\AudioProcessing\logs\app.log`）与系统/显卡信息。
- **新功能 / 重构**：先开 Issue 说明动机与方案，等维护者回复再动手——
  避免你花几天写完却被拒。
- **安全问题**：不要公开细节，请私下联系维护者。

## 2. 开发环境

不要用系统 Python，也不要在项目里装依赖：**一切都用项目自带的运行时**。

```powershell
.\runtime\python\python.exe -m pytest -q          # 全量单测（约 10 秒）
.\runtime\python\python.exe -m app.main           # 直接跑应用
.\run.ps1                                          # 同上（包装脚本）
```

需要重建运行时 / 补齐模型时见 [docs/05-runtime.md](docs/05-runtime.md)
与 [docs/model-manifest.md](docs/model-manifest.md)。

## 3. 代码结构（改哪里）

| 目录 | 职责 | 可以依赖 |
|---|---|---|
| `app/core/` | 混音、EQ、播放引擎、包络、峰值 | 只依赖 numpy/scipy 等 |
| `app/separation/` | 模型适配器、任务、模型清单 | `app/core` |
| `app/project/` | `project.json` 模型与原子存储 | pydantic |
| `app/export/`、`app/io/` | 导出任务、解码、ffmpeg 查找 | `app/core` |
| `app/ui/` | Qt 界面 | `app/controller.py` 与 `app/core` |
| `app/controller.py` | 应用层编排，**UI 只通过它与领域层交互** | 全部 |

硬规则：`app/ui/` **不要**直接读磁盘、跑推理或算混音；`app/core/` **不要** import Qt。
接口契约见 [docs/07-frontend-api.md](docs/07-frontend-api.md)。

## 4. 代码规范

- **PEP 8**、4 空格缩进、单行不超过 100 字符；模块顶部 `from __future__ import annotations`。
- **类型标注**：公开函数/方法必须有参数与返回类型；内部小函数可以省略。
- **注释写"为什么"**，不要重复代码本身。踩过的坑（比如某个库的行为）值得写清楚。
- **界面文案统一中文**，语气与现有界面一致（简洁、不用感叹号）。
- **日志**用 `logging.getLogger("app.xxx")`，不要 `print`。
- **不要新增重量级依赖**：Qt、音频、DSP、推理相关的新依赖请先在 Issue 里讨论。
- **不要引入联网行为**：应用必须保持完全离线（CI 里有一项检查网络调用的用例）。
- 新增文件请在文件头写一段 docstring，说明职责与关键设计。

## 5. 测试要求

提交 PR 前必须满足：

1. `.\runtime\python\python.exe -m pytest -q` **全绿**（不允许跳过失败用例）。
2. 新功能 / Bug 修复**带测试**：优先加在对应的 `tests/test_*.py`；
   涉及 DSP 的用确定性数据（`np.random.default_rng(seed)`），不要依赖音频设备。
3. 涉及界面的改动附**离屏截图**（`QT_QPA_PLATFORM=offscreen`）或说明手工验证步骤。
4. 涉及分离/导出的改动，说明是否跑过冒烟：

```powershell
.\runtime\python\python.exe -u scripts\e2e_smoke.py "songs\你的歌.mp3"
.\runtime\python\python.exe -u scripts\qa_check.py --skip-perf
```

测试会在会话级共享一个 `QApplication`（见 `tests/conftest.py`），
不要自己再 `QApplication(...)`，也不要让测试真的播声音。

## 6. 提交信息

采用简化 Conventional Commits，**中文正文**：

```
feat(eq): 支持拖动节点改 Q
fix(ui): 组行增益数值与叶子行不对齐
docs: 补第三方许可声明
test(mixer): 覆盖静音恢复时的滤波器状态
```

- 标题 ≤ 72 字符，动词开头，说清"做了什么"；
- 正文写"原问题 → 现在怎么做 → 怎么验证"；
- 一个提交只做一件事；格式化代码、重命名等请单独提交。

## 7. Pull Request 流程

1. Fork 本仓库，从 `main` 切分支：`git switch -c fix/mixer-clip`。
2. 改代码 + 加测试 + 本地全绿。
3. 提交（见上），推送，然后对 `main` 开 PR。
4. PR 描述里写：
   - 关联 Issue（`Closes #12`）；
   - 行为变化（用户能看到什么不同）；
   - 验证方式（测试名 / 截图 / 实听结果）；
   - 已知限制或后续工作。
5. 维护者会做代码审查；可能需要你补测试或改实现，请保持回应。
6. 合并方式：squash merge（保持历史干净）。

## 8. 不要提交的东西

- `models/`（权重体积大、许可未清）、`runtime/`、`vendor/`、`.scratch/`、`songs/`；
- 任何真实歌曲的音频、分离结果或导出文件（版权与体积问题）；
- 打包产物（`dist/`、`build/`）、`*.log`、崩溃转储。

以上都已在 `.gitignore` 里排除，`git status` 里看到它们说明你的忽略规则被改了。

## 9. 许可与贡献者授权

本项目按 [PolyForm Noncommercial 1.0.0](LICENSE) 授权（非商业免费，商用需授权）。

提交 PR 即表示你同意：

- 你的贡献以**同一许可**发布，且你有权这样做（不要提交来自不兼容许可的代码）；
- 你的贡献是原创或已获得必要授权，不侵犯第三方版权；
- 你的贡献**不包含**任何第三方模型权重或受限制的音频素材。

如果你代表的组织需要商业使用，请先联系维护者取得书面授权，再谈贡献形式。

## 10. 行为准则（简短版）

- 对事不对人，不人身攻击、不歧视；
- 提问前先读文档与 FAQ，描述尽量具体（版本、日志、复现步骤）；
- 维护者是业余时间做这个项目，请给合理的时间预期。
