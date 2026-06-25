# Repo 同步政策

## 目標

本專案可能同時存在公司 repo 與個人備援 repo。兩邊同步不是永遠盲目相同，而是依 commit 影響範圍標記同步目的地。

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
