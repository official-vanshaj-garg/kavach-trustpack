import type { ImportData, PackDocumentsData, PackSummary } from "../types/api";
import { requestJson } from "./client";

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isPackSummary(v: unknown): boolean {
  return (
    isRecord(v) &&
    typeof v.id === "number" &&
    typeof v.title === "string" &&
    typeof v.version === "number" &&
    (v.access === "public" || v.access === "reviewer") &&
    typeof v.publisher === "string" &&
    typeof v.doc_count === "number"
  );
}

function isPacksList(v: unknown): boolean {
  return isRecord(v) && Array.isArray(v.packs) && v.packs.every(isPackSummary);
}

function isImportData(v: unknown): boolean {
  return (
    isRecord(v) &&
    isPackSummary(v.pack) &&
    (v.reason === "ACCEPTED" || v.reason === "ALREADY_INSTALLED") &&
    isRecord(v.checks)
  );
}

function isPackDocumentsData(v: unknown): boolean {
  return (
    isRecord(v) &&
    typeof v.pack_id === "number" &&
    typeof v.version === "number" &&
    Array.isArray(v.documents)
  );
}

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
