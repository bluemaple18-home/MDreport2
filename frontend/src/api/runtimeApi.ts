import type {
  ActionType,
  MainTab,
  RuntimeContext,
  RuntimeEnvelope,
  RuntimeFrameResult,
  SspMediaDemandResponse,
  RuntimeStatusResult,
  SspMediaDemandSlot,
  DspOrderAttributionChange,
  SubTab,
} from "../types";

function resolveApiBase(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL || "").trim();
  if (!raw) {
    return "";
  }
  return raw.replace(/\/+$/, "");
}

function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const base = resolveApiBase();
  return `${base}${normalizedPath}`;
}

const inFlightFrameRequests = new Map<string, Promise<RuntimeEnvelope<RuntimeFrameResult>>>();

function runtimeContextPayload(ctx: RuntimeContext): Record<string, string> {
  const payload: Record<string, string> = {
    root: ctx.root,
    env: ctx.env,
    manifest: ctx.manifest,
    workflow: ctx.workflow,
    template_version: ctx.template_version,
    rule_version: ctx.rule_version,
    artifact_root: ctx.artifact_root,
  };
  if (ctx.sandbox) {
    payload.sandbox = ctx.sandbox;
  }
  return payload;
}

function withQuery(ctx: RuntimeContext): string {
  return new URLSearchParams(runtimeContextPayload(ctx)).toString();
}

export function buildExportDownloadUrl(
  ctx: RuntimeContext,
  artifactPath: string,
  route?: { main_tab?: MainTab; sub_tab?: SubTab },
): string {
  const params = new URLSearchParams({
    root: ctx.root,
    env: ctx.env,
    manifest: ctx.manifest,
    workflow: ctx.workflow,
    template_version: ctx.template_version,
    rule_version: ctx.rule_version,
    artifact_root: ctx.artifact_root,
    artifact_path: artifactPath,
  });
  if (ctx.sandbox) {
    params.set("sandbox", ctx.sandbox);
  }
  if (route?.main_tab) {
    params.set("main_tab", route.main_tab);
  }
  if (route?.sub_tab) {
    params.set("sub_tab", route.sub_tab);
  }
  return `${buildApiUrl("/api/export/download")}?${params.toString()}`;
}

async function parseEnvelope<T>(resp: Response): Promise<RuntimeEnvelope<T>> {
  const payload = (await resp.json()) as RuntimeEnvelope<T>;
  if (!resp.ok) {
    return {
      status: "error",
      error_code: payload.error_code || "HTTP_ERROR",
      message: payload.message || `HTTP ${resp.status}`,
      details: payload.details,
      result: payload.result,
    };
  }
  return payload;
}

export async function fetchStatus(ctx: RuntimeContext): Promise<RuntimeEnvelope<RuntimeStatusResult>> {
  const resp = await fetch(buildApiUrl("/api/status"), {
    method: "POST",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(runtimeContextPayload(ctx)),
  });
  return parseEnvelope<RuntimeStatusResult>(resp);
}

export async function fetchFrame(
  ctx: RuntimeContext,
  period?: { period_week_start: string; period_week_end: string },
  route?: { main_tab?: MainTab; sub_tab?: SubTab },
  options?: { row_limit?: number },
): Promise<RuntimeEnvelope<RuntimeFrameResult>> {
  const payload: Record<string, string | number> = runtimeContextPayload(ctx);
  if (period?.period_week_start) {
    payload.period_week_start = period.period_week_start;
  }
  if (period?.period_week_end) {
    payload.period_week_end = period.period_week_end;
  }
  if (route?.main_tab) {
    payload.main_tab = route.main_tab;
  }
  if (route?.sub_tab) {
    payload.sub_tab = route.sub_tab;
  }
  if (options?.row_limit && options.row_limit > 0) {
    payload.row_limit = options.row_limit;
  }
  const url = buildApiUrl("/api/frame");
  const requestKey = `${url}:${JSON.stringify(payload)}`;
  const existing = inFlightFrameRequests.get(requestKey);
  if (existing) {
    return existing;
  }
  const request = fetch(url, {
    method: "POST",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  })
    .then((resp) => parseEnvelope<RuntimeFrameResult>(resp))
    .finally(() => {
      inFlightFrameRequests.delete(requestKey);
    });
  inFlightFrameRequests.set(requestKey, request);
  return request;
}

export async function fetchSspMediaDemand(
  ctx: RuntimeContext,
  params: {
    category: string;
    source: string;
    period_week_start: string;
    period_week_end: string;
    scope_mode: "all" | "07-22";
    day_limit: number;
    threshold: number;
    only_unmet: boolean;
  },
): Promise<RuntimeEnvelope<SspMediaDemandResponse>> {
  const payload = {
    ...runtimeContextPayload(ctx),
    workflow: "ssp",
    category: params.category,
    source: params.source,
    period_week_start: params.period_week_start,
    period_week_end: params.period_week_end,
    scope_mode: params.scope_mode,
    day_limit: params.day_limit,
    threshold: params.threshold,
    only_unmet: params.only_unmet,
  };
  const resp = await fetch(buildApiUrl("/api/ssp/media-demand"), {
    method: "POST",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  return parseEnvelope<SspMediaDemandResponse>(resp);
}

export type ActionPayload = {
  action: ActionType;
  main_tab?: MainTab;
  sub_tab?: SubTab;
  rows?: Array<Record<string, unknown>>;
  updates?: Array<Record<string, unknown>>;
  ssp_media_slots?: SspMediaDemandSlot[];
  month?: string;
  zone_group_id?: number;
  date?: string;
  monthly_p4_inputs?: Record<string, number>;
  template_kind?: "base" | "check";
  filename?: string;
  content_base64?: string;
  changes?: DspOrderAttributionChange[];
  reason_code?: string;
  reason_text?: string;
  actor_email?: string;
  period_preset?:
    | "last_week"
    | "two_weeks_ago"
    | "three_weeks_ago"
    | "four_weeks_ago"
    | "current_week"
    | "current_month"
    | "last_7_days"
    | "last_14_days"
    | "custom";
  period_week_start?: string;
  period_week_end?: string;
};

export async function postAction(
  ctx: RuntimeContext,
  payload: ActionPayload,
): Promise<RuntimeEnvelope<Record<string, unknown>>> {
  const resp = await fetch(buildApiUrl("/api/action"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ...ctx, ...payload }),
  });
  return parseEnvelope<Record<string, unknown>>(resp);
}
