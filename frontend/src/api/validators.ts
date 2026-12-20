import type { CheckState } from "../types/api";

const IDENTIFIER_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/;
const CITATION_ID_RE = /^C[1-9][0-9]*$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const UTC_Z_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$/;
const CHECK_KEYS = new Set(["signature", "scope", "hashes", "time", "version", "activation"]);

export function isPlainRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isNonEmptyString(v: unknown, maxLen?: number): v is string {
  return typeof v === "string" && v.length > 0 && (maxLen === undefined || v.length <= maxLen);
}

function isPosSafeInt(v: unknown): v is number {
  return typeof v === "number" && Number.isSafeInteger(v) && v > 0;
}

function isNonNegSafeInt(v: unknown): v is number {
  return typeof v === "number" && Number.isSafeInteger(v) && v >= 0;
}

function isNullableString(v: unknown): v is string | null {
  return v === null || typeof v === "string";
}

function isCheckState(v: unknown): v is CheckState {
  return v === "passed" || v === "failed" || v === "not_evaluated";
}

export function isChecksMap(v: unknown): v is Record<string, CheckState> {
  if (!isPlainRecord(v)) {
    return false;
  }
  const entries = Object.entries(v);
  if (entries.length === 0) {
    return false;
  }
  return entries.every(([k, val]) => CHECK_KEYS.has(k) && isCheckState(val));
}

export function isHealthData(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    isNonEmptyString(v.app) &&
    typeof v.db === "boolean" &&
    typeof v.cedar_ready === "boolean" &&
    typeof v.ai_ready === "boolean" &&
    isNonEmptyString(v.model) &&
    isNonEmptyString(v.version)
  );
}

export function isAuthData(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    isPlainRecord(v.user) &&
    isNonEmptyString(v.user.id) &&
    (v.user.role === "reader" || v.user.role === "reviewer") &&
    isNonEmptyString(v.csrf_token)
  );
}

export function isPackSummary(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    isPosSafeInt(v.id) &&
    isNonEmptyString(v.title, 120) &&
    isPosSafeInt(v.version) &&
    v.version <= 1_000_000 &&
    (v.access === "public" || v.access === "reviewer") &&
    typeof v.publisher === "string" &&
    IDENTIFIER_RE.test(v.publisher) &&
    typeof v.issued_at === "string" &&
    UTC_Z_RE.test(v.issued_at) &&
    typeof v.expires_at === "string" &&
    UTC_Z_RE.test(v.expires_at) &&
    isNonNegSafeInt(v.doc_count)
  );
}

export function isPacksList(v: unknown): boolean {
  return isPlainRecord(v) && Array.isArray(v.packs) && v.packs.every(isPackSummary);
}

export function isImportData(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    isPackSummary(v.pack) &&
    (v.reason === "ACCEPTED" || v.reason === "ALREADY_INSTALLED") &&
    isChecksMap(v.checks)
  );
}

export function isSignedDocument(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    typeof v.doc_id === "string" &&
    IDENTIFIER_RE.test(v.doc_id) &&
    isNonEmptyString(v.title, 120) &&
    isNonEmptyString(v.source_name, 200) &&
    (v.source_url === null || (typeof v.source_url === "string" && v.source_url.length <= 500)) &&
    isNonEmptyString(v.source_section, 200) &&
    isNonEmptyString(v.text, 12_000) &&
    typeof v.sha256 === "string" &&
    SHA256_RE.test(v.sha256)
  );
}

export function isPackDocumentsData(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    isPosSafeInt(v.pack_id) &&
    isPosSafeInt(v.version) &&
    v.version <= 1_000_000 &&
    Array.isArray(v.documents) &&
    v.documents.every(isSignedDocument)
  );
}

export function isEvidence(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    typeof v.citation_id === "string" &&
    CITATION_ID_RE.test(v.citation_id) &&
    isPosSafeInt(v.pack_id) &&
    isPosSafeInt(v.version) &&
    v.version <= 1_000_000 &&
    typeof v.doc_id === "string" &&
    IDENTIFIER_RE.test(v.doc_id) &&
    isNonEmptyString(v.title, 120) &&
    typeof v.source_name === "string" &&
    v.source_name.length <= 200 &&
    (v.source_url === null || (typeof v.source_url === "string" && v.source_url.length <= 500)) &&
    typeof v.source_section === "string" &&
    v.source_section.length <= 200 &&
    isNonEmptyString(v.excerpt) &&
    isNonNegSafeInt(v.start_offset) &&
    isPosSafeInt(v.end_offset) &&
    v.end_offset > v.start_offset
  );
}

export function isSearchData(v: unknown): boolean {
  return isPlainRecord(v) && Array.isArray(v.hits) && v.hits.every(isEvidence);
}

export function isAskData(v: unknown): boolean {
  if (!isPlainRecord(v)) {
    return false;
  }
  if (
    (v.mode !== "ai" && v.mode !== "sources" && v.mode !== "no_evidence") ||
    typeof v.answer !== "string" ||
    !Array.isArray(v.citations) ||
    !v.citations.every(isEvidence) ||
    !isNullableString(v.model) ||
    !isNonNegSafeInt(v.elapsed_ms)
  ) {
    return false;
  }
  if (v.mode === "no_evidence") {
    return v.answer === "" && v.citations.length === 0 && v.model === null;
  }
  if (v.mode === "sources") {
    return v.answer === "" && v.citations.length >= 1;
  }
  return v.answer.length > 0 && v.citations.length >= 1 && v.citations.length <= 3 && isNonEmptyString(v.model);
}

export function isAuditEvent(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    isPosSafeInt(v.id) &&
    typeof v.occurred_at === "string" &&
    UTC_Z_RE.test(v.occurred_at) &&
    isNullableString(v.user_id) &&
    isNonEmptyString(v.action) &&
    isNonEmptyString(v.outcome) &&
    isNonEmptyString(v.reason_code) &&
    isNullableString(v.pack_ref) &&
    isNullableString(v.policy_id) &&
    isNonEmptyString(v.request_id) &&
    typeof v.safe_detail === "string"
  );
}

export function isAuditData(v: unknown): boolean {
  return (
    isPlainRecord(v) &&
    Array.isArray(v.events) &&
    v.events.every(isAuditEvent) &&
    (v.next_cursor === null || isPosSafeInt(v.next_cursor))
  );
}
