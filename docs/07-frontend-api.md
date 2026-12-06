# 前端接口文档（UI ↔ 应用层契约）

> 面向：接手重新设计界面的前端同学 / 前端 agent
> 版本：v1.0（2026-12-02）
> 结论先说：**前端只依赖 `AppController` 这一个对象 + 它发出的信号 + 若干只读数据类**。
> 现有的 `app/ui/*.py` 只是这套契约的一份参考实现，可以整体替换；`app/core`、`app/project`、
> `app/separation`、`app/export` 都不需要动，也不需要理解。

---

## 0. 一页速览

```
┌────────────────────────────┐        ┌──────────────────────────────────────────┐
│  前端（任意 UI 技术）        │        │  app/controller.py : AppController       │
│                            │        │                                          │
│  控件 → 调用方法            │──────▶ │  导入 / 分离 / 播放 / 调音 / 导出 / 查询    │
│  控件 ← 订阅 Qt 信号        │◀────── │  projectChanged / mixChanged / ...        │
└────────────────────────────┘        └──────────────────────────────────────────┘
                                                   │
                          ┌────────────────────────┼────────────────────────┐
                          ▼                        ▼                        ▼
                   AudioEngine（播放）        SeparationJob/ExportJob     ProjectStore
                   sounddevice + 预渲染        QThread（只在后台）         project.json 原子写
```

**三条铁律**

1. **所有方法都在 UI 线程调用。** 耗时工作（分离、导出）由控制器自己起后台线程，前端不要另起线程。
2. **前端不做音频数学。** 增益、静音、独奏、`peak_scale` 还原、重采样、重放，全部由 `mix_params` / `mixer`
   完成；界面只显示和修改参数（dB / bool）。
3. **状态只从信号回读。** 调完 `set_track_mix()` 后不要自己改控件状态，等 `mixChanged` 回来再渲染；
   否则会和"自动保存 2 秒"、"重新分离后混音重置"等行为打架。

---

## 1. 启动与收尾

### 1.1 启动顺序（必须照这个顺序）

```python
from app.settings import SettingsStore, resolve_app_dir
from app.controller import AppController
from app.ui import brand, motion                # ← 图标 + 动效开关
from app.ui.main_window import MainWindow      # ← 前端替换成自己的窗口
from app.ui.theme import apply_theme           # ← 设计 token / QSS / 字体 / 中文翻译
from app.ui.splash import SplashScreen         # ← 可选：启动窗

app_dir, used_fallback = resolve_app_dir()     # %LOCALAPPDATA%\AudioProcessing，不可写则退到临时目录
store = SettingsStore(app_dir)
settings = store.load()                        # 读 settings.json，损坏时自动回默认值

app = QApplication(sys.argv)
apply_theme(app)                               # 必须在建窗口之前；只影响观感
app.setApplicationName("Remee Music")
app.setWindowIcon(brand.app_icon())            # 任务栏 / Alt+Tab
motion.set_enabled(settings.animations)        # 应用内开关优先于系统设置

holder = {}

def build():                                   # 放到事件循环里，启动窗才不会卡住
    controller = AppController(store, settings)
    window = MainWindow(settings, controller)
    holder["controller"] = controller
    holder["window"] = window
    splash.finish(window)                      # 到点淡出并把主窗口交出来

splash = SplashScreen()
splash.show()
QTimer.singleShot(60, build)

code = app.exec()

# ↓ 顺序不能变，否则进程退出时 0xC0000409 崩溃
holder["controller"].shutdown()
import sounddevice as sd
sd._terminate()
```

说明：

- `SplashScreen.finish(window)` 会调用 `window.show()`；窗口若实现了 `play_entrance()`，
  启动窗还会触发它做分层入场。换前端时这两个方法都可省略（只 `window.show()` 也行）。
- **动效开关在应用内**（`Settings.animations`，默认开）：`motion.set_enabled()` 之后
  `motion.animations_enabled()` 只看这个开关，**不再受 Windows「动画效果」影响**——
  之前正是系统那个开关被关掉，导致启动窗、入场、空态漂移全部静默消失。
- 主窗口关闭时会 `controller.shutdown()` 并停掉波形/空态定时器，外部不要再重复调用。
- 图标资源：`app/ui/assets/app.ico`（多尺寸）+ `app.png` + `app_mark.svg`，
  统一由 `scripts/make_icon.py` 从 `app/ui/brand.py` 生成；`brand.mark_pixmap()` /
  `brand.draw_bars()` 供启动窗与关于页复用（同一份几何，不会走样）。

### 1.2 `AppController.__init__` 签名

```python
AppController(store: SettingsStore, settings: Settings, project_root: Path | None = None)
```

| 参数 | 说明 |
|---|---|
| `store` | `SettingsStore`，提供 `app_dir`（数据目录）、`log_dir()`、`path`（settings.json） |
| `settings` | 当前设置；之后改设置用 `apply_settings()`，不要直接改 `controller.settings` 了事 |
| `project_root` | 应用根目录（找 `models/`、`vendor/ffmpeg`）。默认按 `app/controller.py` 位置推断，正常不用传 |

构造后可用的只读属性：

