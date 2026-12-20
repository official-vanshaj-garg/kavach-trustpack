export type UserRole = "reader" | "reviewer";

export interface UserInfo {
  id: string;
  role: UserRole;
}

export interface AuthData {
  user: UserInfo;
  csrf_token: string;
}

export interface HealthData {
  app: string;
  db: boolean;
  cedar_ready: boolean;
  ai_ready: boolean;
  model: string;
  version: string;
}

export type CheckState = "passed" | "failed" | "not_evaluated";

export interface PackSummary {
  id: number;
  title: string;
  version: number;
  access: "public" | "reviewer";
  publisher: string;
  issued_at: string;
  expires_at: string;
  doc_count: number;
}

export interface ImportData {
  pack: PackSummary;
  reason: "ACCEPTED" | "ALREADY_INSTALLED";
  checks: Record<string, CheckState>;
}

export interface SignedDocument {
  doc_id: string;
  title: string;
  source_name: string;
  source_url: string | null;
  source_section: string;
  text: string;
  sha256: string;
}

export interface PackDocumentsData {
  pack_id: number;
  version: number;
  documents: SignedDocument[];
}

export interface Evidence {
  citation_id: string;
  pack_id: number;
  version: number;
  doc_id: string;
  title: string;
  source_name: string;
  source_url: string | null;
  source_section: string;
  excerpt: string;
  start_offset: number;
  end_offset: number;
}

export interface SearchData {
  hits: Evidence[];
}

export type AskMode = "ai" | "sources" | "no_evidence";

export interface AskData {
  mode: AskMode;
  answer: string;
  citations: Evidence[];
  model: string | null;
  elapsed_ms: number;
}

export interface AuditEvent {
  id: number;
  occurred_at: string;
  user_id: string | null;
  action: string;
  outcome: string;
  reason_code: string;
  pack_ref: string | null;
  policy_id: string | null;
  request_id: string;
  safe_detail: string;
}

export interface AuditData {
  events: AuditEvent[];
  next_cursor: number | null;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
  checks?: Record<string, CheckState>;
}
