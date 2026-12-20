import type { AskData } from "../types/api";
import { requestJson } from "./client";
import { isAskData } from "./validators";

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
