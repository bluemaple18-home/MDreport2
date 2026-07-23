import { useMemo, useState } from "react";
import type {
  DspOrderAttributionChange,
  DspOrderAttributionPreview,
  DspOrderAttributionSnapshot,
} from "../../types";
import { formatAmount } from "../../utils/format";
import { ActionButton, Field } from "../ui";
import {
  buildAttributionChanges,
  canPreviewAttribution,
  filterAttributionOrders,
  groupAttributionOrders,
  TARGET_EXCLUDED,
  TARGET_SYSTEM,
} from "./dspOrderAttributionRules";

type DspOrderAttributionProps = {
  snapshot?: DspOrderAttributionSnapshot;
  busy: boolean;
  onPreview: (
    changes: DspOrderAttributionChange[],
    reasonCode: string,
    reasonText: string,
  ) => Promise<{ ok: boolean; message: string; preview?: DspOrderAttributionPreview }>;
  onConfirm: (
    changes: DspOrderAttributionChange[],
    reasonCode: string,
    reasonText: string,
  ) => Promise<{ ok: boolean; message: string }>;
};

export function DspOrderAttribution({ snapshot, busy, onPreview, onConfirm }: DspOrderAttributionProps) {
  const [selected, setSelected] = useState<string[]>([]);
  const [target, setTarget] = useState("");
  const [reasonCode, setReasonCode] = useState("");
  const [reasonText, setReasonText] = useState("");
  const [preview, setPreview] = useState<DspOrderAttributionPreview>();
  const [message, setMessage] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const filteredOrders = useMemo(
    () => filterAttributionOrders(snapshot?.orders || [], searchQuery),
    [searchQuery, snapshot?.orders],
  );
  const groups = useMemo(() => groupAttributionOrders(filteredOrders), [filteredOrders]);
  const draftChanges = useMemo(() => buildAttributionChanges(selected, target), [selected, target]);
  const previewEnabled = canPreviewAttribution(selected, target, reasonCode, reasonText) && !busy;

  function invalidatePreview() {
    setPreview(undefined);
    setMessage("");
  }

  function toggleOrder(orderId: string) {
    setSelected((current) => current.includes(orderId)
      ? current.filter((value) => value !== orderId)
      : [...current, orderId]);
    invalidatePreview();
  }

  async function handlePreview() {
    const result = await onPreview(draftChanges, reasonCode, reasonText);
    setPreview(result.preview);
    setMessage(result.message);
  }

  async function handleConfirm() {
    if (!preview) {
      return;
    }
    const result = await onConfirm(draftChanges, reasonCode, reasonText);
    setMessage(result.message);
    if (result.ok) {
      setSelected([]);
      setTarget("");
      setReasonCode("");
      setReasonText("");
      setPreview(undefined);
    }
  }

  if (!snapshot) {
    return <div className="state-block empty">目前沒有可供歸屬修正的訂單資料。</div>;
  }

  return (
    <section className="dsp-attribution" data-testid="dsp-order-attribution">
      <header className="dsp-attribution-head">
        <div>
          <h3>訂單歸屬修正</h3>
          <p>{snapshot.week_start}～{snapshot.week_end}｜整張訂單永久歸屬，不拆金額、不回寫 Rawdata 金額。</p>
        </div>
        <span className="badge badge-idle">已選 {selected.length} 張</span>
      </header>

      <div className="dsp-attribution-filter">
        <label className="dsp-attribution-search">
          <span>搜尋訂單</span>
          <input
            type="search"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="輸入訂單名稱或編號"
            data-testid="attribution-order-search"
          />
        </label>
        <div className="dsp-attribution-filter-meta" aria-live="polite">
          <strong>顯示 {filteredOrders.length} / {snapshot.orders.length} 張</strong>
          {searchQuery ? (
            <button type="button" className="text-button" onClick={() => setSearchQuery("")}>清除搜尋</button>
          ) : null}
        </div>
      </div>

      <div className="dsp-attribution-groups">
        {groups.length === 0 ? <div className="state-block empty">找不到符合名稱或編號的訂單。</div> : groups.map((group) => (
          <details className="dsp-attribution-group" key={group.distributor} open={searchQuery.trim() ? true : undefined}>
            <summary>
              <span>{group.distributor}</span>
              <strong>{group.orders.length} 張｜{formatAmount(group.amount)}</strong>
            </summary>
            <div className="dsp-attribution-table-wrap">
              <table className="dsp-attribution-table">
                <thead><tr><th>選取</th><th>訂單</th><th>系統歸屬</th><th>目前歸屬</th><th>本期金額</th><th>區間外金額</th><th>狀態</th></tr></thead>
                <tbody>
                  {group.orders.map((order) => (
                    <tr key={order.order_id}>
                      <td><input type="checkbox" checked={selected.includes(order.order_id)} onChange={() => toggleOrder(order.order_id)} aria-label={`選取訂單 ${order.order_id}`} /></td>
                      <td>{order.order_id}</td>
                      <td>{order.system_distributor}</td>
                      <td>{order.status === "excluded" ? "排除區" : order.final_distributor}</td>
                      <td className="num-cell">{formatAmount(order.current_week_amount)}</td>
                      <td className="num-cell">{formatAmount(order.other_period_amount)}</td>
                      <td>{order.manually_adjusted ? "人工修正" : "系統計算"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ))}
      </div>

      <section className="dsp-attribution-draft">
        <h4>修正草稿</h4>
        <div className="dsp-attribution-fields">
          <Field label="改到">
            <select value={target} onChange={(event) => { setTarget(event.target.value); invalidatePreview(); }} data-testid="attribution-target">
              <option value="">請選目標</option>
              {snapshot.distributors.map((distributor) => <option value={distributor} key={distributor}>{distributor}</option>)}
              <option value={TARGET_EXCLUDED}>排除這些訂單</option>
              <option value={TARGET_SYSTEM}>還原系統歸屬</option>
            </select>
          </Field>
          <Field label="修正原因">
            <select value={reasonCode} onChange={(event) => { setReasonCode(event.target.value); invalidatePreview(); }} data-testid="attribution-reason">
              <option value="">請選原因</option>
              {snapshot.reason_options.map((option) => <option value={option.value} key={option.value}>{option.label}</option>)}
            </select>
          </Field>
          <Field label={reasonCode === "other" ? "原因說明（必填）" : "補充說明"}>
            <textarea value={reasonText} onChange={(event) => { setReasonText(event.target.value); invalidatePreview(); }} rows={2} data-testid="attribution-reason-text" />
          </Field>
        </div>
        <div className="btn-row">
          <ActionButton label="預覽調整" onClick={() => void handlePreview()} disabled={!previewEnabled} testId="attribution-preview" />
          <ActionButton label="確認歸屬修正" onClick={() => void handleConfirm()} disabled={!preview || busy} variant="secondary" testId="attribution-confirm" />
        </div>
        {message ? <div className={`state-block ${preview ? "warn" : "empty"}`} role="status">{message}</div> : null}
      </section>

      {preview ? (
        <section className="dsp-attribution-preview" data-testid="attribution-preview-result">
          <h4>零和預覽</h4>
          <div className="dsp-attribution-total">
            總金額：{formatAmount(preview.current_week_total_before)} → {formatAmount(preview.current_week_total_after)}（不變）
          </div>
          <div className="dsp-attribution-impact-list">
            {preview.impacts.map((impact) => (
              <span className={impact.delta < 0 ? "impact-negative" : "impact-positive"} key={impact.distributor}>
                {impact.distributor} {impact.delta > 0 ? "+" : ""}{formatAmount(impact.delta)}
              </span>
            ))}
          </div>
          {preview.orders.some((order) => order.other_period_amount > 0) ? (
            <p className="workspace-note">提醒：部分訂單在目前累計區間外也有金額；確認後整張訂單的歷史與未來資料都會採用新歸屬。</p>
          ) : null}
        </section>
      ) : null}

      <details className="dsp-attribution-history">
        <summary>修正歷程（{snapshot.history.length}）</summary>
        {snapshot.history.length === 0 ? <div className="state-block empty">尚無人工修正紀錄。</div> : (
          <div className="dsp-attribution-table-wrap">
            <table className="dsp-attribution-table">
              <thead><tr><th>時間</th><th>訂單</th><th>目標</th><th>原因</th><th>操作者</th><th>動作</th></tr></thead>
              <tbody>{snapshot.history.map((item) => (
                <tr key={item.id}>
                  <td>{item.created_at}</td><td>{item.order_id}</td>
                  <td>{item.target_type === "excluded" ? "排除區" : item.target_type === "system" ? "系統歸屬" : item.target_distributor}</td>
                  <td>{item.reason_text || snapshot.reason_options.find((option) => option.value === item.reason_code)?.label || item.reason_code}</td>
                  <td>{item.actor_email}</td>
                  <td><button type="button" className="text-button" onClick={() => { setSelected([item.order_id]); setTarget(TARGET_SYSTEM); setReasonCode("should_not_be_excluded"); invalidatePreview(); }}>帶入還原草稿</button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </details>
    </section>
  );
}
