import type { ImportData, PackDocumentsData, PackSummary } from "../types/api";
import { requestJson } from "./client";
import { isImportData, isPackDocumentsData, isPacksList } from "./validators";

export function listPacks(signal?: AbortSignal): Promise<{ packs: PackSummary[] }> {
  return requestJson<{ packs: PackSummary[] }>("/packs", {
    signal,
    validateData: isPacksList,
  });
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
    validateData: isImportData,
  });
}

export function getPackDocuments(
  packId: number,
  signal?: AbortSignal,
): Promise<PackDocumentsData> {
  return requestJson<PackDocumentsData>(`/packs/${packId}/documents`, {
    signal,
    validateData: isPackDocumentsData,
  });
}