| 属性 | 类型 | 说明 |
|---|---|---|
| `controller.project` | `Project \| None` | 当前项目内存对象（**只读**，改混音请用方法） |
| `controller.project_store` | `ProjectStore \| None` | 项目的磁盘句柄，`project_store.dir` 是项目根目录 |
| `controller.projects_dir` | `Path` | 新建项目的父目录（`<app_dir>/projects`） |
| `controller.engine` | `AudioEngine` | 播放引擎（见 §6），一般只订阅它的信号 |
| `controller.adapter.models_dir` | `Path` | 模型目录，模型管理页要显示它 |
| `controller.root` | `Path` | 应用根目录（关于页/自检用） |

### 1.3 关闭

```python
controller.shutdown()   # 停播放、存项目、等后台任务收尾（最多 15 s）
```

前端自己不要再调 `engine.shutdown()` 或 `sd._terminate()`，`shutdown()` 已包含前者，后者必须放在 `app.exec()` 之后。

---

## 2. 信号总表

> Qt 信号，跨线程的已用 `QueuedConnection` 排队到 UI 线程，前端**不需要**做线程切换。
> 参数里的 `object` 表示 Python 对象（`Project` / `ResolvedMix` / `dict` / `ExportResult`）。

| 信号 | 参数 | 何时发 | 前端应做什么 |
|---|---|---|---|
| `projectChanged` | `Project \| None` | 导入完成、打开项目、分离完成（任何项目树/混音结构变化）；**`None` = 当前项目被关闭/删除**，界面应回到空状态 | 刷新窗口标题、项目信息、轨道树结构；收到 `None` 时清空界面并禁用"分离/导出/占用" |
| `mixChanged` | `ResolvedMix \| None` | 每次 `set_track_mix`、分离完成、删除分轨、打开项目；`None` 表示没有混音结果 | **重画轨道面板与波形行**（解析结果）；`None` 时清空轨道与波形 |
| `progressChanged` | `float fraction, str message` | 分离进度（0~1） | 进度条 + 状态文字 |
| `separationFinished` | `dict[str, Path]` | 分离/细分成功 | 可选：提示"6 轨已写入" |
| `busyChanged` | `bool` | 分离或导出开始/结束 | **统一置灰/恢复全部动作按钮** |
| `errorOccurred` | `str` | 任何失败（已是中文可展示文案） | 弹窗或 toast，**不要加 traceback** |
| `statusChanged` | `str` | 状态栏文案（"播放中"、"已保存"…） | 状态栏左侧显示 |
| `playbackStateChanged` | `bool` | 播放/暂停/停止 | 播放按钮图标切换 |
| `playbackPositionChanged` | `float 秒` | 播放中约 30 Hz | 播放头、时间标签、进度滑块 |
| `exportStarted` | – | 导出任务启动 | 进度条归零、显示进度区 |
| `exportProgress` | `float, str` | 导出进度 | 同上 |
| `exportFinished` | `ExportResult` 或 `list[ExportResult]` | 导出成功（单轨模式下是列表） | 提示文件路径/峰值/衰减 |
| `exportFailed` | `str` | 导出失败 | 弹窗（同 `errorOccurred`） |
| `exportCancelled` | – | 用户取消导出 | 提示"已取消，未留下半成品" |
| `longAudioWarning` | `str` | 导入 > 15 分钟的素材 | 信息弹窗（不阻塞导入） |

**不要依赖信号到达顺序**——同一动作可能连续发多条（例如分离完成依次是
`busyChanged(False)` → `separationFinished` → `mixChanged` → `projectChanged` → `statusChanged`）。
正确姿势是每个槽都"从当前状态重算"，而不是累加。

---

## 3. 方法总表

### 3.1 导入 / 项目

| 方法 | 返回 | 说明 |
|---|---|---|
| `import_file(path: Path) -> bool` | 成功与否 | 解码 → 统一 44.1 kHz/立体声/float32 → 建项目 → 写 `project.json`。**同步调用**，常规 1~3 s（长音频更久），建议给鼠标忙碌光标或转圈 |
| `open_project(project_dir: Path) -> bool` | | 打开一个项目文件夹（读 `project.json`，主文件坏时自动用 `.bak`） |
| `recent_projects() -> list[Path]` | | 最近打开（已过滤掉磁盘上不存在的） |
| `delete_project(project_dir: Path) -> bool` | 成功与否 | **删除整个项目文件夹**：原始音频、全部分离结果、波形缓存、导出文件都在内。目录里没有 `project.json` 会被拒绝（防误删）；删的是当前项目时会先停播放、放掉文件句柄，再发 `projectChanged(None)` / `mixChanged(None)` 让界面回到空状态 |
| `forget_recent(project_dir: Path) -> bool` | | 只从"最近打开"列表移除，**不删磁盘文件**（项目已丢失/损坏时用） |
| `save_project() -> None` | | 立即落盘；混音改动本来就有 2 s 自动保存，这里用于"退出前/手动保存" |
| `usage_report() -> list[UsageItem]` | | 磁盘占用清单（同步扫描目录，大项目可能卡 100~300 ms） |
| `clear_cache() -> bool` | | 清波形缓存（安全，下次自动重建） |
| `clear_exports() -> bool` | | 清导出目录 |
| `remove_separation_node(node_key: str) -> bool` | | 删除某一级分离结果（含磁盘文件）；删掉鼓组细分后，原 `drums` 轨自动回到混音 |

