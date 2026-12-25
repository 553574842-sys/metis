# Apple HIG 视觉与组件升级 · 准备待办

状态：已完成（2026-12-23 实施；P0–P7 全部落地）  
范围：作品资料库（WorksPage）为首个完整落地页面，设计令牌与组件样式已复用到整个工作台及收件箱。

实施结果：
- 新增 `frontend/src/apple.css` 并在 `main.tsx` 末尾引入，统一字体栈、语义色、连续圆角（`corner-shape: squircle` 渐进增强）、L0–L5 层级、按钮/开关/搜索/列表/弹窗样式。
- 作品资料库：标题 28/34（移动端 34/41）、玻璃胶囊操作按钮、inset grouped 收藏卡片、标准开关、搜索清除按钮、整行可点击 + 尾部 chevron、L4 状态与进度；同步按钮降为行内 accent 样式，每页仅保留一个着色主操作。
- 全站：侧边栏、总览、账号、知识、报告、系统、学习、收件箱、登录页统一应用令牌；增加深色、增强对比、减少透明度、减少动态与 coarse pointer 44px 点击区。
- 已拍板：1) 连续圆角渐进增强；2) Windows 优先 MiSans；3) 整行点击 + 箭头，移除独立“详情”；4) 不加“收藏同步”可见标题；5) 桌面标题 28px、窄屏 34px。
- 验证：`npx vitest run` 11 个文件 49 项通过；`npm run build` 通过；预览检查作品资料库（浅色/深色/移动端）及账号、知识、学习、报告、收件箱。

## 0. 现有约束（来自 DESIGN.md，升级时不推翻）

- Windows / Web 工作台：保留自绘窗口控件与既有 Windows 操作位置。
- 保留原青色作为唯一强调色（相当于系统 accent color）；不改成系统蓝。
- 页面标题继续承担工具栏职责，不新增独立顶栏；说明文字默认折叠。
- 既有导航分组、入口名称、权限、URL 状态（work / 筛选 / 分页 / 标签）和接口保持不变。
- 浏览不触发采集或模型调用；不修改既有采集、解析、脑图任务。
- 正文不低于 15px，列表正文 14px；重要辅助文字不能依赖 11px 极小字号。
- 状态始终包含文字，不能只靠颜色；尊重 prefers-reduced-motion。
- 原有 Apple HIG 参考方向延续，本次是细化到圆角曲率、字体样式与组件状态。

## 1. 调研结论摘要

来源：Apple HIG（Buttons / Typography / Color / Materials / Layout / Motion / App Icons / Accessibility / Toggles / Lists and Tables / Search Fields）、WWDC25 219「Meet Liquid Glass」、WWDC25 356「Get to know the new design system」、SwiftUI `RoundedCornerStyle.continuous` / `ConcentricRectangle` / `Adopting Liquid Glass`。

- 圆角：Apple `.continuous` 为连续曲率圆角（G2 方向），普通 CSS `border-radius` 为直线 + 圆弧的 G1 拼接，切点曲率从 0 跳到 1/R。
- 平滑近似（第三方 Figma squircle）：`p = (1 + s) × R`，`arcMeasure = 90° × (1 − s)`；s = 0 为普通圆角，s = 0.6 时名义 24px 圆角占用直边 38.4px、保留圆弧 36°。
- 同心嵌套：`r_inner = r_outer − padding`；胶囊半径 = 高度 / 2；例如外 24 / 间距 8 → 内 16。
- 三种形状：固定形状、胶囊、同心形状；避免 pinched（夹紧）和 flared（外翻）。
- 字体：SF Pro / SF Pro Rounded / SF Mono / New York；中文 Apple 平台用 PingFang SC。iOS 默认档：Large Title 34/41 Bold、Title 1 28/34、Title 2 22/28、Title 3 20/25 Semibold、Headline 17/22 Semibold、Body 17/22、Callout 16/21、Subhead 15/20、Footnote 13/18、Caption 1 12/16、Caption 2 11/13。避免 Light / Thin / Ultralight 字重；不要混用多套字体。
- 色彩：语义动态色（label / secondaryLabel / tertiaryLabel / separator / grouped background / system fill），颜色只用于主操作、选中、链接和状态；对比度 ≥ 4.5:1（≤17pt）或 3:1（18pt / 加粗）；需同时提供浅色、深色、增强对比度变体。
- Liquid Glass：只属于悬浮在内容之上的功能层（工具栏、Tab Bar、侧边栏、悬浮控件）；内容层使用标准材质；禁止玻璃叠玻璃。Regular 变体可自适应，Clear 变体只用于媒体丰富背景且需要时加 35% 暗色压暗层。具备折射（lensing）、高光、自适应阴影、tint、触摸发光、增厚形变、滚动边缘模糊（soft / hard）。
- 按钮：每页最多 1–2 个 prominent 按钮；用样式而非尺寸区分首选操作；必须有 press state；横向按钮行用胶囊，竖排按钮栈用圆角矩形；触摸点击区至少 44×44pt（visionOS 60×60，macOS 默认 28×28、最小 20×20）；控件有边框周围约 12pt、无边框约 24pt 间距；加载时按钮内显示活动指示器并改文案。
- 开关：开关样式只放在列表行内，由行上下文说明含义；开/关不能只靠颜色区分。
- 搜索：搜索框含搜索图标、清除按钮、占位文字；可用 scope bar / token 过滤；聚焦有明确反馈。
- 列表：分组列表使用 inset grouped 容器；行高、内边距、section 圆角增大；多列表格使用描述性标题；内容层不使用玻璃。
- 布局：先由分组、对齐、留白建立层级；渐进式披露；控件与内容分离；尊重安全区与 Dynamic Type。
- 动效：有目的、短、可取消；高频交互不加多余动画；按压反馈必须存在；Reduce Motion 下弱化效果并去掉弹性；避免悬停上浮。
- 无障碍：不能只靠颜色；支持深色、增强对比、减少透明度、减少动态；焦点可见。

