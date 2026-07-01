# Repo 同步政策

## 目標

本專案可能同時存在公司 repo 與個人備援 repo。兩邊同步不是永遠盲目相同，而是依 commit 影響範圍標記同步目的地。

## 主要紀錄來源

公司 repo `ClickForce-RD/MDreportPlatform` 是本專案唯一 canonical source of truth。

環境資料映射與部署前檢查以 `docs/ENVIRONMENT_LAYOUT.md` 為準。

原則：
- 所有產品程式碼、資料契約、測試、共用文件、部署可重建設定，都必須先進公司 repo。
- Mac mini 是測試機，雲端是正式機；兩邊都是部署環境，不是主要歷史來源。
- 測試機與正式機應從公司 repo `git pull --ff-only` 更新，差異只能來自 env/config/service unit。
- 個人 repo 只作個人備援或個人工具用途，不作正式同步判定來源。
- 若個人 repo 因安全審查或同步風險被跳過，commit message 必須用 trailer 註記原因。
- 環境差異放在 env/config/service unit，不用讓兩邊程式碼各自長出分支。

## 環境推進流程

目前環境定義：
- `dev branch`：開發分支，例如 `codex/<task>` 或 `feature/<task>`。
- `test`：Mac mini，供 Matt 驗證與公司內部測試。
- `prod`：雲端正式機，供公司同事穩定使用。

標準流程：
1. 在 `dev branch` 開發與 commit。
2. 推到公司 repo 的同名 branch。
3. Mac mini 測試機 checkout 指定 branch 或 commit SHA 驗收。
4. 驗收通過後 merge 到 `main`。
5. 雲端正式機只部署 `main` 或已標記的 production tag。
6. 正式機部署的 commit SHA 必須可追溯到測試機驗收過的 commit。

禁止事項：
- 正式機不得直接部署未驗收的開發分支。
- 測試機修好的內容不得只留在測試機本地，必須回到公司 repo。
- 不用靠手動複製檔案同步測試機與正式機；例外時必須在 commit 或 handoff 註明。

正式機資料規則：
- 雲端正式機只維護 `data/mdrep.sqlite` 作為 prod runtime DB。
- 雲端正式機不建立 `data_test` 或多個 `data_sandbox/<user>` DB 副本。
- 每日抓數排程在雲端正式機應設定 `MDREP_FRONTEND_SYNC_ENABLED=0`，避免把 prod DB 複製成多份吃滿磁碟。

## 同步範圍

### both

共用產品程式碼、資料契約、前端行為、測試、文件規格。這類 commit 需要同步公司 repo 與個人 repo。

範例：
- 前端 UI / controller 修正
- API frame / DB repository 行為修正
- 測試與契約更新
- 共用 README / SOP

### company-only

公司雲端部署、Linux systemd、nginx、公司機器專用維運設定。這類 commit 可只同步公司 repo，不要求個人 repo 跟進。

條件：
- 不影響主機 macOS runtime
- 不含密碼、DB、私密資料
- 目的只是讓公司雲端部署可重建

### personal-only

個人開發輔助、個人機器專用設定、與公司部署無關的本機工具。這類 commit 不推公司 repo。

條件：
- 不影響公司雲端與同事使用
- 不含公司部署必要檔

## Commit 註記格式

之後 commit message 可加 trailer：

```text
Sync-Scope: both | company-only | personal-only
Sync-Reason: <簡短原因>
Company-Repo: pushed | skipped
Personal-Repo: pushed | skipped
Canonical-Repo: ClickForce-RD/MDreportPlatform
```

若 commit 會影響部署環境，另加：

```text
Test-Deploy: pending | deployed | skipped
Prod-Deploy: pending | deployed | skipped
```

## 當前例外紀錄

### 2026-06-25

Commit：`63ef5fe Add cloud daily fetch systemd harness`

Sync-Scope：`company-only`

理由：
- 內容是雲端 Linux systemd daily-fetch harness：
  - `deploy/systemd/mdreport-daily-fetch.service`
  - `deploy/systemd/mdreport-daily-fetch.timer`
  - `scripts/install_cloud_daily_fetch_systemd.sh`
- 主機 macOS runtime 不使用這三個檔案。
- 雲端已從公司 repo pull 並安裝 timer。
- 個人 repo 推送被安全審查擋下；此 commit 可接受不同步個人 repo。

狀態：
- Company-Repo：`pushed`
- Cloud：`deployed`
- Personal-Repo：`skipped`

### 2026-06-30

Commit：`4eee306 Update SSP anomaly supplier triage`

Sync-Scope：`both`

理由：
- SSP 成效救火異常供應商清單新增 7 日累積曝光門檻。
- 成效/請求異常供應商收合區移到每日總表上方。
- 正式雲端從公司 repo `main` fast-forward 部署。

雲端部署入口：
- Public URL：`https://mdreport.holmesmind.com/`
- JumpServer：`ssh -p 2222 matt@jump.holmesmind.com`
- JumpServer asset：`adsp-SRV`
- Repo path：`/home/ubuntu/matt/MDreportPlatform`
- Service：`mdreport-platform.service`

驗收：
- `corepack pnpm --dir frontend build`
- `.venv/bin/python scripts/check_runtime_environment.py --profile cloud-prod`
- `systemctl status mdreport-platform.service --no-pager -l`
- Public URL loads `/assets/index-*.js`
- `POST https://mdreport.holmesmind.com/api/status` returns `status=ok`

狀態：
- Company-Repo：`pushed`
- Cloud：`deployed`
- Personal-Repo：`not required`

### 2026-07-01

Commit：`cb07ad3 Fix SSP current month fallback range`

Sync-Scope：`company-only`

理由：
- 修正 SSP 成效救火在每月 1 號按「本月」時，前端送出空區間後 fallback 到昨天的問題。
- `current_month` 改為以昨天所在月份為準；2026-07-01 會查 `2026-06-01` 到 `2026-06-30`。

雲端部署入口：
- Public URL：`https://mdreport.holmesmind.com/`
- JumpServer：`ssh -p 2222 matt@jump.holmesmind.com`
- JumpServer asset：`adsp-SRV`
- Repo path：`/home/ubuntu/matt/MDreportPlatform`
- Service：`mdreport-platform.service`

驗收：
- `corepack pnpm --dir frontend test:controller-guard`
- `corepack pnpm --dir frontend build`
- `.venv/bin/python scripts/check_runtime_environment.py --profile cloud-prod`
- `systemctl status mdreport-platform.service --no-pager -l`
- Public URL loads `assets/index-BM_D4oWY.js`
- `POST https://mdreport.holmesmind.com/api/status` returns `status=ok`
- `POST https://mdreport.holmesmind.com/api/frame` for `2026-06-01` to `2026-06-30` returns 10,607 rows without period fallback

狀態：
- Company-Repo：`pushed`
- Cloud：`deployed`
- Personal-Repo：`not required`
