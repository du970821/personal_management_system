# Playwright E2E

E2E 用例针对已部署的测试/预发环境运行，需设置：

- `E2E_BASE_URL`：目标环境地址，例如 `http://117.72.166.35:18080`（HTTP 明文部署）或 `https://<host>:18080`
- `E2E_EMAIL` / `E2E_PASSWORD`：管理员测试账号的邮箱和密码（不得为真实管理员凭据；不再需要 TOTP 种子文件）
- 新账号/改密用例（`tests/e2e/auth-flow.spec.ts`）自动使用随机邮箱与测试密码，不依赖清理；无需额外环境变量

运行：

```bash
npx playwright install chromium
E2E_BASE_URL=http://117.72.166.35:18080 \
E2E_EMAIL=... E2E_PASSWORD=... \
npm run test:e2e
```

覆盖范围：

- `theme.spec.ts`：首访跟随系统、手动覆盖/持久化、设置页外观三段、退出后保持、404/注册入口、挂载前无闪烁与无 CSP 报错。
- `theme-pages.spec.ts`：双主题全部主路由、侧栏 236px/分组/高亮/账户区（含 `scrollWidth <= clientWidth` 与邮箱省略）、弹窗/空态/消息/骨架双主题、非模态主按钮 ≤1、危险/成功按钮 hover 对比度 ≥4.5:1。
- `search-flow.spec.ts`：已在 `/search` 页时顶栏输入实时同步 `q` 并刷新结果，清空后回到空态。
- `dashboard.spec.ts`：真实接口造数的 hero/mini/到期/趋势/提醒/勾选今日待办、空态、主/次请求错误隔离、导出 JSON 下载。
- `responsive.spec.ts`：375/414/767 全路由无横向溢出、移动抽屉、触控 ≥40px、输入 16px、弹窗不超视口。

- `core-flow.spec.ts`：管理员密码登录、品牌/购买、保险库密码 step-up/reveal、存储/控制台/URL 干净、无外部请求、退出（缺少管理员凭据时跳过）。
- `auth-flow.spec.ts`：
  - 登录页注册入口 → 注册新账号 → 自动登录进入首页（无二维码/动态码）→ 空数据空间 → 新增品牌 → 退出 → 重新密码登录；
  - 重复邮箱、弱密码、当前密码错误的明确提示且不误跳转；
  - 同一新账号双浏览器上下文：A 修改密码（无需动态码）后 B 下一次请求被踢回 `/login`，旧密码登录失败、新密码成功、A 当前会话仍有效；
  - 管理员密码回归、看不到新账号数据（缺少管理员凭据时跳过）。

本仓库的自动化验证主要在 `implementation.md` 中记录实际执行过的后端 pytest 与前端 lint/type-check/unit/build；浏览器 E2E 若未在目标环境执行，会在 `implementation.md` 中明确标注未验证，不以假结果代替。