## 2. 与 Metis 信息层级的结合方式

### 2.1 先分“面”，再分层级

Apple 的层级不是单纯的字号大小，而是两个正交维度：

1. **层（Plane）**：功能层（可操作、浮动、玻璃）vs 内容层（被阅读的数据、标准表面）。
2. **级（Level）**：在同一内容层内，通过布局分组 → 字号 → 字重 → 颜色对比 → 形状/材质逐级加强。

Metis 作品资料库采用：

- 功能层（L0）：返回上一步、右侧页面操作（手动导入素材 / 采集作品链接）、搜索框与筛选/排序控件、同步按钮、自动拆解开关、详情/进入箭头。
- 内容层（L1–L5）：页面标题、收藏同步分组、作品分组列表、行标题、元信息/状态/进度、辅助提示。
- 页面标题本身按 DESIGN.md 保留在原位置并承担工具栏职责；标题文字留在内容层（保证对比度），只有右侧操作按钮和返回入口使用功能层外观。

### 2.2 层级定义与 Apple 样式映射

| 层级 | 信息类别 | 当前页面文字 | Apple 文字样式 / 组件类比 | 字体（Apple / Windows 回退） | 字号 / 行高 / 字重 | 语义颜色 | 形状 / 表面 |
|---|---|---|---|---|---|---|---|
| L0 功能层 | 导航、操作 | 返回上一步；手动导入素材；采集作品链接；搜索作品…；全部状态；筛选条件；同步最新收藏；同步我的收藏；收藏专辑；同步该专辑；自动拆解开关；详情 | Toolbar / Navigation / Button / Search field / Pop-up button / Switch / Disclosure | UI 字体：SF Pro Text / PingFang SC；Windows 回退 MiSans / HarmonyOS Sans SC / Microsoft YaHei UI | 按钮 17/22 Semibold（Web 桌面可 15/20 Semibold）；搜索 17/22；行内辅助按钮 15/20；状态文字 13/18 | label / secondaryLabel / accent；主按钮白字；禁用降透明度 | 主操作一个 glassProminent tinted 胶囊；次操作 regular glass 胶囊；行内操作 regular glass 或强调色文字；图标按钮圆形；开关标准 switch；搜索框灰色填充胶囊 |
| L1 页面标题 | 页面锚点 | 作品资料库 + 信息图标 | Large Title | SF Pro Display / PingFang SC；Windows 回退 MiSans / Microsoft YaHei UI | 34/41 Bold（桌面密排可 28/34 Bold） | label | 无容器，左对齐，上方留白；信息图标为 44pt 点击区的 tertiary 图标按钮 |
| L2 分组 / 分区 | 收藏同步区、作品列表标题 | 抖音收藏 / 小红书收藏；作品 3753 | Inset grouped section / header | SF Pro Text / PingFang SC | 对象名 Headline 17/22 Semibold；分组头 Subhead 15/20 Semibold 或 Footnote 13/18 Semibold | label（对象名）/ secondaryLabel（分组头与数量） | 外层卡片连续圆角 28 + 内边距 16；数量放分组头 trailing 次要位置，等宽数字，不做重色胶囊 |
| L3 行主体 | 作品标题、同步对象名 | 作品标题；抖音收藏 / 小红书收藏 | List row title / Headline | SF Pro Text / PingFang SC | 作品标题 Headline 17/22 Semibold 可降为 Body 17/22（列表密排可 Subhead 15/20 Semibold）；对象名 Headline 17/22 Semibold | label | 行高 64–72；左侧图标/缩略图 36–40 与行内圆角同心；无独立边框；整行可点击 |
| L4 行内次要信息 | 元信息、日期、状态、统计与进度 | 示例创作者 · 抖音；2026/12/12；失败待重试 / 已拆解 / 拆解中；已授权 / 未登录；作品数 / 本次新增 / 已拆解 x/y / 待拆解；分页范围 | Footnote / Caption / Badge / Progress | SF Pro Text / PingFang SC；数字用 SF Mono / 等宽数字 | 元信息与日期 Footnote 13/18 Regular；状态徽标 Caption 1 12/16 Semibold；进度 Footnote 13/18 | secondaryLabel；状态用语义绿/橙/红并配文字/圆点/图标；已完成绿、进行中次级、失败橙/红 | 徽标为小胶囊或轻 tint 背景，不重色；进度为行内文字，不加卡片；日期 tabular-nums 不换行 |
| L5 辅助与披露 | 登录说明、筛选说明、空状态提示、分析边界 | 如何登录；筛选条件展开内容；空状态提示 | Footnote / Caption / Disclosure | SF Pro Text / PingFang SC | Footnote 13/18 Regular 或 Caption 1 12/16；展开内容正文 14–15px | tertiaryLabel / secondaryLabel | 默认折叠；details summary 用 accent 或 secondary；展开区与行内文字左对齐，不再套卡片 |

