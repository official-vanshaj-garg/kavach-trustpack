import type { ImportData, PackDocumentsData, PackSummary } from "../types/api";
import { requestJson } from "./client";

export function listPacks(signal?: AbortSignal): Promise<{ packs: PackSummary[] }> {
  return requestJson<{ packs: PackSummary[] }>("/packs", { signal });
}

export function importPack(file: File, signal?: AbortSignal): Promise<ImportData> {
  const form = new FormData();
  form.append("file", file);
  return requestJson<ImportData>("/packs/import", {
    method: "POST",
    body: form,
    isJson: false,
    requireCsrf: true,
    signal,
    timeoutMs: 30_000,
  });
}

export function getPackDocuments(
  packId: number,
  signal?: AbortSignal,
): Promise<PackDocumentsData> {
  return requestJson<PackDocumentsData>(`/packs/${packId}/documents`, { signal });
}
