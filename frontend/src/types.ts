// Mirror of backend/app/contracts.py. Keep both in sync.
export type Role = "student" | "validator";

export interface User {
  username: string;
  display_name: string;
  role: Role;
  is_demo?: boolean;
}

export interface LoginResponse {
  token: string;
  user: User;
}

export interface Procedure {
  id: string;
  title: string;
}

export interface ExtractionResult {
  document_id: string;
  filename: string;
  document_type: string;
  confidence: number;
  fields: Record<string, { value: string; confidence: number; box: number[] | null; needs_verification?: boolean }>;
  warnings: string[];
  ocr_text?: string;
}

export interface Issue {
  code: string;
  severity: "error" | "warning";
  message: string;
  document_type: string | null;
  field: string | null;
}

export interface Report {
  application_id: string;
  procedure_id: string;
  created_at: string | null;
  updated_at: string | null;
  status: "INCOMPLETE" | "BLOCKED" | "READY_FOR_REVIEW" | "APPROVED";
  checklist: { document_type: string; label: string; provided: boolean }[];
  issues: Issue[];
  form: Record<string, string>;
  approved_by: string | null;
  blocked_by: string | null;
  blocked_reason: string | null;
}

export interface Application {
  id: string;
  procedure_id: string;
  owner?: string | null;
  status: Report["status"];
  created_at: string | null;
  updated_at: string | null;
  documents: ExtractionResult[];
}

export interface ChatResponse {
  answer: string;
  citations: { source: string; section: string; excerpt: string }[];
}