### 2.3 层级由哪些手段建立（按优先级）

1. **分组与表面**：先用品面而不是边框堆叠。页面：`systemGroupedBackground`；收藏同步和作品列表各一张 `secondarySystemGroupedBackground` 连续圆角卡片（28，内边距 16）；卡片内部只用内缩分隔线和留白，不再嵌套第二层卡片。
2. **布局与对齐**：页面左右边距 16–20，区块间距 24；行内采用“左侧媒体/图标 → 中间标题 + 元信息 → 右侧状态/箭头”三段；文字左对齐，头像/图标与标题首行对齐。
3. **字号步进**：全页只用 L1–L5 五档样式，不再出现 11 / 11.5 / 12.5 / 13.5 / 550 / 650 等碎片尺寸与字重；中文不额外加 tracking，数字用 tabular-nums。
4. **字重**：Regular 400 为主，Semibold 600 用于标题和强调，Bold 700 只用于 Large Title；不使用 Light / Thin。
5. **颜色对比**：label（主）→ secondaryLabel（次）→ tertiaryLabel（辅助）三级就够；accent 只用于主按钮、链接、选中、焦点、开启开关；状态色只出现在状态徽标与错误提示，并且不得比行标题更大/更粗。
6. **形状与材质**：只有功能层使用 Liquid Glass；内容层卡片全部为不透明标准表面；胶囊仅用于按钮、搜索框、状态徽标与开关，不用于内容卡片。
7. **交互状态**：以按压（scale 0.97–0.98 + 亮度/填充变化）代替上浮位移；行悬停只做背景轻变化；选中行用 accent 浅底（不用左侧竖条）；“详情”并入整行点击 + 尾部 chevron，避免行内双重可点击目标。

### 2.4 关键取舍（防止层级被 Apple 视觉语言冲散）

- **一个页面只有一个着色主操作**：采集作品链接（glassProminent tinted）。手动导入素材为 regular glass。同步按钮虽然放在行内，但使用较低强调（regular glass + accent 文字或轻 tint），不能做出 4 个实心主按钮。
- **数量与进度降为 L4**：作品 3753 不再用重色胶囊；改成“作品”分组头右侧的 secondaryLabel 等宽数字。同步进度（本次新增 / 已拆解 x/y / 待拆解）统一 Footnote secondaryLabel，保留数字 tabular。
- **状态是 L4，不是标题**：徽标字号 12/16 Semibold，放在行尾 accessory 区域；颜色只做辅助，必须同时有文字（必要时加圆点/图标）。
- **玻璃只出现在 L0**：不把同步卡片或作品列表做成毛玻璃；如果顶部标题行使用玻璃底，仅限操作容器，标题文字保持高对比。
- **元信息不缩小到看不清**：元信息使用 Footnote 13/18 secondaryLabel；即使要弱化，也不用 11px 代替颜色和字重层级；DESIGN.md 明确重要辅助文字不依赖极小字号。
- **辅助信息渐进披露**：如何登录、筛选条件、分析边界默认折叠；展开后仍是 L5 样式，不改变主层级。
- **桌面密度与触屏兼容**：桌面用 28/34 Bold 标题、15/20 列表标题；触屏/窄屏回到 34/41 与 17/22，行高自动增高；点击区始终 ≥ 44px（桌面可视觉 32–36px + 透明 padding 补足）。
- **深色与无障碍不改变层级**：只切换语义色 token；对比度 ≥ 4.5:1；支持 prefers-reduced-motion / prefers-reduced-transparency / prefers-contrast；状态不只靠颜色。

