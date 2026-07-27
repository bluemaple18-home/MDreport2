export type DoohCategory = "DOOH外部" | "DOOH北流";

export function matchesDoohCategory(row: Record<string, unknown>, category: DoohCategory): boolean {
  const levelD = String(row["分類層級D"] ?? "").trim();
  if (levelD) {
    return levelD === category;
  }
  return String(row["最終經銷商"] ?? row["經銷商"] ?? "").trim() === category;
}
