# 前端重设计 v2：参照 Unicorn Studio 线上版（2026-12-04）

> 版本：v2.0（v1「深色玻璃」方案已被本版取代，v1 的 token 只保留在 git 历史里）
> 参考：https://www.unicorn.studio/ （2026-12-04 实测）
> 原则：**只动观感与动效，不动业务逻辑、信号契约、波形栅格化管线**。

---

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 视觉语言 | 中性近黑 `#101010` + 1px 发丝边框 + 衬线大标题 + 靛蓝仅作选中/焦点 |
| 主操作按钮 | 白底黑字（参考站点的 CTA），不再是靛蓝渐变 |
| 字体 | 内置 Inter（界面西文/数字）+ Noto Serif SC（标题），均 OFL-1.1 |
| 启动 | 无边框启动窗 1.5 s + 主窗口分层淡入；点击/按键可跳过 |
| 空状态 | 原生 QPainter 点阵 + 漂移波线，**移除 QtWebEngine / three.js 依赖** |
| 无障碍 | 读取 Windows「显示动画」开关，关闭时跳过启动窗与入场动画 |
| 测试 | 184 → 199 个单测全通过；e2e 冒烟、QA 清单见 §7 |

---

## 1. 参考研究（实测，不靠截图猜）

### 1.1 页面结构（1440×900 视口，全页高 10457 px）

| 区块 | 位置（y） | 内容 |
|---|---|---|
| 顶部导航 | 0–80 | 左 logo，右 Docs / Templates / MCP / Pricing + 白色 Sign up + 深色 Log in + 主题切换 |
| Hero | 160–560 | 衬线双行大标题、18px 灰色 lede（max-width 600，居中）、白色 CTA + "Watch the film 0:57" |
| 编辑器截图框 | 560–1234 | 1px 边框、圆角 10 的整块截图，压在点阵网格背景上 |
| 客户 logo 墙 | 1258–1616 | 5×2 单色 logo，13px 标题 |
| "Made in Unicorn" | 1616–3377 | 两色衬线大标题 + 可拖拽场景画板 |
| 三个能力区块 | 3377–6857 | 每块：装饰发丝分隔线 + 两色衬线标题 + 小号 meta 行 + 2 列卡片 |
| 社区/定价/收尾 | 6857–9921 | 卡片墙、Free/Legend 双栏、结尾 CTA |
| 页脚 | 9921–10457 | 4 列链接 + 版权 |

### 1.2 排版（computed style）

| 元素 | 字体 | 字号/行高 | 字距 | 颜色 |
|---|---|---|---|---|
| H1 | Faculty Glyphic（衬线） | 63.36 / 68.43 px | −1.27 px（−0.02em） | `#DFDFDF`（渐变文字填充） |
| H2 | 同上 | 44 / 51.92 px | −1.54 px | `#DFDFDF` |
| Lede | Inter | 18 / 24.3 px | −0.16 px | `#8C8C8C`，宽 600，居中 |
| 正文/导航 | Inter | 13–14 px | −0.01em | `#8C8C8C` → 悬停 `#DFDFDF` |
| 微标签 | Inter | 11 px | 宽字距 | `#9C9C9C` |
| 主 CTA | Inter 600 | 16 px | −0.16 px | 白底 `#FCFEFF` / 深字 `#05060A`，圆角 **3px**，内边距 10×20，高 44 |
| 容器 | — | max-width 1380，左右 32 px 内边距 | | |
| 区块垂直留白 | — | `--space-12`（192 px 量级） | | |

### 1.3 颜色与形状

- 页面底 `#101010`（body `#181818`），卡片描边 `#2A2A2A`，圆角 10px；
- 主色只出现在**选中框**：靛紫 `#6E6BFF` 量级的 1.5px 描边 + 小方handle（截图像素采样 (97,86,152) 为抗锯齿后的混合值）；
- 全站无投影、无毛玻璃、无发光光斑——层次完全靠 1px 线与留白。

### 1.4 动效清单（读 CSS 规则得到，非估算）

| 动效 | 属性 | 时长 | 缓动 | 触发 |
|---|---|---|---|---|
| 场景图入场 | opacity 0→1、blur 6px→0 | 600 ms | `cubic-bezier(0.22,1,0.36,1)` | 进入视口 |
| 拖拽框描边绘制 | stroke-dashoffset 1.02→0 | 480 ms | 同上 | 进入视口 |
| 移动端菜单项 | opacity/transform | 450/600 ms | ease / `cubic-bezier(.22,1,.36,1)` | 点击，延迟 `0.12s + i×0.05s` |
| 播放头 | left 0→100% | 8 s | linear，无限循环 | 自动 |
| 导出轮播 | translateX 分段 | 8 s | 分段贝塞尔 | 自动 |
| 悬停（链接/按钮） | color / box-shadow | 0.15–0.25 s | ease | 悬停 |