### 2.5 页面结构顺序（信息层级 → 布局）

1. **L0 返回入口**：返回上一步（轻量图标 + 文字，44pt 点击区）。
2. **L1 标题行**：作品资料库（左）+ 信息图标；右侧操作组（手动导入素材 = 次，采集作品链接 = 主）；标题与操作同基线对齐。
3. **L0/L2 收藏同步分组卡片**：抖音收藏行、小红书收藏行、自动拆解开关行（或在“小红书收藏”行内作为 trailing 控件）；每行内：对象名 L3 → 状态 L4 → 操作按钮 L0 → 进度 L4；登录说明折叠为 L5。
4. **L0 搜索与筛选区**：搜索框（整行或自适应宽度）+ 状态筛选 pop-up + 筛选条件（菜单/展开层）；与卡片间距 16。
5. **L2/L3 作品分组卡片**：分组头“作品 + 数量”；表头/列头使用 Footnote secondary；每行：图标 → 作品标题 L3 + 元信息 L4 → 日期 L4 → 处理状态徽标 L4 → 尾部 chevron；整行可点击；选中态 accent 浅底；分隔线从文字起始位置内缩。
6. **L4 分页**：左侧“1–30 / 3753”Footnote；右侧上一页 / 下一页胶囊按钮。

## 3. 准备待办清单

### P0 设计令牌与基础样式（前置）

- [x] 定义字体栈 token：`--font-ui` / `--font-display` / `--font-mono`；确认 Windows 回退（MiSans / HarmonyOS Sans SC / Microsoft YaHei UI）与 Apple 平台 SF / PingFang 的优先级。
- [x] 定义文字样式 token（L1–L5 + L0 控件）：字号、行高、字重、颜色角色，全站替换碎片值。
- [x] 定义语义颜色 token：label / secondaryLabel / tertiaryLabel / placeholder / separator / groupedBackground / secondaryGroupedBackground / systemFill / accent / success / warning / error；含深色与增强对比变体。
- [x] 定义圆角 token：`--r-card: 28`、`--r-panel: 24`、`--r-control: 12`、`--r-capsule: 999`，并实现 `r_inner = r_outer − padding` 的同心规则（CSS 变量或组件参数）。
- [x] 评估连续圆角实现：优先 CSS `corner-shape` 渐进增强 + SVG/clip-path 回退；仅对大容器启用，记录性能与阴影裁切方案。
- [x] 定义间距 token：4 / 8 / 12 / 16 / 20 / 24 / 32；行高 64–72；卡片内边距 16。
- [x] 定义交互 token：按压缩放、过渡时长、ease、焦点环样式；接入 reduced-motion / reduced-transparency / contrast 媒体查询。

### P1 页面头部与 L0 操作

- [x] 标题按 L1（Large Title 桌面 28–34）重排；信息图标改为 44pt 点击区图标按钮。
- [x] 右侧操作改为主次胶囊按钮：采集作品链接（唯一 tinted prominent）、手动导入素材（regular glass）；同高、间距 8–12。
- [x] 返回上一步改为轻量胶囊/图标按钮，保持既有返回行为与 URL 逻辑。
- [x] 按钮补齐 hover / active / focus-visible / disabled / loading 状态；移除悬停上浮。

### P2 收藏同步卡片（内容层分组）

- [x] 外卡片：连续圆角 28 + 内边距 16 + 标准表面（不用玻璃）。
- [x] 对象名升为 L3 Headline；状态改为 L4 secondaryLabel 胶囊（语义色 + 文字/圆点）。
- [x] 抖音收藏：学习方式下拉改为标准 pop-up 按钮/菜单；同步按钮降为行内 regular glass 胶囊；进度 L4 等宽数字。
- [x] 小红书收藏：收藏专辑、同步我的收藏改为行内胶囊；专辑列表用内缩分隔/胶囊行；登录说明保持 L5 折叠。
- [x] 自动拆解：文字胶囊按钮改为标准开关形态，放进行内或独立设置行；保留 `aria-label` 开关语义；开/关不只靠颜色。
- [x] 同步中按钮内显示活动指示器并保留“同步中…”文案；错误提示用 ErrorBox 语义色 + 图标 + 文本。

### P3 搜索与筛选（L0 控件）

