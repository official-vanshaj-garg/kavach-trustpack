import type { AuditData } from "../types/api";
import { requestJson } from "./client";

function isAuditData(v: unknown): boolean {
  if (typeof v !== "object" || v === null || Array.isArray(v)) {
    return false;
  }
  const r = v as Record<string, unknown>;
  return (
    Array.isArray(r.events) &&
    (r.next_cursor === null || typeof r.next_cursor === "number")
  );
}

export function listAudit(
  limit = 50,
  beforeId?: number,
  signal?: AbortSignal,
): Promise<AuditData> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (beforeId !== undefined) {
    params.set("before_id", String(beforeId));
  }
  return requestJson<AuditData>(`/audit?${params.toString()}`, {
    signal,
    validateData: isAuditData,
  });
}
