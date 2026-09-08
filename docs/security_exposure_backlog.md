# MDreport2 Security / Exposure Backlog

更新：2026-09-09
狀態：`ACTIVE / SECURITY HARDENING`
定位：本檔為 MDreport2 目前最新的 security backlog；本 repo 未另有正式 backlog authority，因此後續安全修補卡以本檔為入口，工程 handoff 仍依 `.work/current/` 既有流程。
用途：記錄 public repo 與 runtime UI shell 的安全邊界缺口。僅記錄修補目標與驗收條件；不公開 exploit payload、真實帳密、production endpoint、private token 或可直接濫用的操作步驟。

## P0 — Local admin boundary

### SEC-P0-01 — UI shell mutation API authentication

**狀態：MISSING / HIGH RISK IF EXPOSED**

目標：`/api/action` 不得把 `localhost` 當 authentication。任何 mutation action 都必須通過 explicit local-admin authorization。

最低要求：

- 預設只綁 loopback；非 loopback bind 必須 fail closed 或要求明確 secure mode。
- 每次啟動產生 bounded local bearer/session token，mutation request 必須攜帶。
- Host / Origin allowlist 與 exact Content-Type 檢查。
- HTTP caller 不得自由指定任意 runtime root；root/manifest authority 由 server startup context 決定。
- mutation action 使用 explicit allowlist，sandbox/live boundary 不可由 caller 擴權。
- authentication / context validation 失敗不得執行任何 canonical mutation。

驗收：未授權 request、錯 Host/Origin、root override、sandbox→live promotion attempt 均 fail closed；合法 loopback admin flow 不回歸。

### SEC-P0-02 — Default branch governance

**狀態：MISSING**

最低要求：require PR、required CI/review、禁止 force push 與 branch deletion；automation mutation 必須可追蹤。

## P1 — Credential and request-surface hygiene

### SEC-P1-01 — Secret-file ignore policy

**狀態：PARTIAL**

目標：補強 repo-level ignore / pre-commit policy，避免未來本機 credential 被 `git add` 帶入。

建議至少 cover：`.env`、`.env.*`（保留 example）、`*.pem`、`*.key`、credential/secret 類本機檔案與 runtime logs。

驗收：fixture secret-like local files 不進 tracking；example config 保留 placeholder-only。

### SEC-P1-02 — Credential transport minimization

**狀態：PARTIAL**

目標：避免 email/password/auth-decrypt-key 等敏感值成為 browser payload 的常態 transport；優先 server-side env/secret store resolution。

規則：

- browser payload 不成為 credential authority。
- response/error/log 不回顯敏感值。
- live fetch action 與 sandbox/test action 的 credential path 分離。

## P1 — Public repository exposure hygiene

### SEC-P1-03 — `.work/current` / handoff exposure review

**狀態：MISSING**

目標：盤點 `.work/` 已追蹤 handoff、review、evidence，分類哪些必須公開、哪些應移到 private workspace。

Public repo 僅保留 reproducibility 必需且已去敏的材料；不得新增 production credential、內網資訊、攻擊細節或 defensive blind-spot intelligence。

## Current checks

- UI shell 預設 host 為 `127.0.0.1`：`PASS AS DEFAULT / NOT AUTHENTICATION`。
- `/api/action` mutation surface 很廣，需以 explicit admin boundary 保護。
- historical secret absence 尚未完成 full-history Git-object scan；目前標 `NOT_FOUND_IN_BOUNDED_CHECK`。

## 後續驗證

完整歷史 secret scan 使用 full Git history + gitleaks/trufflehog 類工具；若命中真 secret，只記錄位置、revocation/rotation requirement，不把 secret 值寫入 public backlog 或 issue。
