# Playwright E2E

E2E 用例针对已部署的测试/预发环境运行，需设置：

- `E2E_BASE_URL`（例如 `https://<host>:18080`）
- `E2E_EMAIL` / `E2E_PASSWORD`（测试用户，不得为真实凭据）
- `E2E_TOTP_SECRET_FILE`（指向测试环境一次性 TOTP QR/URI 文件路径，仅测试使用；不要写入报告）

运行：`npx playwright install chromium && npm run test:e2e`。

本仓库的自动化验证主要在 `implementation.md` 中记录实际执行过的后端 pytest 与前端 lint/type-check/unit/build；浏览器 E2E 若未在目标环境执行，会在 `implementation.md` 中明确标注未验证，不以假结果代替。