导入失败不会抛异常，走 `errorOccurred` 并返回 `False`。

### 3.2 分离

| 方法 | 返回 | 说明 |
|---|---|---|
| `start_separation() -> bool` | | 一级 6 轨（人声/鼓/贝斯/吉他/钢琴/其他）。**会先暂停播放**；完成时混音状态重置为默认 |
| `start_drum_separation() -> bool` | | 二级细分：把 `drums` 拆成 底鼓/军鼓/嗵鼓/镲片 |
| `expandable_drum_parent() -> str \| None` | | 有没有可细分的鼓轨（用于"鼓组细分"按钮可用性） |
| `cancel_separation() -> None` | | 取消（杀子进程、清临时目录，不留半成品） |

前置条件：`start_separation` 需要已有项目；`start_drum_separation` 需要已有分轨且 `drums` 尚未细分。
不满足条件时返回 `False` 并 `errorOccurred`。返回 `True` 只代表"任务已启动"，结果看信号。

### 3.3 播放

| 方法 | 说明 |
|---|---|
| `play()` / `pause()` / `toggle_play()` / `stop()` | 标准传输控制；`stop()` 回到 0 s |
| `seek(seconds: float)` | 跳转（自动夹到 [0, duration]） |
| `set_master_db(db: float)` | 主音量，-60 ~ +12 dB；会写进设置 |
| `set_loop(a, b)` / `set_loop_enabled(bool)` / `clear_loop()` | A/B 循环区间（秒） |
| `loop -> (start, end, enabled)` | 只读属性，回读当前循环状态 |

没有音轨时 `play()` 会 `errorOccurred("还没有可播放的音轨，请先分离。")`。

### 3.4 调音

```python
set_track_mix(key: str, *, gain_db: float | None = None,
              muted: bool | None = None, soloed: bool | None = None) -> None
```

- `key` 是**叶子轨键** `"bs_roformer_sw6:vocals"`，也可以是**组键**（见 §5.3）。
- 未传的参数保持原值；`gain_db` 会被夹到 `[-60, +12]`。
- 生效是实时的（播放中立刻听到），并在 2 s 后自动写入 `project.json`。
- 改完等 `mixChanged` 回来再刷新界面。

```python
set_track_eq(key: str, params: EqParams) -> None
```

- 只作用于**叶子轨**（组没有音频；组行不显示 EQ 入口）。
- 生效是实时的（播放中 50 ms 平滑过渡），同样 2 s 后自动保存。
- **不会发 `mixChanged`**：EQ 编辑是连续拖动，重建轨道行会打断手感；
  界面自己的 EQ 编辑器就是当前状态的来源。换轨/重新分离/打开项目时照常走 `mixChanged`。
- 导出的混音与单轨都用同一份参数，所以"听到什么就导出什么"仍然成立。
- `EqParams` 见 §5.8；传进来的值会被夹到合法范围（见同一节）。

### 3.5 导出

```python
can_export() -> bool          # 没有任何 stem 时为 False（只剩原始音频预览轨时不允许导出）
start_export(out_path: Path, fmt: str, normalize_peak: bool,
             stem_keys: list[str] | None = None,
             apply_gain: bool = True) -> bool
cancel_export() -> None
```

| 参数 | 说明 |
|---|---|
| `out_path` | **混音模式**：目标文件路径；**单轨模式**（`stem_keys` 非空）：目标**目录** |
| `fmt` | `"wav16" / "wav24" / "flac" / "mp3"`（见 §5.7） |
| `normalize_peak` | 防削波：仅当峰值 > 0.99 时整体等比衰减，默认 `True` |
| `stem_keys` | 要逐条导出的叶子轨键；`None` = 导出混音 |
| `apply_gain` | 单轨模式是否套用当前处理（增益**与 EQ**）；关掉 = 导出文件原始电平、不做 EQ |

导出前会暂停播放；全过程原子落盘，取消/失败不会留下半个文件。

### 3.6 设置 / 查询

| 方法 | 返回 | 说明 |
|---|---|---|
| `apply_settings(settings: Settings)` | | 保存设置；**若音频输出设备变了会自动重建播放引擎**（播放状态尽量保持） |
| `save_settings()` | | 只落盘 |
| `selfcheck() -> list[CheckResult]` | | 运行自检（模型/ffmpeg/音频输出/计算设备/磁盘），约 1 s |
| `mark_selfcheck_done()` | | 标记首次自检已做（`settings.selfcheck_done`） |
| `model_report() -> list[ModelStatus]` | | 模型清单与就绪状态（同步 stat 文件，很快） |
| `resolved_mix() -> ResolvedMix \| None` | | 当前生效的混音解析结果（也是最近一次 `mixChanged` 的对象） |

### 3.7 设备枚举（设置页用）

```python
from app.ui.settings_dialog import output_devices   # 参考实现，可以抄逻辑
output_devices() -> list[tuple[显示名, 设备名]]
```

用 `sounddevice.query_devices()` 过滤 `max_output_channels > 0`。

---

## 4. 状态机与控件可用性

前端只需要维护一个"忙"标志（`busyChanged`）和"有没有分轨"（`mixChanged.tracks` 非空），
其余都可从项目数据推出。

