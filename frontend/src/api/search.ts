import type { SearchData } from "../types/api";
import { requestJson } from "./client";

export function searchEvidence(
  query: string,
  packId?: number,
  signal?: AbortSignal,
): Promise<SearchData> {
  const payload: { query: string; pack_id?: number } = { query };
  if (packId !== undefined) {
    payload.pack_id = packId;
  }
  return requestJson<SearchData>("/search", {
    method: "POST",
    body: JSON.stringify(payload),
    requireCsrf: true,
    signal,
  });
}
