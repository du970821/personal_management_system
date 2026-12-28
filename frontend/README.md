# 前端说明（Vue 3 + Element Plus + TypeScript）

前端位于 `frontend/`，使用 Vue 3、TypeScript、Vite、Pinia、Vue Router 与 Element Plus。
本次 UI 升级新增明暗双主题（晨光靛蓝 / 夜航墨蓝）、236px 分组侧边导航、移动抽屉与仪表盘数据聚合；
所有数据仍来自既有 `/api/v1/*` 接口，后端 API、数据库与部署契约未改变。

## 本地开发与构建

```bash
cd frontend
npm ci
npm run dev        # 开发代理 /api/v1 -> http://127.0.0.1:8000
npm run lint
npm run type-check
npm run test:unit
npm run build      # vue-tsc --noEmit && vite build，并自动执行 postbuild CSP hash 校验
npm run csp:hash   # 打印 index.html / dist/index.html 中内联主题脚本的 sha256
```

Playwright E2E 针对已部署环境，详见 `tests/e2e/README.md`：

```bash
E2E_BASE_URL=http://117.72.166.35:18080 \
E2E_EMAIL=... E2E_PASSWORD=... npm run test:e2e
```

## 主题机制

- **HTML 属性**：主题挂在 `<html data-theme="light|dark">` 上，同时设置 `color-scheme` 与兜底 `background-color`。
- **偏好存储**：`localStorage["pms.theme"]`，值域 `system | light | dark`，默认 `system`；缺失/非法/读取异常回退 `system`。
  仅保存在当前浏览器，不同步账号/设备，退出登录不会清除。读写均带 try/catch，localStorage 不可用时仍可在内存切换。
- **解析规则**：`light`/`dark` 手动值优先于系统；`system` 使用 `prefers-color-scheme: dark` 实时解析，并监听
  `matchMedia('(prefers-color-scheme: dark)')` 的 `change` 事件（仅系统模式更新 DOM）。
- **防闪烁**：`index.html` 的 `<head>` 内联同步脚本 `#pms-theme-init` 在模块脚本之前读取偏好、设置 `data-theme`、
  `color-scheme` 与主题兜底底色；`src/main.ts` 在挂载前调用 `useThemeStore(pinia).init()` 进行幂等校准。
- **切换入口**：
  - 登录后任意页面顶栏 `ThemeToggle`（`data-testid="theme-toggle"`，40×40，日/月图标，动态 `aria-label`）；
  - 登录/注册/404 页面右上角固定同一按钮（`AuthShell`）；
  - 设置 → 外观：`AppearanceSelector` 三分段（跟随系统 / 浅色 / 深色，`data-testid="theme-pref-*"`），
    显示“当前：浅色/深色（跟随系统/手动）”。
- **状态实现**：`src/utils/theme.ts` 为纯函数（规范化/解析/读写/应用），`src/stores/theme.ts` 为单例 Pinia store
  （系统监听、跨标签页 `storage` 同步、`toggle()`）。组件只依赖角色 token，不写主题判断分支。

## 设计 tokens 与 Element Plus 映射

`src/styles/tokens.css` 分三层：

1. `:root`：字体栈（PingFang SC / HarmonyOS Sans SC / Microsoft YaHei / Noto Sans SC / system-ui）、
   字号阶梯 `--pms-fs-12/13/14/15/20/24/38`、4 的倍数间距（`--pms-space-1..10`）、布局尺寸与兼容别名。
2. `:root, html[data-theme="light"]`：浅色 canonical tokens 与 `--el-*` 映射。
3. `html[data-theme="dark"]`：深色 canonical tokens 与 `--el-*` 映射。

关键语义 token（完整值见 `tokens.css`）：

| 语义 | 浅色 晨光靛蓝 | 深色 夜航墨蓝 |
| --- | --- | --- |
| bg / card / line | `#F4F5FB` / `#FFFFFF` / `#E8EAF3` | `#070C18` / `#101A2E` / `#1C2942` |
| text / muted / faint | `#0F172A` / `#64748B` / `#94A3B8` | `#E7EDF7` / `#8A9BB5` / `#5A6B85` |
| 主色 | `--pms-brand #4F46E5`（`--el-color-primary`） | `--pms-accent #2DD4BF`（`--el-color-primary`） |
| 状态 | ok `#059669` / warn `#D97706` / danger `#DC2626` | accent `#2DD4BF` / amber `#FBBF24` / rose `#FB7185` |
| 圆角 | 卡片 16 / 控件 10 | 卡片 18 / 控件 12 |