| 状态 | 判据 | 导入/打开 | 分离 | 鼓组细分 | 取消 | 保存 | 导出 | 播放 | 调音 |
|---|---|---|---|---|---|---|---|---|---|
| 空 | `project is None` | ✅ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| 有项目未分离 | `project` 有、`resolved.tracks` 空 | ✅ | ✅ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| 分离/导出中 | `busy == True` | ❌ | ❌ | ❌ | ✅ | ✅ | ❌ | 建议禁用 | 可禁用 |
| 有分轨 | `resolved.tracks` 非空 | ✅ | ✅ | 看 `expandable_drum_parent()` | ❌ | ✅ | ✅ | ✅ | ✅ |
| 播放中 | `engine.is_playing` | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | 显示"暂停" | ✅ |

参考实现的连线（可以直接照抄结构）：

```python
c.projectChanged.connect(self._on_project_changed)     # 标题、时长、清空循环
c.mixChanged.connect(self._on_mix_changed)             # 轨道树 + 波形
c.progressChanged.connect(self._on_progress)           # 进度条
c.busyChanged.connect(self._on_busy)                   # 全部按钮 enable
c.statusChanged.connect(status_bar.showMessage)
c.errorOccurred.connect(self._show_error)              # QMessageBox.warning
c.playbackStateChanged.connect(self._on_play_state)
c.playbackPositionChanged.connect(self._on_position)   # 播放头 + 波形跟随
c.exportStarted.connect(...); c.exportProgress.connect(...)
c.exportFinished.connect(...); c.exportFailed.connect(...); c.exportCancelled.connect(...)
c.longAudioWarning.connect(lambda msg: QMessageBox.information(self, "长音频提示", msg))
c.separationFinished.connect(...)
```

---

## 5. 数据结构

### 5.1 `Project`（`project.json` 的根，pydantic 模型，只读）

| 字段 | 类型 | 说明 |
|---|---|---|
| `version` | `int` | 当前 `2` |
| `id` | `str` | 12 位随机 id |
| `name` | `str` | 项目名（= 导入文件的文件名） |
| `created_at` / `updated_at` | ISO 字符串 | |
| `source` | `SourceInfo` | 原始素材信息 |
| `stems` | `dict[str, StemNode]` | 分离结果树，键如 `bs_roformer_sw6` |
| `mix` | `MixState` | 混音状态（增益/静音/独奏） |
| `active_expansions` | `list[str]` | 预留字段，当前未使用 |

### 5.2 树结构（`StemNode`）

```jsonc
{
  "version": 2,
  "id": "a1b2c3d4e5f6",
  "name": "某首歌",
  "source": {
    "path": "original/某首歌.mp3", "sha256": "…",
    "duration_s": 340.2, "sample_rate": 44100, "channels": 2, "codec": "mp3"
  },
  "stems": {
    "bs_roformer_sw6": {
      "model_id": "bs_roformer_sw6",
      "parent": null,
      "parent_stem": null,
      "files": { "vocals": "stems/bs_roformer_sw6/vocals.flac", "drums": "…", "…": "…" },
      "peak_scale": 0.911,
      "children": {
        "bs_roformer_sw6__drumsep_htdemucs": {
          "model_id": "drumsep_htdemucs",
          "parent": "bs_roformer_sw6",
          "parent_stem": "drums",          // 只替换父节点的 drums，其余 5 轨不动
          "files": { "kick": "…", "snare": "…", "toms": "…", "cymbals": "…" },
          "peak_scale": 1.0,
          "children": {}
        }
      }
    }
  },
  "mix": {
    "tracks": {
      "bs_roformer_sw6:vocals": {
        "gain_db": 0.0, "muted": false, "soloed": false,
        "eq": {
          "enabled": true,
          "bands": [
            { "type": "lowshelf",  "freq_hz": 80.0,    "gain_db": 3.0, "q": 0.8 },
            { "type": "peak",      "freq_hz": 250.0,   "gain_db": 0.0, "q": 0.9 },
            { "type": "peak",      "freq_hz": 1000.0,  "gain_db": -2.0, "q": 1.2 },
            { "type": "peak",      "freq_hz": 4000.0,  "gain_db": 0.0, "q": 0.9 },
            { "type": "highshelf", "freq_hz": 12000.0, "gain_db": 0.0, "q": 0.8 }
          ]
        }
      }
    },
    "group_gain_db": {},
    "master_gain_db": 0.0
  }
}
```

要点：

- `files` 里是**相对项目目录**的 POSIX 路径。
- `peak_scale`：分离落盘时为避免削波对整组做的统一衰减；**前端永远不要自己乘它**，
  `ResolvedTrack.linear_gain_db` 已经还原好了。
- 子节点带 `parent_stem` = 只替换父节点的一条 stem（鼓组细分就是这种）；不带 = 整个父节点让位。
- `eq` 是**新增字段**，`version` 仍是 2：旧项目没有它时自动得到"平直 EQ"，旧程序读到它也只是忽略。

### 5.3 键的命名规则（前端画轨道树必读）

| 概念 | 键 | 例子 |
|---|---|---|
| 节点键 | `model_id`（第一级）或 `<父节点键>__<model_id>` | `bs_roformer_sw6`、`bs_roformer_sw6__drumsep_htdemucs` |
| 叶子轨键 | `<节点键>:<stem>` | `bs_roformer_sw6:vocals` |
| 组键（被替换的那条父轨） | 就是那条父轨的叶子键 | `bs_roformer_sw6:drums` |
| 整节点被替换时的组键 | 父节点键 | （当前只有 `parent_stem` 模式） |