- [x] 搜索框改为灰色填充胶囊样式，含图标、占位文字；有内容时提供清除按钮；保留现有 300ms 防抖与 URL 同步。
- [x] 状态筛选改为带 chevron 的 pop-up 按钮或菜单。
- [x] 筛选条件（平台 / 账号 / 起始 / 截至）改为菜单或展开层，保持现有 query 参数、日期控件和 URL 同步。
- [x] 筛选控件与卡片间距 16；触摸点击区 ≥ 44px。

### P4 作品列表与分页（内容层）

- [x] 容器改为 inset grouped 卡片：外圆角 28；分组头“作品 + 数量”按 L2；数量使用等宽数字、secondaryLabel。
- [x] 行高 64–72；行三段布局；标题 L3、元信息与日期 L4；状态徽标 L4 小胶囊；分隔线内缩到文字起始线。
- [x] 整行可点击进入详情；尾部 chevron 作为 accessory；评估移除独立“详情”文字按钮（同步更新测试）。
- [x] 选中行使用 accent 浅底（去掉左侧竖条）；行 hover 仅背景轻变化；不改变 URL 选中逻辑。
- [x] 移动端改纵向阅读行：标题 → 元信息 → 状态/箭头；日期可隐藏或并入元信息。
- [x] 分页改为 L4 文字 + 胶囊按钮；按钮 loading/disabled 明确；保留 30 条/页与 URL 分页。

### P5 深层页面与复用

- [x] 作品详情 / 弹窗 / 抽屉改为连续圆角 28+；Sheet 式进入退出；检查内部圆角与内边距同心。
- [x] 将 tokens、按钮、开关、搜索框、状态徽标、分组卡片抽成可复用样式/组件，用于账号页、知识页、学习页。
- [x] 确认不触碰既有采集、解析、AI 问答、脑图任务与接口。

### P6 无障碍与外观

- [x] 深色模式 token 与系统偏好检测；对比度检查（正文 ≥ 4.5:1，大字/加粗 ≥ 3:1）。
- [x] 键盘焦点环、Tab 顺序、Esc 关闭弹窗、按钮与开关的 aria 属性复查。
- [x] 实现 prefers-reduced-motion / prefers-reduced-transparency / prefers-contrast 降级。
- [x] 状态不单靠颜色；图标与应用名称/aria-label 一致。

### P7 验证与交付

- [x] 更新 XhsFavoritesPanel / DouyinFavoritesPanel / WorksPage 相关 vitest 断言（按钮名、开关、详情入口等）。
- [x] 运行 `npx vitest run`、`npm run build`，前端全量通过。
- [x] 预览截图：桌面 / 手机 / 深色 / 减少动态；检查表头与数据列对应、文字不截断、圆角同心。
- [x] 更新 DESIGN.md 末尾“当前实现”记录与 README 界面说明。

## 4. 已拍板的小决策（2026-12-23 按推荐方案锁定）

### 决策 1：大卡片怎么做出“苹果连续圆角”

- **是什么**：普通 CSS `border-radius` 是圆弧，转角处曲率会突变；苹果那种更顺滑的圆角需要特殊曲线。
- **方案 A：渐进增强**：新浏览器用 CSS `corner-shape: squircle`，不支持的浏览器自动退回普通 `border-radius`。代码简单、字体仍可选中，但老浏览器看到的是普通圆角。
- **方案 B：SVG / clip-path 精确绘制**：所有浏览器都能得到平滑曲线，但要额外处理阴影被裁切、实现和性能成本更高。
- **建议**：先采用方案 A，只在 20px 以上的卡片/弹窗使用；如果预览发现 Chrome 里效果不稳定，再用方案 B 只包卡片外层。小按钮和徽标继续普通圆角即可（肉眼几乎看不出差别）。

### 决策 2：Windows 上中文/英文用什么回退字体

- **是什么**：苹果设备的 SF Pro + PingFang SC 在 Windows 上通常没有，需要指定替代字体。
- **MiSans**：小米字体，字形更现代、偏几何，数字和英文干净，接近苹果的克制感。
- **HarmonyOS Sans SC**：华为字体，中英文混排稳，字重齐全，屏幕阅读舒适。
- **建议**：优先 MiSans，缺失时回退 HarmonyOS Sans SC / Microsoft YaHei UI；Apple 设备仍优先 SF Pro + PingFang SC。这样苹果设备原生、Windows 也接近苹果观感。两者都可免费商用，但上线前仍需核对许可证文本。

### 决策 3：作品列表的“详情”还留不留

