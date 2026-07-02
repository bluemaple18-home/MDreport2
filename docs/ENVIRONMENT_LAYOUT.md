# 環境與資料路徑規範

## 目標

MDreport 只維護一份公司 repo 程式碼，但允許不同機器有不同本機資料。

核心規則：
- 公司 repo 是唯一程式碼主線。
- DB、sandbox、正式資料留在各機器本機，不進 git。
- 程式只能透過 `root + manifest` 解路徑，不得寫死 `/Users/...` 或 `/home/...`。
- 測試機驗收過的 commit，才可以部署到雲端正式機。

## 環境矩陣

| 環境 | 機器 | Profile | Env | Manifest | DB | Artifact | Sandbox |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 測試機 | Mac mini | `mini-test` | `test` | `bootstrap.test.manifest.json` | `data_test/mdrep.test.sqlite` | `artifacts_test` | `data_sandbox/<user>/mdrep.test.sqlite` |
| 正式機 | Cloud | `cloud-prod` | `prod` | `bootstrap.manifest.json` | `data/mdrep.sqlite` | `artifacts` | 不使用 |
| 本機正式檢查 | Mac mini / dev | `local-prod` | `prod` | `bootstrap.manifest.json` | `data/mdrep.sqlite` | `artifacts` | 可存在但不作 prod runtime |

## Repo 與資料邊界

進 git：
- `app/`
- `domain/`
- `infra/`
- `frontend/`
- `scripts/`
- `deploy/`
- `docs/`
- `bootstrap.manifest.json`
- `bootstrap.test.manifest.json`
- 測試與契約

不進 git：
- `data/*.sqlite`
- `data_test/*.sqlite`
- `data_sandbox/*/*.sqlite`
- `artifacts/`
- `artifacts_test/`
- 機器本地 `.env`
- API 帳號密碼

## Mini 測試機規則

Mac mini 可以保留測試帳號與 sandbox DB。

標準檢查：

```bash
cd <repo-root>
uv run python scripts/check_runtime_environment.py --profile mini-test
```

測試網址應使用：

```text
env=test
manifest=bootstrap.test.manifest.json
artifact_root=artifacts_test
sandbox=<user>
```

若要測試正式資料行為，可使用 `local-prod` profile，但不能把它當雲端正式驗收：

```bash
cd <repo-root>
uv run python scripts/check_runtime_environment.py --profile local-prod
```

## 雲端正式機規則

雲端正式機只跑正式資料。

正式入口：
- Public URL：`https://mdreport.holmesmind.com/`
- JumpServer：`ssh -p 2222 matt@jump.holmesmind.com`
- JumpServer asset：`adsp-SRV`
- Server user：`ubuntu`
- Repo path：`/home/ubuntu/matt/MDreportPlatform`
- Service：`mdreport-platform.service`
- App bind：`127.0.0.1:8511`，由 nginx 對外代理到 `mdreport.holmesmind.com`

標準檢查：

```bash
cd <repo-root>
uv run python scripts/check_runtime_environment.py --profile cloud-prod
```

雲端正式機必須符合：
- `env=prod`
- `manifest=bootstrap.manifest.json`
- DB 是 `data/mdrep.sqlite`
- 不使用 `data_test`
- 不使用 `data_sandbox`
- daily fetch service 設定 `MDREP_DAILY_FETCH_ENV=prod`
- daily fetch service 設定 `MDREP_FRONTEND_SYNC_ENABLED=0`

### 正式 service env

repo 只提供不含 secret 的範本：`config/mdreport-platform.env.example`。

真正的 SMTP 帳密與 auth secret 不進 git，應由 SRE 放進 `mdreport-platform.service` 的 systemd drop-in 或既有 secret 管理。外部 hub 登入審核至少需要：

```bash
MDREP_EXTERNAL_AUTH_ENABLED=1
MDREP_EXTERNAL_AUTH_ALLOWED_DOMAINS=clickforce.com.tw
MDREP_EXTERNAL_AUTH_SECRET=<long-random-secret>
MDREP_EXTERNAL_AUTH_SMTP_HOST=<smtp-host>
MDREP_EXTERNAL_AUTH_SMTP_PORT=587
MDREP_EXTERNAL_AUTH_SMTP_USER=<smtp-user>
MDREP_EXTERNAL_AUTH_SMTP_PASSWORD=<smtp-password>
MDREP_EXTERNAL_AUTH_FROM=<sender@clickforce.com.tw>
MDREP_EXTERNAL_AUTH_SMTP_TLS=1
```

