# Playwright E2E

E2E 用例针对已部署的测试/预发环境运行，需设置：

- `E2E_BASE_URL`：目标环境地址，例如 `http://117.72.166.35:18080`（HTTP 明文部署）或 `https://<host>:18080`
- `E2E_EMAIL` / `E2E_PASSWORD` / `E2E_TOTP_SECRET_FILE`：管理员测试账号（不得为真实凭据/种子；`E2E_TOTP_SECRET_FILE` 指向测试环境一次性 TOTP URI 文件路径，仅测试使用，不要写入报告）
- 新账号/改密用例（`tests/e2e/auth-flow.spec.ts`）自动使用随机邮箱与测试密码，不依赖清理；无需额外环境变量

运行：

```bash
npx playwright install chromium
E2E_BASE_URL=http://117.72.166.35:18080 \
E2E_EMAIL=... E2E_PASSWORD=... E2E_TOTP_SECRET_FILE=/path/to/totp-uri.txt \
npm run test:e2e
```

覆盖范围：

- `core-flow.spec.ts`：管理员 TOTP 登录、品牌/购买、保险库 step-up/reveal、存储/控制台干净、退出（缺少管理员凭据时跳过）。
- `auth-flow.spec.ts`：
  - 登录页注册入口 → 注册新账号 → 返回登录页预填邮箱 → 仅密码登录 → 空数据空间 → 新增品牌 → 退出；
  - 重复邮箱、弱密码、当前密码错误的明确提示且不误跳转；
  - 同一新账号双浏览器上下文：A 修改密码后 B 下一次请求被踢回 `/login`，旧密码登录失败、新密码成功、A 当前会话仍有效；
  - 管理员 TOTP 回归、看不到新账号数据（缺少管理员凭据时跳过）。

本仓库的自动化验证主要在 `implementation.md` 中记录实际执行过的后端 pytest 与前端 lint/type-check/unit/build；浏览器 E2E 若未在目标环境执行，会在 `implementation.md` 中明确标注未验证，不以假结果代替。