组的增益/静音/独奏通过 `ResolvedTrack.spec.ancestors` 向下作用；`ancestors` 是从近到远的祖先键元组。

### 5.4 `ResolvedMix` / `ResolvedTrack`（`mixChanged` 的载荷）

```python
@dataclass(frozen=True)
class ResolvedMix:
    tracks: tuple[ResolvedTrack, ...]
    any_solo: bool
    master_gain_db: float
    duration_s: float
    sample_rate: int
    # 便捷：audible_tracks、track(key)

@dataclass(frozen=True)
class ResolvedTrack:
    spec: TrackSpec        # key / node_key / stem_key / label / path / peak_scale / ancestors
    gain_db: float         # 已含祖组增益
    muted: bool            # 已含祖组静音
    soloed: bool           # 自身或祖组独奏
    audible: bool          # 最终是否发声
    eq: EqParams           # 这条轨自己的 5 段 EQ（见 §5.8；组不向下继承）
    # 便捷属性：key / path / label / linear_gain / linear_gain_db
```

**渲染轨道面板时**：显示名用 `spec.label`（当前是英文 stem 名，中文映射在 `app/ui/track_panel.py:STEM_LABELS`，
新前端可以直接搬这张表）；增益滑块显示 `project.mix.tracks[key].gain_db`（**自身增益**，不是有效增益）；
`gain_db`（有效）、`audible` 用于混音，不用来显示。

> **未分离时的"原始音频预览轨"**（2026-12-06 新增）：项目还没有任何 stem 时，
> `resolve_mix()` 会返回**一条**合成轨：
>
> - `key = "source:original"`，`spec.stem_key = "original"`，`spec.label = "original"`；
> - `path` 指向 `original/normalized.wav`（导入时统一过的 44.1 kHz 立体声），
>   缺失时退回 `project.source.path`；
> - 它照常参与播放，因此"导入后即可看波形、试听整首歌"；
> - 但 `can_export()` 在没有任何 stem 时返回 `False`，导出按钮应保持禁用；
> - 第一次分离完成后该轨自动消失（`project.mix` 会被重置）。
>
> 新前端若自己实现轨道列表，需要给 `original` 一个中文名（如"原始音频"），
> 并且不要把它当成可导出的分轨。

### 5.5 `PeakEnvelope`（波形数据）

```python
@dataclass(frozen=True)
class PeakEnvelope:
    mins: np.ndarray      # float32，每桶最小值（≤0）
    maxs: np.ndarray      # float32，每桶最大值（≥0）
    bucket_frames: int
    total_frames: int
    sample_rate: int
    # 便捷：duration_s、times（每桶中心秒数）
```

默认每秒 120 个桶（`buckets_per_second=120`），340 s 的歌约 4 万个点/轨。

### 5.6 其余数据类

| 类 | 字段 | 用途 |
|---|---|---|
| `ExportResult` | `path, fmt, duration_s, peak_dbfs, applied_scale, frames` | 导出完成提示（`applied_scale < 1` 说明做过防削波衰减，dB = `20*log10(applied_scale)`） |
| `ModelStatus` | `spec`（`key/name/purpose/files/wired/license_note`）、`ready`、`problems`、`size_bytes`；`summary()` 返回"就绪/缺失/异常/未接入" | 模型管理页 |
| `CheckResult` | `key, label, level("ok"/"warn"/"fail"), detail, action`、`ok` | 自检页（`action` 是给用户的修复建议） |
| `UsageItem` | `key, label, path, size_bytes, files, kind("node"/"original"/"exports"/"cache"/"other"), removable` | 磁盘占用页 |
| `Settings` | `device, output_device, models_dir, ffmpeg_path, recent_projects, master_volume_db, peak_normalize, follow_playhead, animations, selfcheck_done` | 设置页（`animations` = 启动窗/入场/空态漂移，默认 `True`） |

### 5.7 导出格式表（`app.core.mixdown.FORMATS`）

| `fmt` | 扩展名 | 编码 | 说明 |
|---|---|---|---|
| `wav16` | `.wav` | PCM 16-bit | 兼容性最好 |
| `wav24` | `.wav` | PCM 24-bit | 默认 |
| `flac` | `.flac` | PCM 24-bit 无损 | 体积小 |
| `mp3` | `.mp3` | libmp3lame 320 kbps | **需要内置/可找到 ffmpeg**，否则不显示该选项 |

必要操作：`find_binary("ffmpeg", settings.ffmpeg_path)` 为 `None` 时把 MP3 从下拉框里去掉。
默认输出路径用 `default_export_path(project_dir, project_name, fmt)`
→ `<项目>/exports/<项目名>_mix_<YYYYmmdd-HHMMSS>.<ext>`。

### 5.8 `EqParams` / `BandParams`（5 段参量 EQ）