- **是什么**：现在每行末尾有一个“详情 ›”文字按钮；苹果列表习惯是整行都可以点，末尾只放一个箭头提示。
- **保留“详情”**：可发现性强，用户一眼知道能点；但一行里出现两个可点击目标（标题按钮 + 详情按钮），且和苹果列表样式不一致。
- **只留整行点击 + 箭头**：更简洁、更接近 iOS / macOS 列表，行内只有一个点击目标；需要同步修改测试，也有少数用户可能不知道整行可点（但悬停背景变化和箭头能提示）。
- **建议**：改成整行可点 + 尾部箭头，去掉“详情”文字；如果担心可发现性，可保留鼠标悬停时整行浅底变化和箭头变色。

### 决策 4：收藏同步卡片要不要加“收藏同步”小标题

- **是什么**：苹果分组列表通常会在卡片上方放一个小号分组标题（如“收藏同步”），下面才是“抖音收藏 / 小红书收藏”两行。
- **加标题**：层级更清楚，符合 iOS 分组列表语义；但页面上多一行文字，和之前“精简字”的方向略有冲突。
- **不加标题**：更紧凑，利用两行“抖音收藏 / 小红书收藏”本身就能理解这是收藏同步区。
- **建议**：不加可见标题，保留卡片上方的留白和圆角分组来区分；屏幕阅读器仍保留 `aria-label="收藏同步"`。如果以后同步项超过 2 个再加标题。

### 决策 5：桌面端页面标题用多大

- **是什么**：苹果 iOS 默认 Large Title 是 34px；桌面工作台信息密度更高。
- **34px**：更接近 iPhone / iPad 的大标题，气势足，但桌面一屏能看到的列表行会少一点。
- **28px**：更接近 macOS 窗口标题的紧凑感，工作台更耐看、不占高度；触屏/窄屏仍可回到 34px。
- **建议**：桌面端用 28/34 Bold，窄屏（≤670px）回到 34/41 Bold；保持左对齐、不额外加字距。

## 5. 信息层级结合八条硬规则（2026-12-23 追加）

1. **面与级分离**：功能层 = 返回、按钮、搜索、筛选、开关、进入箭头；内容层 = 标题、同步分组、作品列表、元信息、状态。Liquid Glass 只在功能层，内容层用不透明标准卡片。
2. **每页只有一个着色主操作**：采集作品链接为唯一 tinted prominent；手动导入素材为 regular glass；同步/专辑等行内操作再降一档；强调色只用于主操作、链接、选中、焦点与开启开关。
3. **数字与进度降为 L4**：“作品”数量放在 L2 分组头右侧，用 secondaryLabel 等宽数字；同步进度统一 Footnote secondaryLabel，不再做重色胶囊。
4. **状态属于 L4**：状态徽标 12/16 Semibold、小胶囊或轻 tint，放行尾 accessory；必须有文字（可加圆点/图标），颜色只是辅助，不能比 L3 标题更大更粗。
5. **交互层级与视觉层级一一对应**：整行作品可点击 + 尾部 chevron，移除行内同权重“详情”按钮；选中用 accent 浅底、不用左侧竖条；悬停只做背景轻变化，按下 0.97–0.98 缩放，不上浮；自动拆解用标准开关并放在行内。
6. **字体收成五档**：L1 34/41 Bold（桌面可 28/34）、L2 分组头 15/20 Semibold / 对象名 17/22 Semibold、L3 17/22 Semibold（密排 15/20）、L4 元信息 13/18 Regular + 状态 12/16 Semibold、L5 13/18 或 12/16；去掉 550/650 中间字重与 11px 滥用；中文不加字距，数字用等宽。
7. **页面结构顺序**：返回入口 → L1 标题 + 信息图标与右侧 L0 操作组 → 收藏同步分组卡片 → L0 搜索与筛选 → 作品分组卡片（L2 分组头 → 列头 → L3 行标题 + L4 元信息/日期/状态 + L0 chevron）→ L4 分页 + L0 胶囊按钮。
8. **深色与无障碍不改层级**：只替换语义色 token；正文对比度 ≥ 4.5:1、大字/加粗 ≥ 3:1；状态不只靠颜色；支持减少动态、减少透明度、增强对比；移动端行高自动增高，日期可隐藏或并入元信息。
## 6. 2026-12-23 第二轮：深浅切换、等高校验与配色调研

### 6.1 配色调研结论（参考 Apple HIG Color / Dark Mode / Accessibility）