- 正文/标签/按钮文字使用 `*-ink` token 保证 WCAG AA（≥4.5:1）；图形/控件边界使用 `--pms-control-border`（≥3:1）；
  浅色 `--pms-muted` 仅用于卡片上，页面底上的次要文字用 `--pms-text-secondary`；`--pms-faint` 不用于必读正文。
- 危险/成功按钮 hover 使用独立前景/背景 token（`--pms-danger-hover[-ink]`、`--pms-ok-hover[-ink]`）：
  浅色危险 `#FFFFFF / #DC2626`（4.83:1）、成功 `#FFFFFF / #047857`（5.48:1）；深色危险 `#03131A / #FB7185`（7.02:1）、
  成功 `#03131A / #2DD4BF`（10.15:1），两套主题均满足 ≥4.5:1。
- `src/styles/element-plus.css` 对按钮、输入、表格、弹窗、抽屉、消息、下拉、日期面板、分页、标签、骨架、
  复选框/单选/开关逐项覆盖。teleport 到 `body` 的浮层仍继承 `html` 上的变量，因此两套主题均完整生效。
- 旧标签颜色（如数据库中的 `#409EFF`）不迁移；`TagChip.vue` 按亮度选择可读前景色（`utils/color.ts`）。
- 新增组件请只使用 `--pms-*` 角色 token；禁止硬编码 `#409EFF`/旧蓝色/旧浅色。

## CSP 与内联主题脚本维护

`frontend/nginx/nginx.conf` 的 CSP 保持 `script-src 'self'`，仅追加主题脚本的精确 SHA-256 hash；
**禁止**为脚本增加 `'unsafe-inline'`。其余指令（`style-src 'self' 'unsafe-inline'` 等）保持不变。

修改 `frontend/index.html` 内联脚本后：

```bash
npm run csp:hash   # 复制输出的 'sha256-...' 更新到 nginx/nginx.conf 的 script-src
npm run build      # postbuild 的 verify-csp-hash.mjs 会校验 dist/index.html 与 nginx.conf 一致
```

`scripts/verify-csp-hash.mjs` 断言：源/构建产物脚本文本一致、`script-src` 含该 hash 且不含 `'unsafe-inline'`、
保留 `'self'` 且没有新增外链域。若将来 Vite 改写内联脚本导致 hash 不稳定，可将脚本移到 `public/theme-init.js`
并在 `index.html` 用同源同步 `<script src="/theme-init.js"></script>`（仍保持无闪烁与 `script-src 'self'`）。

## 导航与页面结构

- 桌面 `≥1000px`：左侧 `236px` 常驻侧栏（总览 / 资产 / 日常 / 更多 分组），带图标、角标与 `aria-current`；
  底部账户区头像 + 邮箱下拉（设置 / 退出登录）；`AccountMenu` 的 `el-dropdown` 以 `.account-dropdown` 约束为
  `width: 100% / min-width: 0`，邮箱单行省略，不产生侧栏横向溢出。顶栏包含标题（唯一 `<h1>`）、全局搜索、通知铃铛、主题切换、
  “快速新增”（非模态页面唯一填充主按钮）。
- `<1000px`：隐藏侧栏，菜单按钮打开 `el-drawer` 导航抽屉，复用 `AppNav` 与账户区。
- `<768px`：单列布局、无页面级横向溢出、`.table-wrap` 内部横向滚动、可点击区域 ≥40px（快速新增 44px）、
  输入框/选择器字号 16px 防 iOS 自动缩放、弹窗 `max-width: calc(100vw - 24px)`。
- 主按钮规则：登录后非模态页面仅顶栏“快速新增”为 `.el-button--primary`；页面头部/空态/筛选/卡片内按钮
  使用默认或 tonal 样式；弹窗/抽屉内的保存/确认按钮为该模态层唯一 primary。
- 空态、加载骨架（`ListSkeleton` / `aria-busy`）、页面错误（`PageError`）与区块错误（`SectionError`）统一。
- 快速新增通过 `?new=1` 打开目标页新增弹窗（`useNewQuery` 打开后 `router.replace` 去掉参数），不新增路由。
- 顶栏全局搜索在其他页面防抖 300ms 后 `push` 到 `/search?q=...`；已在 `/search` 页时转为 `replace` 实时同步 `q`
  （保留其他 query 参数，清空输入移除 `q`），逻辑集中在 `src/utils/searchRoute.ts` 并有单测/E2E 回归。

