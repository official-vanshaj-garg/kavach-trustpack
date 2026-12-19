import type { AskData } from "../types/api";
import { requestJson } from "./client";

function isAskData(v: unknown): boolean {
  if (typeof v !== "object" || v === null || Array.isArray(v)) {
    return false;
  }
  const r = v as Record<string, unknown>;
  return (
    (r.mode === "ai" || r.mode === "sources" || r.mode === "no_evidence") &&
    typeof r.answer === "string" &&
    Array.isArray(r.citations) &&
    (r.model === null || typeof r.model === "string") &&
    typeof r.elapsed_ms === "number"
  );
}

export function askQuestion(
  question: string,
  packId?: number,
  signal?: AbortSignal,
): Promise<AskData> {
  const payload: { question: string; pack_id?: number } = { question };
  if (packId !== undefined) {
    payload.pack_id = packId;
  }
  return requestJson<AskData>("/ask", {
    method: "POST",
    body: JSON.stringify(payload),
    requireCsrf: true,
    signal,
    timeoutMs: 65_000,
    validateData: isAskData,
  });
}