### 1.5 两版参考的差异（已向用户确认以线上版为准）

| | 线上版（2026-12） | 参考视频（旧版） |
|---|---|---|
| 主色 | 白 CTA + 靛紫选中框 | 紫色渐变 CTA |
| Hero 视觉 | 点阵网格 + 编辑器截图 | 发光紫色烟雾 WebGL |
| 字体 | 衬线大标题 | 无衬线粗标题 |

本次**不实现**紫色烟雾与 WebGL 背景（旧版语言），避免与新版混搭。

---

## 2. 从 Web 到 Qt：哪些能搬，哪些不能

本项目是 PySide6 桌面应用，没有 CSS/Tailwind，也没有"页面"概念。参考里的
响应式断点、`prefers-reduced-motion`、语义标签、alt 文本对应到桌面端分别是
"窗口最小尺寸"、"系统动画开关"、"控件可访问名称"、"tooltip"。

| 参考做法 | 本项目落法 |
|---|---|
| CSS 变量 / Tailwind theme | `app/ui/theme.py` 的模块级 token + `build_qss()` |
| 组件库（Button/Card/Badge…） | QSS 选择器 + `objectName`（`#primaryButton`、`#card`、`#trackRow`） |
| 字体 `@font-face` | `QFontDatabase.addApplicationFont()` 注册 `app/ui/assets/fonts/*.ttf` |
| CSS transition/keyframes | `QPropertyAnimation` + `QGraphicsOpacityEffect`；装饰动画用 `QTimer` |
| WebGL 背景 | `QPainter` 直接绘制（点阵贴图 + 正弦线） |
| `prefers-reduced-motion` | `app/ui/motion.py` 读 Windows `SPI_GETCLIENTAREAANIMATION` |
| 响应式 360/768/1440 | 主窗口最小 1180×720；控件随 Splitter 伸缩，不设断点 |

---

## 3. 设计 token v2（`app/ui/theme.py`）

```
底色      BG_WINDOW #0E0E0E   BG_PANEL #121212   BG_ELEVATED #171717   BG_INPUT #141414
线        LINE #262626        LINE_SOFT #1C1C1C  LINE_STRONG #343434
文字      TEXT #E6E6E6        TEXT_MUTED #8C8C8C TEXT_FAINT #5C5C5C    TEXT_ON_LIGHT #0A0A0A
主色      ACCENT #6E6BFF      ACCENT_SOFT rgba(110,107,255,.16)        ACCENT_LINE rgba(...,.55)
主按钮    WHITE #FCFEFF（底） / TEXT_ON_LIGHT（字）
语义      MUTE #E5484D  SOLO #E0B24A  OK #4CAF50  WARN #D9A536  FAIL #E5484D  PLAYHEAD #FF6B6B
圆角      RADIUS 3px（按钮/输入）  RADIUS_CHIP 4px（M/S、A/B）  RADIUS_CARD 10px
字号      DISPLAY 30 / TITLE 17 / BODY 13 / SMALL 12 / CAPTION 11 / TINY 10（px）
行高      轨道 30px  工具栏 ~40px  传输条 60px
字体      FONT_UI Inter→雅黑→Segoe UI；FONT_DISPLAY Noto Serif SC；FONT_MONO Consolas
```

新增/变更的 token：`BG_ELEVATED`、`BG_INPUT`、`LINE_SOFT`、`LINE_STRONG`、
`TEXT_ON_LIGHT`、`ACCENT_LINE`、`RADIUS_CHIP`、`ROW_HEIGHT`、六个 `SIZE_*`、
`FONT_DISPLAY`、`ASSET_DIR`。删除：`BG_DIALOG_TOP/BOTTOM`（不再用渐变）、
`SURFACE*`（改用具名底色）、`ACCENT_HI/ACCENT_DEEP`（不再用渐变按钮）。

字体：`Inter-VF.ttf`（0.84 MB）+ `NotoSerifSC-VF.ttf`（23.96 MB），均为可变字体，
Qt 6.12 能正确取到 400/600 命名实例；许可全文随包放在 `app/ui/assets/fonts/`。

---

## 4. 动效实现

| 动效 | 实现 | 参数 |
|---|---|---|
| 启动窗 | `SplashScreen`（`app/ui/splash.py`），无边框 + 半透明底 + QPainter | 停留 `MOTION_SPLASH_HOLD` 1500 ms，淡出 `MOTION_SPLASH_FADE` 220 ms，60 fps；点击/任意键跳过 |
| 启动窗内容 | 点阵网格、衬线标题、三条漂移正弦线、底部 1px 进度线 | 波线振幅 15/8/5 px，相位 0.055/帧 |
| 主窗口入场 | `MainWindow.play_entrance()`：整窗 opacity 0→1，随后 4 个区块错峰 | 整窗 `MOTION_BASE` 260 ms OutCubic；区块 260 ms，间隔 `MOTION_STAGGER` 55 ms，起始 `MOTION_DELAY` 90 ms |
| 空态漂移 | `WaveBackdrop`，30 fps QTimer | 相位 0.012/帧；线宽 1px；白 22α / 靛蓝 34α |
| 悬停 | QSS `:hover`（无过渡，Qt 不支持 CSS transition） | 即时切换 |
| 关闭动画 | `motion.animations_enabled()` 为假时：不显示启动窗、不做入场、空态只画一帧 | — |