```python
from app.core.eq import (
    BAND_KINDS, BAND_LABELS, BAND_RANGES, DEFAULT_BANDS,
    BandParams, EqParams, sanitize, with_band, response_db, clamp_freq,
)

@dataclass(frozen=True)
class BandParams:
    kind: str        # "lowshelf" / "peak" / "highshelf"（由段位置决定，外部不要改）
    freq_hz: float   # 中心/转折频率
    gain_db: float   # ±15 dB
    q: float         # 峰值段 = Q；架式段 = 斜率 S

@dataclass(frozen=True)
class EqParams:
    enabled: bool                       # False = 旁通（参数保留）
    bands: tuple[BandParams, ...]       # 固定 5 段
    # 属性：is_flat（全 0 dB）、active（启用且非平直）
```

固定形态与范围（`BAND_RANGES`）、默认值（`DEFAULT_BANDS`）：

| 段 | 类型 | 默认频率 | 默认 Q / 斜率 | 频率范围 |
|---|---|---|---|---|
| 1 | 低架 lowshelf | 80 Hz | S 0.8 | 20–500 Hz |
| 2 | 峰值 peak | 250 Hz | Q 0.9 | 20–2 kHz |
| 3 | 峰值 peak | 1 kHz | Q 0.9 | 80–8 kHz |
| 4 | 峰值 peak | 4 kHz | Q 0.9 | 300–16 kHz |
| 5 | 高架 highshelf | 12 kHz | S 0.8 | 2–20 kHz |

增益 ±15 dB；峰值段 Q 0.3–8；架式段斜率 0.5–1.5。越界值由 `sanitize()` 夹好，
所以前端可以放心把拖动结果直接交给 `set_track_eq()`。

要点：

- **不可变对象**：改一段用 `with_band(params, index, gain_db=…, freq_hz=…, q=…)` 拿新副本，
  跨线程传递安全。`params.bands[i].kind` 永远是 `BAND_KINDS[i]`。
- **曲线怎么画**：`response_db(bands, freqs_hz, sample_rate)` 返回组合频响（dB，纯 numpy，
  与音频用同一套 RBJ 系数），直接当折线用；`db_at(bands, freq)` 是单点版。
- **旁通**：`enabled=False` 时整链跳过、输出与输入逐样本相同；重新启用会清空滤波器状态。
- **平滑**：播放中改参数在 50 ms 内线性过渡（不会爆音）；导出从 0 开始，没有过渡。
- **削波**：提升段可能顶到 0 dBFS。导出侧的"防削波（峰值归一化）"选项照旧兜底，
  播放侧不加限幅器。
- **参考实现**：`app/ui/eq_curve.py`（自绘曲线 + 拖动节点）与 `app/ui/eq_editor.py`
  （行内展开区）可以直接抄，也可以换任意控件形态（滑块、旋钮），只要最终调 `set_track_eq`。


---

## 6. 播放引擎（`controller.engine`）

一般不需要直接调用，但前端可能要用它做"播放头跟随"和诊断。

| 成员 | 类型 | 说明 |
|---|---|---|
| `loaded` | 信号 `(float 时长)` | 加载完成 |
| `finished` | 信号 `()` | 自然播放到结尾 |
| `stateChanged` / `positionChanged` / `errorOccurred` | 信号 | 已被控制器转发成 `playbackStateChanged` / `playbackPositionChanged` / `errorOccurred` |
| `duration_s` / `position_s` / `is_playing` | 属性 | 只读 |
| `underruns` / `restarts` | `int` | 丢块次数 / 预渲染线程重启次数，排障用（正常应为 0） |
| `sample_rate` | `int` | 实际输出采样率（素材 44.1 k，设备不支持时会换采样率并内存重采样） |

行为约定：

- `load()` 只在 `play()` / 混音结构变化时由控制器调用，前端不要自己 load。
- 输出设备采样率不是 44.1 kHz 时，素材会被整轨重采样进内存（内存占用上升，不影响正确性）。
- 播放是"预渲染线程 + 有界队列 + 回调只读队列"，UI 卡顿不会直接导致音频爆音；但**前端不要在主线程做重活**。

---

## 7. 波形绘制契约（重新设计时最容易踩坑的地方）

### 7.1 数据来源

```python
from app.ui.waveform import PeakLoader            # QThread，可复用
loader = PeakLoader(
    entries=[(track.key, track.label, track.path) for track in resolved.tracks],
    parent=self,
    cache_dir=controller.project_store.dir / "cache",
)
loader.loaded.connect(lambda items: my_view.set_tracks(items))   # list[(key, label, PeakEnvelope)]
loader.failed.connect(lambda msg: status_bar.showMessage(f"波形生成失败：{msg}"))
loader.start()
```

`items` 的顺序与传入的 `entries` 一致（文件缺失的轨会被跳过）；包络有磁盘缓存（`cache/`），二次打开秒开。

### 7.2 性能红线（上一版就是在这里翻车的）

- **播放头移动时只移动一条线**，不要每条轨重算包络、不要重画填充多边形。
- 实测（340 s、6 轨）：每帧重建 `FillBetweenItem` 多边形 **258~336 ms** → 整首歌卡成幻灯片；
  改成"波形一次性栅格化成位图 + 播放头单独移动"后 **2~5 ms/帧**。
- 缩放/换轨/改窗口大小才重建波形，并且叠 40 ms 防抖。
- 长歌（>10 分钟）与短歌的单帧成本基本相同（只和视图像素宽度有关），**不要按歌曲长度做抽样降级**。

### 7.3 交互要求（FR-402/406）