- **深色不是纯反色，而是 base / elevated 两层**：base 更暗（工作台用纯黑 `#000000`），分组卡片抬一层（`#1C1C1E`），浮起/选中层再抬一层（`#2C2C2E`），侧边栏略高于 base 但低于卡片（`#141416`），用亮度差而不是重阴影区分层级。
- **语义色成对定义**：文字 `label / secondaryLabel / tertiaryLabel`、分隔线 `separator`、填充 `fill`、强调 `primary` 与主按钮填充 `primary-fill`、主按钮前景 `primary-on`；深色下不沿用浅色的深青底 + 白字（对比不足、发灰），改为亮青 `#5AC8E0` 底 + 深墨 `#05262C` 字（对比 8.16:1），浅色保持 `#0B6E80` + 白字（5.91:1）。
- **状态色采用 iOS 动态色系**：success `#1E7A3C` / 深色 `#32D74B`，warning `#A24F00` / 深色 `#FFB340`，danger `#D70015` / 深色 `#FF6961`；底色用同色低透明度 tint，避免深色下徽标发棕发脏。
- **禁用态不再整颗降透明度**：改用中性 `fill` 背景 + `tertiaryLabel` 文字，避免深色下发灰发脏、层级混乱。
- **对比度**：正文/小字目标 ≥ 4.5:1，大字或加粗 ≥ 3:1；深色强调文本 `#5AC8E0` 在 `#1C1C1E` 上 8.73:1，浅色强调文本 `#0B6E80` 在 `#FFFFFF` 上 5.91:1。

### 6.2 新增浅色 / 深色切换

- 新增 `frontend/src/theme.tsx`：读取 `localStorage['metis-theme']`；无手动选择时跟随系统 `prefers-color-scheme`，并监听系统切换；手动点击后写入 `data-theme="light|dark"` 并持久化。`main.tsx` 首次渲染前同步应用，避免深色用户首屏闪白。
- 入口：侧边栏品牌区右侧（桌面与移动端均可见）与学习收件箱页头右侧，使用 Apple 分段胶囊控件（太阳/月亮，`role="group" aria-label="外观模式"`，选中态 `aria-pressed`，粗指针环境点击区 ≥ 40px）。
- 所有深色令牌、Logo 反色、增强对比度规则改为基于 `:root[data-theme="dark"]`，不再只依赖系统媒体查询。

### 6.3 左右双栏高度对齐排查

- 作品资料库分裂视图：左右两栏共用 `--split-height: clamp(520px, calc(100dvh - 150px), 920px)`；左栏 flex 列（列表内部滚动 + 分页固定底部），右栏等高内部滚动，并取消 sticky 造成的错位；实测两栏 top/bottom 像素一致（滚动容器 618px 等高）。
- 每日报告：`.report-layout` 左右共用 `--report-height: clamp(520px, calc(100dvh - 190px), 860px)`，内部各自滚动；实测日期列表与报告正文 top/bottom 一致。
- 账号管理、AI 知识中心：沿用同一网格行 stretch，实测左右两栏 top/bottom 一致。
- 窄屏（≤670px）全部恢复上下堆叠与自然高度，不强制等高。

## 7. 2026-12-23 第三轮：学习收件箱纳入工作台壳层

- 问题：`/inbox` 之前绕过 `WorkspaceApp`，在桌面端表现为独立窄栏页面，没有侧边栏，页面标题/页头也与其它页面不一致。
- 修复：本机（`localhost` / `127.0.0.1` / `::1`）访问 `/inbox` 时纳入工作台壳层（共用侧边栏、主题切换、返回入口、页面宽度与 `page-title` 标题样式），收件箱内容最大宽度 920px；手机经 Tailscale 访问时仍保留独立配对页和页头，不影响手机端流程。
- 新增 `InboxPage` 的 `embedded` 属性：嵌入时隐藏独立页头/页脚，标题区改为与其他页面一致的标题 + 说明图标 + 连接状态胶囊。
- 验证：49 项前端测试通过，构建通过；桌面与 375px 窄屏预览正常。

## 8. 2026-12-24 多巴胺视觉改版

- 参考用户生成的多巴胺 UI 参考图：暖奶油白画布、纯白大圆角卡片、珊瑚橙渐变主按钮、彩色圆角图标块、柔和桃色投影与粉彩状态胶囊。
- 新增 `frontend/src/dopamine.css` 并在 `main.tsx` 最后引入，覆盖 apple.css 的语义令牌与组件皮肤；保留既有布局、可达性、聚焦环、等高校验与响应式逻辑。
- 浅色：暖白底 `#FFF8F1` + 桃色放射渐变，卡片 32px 圆角，主色珊瑚橙 `#C2410C`，主按钮/行内主操作渐变 `#D1451A → #D6336C`（白字对比 ≥ 4.5:1），状态色粉彩绿/琥珀/天蓝，侧边栏白底 + 8 个路由各自的彩色圆角图标块 + 珊瑚渐变活动胶囊。
- 深色：改为暖葡萄/可可深色（`#181113` 底、`#231A1D` 卡片、`#1E1518` 侧栏），强调色暖橙 `#FF9D72`，不再使用冷黑/深海军蓝。
- 收藏同步卡片加入抖音/小红书彩色平台图标；作品列表图标按行循环六种糖果渐变；输入框、筛选器、徽标、标签页、报告封面与概览提示卡统一新皮肤。
- 修复移动端侧边栏被宽度覆盖的问题，窄屏恢复全宽顶部栏与下拉导航；侧边栏隐藏原生滚动条。
- 验证：49 项测试、生产构建通过；1280px 桌面、375px 移动端、浅色/深色与作品分裂视图（双栏等高）预览正常，控制台无错误。