## 仪表盘指标口径（重要）

全部由前端调用既有接口聚合，无新增后端字段，不使用原型硬编码数据：

- 数据源：`GET /dashboard?days=30`（共享 store，30s 缓存、focus 刷新、用户切换/登出清空）、
  `GET /subscriptions?status=active&sort=next_renewal_date&page_size=100`（按 `total_pages` 取完，硬上限 100 页 / 10,000 条）、
  `GET /reminders?page_size=5`、`PATCH /todos/{id}`、`POST /export`。
- **本月订阅支出**：当前生效 `CNY` 订阅的**月化金额**合计（`weekly*52/12`、`monthly`、`quarterly/3`、`yearly/12`、
  `custom*365.25/12/cycle_days`）；非 CNY 不计入并提示“另有 N 项非 CNY 订阅未计入”。不是历史实际扣款。
- **每月支出趋势**：含当前月在最近 6 个自然月，按生效 CNY 订阅及 `created_at` 回溯月化估算；当前月柱值与 hero 一致；
  副标题明确“按生效订阅月化估算”。不展示“较上月”“今年共花费”等无真实数据来源字段。
- **7 天内到期**：`0 <= days_until_renewal <= 7`（不含逾期）；侧栏订阅角标使用 `/dashboard.upcoming` 的
  `0 <= days_until <= 7`。
- **今日待办**：`/dashboard.upcoming` 中 `type === "todo"` 且未完成；小卡计数为 `days_until === 0`，存在逾期时提示
  “另有 X 项逾期”，不伪造“今日已完成数”。勾选后 `PATCH /todos/{id}`，成功后从列表移除并同步角标。
- **即将到期**：卡片展示前 5 条，抽屉展示全部（后端 `upcoming` 最多 50 条）；订阅行按 id 关联 active subscriptions
  补齐周期/金额，关联不到则降级显示标题/日期。
- **最近提醒**：`/reminders?page_size=5`；状态映射 成功/重试/待发送/发送中/失败/已取消。
- **导出**：仪表盘“导出数据”调用 `POST /export {include_vault_metadata:false}` 下载 JSON；不生成“本月报告”。

已知限制：无历史实际扣款、无今日已完成数、无环比；`/dashboard.upcoming` 服务端最多 50 条；多页订阅硬上限 10,000 条；
主题偏好仅保存在本机浏览器 localStorage；旧 `#409EFF` 标签数据不迁移，仅在渲染层保证可读。

## 测试位置

- 单元测试（Vitest，`tests/unit/`）：
  - `theme.spec.ts`：主题解析/持久化/系统监听/切换按钮/设置外观三段；
  - `theme-init-csp.spec.ts`：head 内联脚本行为与 CSP SHA-256 校验；
  - `tokens.spec.ts`：两套 token 精确值、字体/字号/间距、WCAG 对比度（含危险/成功按钮 hover 前景背景）、无 `#409EFF`；
  - `search-route.spec.ts`：顶栏搜索在 `/search` 与其它页面的路由同步与 query 保留/清理；
  - `dashboard.spec.ts`：月化、CNY 汇总、6 月趋势、7 天边界、今日待办、到期 pill、提醒状态、角标/问候；
  - `components.spec.ts`：双主题共享组件与仪表盘子组件断言；
  - `dashboard-store.spec.ts`：缓存/去重/失败保留旧数据/用户隔离/本地更新；
  - 以及既有 auth/login/register/settings/step-up/vault 等回归测试。
- E2E（Playwright，`tests/e2e/`）：
  - `theme.spec.ts`：首访跟随系统、手动覆盖、持久化、设置外观、无闪烁、无 CSP 报错；
  - `theme-pages.spec.ts`：双主题全部主路由、侧栏 236px/分组/高亮/无横向溢出/邮箱省略、弹窗/消息/空态/骨架、主按钮约束、危险与成功按钮 hover 对比度；
  - `search-flow.spec.ts`：在 `/search` 页输入顶栏搜索词后 URL 与结果实时更新、清空后回到空态；
  - `dashboard.spec.ts`：真实接口造数的仪表盘聚合、勾选待办、空态、主/次请求错误隔离、导出下载；
  - `responsive.spec.ts`：375/414/767 全路由无横向溢出、移动抽屉、触控 ≥40px、输入 16px、弹窗不超视口；
  - 既有 `auth-flow.spec.ts` / `core-flow.spec.ts` 保持兼容。