| 交互 | 行为 |
|---|---|
| 点波形 | `seek(秒)` |
| 拖动播放头 | 实时 `seek` |
| Ctrl+滚轮 | 以鼠标位置为锚点缩放时间轴 |
| 播放时 | 播放头超出右侧 82% 视宽时滚动视图（可关，"跟随播放头"设置项） |
| A/B 循环 | 波形上高亮区间，`set_loop(a, b)` / `clear_loop()` |

---

## 8. 典型流程（伪代码）

```python
# 1) 导入
if controller.import_file(Path(r"D:\Music\song.mp3")):
    pass                                   # 结果走 projectChanged / mixChanged / statusChanged

# 2) 分离（按钮在 busy=False 且 project 非空时可用）
controller.start_separation()              # 进度：progressChanged(fraction, msg)

# 3) 调音
controller.set_track_mix("bs_roformer_sw6:vocals", gain_db=-3.0)
controller.set_track_mix("bs_roformer_sw6:drums", muted=True)
controller.set_track_mix("bs_roformer_sw6:bass", soloed=True)
controller.set_master_db(-2.0)

# 4) 试听
controller.play()                          # playbackPositionChanged 驱动播放头
controller.set_loop(30.0, 45.0); controller.set_loop_enabled(True)
controller.pause()

# 5) 导出
out = default_export_path(project_dir=controller.project_store.dir,
                          project_name=controller.project.name, fmt="wav24")
controller.start_export(out, "wav24", normalize_peak=True)                 # 混音
controller.start_export(controller.project_store.dir / "exports", "flac",
                        normalize_peak=True,
                        stem_keys=["bs_roformer_sw6:vocals",
                                   "bs_roformer_sw6:drums"], apply_gain=True)  # 逐条
```

---

## 9. 项目磁盘布局

```
%LOCALAPPDATA%\AudioProcessing\
├─ settings.json                 # 设置（原子写）
├─ logs\app.log                  # 滚动日志（关于页给用户看路径）
├─ models\                       # 模型目录（可在设置里改）
└─ projects\
   └─ 某首歌\                    # ← 一个项目 = 一个自包含文件夹，可整体搬走
      ├─ project.json            # 元数据 + 混音状态
      ├─ project.json.bak        # 上一次的备份
      ├─ original\
      │  ├─ 某首歌.mp3            # 用户原始文件（保留）
      │  └─ normalized.wav       # 44.1k/立体声/float32，分离与播放的统一输入
      ├─ stems\
      │  ├─ bs_roformer_sw6\{vocals,drums,bass,guitar,piano,other}.flac
      │  └─ drumsep_htdemucs\{kick,snare,toms,cymbals}.flac
      ├─ cache\                  # 波形包络 .npz（可删，自动重建）
      └─ exports\                # 默认导出目录
```

前端需要在界面上体现的路径：`controller.projects_dir`（新建项目处）、`project_store.dir`（当前项目）、
`controller.store.app_dir`（"打开数据目录"）、`controller.store.log_dir()`（"查看日志"）。

---

## 10. 错误与文案约定

- **所有失败都走 `errorOccurred(str)`**，文案已是"原因 + 建议动作"的中文（由 `app/user_errors.py` 翻译），
  前端直接展示，不要拼接异常类型或 traceback。
- `statusChanged` 是**瞬时**状态（状态栏一行），不要用它做重要提示。
- 需要用户确认/选择的东西（导出参数、设置）由前端自己弹对话框收集，再调方法。
- 同步方法（导入、删除分轨、清缓存）失败时返回 `False`，同时已发 `errorOccurred`。

常见错误文案（前端可据此决定是否给"去设置"按钮）：

| 场景 | 触发 | 文案关键片段 |
|---|---|---|
| 缺 ffmpeg | 导入 m4a/aac 或导出 MP3 | "找不到 ffmpeg，无法解码这个格式" |
| 显存不足 | 分离时 CUDA OOM | "显存/内存不足…切换为 CPU 再试" |
| 模型缺失 | 分离前检查 | "分离模型不完整，缺少：…" |
| 磁盘满 | 导出/保存 | "磁盘空间不足" |
| 长音频 | 导入 > 15 min | "属于长素材…预计需要 N 分钟"（`longAudioWarning`） |
| 超 2 小时 | 导入前 | "超过 2 小时上限…请先裁剪" |

---

## 11. 快捷键与交互约定（FR-307，建议保留）

| 键 | 行为 |
|---|---|
| `Space` | 播放/暂停 |
| `←` / `→` | 后退/前进 5 s |
| `M` | 静音当前选中轨 |
| `L` | 开关 A/B 循环 |
| `Ctrl+O` | 导入 |
| `Ctrl+R` | 分离 |
| `Ctrl+D` | 鼓组细分 |
| `Ctrl+E` | 导出 |
| `Ctrl+S` | 保存项目 |

---

## 12. 现有参考实现（可以直接抄结构，也可以整个丢掉）