补充两处"非动效"细节：

- **主操作按钮**：工具栏的「分离」用白底黑字（`#primaryAction`），和空状态的「导入音频…」
  同一套 CTA 语言；没有项目时它自动退回透明+灰字，不会和「导入」抢焦点。
- **原生标题栏**：Windows 上用 `DwmSetWindowAttribute(20/19)` 把标题栏切成深色，
  通过全局事件过滤器套到主窗口与所有对话框；失败时保持系统默认，不报错。

入场动画结束后立即 `setGraphicsEffect(None)`，避免离屏合成拖慢波形绘制。

---

## 5. 文件改动

| 文件 | 动作 |
|---|---|
| `app/ui/theme.py` | 重写：新 token、Fusion + 深色 Palette、全局 QSS、字体注册、Qt 中文翻译 |
| `app/ui/splash.py` | 新增：无边框启动窗 |
| `app/ui/empty_state.py` | 新增：点阵 + 漂移波线背景、空态覆盖层 |
| `app/ui/motion.py` | 新增：系统动效偏好 |
| `app/ui/visual_view.py`、`assets/three.min.js`、`assets/visual.html` | **删除**（不再依赖 WebEngine） |
| `app/ui/assets/fonts/*`、`check.svg`、`chevron-down.svg` | 新增 |
| `app/ui/main_window.py` | 画布改平底点阵、卡片/传输条新样式、入场动画、焦点处理 |
| `app/ui/track_panel.py` | 行高 30、3px 色条、衬线空态标题、点阵底 |
| `app/ui/waveform.py` | 空态换 `EmptyOverlay`、配色与播放头/循环区颜色 |
| `app/ui/about_dialog.py` | 衬线标题、字体许可条目 |
| `app/ui/icons.py` | 新增 `disabled` 参数（白底按钮上的深色图标） |
| `app/ui/usage_dialog.py` / `recent_dialog.py` | 操作列宽、路径中间省略、hint 取 token |
| `app/main.py` | 启动窗 → 事件循环里构建主窗口；移除 WebEngine 预导入 |
| `app/__init__.py` | 版本 0.4.0 |

> 打包提醒：`app/ui/assets/`（字体、check.svg、chevron-down.svg）必须作为数据文件一起带上，
> 否则会退回系统字体、复选框对勾与下拉箭头消失。PyInstaller 用 `--add-data`，其它打包器同理。

---

## 6. 与参考的差异（没能消除）

1. **没有滚动叙事**：桌面工具是单屏工作区，参考的"逐屏展开 + 进入视口触发"没有对应物，只保留了启动与空态两处叙事性动效。
2. **标题尺度**：参考 H1 是 63px，桌面端 30px 已足够（空态/关于/启动窗），再大会挤压控件。
3. **品牌元素**：未使用参考的 logo、文案、产品名；启动窗文字为本项目自己的名称与说明。
4. **卡片视觉**：参考卡片里是 WebGL 场景截图，本项目卡片里是真实波形与控件，不做装饰性假图。
5. **字体渲染**：参考用 Faculty Glyphic（拉丁衬线），本项目中文衬线用 Noto Serif SC；西文界面用 Inter，字重与字距已对齐参考。
6. **触控目标**：按桌面鼠标操作优化（工具栏 30px、M/S 芯片 22px），没有按移动端 44px 标准放大——这是桌面工具，放大反而降低信息密度。
7. **动效节奏**：Qt 没有 CSS 过渡，悬停是即时切换；参考里 0.15–0.25s 的颜色过渡在桌面端不可得（除非给每个控件套动画，代价不值得）。

---

## 7. 验证

```
.\runtime\python\python.exe -m pytest -q                     # 199 passed
$env:QT_QPA_PLATFORM='offscreen'
.\runtime\python\python.exe -u scripts\e2e_smoke.py          # PASS
.\runtime\python\python.exe -u scripts\qa_check.py --skip-perf
```

- 离屏截图：空状态、真实项目（6 轨）、启动窗、6 个对话框、菜单（`.scratch/*.png`）；
- 波形管线未改：位图重建仍只在换轨/缩放/resize 时发生（40 ms 防抖），播放头移动只动 `InfiniteLine`；
- 信号契约未改：`docs/07-frontend-api.md` 的接口一条未增删。
