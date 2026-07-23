import type { DspOrderAttributionChange, DspOrderAttributionOrder } from "../../types";

export const TARGET_EXCLUDED = "__excluded__";
export const TARGET_SYSTEM = "__system__";

export function filterAttributionOrders(
  orders: DspOrderAttributionOrder[],
  query: string,
): DspOrderAttributionOrder[] {
  const tokens = query.trim().toLocaleLowerCase("zh-Hant").split(/\s+/).filter(Boolean);
  if (tokens.length === 0) {
    return orders;
  }
  return orders.filter((order) => {
    const searchableOrder = order.order_id.toLocaleLowerCase("zh-Hant");
    return tokens.every((token) => searchableOrder.includes(token));
  });
}

export function groupAttributionOrders(
  orders: DspOrderAttributionOrder[],
): Array<{ distributor: string; orders: DspOrderAttributionOrder[]; amount: number }> {
  const groups = new Map<string, DspOrderAttributionOrder[]>();
  for (const order of orders) {
    const key = order.status === "excluded" ? "排除區" : order.final_distributor || "（未歸屬）";
    groups.set(key, [...(groups.get(key) || []), order]);
  }
  return Array.from(groups.entries())
    .map(([distributor, groupedOrders]) => ({
      distributor,
      orders: groupedOrders,
      amount: groupedOrders.reduce((sum, order) => sum + Number(order.current_week_amount || 0), 0),
    }))
    .sort((a, b) => b.amount - a.amount || a.distributor.localeCompare(b.distributor, "zh-Hant"));
}

export function buildAttributionChanges(orderIds: string[], target: string): DspOrderAttributionChange[] {
  return orderIds.map((orderId) => {
    if (target === TARGET_EXCLUDED) {
      return { order_id: orderId, target_type: "excluded" };
    }
    if (target === TARGET_SYSTEM) {
      return { order_id: orderId, target_type: "system" };
    }
    return { order_id: orderId, target_type: "distributor", target_distributor: target };
  });
}

export function canPreviewAttribution(
  orderIds: string[],
  target: string,
  reasonCode: string,
  reasonText: string,
): boolean {
  return orderIds.length > 0
    && Boolean(target)
    && Boolean(reasonCode)
    && (reasonCode !== "other" || Boolean(reasonText.trim()));
}
