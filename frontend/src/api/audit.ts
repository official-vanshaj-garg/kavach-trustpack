import type { AuditData } from "../types/api";
import { requestJson } from "./client";
import { isAuditData } from "./validators";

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