| 文件 | 内容 |
|---|---|
| `app/ui/main_window.py` | 菜单、工具栏、状态栏、信号接线、动作启用逻辑 |
| `app/ui/brand.py` | 品牌：应用图标（`app_icon()`）、标记渲染（`mark_pixmap()` / `draw_bars()`）、SVG 母版 |
| `app/ui/motion.py` | 动效开关：应用内设置优先，系统「动画效果」只作兜底 |
| `app/ui/splash.py` | 启动窗：品牌标记 + 字标 + 两条漂移波线 + 进度线，可点击跳过 |
| `app/ui/track_panel.py` | 轨道行（名称/M/S/增益/EQ 芯片）、组行折叠、EQ 手风琴展开、中文名映射 `STEM_LABELS` |
| `app/ui/eq_curve.py` | 自绘 EQ 曲线：对数频率轴、5 个可拖节点、滚轮改 Q、双击归零、方向键微调 |
| `app/ui/eq_editor.py` | 行内展开区：段选择芯片 + 频率/增益/Q 数值框 + 旁通/重置 |
| `app/ui/waveform.py` | 波形视图（位图缓存画法）+ `PeakLoader` + 播放头/循环/缩放；每轨配色 `STEM_COLORS` / `color_for()` |
| `app/ui/export_dialog.py` | 导出参数收集（模式/格式/防削波/选轨/apply_gain） |
| `app/ui/recent_dialog.py` | 最近项目：占用一览、打开、从列表移除、彻底删除（整目录） |
| `app/ui/settings_dialog.py` | 设置项与音频输出设备枚举 |
| `app/ui/selfcheck_dialog.py` / `models_dialog.py` / `usage_dialog.py` / `about_dialog.py` | 四个信息类对话框 |

**替换前端时唯一需要保留的接线**：§3 的方法调用 + §2 的信号订阅 + §7.2 的波形性能约束。
其余（布局、配色、控件形态、是否用 Ribbon/侧边栏/暗色主题）随便设计。

---

## 13. 如果要换成 Web / 非 Qt 前端

控制器是 Qt 信号驱动的，跨进程需要一层薄桥（两种常见做法）：

1. **进程内桥**：拼一个本地 HTTP/WebSocket 服务（如 FastAPI/`QWebSocketServer`）跑在同一个 Python 进程，
   把方法映射成命令、把信号转成 JSON 事件；前端用浏览器渲染。音频工作仍在 Python 进程内完成。
2. **Qt WebChannel**：`QWebEngineView` + `QWebChannel`，把 `AppController` 暴露成 JS 对象。

桥接时注意：

- 信号里的对象需要序列化：`Project` / `ResolvedMix` / `ExportResult` 都是 dataclass/pydantic，可 `model_dump()` 或 `dataclasses.asdict()`；
- `PeakEnvelope` 是 numpy 数组，适合按 `(key, min[], max[])` 发二进制（Float32Array），或服务端按视图宽度先降采样再发；
- 仍然必须保证"命令在 Python 主线程执行"（Qt 对象有线程亲和性），桥接层用 `QMetaObject.invokeMethod` 或信号把自己弹回主线程。

---

## 14. 已知约束与坑（前端需要知道的）

1. **导入是同步的**：解码 + 写 44.1k WAV，常规 1~3 s；10 分钟素材可能 10 s 以上。请给忙碌反馈，别让界面看起来死了。
2. **重新分离会把混音状态清零**（`project.mix = MixState()`），这是产品行为，前端收到 `mixChanged` 后照实渲染即可。
3. **主音量来自设置**（`settings.master_volume_db`），`Project.mix.master_gain_db` 目前只是保留字段。
4. **组的 M/S 优先级**：静音 > 独奏；任意轨独奏时，其它轨全部不发声（`any_solo`）。
5. **鼓组细分后**，`drums` 那条轨会从"叶子"变成"组"，波形行也随之变成 4 条子轨；`mixChanged` 里 `tracks` 会直接反映这个变化。
6. **无 NVIDIA 显卡时**只能 CPU 推理（约 9 倍实时，5 分钟的歌约 50 分钟）；`device` 设置项提供 自动/CUDA/CPU。
7. **不要长期持有 `ResolvedTrack`**：每次 `mixChanged` 都是新对象；旧对象不会自动更新。
8. **删除分轨是不可撤销的**（会真删文件），前端要二次确认。

---

## 15. 最小可用前端清单（验收用）

- [ ] 菜单/工具栏：导入…、打开项目…、分离、鼓组细分、取消任务、保存、导出混音…（每个命令全界面只出现一次）
- [ ] 轨道面板：每个叶子轨一行（名称、M、S、增益滑块 -60~+12 dB、数值、EQ 芯片），组行可折叠
- [ ] 轨道 EQ：点芯片在行下方展开 5 段参量编辑器（手风琴，同时一条），可旁通/重置，参数随项目保存
- [ ] 波形：每轨一行、共享时间轴、点击定位、播放头、A/B 高亮、Ctrl+滚轮缩放
- [ ] 传输条：播放/暂停、停止、时间 `mm:ss / mm:ss`、进度滑块、A/B 设点、循环开关、主音量
- [ ] 状态栏：消息、分离设备（自动/CUDA/CPU）、任务进度条（空闲隐藏）
- [ ] 对话框：导出、设置、自检、模型状态、磁盘占用、关于、最近项目管理（删除项目）
- [ ] 首次运行自检（`settings.selfcheck_done == False` 时弹一次，完成后 `mark_selfcheck_done()`）
- [ ] 关闭时 `controller.shutdown()` + `sd._terminate()`