## 9. 2026-12-24 学习收件箱分区与标签化改版

- 针对参考图重排收件箱：提交页改为双栏分区（SUBMIT 主卡片 + PIPELINE 流程卡 + IPHONE 提示卡），填满页面宽度，不再留下右侧大块空白。
- 统一标签体系：卡片标题使用 `SUBMIT / PIPELINE / MY LEARNING / KNOWLEDGE / IPHONE` 等大写小标签；主标题、标签、状态分层；状态与分类使用粉彩胶囊（peach/mint/lavender/sky/amber/subtle）。
- 大幅精简文案：移除提交页长说明段落与冗余副标题，改为 3 个短标签；配对页、学习页说明压缩为一行或标签。
- 学习记录列表对齐参考图：彩色圆角缩略图 + 加粗标题 + 降级的创作者/时间小标签 + 右侧粉彩状态胶囊与箭头；标签页改为胶囊按钮。
- 验证：49 项测试、生产构建通过；1280px 桌面与 375px 移动端提交页、学习列表预览正常。

## 10. 2026-12-24 标签降级与黑白主题

- 标题中的 `#话题` 拆分为独立标签：新增 `frontend/src/titleTags.tsx`，从标题提取 hashtag，正文标题保留纯文案，标签缩小为 11px 灰色胶囊，放在标题与作者之间；已应用到作品资料库列表/分裂视图/详情、学习收件箱列表/详情、总览最近作品。
- 新增 `frontend/src/mono.css`（最后引入）覆盖多巴胺配色：全站切换为黑白灰主题，浅色白卡片/浅灰底/黑色主按钮与活动导航，深色为中性黑灰；图标块、缩略图、状态胶囊全部改为黑白灰层次，保留原有分区与标签布局。
- 修复深色下收件箱当前标签页文字对比度问题。
- 验证：49 项测试、生产构建通过；浅色与深色桌面预览检查正常。

## 11. 2026-12-24 弹窗居中修复与爆款拆解独立入口

- 修复“导入有权使用的素材”等原生 `<dialog>` 弹窗飞到左上角、未居中的问题：Tailwind preflight 将 `*` 的 `margin` 重置为 `0`，覆盖了浏览器默认的 `dialog { margin: auto; inset: 0 }`。在 `styles.css` 与 `apple.css` 的 `dialog` 规则中显式补回 `margin: auto; inset: 0; overflow: auto;`，弹窗恢复视口居中且内容可滚动。
- 左侧导航“资料与知识”组下新增“爆款拆解”独立入口（`/hook-lab`，`Flame` 图标），路由接入 `WorkspaceApp`。
- 新增 `frontend/src/HookLabPage.tsx`：双栏布局（左侧作品列表 + 搜索 + 全部/已拆解/拆解中/未拆解筛选 + 分页，右侧作品标题信息与复用的 `HookLabPanel`），默认选中第一条并支持 `?work=` 深链；仅列出已完成解析的作品。
- 后端 `/api/v1/works` 新增 `hook_lab=completed|pending|none` 过滤参数，用于独立页筛选拆解状态；`HookLabPanel` 支持 `onChange` 回调刷新列表。
- 验证：前端 49 项测试、生产构建通过；后端 `test_hook_lab.py` 通过；桌面 1360px、390px 移动端预览正常，弹窗居中，控制台无错误。

## 12. 2026-12-24 品牌 LOGO 换新

- 按用户提供的参考图重绘 Metis 新标志：几何双刃 “M” 图形 + 宽字距 `METIS` 字标；新增 `frontend/src/BrandLogo.tsx`（`MetisLogo` / `MetisMark`，使用 `currentColor` 自动适配浅色/深色）。
- 左上角侧边栏品牌区替换为新标志（横排），移除原黑色 `M` 图标块与旧字标；登录页改为参考图同款竖排大标；手机端收件箱页头同步替换。
- 新增 `frontend/public/metis-mark.svg` 并在 `index.html` 中作为网站 favicon。
- 验证：49 项前端测试、生产构建通过；浅色/深色桌面预览与 390px 移动端检查正常，控制台无错误。