更新 service env 後需重啟：

```bash
sudo systemctl daemon-reload
sudo systemctl restart mdreport-platform.service
systemctl status mdreport-platform.service --no-pager -l
```

## 推進流程

1. 本機開發 commit 到公司 repo branch。
2. Mac mini 用同一個 commit 驗收。
3. 驗收通過後 merge 到公司 repo `main`。
4. 雲端正式機只 pull 公司 repo `main`。
5. 雲端部署前跑 `--profile cloud-prod`。
6. live browser 驗收通過才算完成。

雲端正式部署命令骨架：

```bash
ssh -p 2222 matt@jump.holmesmind.com
# JumpServer prompt: adsp-SRV
cd /home/ubuntu/matt/MDreportPlatform
git fetch origin main
git pull --ff-only origin main
.venv/bin/python scripts/check_runtime_environment.py --profile cloud-prod
corepack pnpm --dir frontend build
sudo systemctl restart mdreport-platform.service
systemctl status mdreport-platform.service --no-pager -l
```

部署後驗收：

```bash
curl -sS https://mdreport.holmesmind.com/ | rg -o 'assets/index-[^" ]+'
curl -sS -X POST https://mdreport.holmesmind.com/api/status \
  -H 'Content-Type: application/json' \
  -d '{"workflow":"ssp","env":"prod"}'
```

## 防爆規則

- 不用個人 repo 當第二條主線。
- 不用手動複製程式碼部署。
- 不把測試 DB 複製到雲端正式機。
- 不把正式 DB 複製成多份 sandbox。
- 不在程式中寫死任何單台機器的絕對路徑。
- 若路徑差異無法透過 manifest 表達，先停手補規範，不要硬改服務。
- 不用 `jump` 短名猜正式入口；正式雲端一律使用 `jump.holmesmind.com:2222` 進 JumpServer，再進 `adsp-SRV`。
- 不把 Mac mini 的 `192.168.9.188:8510` 當正式雲端；它只是本機/內網 live 測試入口。

## 新增測試帳號

新增測試帳號只影響 Mac mini 本機資料：

```text
data_sandbox/<user>/mdrep.test.sqlite
```

不需要新增 git repo，也不需要同步到雲端正式機。

新增後應確認：

```bash
cd <repo-root>
uv run python scripts/check_runtime_environment.py --profile mini-test
```

## 測試身份資料同步

Mac mini daily fetch 抓完資料後，會用 `scripts/sync_frontend_runtime_db.py` 把最新資料映射到測試身份。

預設策略：
- 只同步 `test` 身份線。
- 更新 `data_test/mdrep.test.sqlite`。
- 更新 `data_sandbox/_baseline/test/mdrep.test.sqlite`，供新 sandbox 與 reset 使用。
- 更新 `data_sandbox/<user>/mdrep.test.sqlite` 的大資料表。
- 保留 `data_sandbox/<user>/mdrep.test.sqlite` 的個人調整表。
- 不再預設產生 `data_sandbox/<user>/mdrep.sqlite`。
- 不再預設產生 `data_sandbox/_baseline/prod/mdrep.sqlite`。

保留的個人調整表：
- `overrides_adjustments`
- `ssp_media_slots`
- `monthly_p4_manual_inputs`
- `monthly_p4_test_inputs`
- `monthly_p4_test_templates`
- `run_log`
- `audit_log`
- `publish_runs`
- `evidence_index`

預設同步命令：

```bash
cd <repo-root>
uv run python scripts/sync_frontend_runtime_db.py --sandbox matt --sandbox WEN --sandbox Charlotte --sandbox Nathan
```

若要明確丟棄某個 sandbox 的個人調整，才使用：

```bash
cd <repo-root>
uv run python scripts/sync_frontend_runtime_db.py --sandbox matt --sandbox-refresh-mode replace
```

若要連 `prod` sandbox 檔案一起產生，必須明確 opt-in：

```bash
cd <repo-root>
uv run python scripts/sync_frontend_runtime_db.py --target-env both --sandbox matt
```
